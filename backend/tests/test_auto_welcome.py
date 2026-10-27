import datetime as dt
import smtplib

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Activity, Lead, WelcomeMessage, WhatsAppMessage, Workspace
from app.services import auto_welcome
from tests.conftest import Client, signup
from tests.test_company_email import SETUP, smtp  # noqa: F401  (fixture)
from tests.test_phone_privacy import _member
from tests.test_realestate import _project
from tests.test_whatsapp import TEMPLATES, _connect, meta  # noqa: F401  (fixture)

TEMPLATE = {"name": "site_visit_reminder", "language": "en", "body": TEMPLATES[1]["components"][0]["text"], "body_params": 3, "param_names": ["1", "2", "3"], "header": None}


def _rows(app):
    with app.app_context(), bypass_scope():
        return [(w.channel, w.status, w.detail) for w in db.session.query(WelcomeMessage).order_by(WelcomeMessage.created_at)]


def _lead(cl, **over):
    body = {"first_name": "Priya", "last_name": "Mehta", "email": "priya@example.com", "phone": "+91 98765 43210", "source": "99acres", **over}
    r = cl.post("/api/v1/leads", json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _email_on(cl, **extra):
    r = cl.put("/api/v1/auto-welcome/settings", json={"enabled": True, "email": {"enabled": True}, **extra})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def test_off_by_default_and_owner_only(app, smtp):
    owner, _ = signup(app)
    owner.put("/api/v1/emails/company", json=SETUP)
    d = owner.get("/api/v1/auto-welcome/settings").get_json()["data"]
    assert d["settings"]["enabled"] is False and "rep_name" in d["placeholders"]
    _lead(owner)
    assert _rows(app) == [] and smtp["sent"] == []
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    assert rep.get("/api/v1/auto-welcome/settings").status_code == 403
    assert rep.put("/api/v1/auto-welcome/settings", json={"enabled": True}).status_code == 403


def test_welcome_email_names_the_rep_and_doesnt_count_as_contact(app, smtp):
    owner, _ = signup(app)
    owner.put("/api/v1/emails/company", json=SETUP)
    _member(app, owner, "sales_rep", "ravi@acme.io")
    rep_id = next(m["user_id"] for m in owner.get("/api/v1/team/members").get_json()["data"] if m["email"] == "ravi@acme.io")
    pid, _ = _project(owner)
    _email_on(owner)
    lead = _lead(owner, owner_id=rep_id, project_id=pid)
    assert _rows(app) == [("email", "sent", None)]
    msg = smtp["sent"][-1]
    assert msg["To"] == "priya@example.com" and msg["Subject"] == "Thanks for your enquiry, Priya"
    assert msg["From"] == "Ravi | Acme Homes <sales@acme.io>" and msg["Reply-To"] == "ravi@acme.io"
    text = msg.get_body().get_content()
    assert "Ireo Victory Valley" in text and "Ravi from Acme Studio" in text and "{{" not in text
    got = owner.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]
    assert got["status"] == "new" and got["last_contacted_at"] is None
    with app.app_context(), bypass_scope():
        a = db.session.query(Activity).filter_by(lead_id=lead["id"], type="email").one()
        assert a.title.startswith("Welcome email sent") and a.data["auto_welcome"] and a.user_id is None
    # never twice, however often it is queued or the job runs
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one().id
        assert auto_welcome.on_lead_created(ws, lead["id"]) == 0
        auto_welcome.process(ws)
    assert len(smtp["sent"]) == 1
    assert owner.get("/api/v1/auto-welcome/log").get_json()["data"][0]["lead_name"] == "Priya Mehta"


def test_whatsapp_uses_the_approved_template_with_filled_variables(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    pid, _ = _project(owner)
    r = owner.put("/api/v1/auto-welcome/settings", json={"enabled": True, "email": {"enabled": False}, "whatsapp": {"enabled": True}})
    assert r.status_code == 422  # needs a template first
    r = owner.put("/api/v1/auto-welcome/settings", json={"enabled": True, "email": {"enabled": False},
                                                         "whatsapp": {"enabled": True, "template": TEMPLATE, "params": ["{{first_name}}", "{{project}}"]}})
    assert r.status_code == 422  # every variable must be filled
    r = owner.put("/api/v1/auto-welcome/settings", json={"enabled": True, "email": {"enabled": False},
                                                         "whatsapp": {"enabled": True, "template": TEMPLATE, "params": ["{{first_name}}", "{{project}}", "{{rep_name}} at {{company}}"]}})
    assert r.status_code == 200, r.get_json()
    lead = _lead(owner, project_id=pid)
    assert _rows(app) == [("whatsapp", "sent", None)]
    sent = meta.messages[-1]
    assert sent["to"] == "919876543210" and sent["template"]["name"] == "site_visit_reminder"
    assert [p["text"] for p in sent["template"]["components"][0]["parameters"]] == ["Priya", "Ireo Victory Valley", "Asha Rao at Acme Studio"]
    with app.app_context(), bypass_scope():
        m = db.session.query(WhatsAppMessage).one()
        assert m.user_id is None  # the chat shows it as "Automation"
        assert db.session.get(Lead, lead["id"]).last_contacted_at is None


def test_media_header_templates_and_unknown_placeholders_are_refused(app):
    owner, _ = signup(app)
    r = owner.put("/api/v1/auto-welcome/settings", json={"whatsapp": {"template": {**TEMPLATE, "header": "DOCUMENT"}}})
    assert r.status_code == 422
    r = owner.put("/api/v1/auto-welcome/settings", json={"email": {"body": "Hi {{nickname}}"}})
    assert r.status_code == 422 and "nickname" in r.get_json()["error"]["message"]


def test_failures_are_honest(app, smtp, meta):
    owner, _ = signup(app)
    owner.put("/api/v1/emails/company", json=SETUP)
    owner.put("/api/v1/auto-welcome/settings", json={"enabled": True, "whatsapp": {"enabled": True, "template": TEMPLATE, "params": ["a", "b", "c"]}})
    smtp["fail_send"] = smtplib.SMTPRecipientsRefused({"priya@example.com": (550, b"no such user")})
    lead = _lead(owner)  # WhatsApp was never connected
    rows = {c: (s, d) for c, s, d in _rows(app)}
    assert rows["whatsapp"][0] == "failed" and "Connect WhatsApp" in rows["whatsapp"][1]
    assert rows["email"][0] == "failed" and rows["email"][1]
    with app.app_context(), bypass_scope():
        titles = {a.title for a in db.session.query(Activity).filter_by(lead_id=lead["id"])}
    assert "Welcome WhatsApp not sent" in titles and any(t.startswith("Welcome email not sent") for t in titles)


def test_rules_skip_duplicates_dnc_source_and_budget(app, smtp):
    owner, _ = signup(app)
    owner.put("/api/v1/emails/company", json=SETUP)
    _lead(owner, email="old@example.com", phone="9876500000")
    _email_on(owner, rules={"sources": ["99acres", "website_form"], "min_budget": 5000000, "allow_no_budget": False})
    _lead(owner, first_name="Dup", email="old@example.com", phone="9876511111", budget_max=9000000)
    _lead(owner, first_name="Dnc", email="dnc@example.com", phone="9876522222", budget_max=9000000, tags=["DNC"])
    _lead(owner, first_name="Fb", email="fb@example.com", phone="9876533333", budget_max=9000000, source="facebook")
    _lead(owner, first_name="Cheap", email="cheap@example.com", phone="9876544444", budget_max=2000000)
    _lead(owner, first_name="Nobudget", email="nb@example.com", phone="9876555555")
    _lead(owner, first_name="Good", email="good@example.com", phone="9876566666", budget_max=9000000)
    details = [d for _, s, d in _rows(app) if s == "skipped"]
    assert details == ["Already in the CRM as another lead or client", "Tagged “dnc”", "Source “facebook” isn't in your list",
                       "Budget below your minimum", "No budget on the lead"]
    assert [m["To"] for m in smtp["sent"]] == ["good@example.com"]


def test_website_form_and_imports(app, smtp):
    owner, _ = signup(app)
    owner.put("/api/v1/emails/company", json=SETUP)
    _email_on(owner)
    with app.app_context(), bypass_scope():
        token = db.session.query(Workspace).one().settings["public_form_token"]
    r = Client(app).post(f"/api/v1/public/forms/{token}", json={"first_name": "Web", "email": "web@example.com"})
    assert r.status_code == 200, r.get_json()
    assert smtp["sent"][-1]["To"] == "web@example.com"
    mapping = {"full_name": "Name", "email": "Email"}
    rows = [{"Name": "Old Client", "Email": "old1@example.com"}]
    owner.post("/api/v1/import/commit", json={"entity_type": "leads", "mapping": mapping, "rows": rows, "skip_duplicates": False})
    assert len(smtp["sent"]) == 1  # imports are left alone unless the owner allows them
    _email_on(owner, rules={"include_imports": True})
    owner.post("/api/v1/import/commit", json={"entity_type": "leads", "mapping": mapping, "rows": [{"Name": "New Client", "Email": "new1@example.com"}], "skip_duplicates": False})
    assert smtp["sent"][-1]["To"] == "new1@example.com"


def test_daily_limit_old_and_stuck_rows(app, smtp):
    owner, _ = signup(app)
    owner.put("/api/v1/emails/company", json=SETUP)
    _email_on(owner, daily_limit=1)
    _lead(owner, email="a@example.com", phone="9876500001")
    _lead(owner, email="b@example.com", phone="9876500002")
    assert [s for _, s, _ in _rows(app)] == ["sent", "skipped"] and "Daily limit of 1" in _rows(app)[1][2]
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one()
        l1, l2 = [l.id for l in db.session.query(Lead).order_by(Lead.created_at).limit(2)]
        db.session.query(WelcomeMessage).delete()
        old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)
        db.session.add(WelcomeMessage(workspace_id=ws.id, lead_id=l1, channel="email", status="pending", created_at=old))
        db.session.add(WelcomeMessage(workspace_id=ws.id, lead_id=l2, channel="email", status="sending", updated_at=old))
        db.session.commit()
        auto_welcome.process(ws.id)
    got = sorted(_rows(app), key=lambda r: r[1])
    assert got[0][1] == "failed" and "Not retried" in got[0][2]
    assert got[1][1] == "skipped" and "2 days" in got[1][2]
    assert len(smtp["sent"]) == 1


def test_leads_awaiting_review_wait_for_acceptance(app, smtp):
    owner, _ = signup(app)
    owner.put("/api/v1/emails/company", json=SETUP)
    _email_on(owner)
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one().id
    lead = _lead(owner)  # its welcome goes out at once; start again as if it had arrived awaiting review
    smtp["sent"].clear()
    with app.app_context(), bypass_scope():
        db.session.query(WelcomeMessage).delete()
        db.session.query(Lead).filter_by(id=lead["id"]).update({"status": "pending_review"})
        db.session.commit()
        auto_welcome._queue(ws, [lead["id"]], ["email"], "99acres")
        db.session.commit()
        auto_welcome.process(ws)
    assert _rows(app) == [("email", "pending", None)] and len(smtp["sent"]) == 0
    with app.app_context(), bypass_scope():
        db.session.query(Lead).filter_by(id=lead["id"]).update({"status": "new"})
        db.session.commit()
        auto_welcome.process(ws)
    assert _rows(app) == [("email", "sent", None)] and len(smtp["sent"]) == 1

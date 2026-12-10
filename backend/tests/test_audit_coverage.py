"""Audit logs cover sign-ins, impersonation, sales teams, towers, chats, site visits and admin test emails; the admin page filters by workspace and person."""
import csv
import io

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import AuditLog
from tests.conftest import Client, SIGNUP, signup
from tests.test_admin_and_security import admin_login, make_admin
from tests.test_phone_privacy import _member, _user_id
from tests.test_site_visits import _png, _projects


def _actions(app, prefix=""):
    with app.app_context(), bypass_scope():
        return [r.action for r in db.session.query(AuditLog).filter(AuditLog.action.like(f"{prefix}%")).order_by(AuditLog.created_at)]


def test_sign_ins_sign_outs_and_devices_are_audited(app):
    signup(app)
    bad = Client(app)
    assert bad.post("/api/v1/auth/login", json={"email": SIGNUP["email"], "password": "wrong-password"}).status_code == 401
    assert bad.post("/api/v1/auth/login", json={"email": "nobody@x.io", "password": "wrong-password"}).status_code == 401
    phone, laptop = Client(app), Client(app)
    for c in (phone, laptop):
        assert c.post("/api/v1/auth/login", json={"email": SIGNUP["email"], "password": SIGNUP["password"]}).status_code == 200
    other = next(s for s in laptop.get("/api/v1/auth/sessions").get_json()["data"] if not s["current"])
    assert laptop.delete(f"/api/v1/auth/sessions/{other['id']}").status_code == 200
    assert laptop.post("/api/v1/auth/logout").status_code == 200
    acts = _actions(app, "auth.")
    assert acts.count("auth.login_failed") == 2 and acts.count("auth.login_success") == 2
    assert "auth.session_revoked" in acts and acts[-1] == "auth.logout"
    with app.app_context(), bypass_scope():
        ok_row = db.session.query(AuditLog).filter_by(action="auth.login_success").first()
        assert ok_row.actor_label == SIGNUP["email"] and ok_row.workspace_id is not None and ok_row.summary == f"Signed in: {SIGNUP['email']}"
        unknown = db.session.query(AuditLog).filter(AuditLog.action == "auth.login_failed", AuditLog.actor_label == "nobody@x.io").one()
        assert unknown.actor_type == "system"

    email, pw = make_admin(app)
    adm = admin_login(app, email, pw)
    adm.post("/admin-api/v1/auth/logout")
    assert _actions(app, "admin.") == ["admin.login_success", "admin.logout"]


def test_impersonation_end_and_who_was_behind_it(app):
    import pyotp

    from app.core import crypto
    from app.models import AdminUser

    cust, me = signup(app)
    email, pw = make_admin(app)
    adm = admin_login(app, email, pw)
    secret = pyotp.random_base32()
    with app.app_context(), bypass_scope():
        db.session.query(AdminUser).filter_by(email=email).update({"totp_secret_enc": crypto.encrypt(secret)})
        db.session.commit()
    assert adm.post("/admin-api/v1/auth/reverify", json={"code": pyotp.TOTP(secret).now()}).status_code == 200
    uid = adm.get("/admin-api/v1/users?q=asha").get_json()["data"][0]["id"]
    r = adm.post(f"/admin-api/v1/users/{uid}/impersonate", json={"workspace_id": me["workspace"]["id"], "confirm": True, "reason": "ticket 42"})
    assert r.status_code == 200, r.get_json()
    code = r.get_json()["data"]["url"].split("code=")[1]
    sup = Client(app)
    assert sup.post("/api/v1/auth/impersonate/exchange", json={"code": code}).status_code == 200
    sup.post("/api/v1/leads", json={"first_name": "Made by support"})
    sup.post("/api/v1/auth/logout")
    logs = adm.get("/admin-api/v1/audit-logs?action=lead.created").get_json()["data"]
    assert logs[0]["impersonator_label"] == email
    assert _actions(app, "admin.impersonation") == ["admin.impersonation_granted", "admin.impersonation_started", "admin.impersonation_ended"]
    assert "admin.reverified" in _actions(app, "admin.")


def test_sales_teams_towers_and_chats_are_audited(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    t = owner.post("/api/v1/teams", json={"name": "North"}).get_json()["data"]
    owner.patch(f"/api/v1/teams/{t['id']}", json={"name": "North Gurgaon"})
    owner.delete(f"/api/v1/teams/{t['id']}")
    assert _actions(app, "team.")[-3:] == ["team.created", "team.updated", "team.deleted"]

    a, _ = _projects(owner)
    tower = owner.get(f"/api/v1/projects/{a['id']}").get_json()["data"]["towers"][0]
    assert owner.patch(f"/api/v1/projects/{a['id']}/towers/{tower['id']}", json={"name": "D1"}).status_code == 200
    assert owner.post(f"/api/v1/projects/{a['id']}/towers/{tower['id']}/floors", json={"count": 1, "units_per_floor": 2}).status_code == 200
    owner.put(f"/api/v1/projects/{a['id']}/pin", json={"duration": "7d"})
    acts = _actions(app)
    assert {"tower.updated", "tower.floors_added", "project.pinned"} <= set(acts)

    g = owner.post("/api/v1/chat/conversations", json={"kind": "group", "title": "Sales floor", "member_ids": [_user_id(rep)]}).get_json()["data"]
    m = owner.post(f"/api/v1/chat/conversations/{g['id']}/messages", json={"body": "secret price 1.2 Cr"}).get_json()["data"]
    owner.delete(f"/api/v1/chat/messages/{m['id']}")
    owner.delete(f"/api/v1/chat/conversations/{g['id']}/members/{_user_id(rep)}")
    chat = _actions(app, "chat.")
    assert chat == ["chat.group_created", "chat.message_sent", "chat.message_deleted", "chat.member_removed"]
    with app.app_context(), bypass_scope():
        assert not db.session.query(AuditLog).filter(AuditLog.summary.ilike("%secret price%")).count()  # message text never stored


def test_site_visit_signoff_and_report_download(app):
    owner, _ = signup(app)
    a, _ = _projects(owner)
    lead = owner.post("/api/v1/leads", json={"first_name": "Priya", "phone": "+91 98765 43210"}).get_json()["data"]
    s = owner.post("/api/v1/site-visits/signoffs", json={"lead_id": lead["id"], "client_name": "Priya", "societies": [{"project_id": a["id"], "ratings": {"location": 4}}],
                                                         "signature": _png()}).get_json()["data"]
    owner.post(f"/api/v1/site-visits/signoffs/{s['id']}/report.pdf", json={})  # preview: not logged
    owner.post(f"/api/v1/site-visits/signoffs/{s['id']}/report.pdf?download=1", json={})
    assert _actions(app, "site_visit.") == ["site_visit.signed", "site_visit.report_downloaded"]


def test_admin_test_email_filters_and_csv(app):
    signup(app)
    signup(app, email="b@x.io", name="Bina", company_name="Other Co")
    email, pw = make_admin(app)
    adm = admin_login(app, email, pw)
    assert adm.post("/admin-api/v1/email-templates/password_reset/send-test").status_code == 200
    assert "admin.email_template_test_sent" in _actions(app, "admin.")
    rows = adm.get("/admin-api/v1/audit-logs?workspace=Other").get_json()["data"]
    assert rows and {r["workspace_name"] for r in rows} == {"Other Co"}
    rows = adm.get("/admin-api/v1/audit-logs?person=root@").get_json()["data"]
    assert rows and all(r["actor_label"] == email for r in rows)
    out = adm.get("/admin-api/v1/audit-logs?format=csv").get_data(as_text=True)
    header = next(csv.reader(io.StringIO(out)))
    assert {"before", "after", "device", "workspace", "impersonated_by"} <= set(header)


def test_admin_filter_dropdowns(app):
    a, me_a = signup(app)
    signup(app, email="b@x.io", name="Bina", company_name="Other Co")
    a.post("/api/v1/leads", json={"first_name": "Rohit"})
    email, pw = make_admin(app)
    adm = admin_login(app, email, pw)
    f = adm.get("/admin-api/v1/audit-logs/facets").get_json()["data"]
    assert {"lead.created", "user.signup", "admin.login_success"} <= {x["value"] for x in f["actions"]}
    assert {w["label"] for w in f["workspaces"]} == {"Acme Studio", "Other Co"}
    asha = next(p for p in f["people"] if p["label"] == "Asha Rao")
    assert asha["hint"] == "asha@acme.io" and asha["type"] == "user"
    wid = next(w["value"] for w in f["workspaces"] if w["label"] == "Acme Studio")
    rows = adm.get("/admin-api/v1/audit-logs", query_string={"actions": "lead.created,user.signup", "workspace_ids": wid, "actor_ids": asha["value"]}).get_json()["data"]
    assert sorted(r["action"] for r in rows) == ["lead.created", "user.signup"]
    assert adm.get("/admin-api/v1/audit-logs", query_string={"actor_ids": "not-a-uuid"}).status_code == 200

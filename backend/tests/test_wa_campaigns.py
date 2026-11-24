import datetime as dt
import io
import time
import uuid

import httpx
import pytest

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Activity, Lead, WhatsAppCampaign, WhatsAppCampaignRecipient, WhatsAppMessage, Workspace
from app.services import wa_campaigns, wa_templates, whatsapp
from tests.conftest import signup
from tests.test_phone_privacy import _member
from tests.test_realestate import _project
from tests.test_whatsapp import TEMPLATES, FakeMeta, _connect, _hook, _inbound

OFFER = {"name": "diwali_offer", "language": "en", "status": "APPROVED", "category": "MARKETING",
         "components": [{"type": "BODY", "text": "Hi {{1}}, Diwali prices at {{2}} end Sunday. Visit us this week?"},
                        {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "Stop promotions"}]}]}
PHOTO = {"name": "launch_photo", "language": "en", "status": "APPROVED", "category": "MARKETING",
         "components": [{"type": "HEADER", "format": "IMAGE"}, {"type": "BODY", "text": "Hi {{1}}, our new tower is open for booking."}]}


class CampaignMeta(FakeMeta):
    """FakeMeta plus template writing, resumable uploads and the phone's quality."""

    def __init__(self):
        super().__init__()
        self.created, self.deleted, self.quality = [], [], "GREEN"
        self.templates = [*TEMPLATES, OFFER, PHOTO]

    def get(self, url, params=None, headers=None, **kw):
        if url.endswith("/app"):
            return self._r(200, {"id": "APPID", "name": "CRM"})
        if url.endswith("/PNID") and params and "quality_rating" in (params.get("fields") or ""):
            return self._r(200, {"quality_rating": self.quality, "messaging_limit_tier": "TIER_2K"})
        if url.endswith("/WABA/message_templates"):
            return self._r(200, {"data": self.templates})
        return super().get(url, params=params, headers=headers, **kw)

    def post(self, url, json=None, data=None, files=None, headers=None, params=None, content=None, **kw):
        if url.endswith("/APPID/uploads"):
            return self._r(200, {"id": "upload:SESSION"})
        if url.endswith("/upload:SESSION"):
            assert headers["Authorization"] == "OAuth TOKEN" and content
            return self._r(200, {"h": "4::HANDLE"})
        if url.endswith("/WABA/message_templates"):
            self.created.append(json)
            if "bit.ly" in str(json):
                return self._r(400, {"error": {"message": "Invalid parameter", "error_user_msg": "Shortened links aren't allowed", "code": 100}})
            tid = f"T{len(self.created)}"
            self.templates.append({"id": tid, "name": json["name"], "language": json["language"], "status": "PENDING", "category": json["category"],
                                   "components": json["components"]})
            return self._r(200, {"id": tid, "status": "PENDING", "category": json["category"]})
        return super().post(url, json=json, data=data, files=files, headers=headers, **kw)

    def delete(self, url, params=None, headers=None, **kw):
        self.deleted.append(params)
        return self._r(200, {"success": True})


@pytest.fixture()
def meta(monkeypatch):
    m = CampaignMeta()
    for mod in (whatsapp, wa_templates):
        monkeypatch.setattr(mod.httpx, "get", m.get)
        monkeypatch.setattr(mod.httpx, "post", m.post)
        monkeypatch.setattr(mod.httpx, "delete", m.delete)
    monkeypatch.setattr(wa_campaigns.cache, "client", lambda: None)  # no Redis: health isn't cached, locks always granted
    return m


def _ws(app):
    with app.app_context(), bypass_scope():
        return db.session.query(Workspace).one().id


def _lead(cl, first, phone, **over):
    r = cl.post("/api/v1/leads", json={"first_name": first, "last_name": "Test", "phone": phone, "source": "99acres", **over})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _allow(cl, *ids, status="allowed"):
    r = cl.post("/api/v1/wa-campaigns/consent", json={"entity_type": "lead", "ids": list(ids), "status": status})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _campaign(cl, name="Diwali offer", template="diwali_offer", params=("{{first_name}}", "{{project}}"), audience=None):
    c = cl.post("/api/v1/wa-campaigns/campaigns", json={"name": name}).get_json()["data"]
    body = {"template": {"name": template, "language": "en"}, "params": list(params)}
    if audience is not None:
        body["audience"] = audience
    r = cl.patch(f"/api/v1/wa-campaigns/campaigns/{c['id']}", json=body)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _rows(app, cid):
    with app.app_context(), bypass_scope():
        return {r.name: (r.status, r.detail) for r in db.session.query(WhatsAppCampaignRecipient).filter_by(campaign_id=cid)}


def _all_day(cl):
    """Tests run at any hour: open the sending window all day."""
    assert cl.put("/api/v1/wa-campaigns/settings", json={"quiet_start": 0, "quiet_end": 24}).status_code == 200


def _status_hook(wamid, status, phone="919876543210", error=None):
    s = {"id": wamid, "status": status, "timestamp": str(int(time.time())), "recipient_id": phone}
    if error:
        s["errors"] = [error]
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "PNID"}, "statuses": [s]}}]}]}


# ---- access ----------------------------------------------------------------------------------------------------------

def test_only_the_owner_runs_campaigns(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    admin = _member(app, owner, "admin", "admin@acme.io")
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    assert owner.get("/api/v1/wa-campaigns/overview").status_code == 200
    for cl in (admin, rep):
        assert cl.get("/api/v1/wa-campaigns/overview").status_code == 403
        assert cl.post("/api/v1/wa-campaigns/campaigns", json={"name": "x"}).status_code == 403
        assert cl.get("/api/v1/wa-campaigns/templates").status_code == 403
    # but a rep can record that their client agreed to WhatsApp offers
    lead = _lead(rep, "Neha", "+91 98111 22233")
    d = _allow(rep, lead["id"])
    assert d["changed"] == 1 and d["source"].startswith("Marked by Ravi")
    got = owner.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]
    assert got["wa_marketing"] == "allowed" and got["wa_marketing_source"].startswith("Marked by")
    with app.app_context(), bypass_scope():
        assert db.session.query(Activity).filter_by(lead_id=lead["id"], title="Allowed WhatsApp offers").count() == 1


# ---- templates -------------------------------------------------------------------------------------------------------

def _tpl(**over):
    return {"name": "Diwali Offer 2026", "language": "en", "category": "MARKETING", "body": "Hi {{1}}, Diwali prices at {{2}} end on Sunday. Reply to book a visit.",
            "examples": ["Priya", "Ireo Victory Valley"], "footer": "Reply STOP to opt out",
            "buttons": [{"type": "QUICK_REPLY", "text": "Stop promotions"}, {"type": "URL", "text": "See the project", "url": "https://acme.io/ireo"}], **over}


def test_template_checks_match_meta_rules(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    bad = [
        ({"body": "{{1}}, Diwali prices end Sunday."}, "start or end"),
        ({"body": "Hi {{1}}, prices at {{3}} end Sunday now."}, "in order"),
        ({"examples": ["Priya"]}, "sample for every blank"),
        ({"buttons": [{"type": "URL", "text": "Open", "url": "http://bit.ly/x"}]}, "https://"),
        ({"header_type": "IMAGE"}, "photo or PDF"),
        ({"body": "x" * 1100}, "1,024"),
        ({"header_type": "TEXT", "header_text": "Hi {{1}}"}, "can't have blanks"),
    ]
    for over, words in bad:
        r = owner.post("/api/v1/wa-campaigns/templates", json=_tpl(**over))
        assert r.status_code == 422 and words in r.get_json()["error"]["message"], (over, r.get_json())
    assert meta.created == []


def test_write_submit_and_approve_a_template(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    r = owner.post("/api/v1/wa-campaigns/templates", json={**_tpl(), "submit": True})
    assert r.status_code == 201, r.get_json()
    t = r.get_json()["data"]
    assert t["name"] == "diwali_offer_2026" and t["status"] == "pending" and t["meta_id"] == "T1" and not t["editable"]
    sent = meta.created[0]
    assert sent["category"] == "MARKETING" and sent["language"] == "en"
    body = next(c for c in sent["components"] if c["type"] == "BODY")
    assert body["example"] == {"body_text": [["Priya", "Ireo Victory Valley"]]}
    btns = next(c for c in sent["components"] if c["type"] == "BUTTONS")["buttons"]
    assert btns[0] == {"type": "QUICK_REPLY", "text": "Stop promotions"} and btns[1]["url"] == "https://acme.io/ireo"
    # Meta's webhook approves it
    hook = {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "message_template_status_update", "value": {
        "event": "APPROVED", "message_template_id": "T1", "message_template_name": "diwali_offer_2026", "message_template_language": "en", "reason": None}}]}]}
    assert _hook(owner, hook).status_code == 200
    with app.app_context(), bypass_scope():
        from app.models import WhatsAppTemplate
        assert db.session.query(WhatsAppTemplate).one().status == "approved"
    meta.templates[-1]["status"] = "APPROVED"
    crm = owner.get("/api/v1/wa-campaigns/templates").get_json()["data"]["crm"]
    assert crm[0]["status"] == "approved"
    # a changed template can't be edited once approved, but can be copied into a new draft
    assert owner.patch(f"/api/v1/wa-campaigns/templates/{t['id']}", json=_tpl()).status_code == 409
    cp = owner.post(f"/api/v1/wa-campaigns/templates/{t['id']}/copy").get_json()["data"]
    assert cp["status"] == "draft" and cp["name"] == "diwali_offer_2026_copy"
    # same name and language twice is refused
    assert owner.post("/api/v1/wa-campaigns/templates", json=_tpl()).status_code == 409


def test_rejected_template_shows_the_reason_and_is_synced_without_a_webhook(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    t = owner.post("/api/v1/wa-campaigns/templates", json={**_tpl(), "submit": True}).get_json()["data"]
    meta.templates[-1].update(status="REJECTED", rejected_reason="INCORRECT_CATEGORY")
    crm = owner.get("/api/v1/wa-campaigns/templates").get_json()["data"]["crm"]
    assert crm[0]["status"] == "rejected" and "Marketing" in crm[0]["rejected_reason"] and crm[0]["editable"]
    assert owner.delete(f"/api/v1/wa-campaigns/templates/{t['id']}").status_code == 200
    assert meta.deleted == [{"name": "diwali_offer_2026", "hsm_id": "T1"}]


def test_photo_header_goes_through_metas_upload(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    f = owner.c.post("/api/v1/files", data={"file": (io.BytesIO(b"\xff\xd8\xff photo"), "tower.jpg", "image/jpeg")}, headers=owner._h(),
                     content_type="multipart/form-data").get_json()["data"]
    pdf = owner.c.post("/api/v1/files", data={"file": (io.BytesIO(b"%PDF-1.4"), "b.pdf", "application/pdf")}, headers=owner._h(),
                       content_type="multipart/form-data").get_json()["data"]
    assert owner.post("/api/v1/wa-campaigns/templates", json=_tpl(header_type="IMAGE", header_file_id=pdf["id"])).status_code == 415
    r = owner.post("/api/v1/wa-campaigns/templates", json={**_tpl(header_type="IMAGE", header_file_id=f["id"]), "submit": True})
    assert r.status_code == 201, r.get_json()
    head = meta.created[0]["components"][0]
    assert head == {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": ["4::HANDLE"]}}


# ---- audience --------------------------------------------------------------------------------------------------------

def test_audience_leaves_out_who_it_should_and_says_why(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    pid, _ = _project(owner)
    a = _lead(owner, "Asha", "+91 98000 00001", project_id=pid)
    b = _lead(owner, "Bala", "+91 98000 00002")
    c = _lead(owner, "Chetan", "+91 98000 00003", tags=["broker"])
    d = _lead(owner, "Dev", "+1 415 555 0100")
    e = _lead(owner, "Esha", "98000 00009")
    with app.app_context(), bypass_scope():  # an older duplicate (new ones are refused): same number as Asha
        lead = db.session.get(Lead, uuid.UUID(e["id"]))
        lead.phone, lead.phone_key = "98000 00001", None
        db.session.commit()
    f = _lead(owner, "Farah", "+91 98000 00006")
    _lead(owner, "Gopal", "")  # no number
    _allow(owner, a["id"], c["id"], d["id"], e["id"])
    _allow(owner, f["id"], status="stopped")
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {}}).get_json()["data"]
    assert p["count"] == 1 and p["sample"] == ["Asha Test"] or p["sample"] == ["Esha Test"]
    ex = p["excluded"]
    assert ex["tagged"] == 1 and ex["us_number"] == 1 and ex["same_number"] == 1 and ex["stopped"] == 1 and ex["no_phone"] == 1
    assert ex["no_consent"] == 1  # Bala never said yes ...
    assert p["count_allowed"] == 1 and p["count_allowed_or_recent"] == 2  # ... but enquired recently
    p2 = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"consent": "allowed_or_recent"}, "category": "MARKETING"}).get_json()["data"]
    assert p2["count"] == 2 and "no_consent" not in p2["excluded"]
    assert abs(p2["cost"] - round(0.8631 * 1.18 * 2, 2)) < 0.01
    # the owner can change the GST %: 0 shows the price before GST
    assert owner.put("/api/v1/wa-campaigns/settings", json={"gst": 0}).status_code == 200
    p0 = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"consent": "allowed_or_recent"}, "category": "MARKETING"}).get_json()["data"]
    assert abs(p0["cost"] - round(0.8631 * 2, 2)) < 0.01
    assert owner.put("/api/v1/wa-campaigns/settings", json={"gst": 99}).status_code in (400, 422)
    owner.put("/api/v1/wa-campaigns/settings", json={"gst": 18})
    # filters: only the project
    p3 = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"consent": "allowed_or_recent", "project_ids": [pid]}}).get_json()["data"]
    assert p3["count"] == 1
    assert b  # used


# ---- sending ---------------------------------------------------------------------------------------------------------

def test_campaign_sends_personal_messages_and_reports(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    pid, _ = _project(owner)
    leads = [_lead(owner, n, f"+91 98000 0000{k}", project_id=pid) for k, n in enumerate(["Asha", "Bala", "Chetan"], 1)]
    _allow(owner, *[x["id"] for x in leads])
    # a field written with single braces would go out as plain text, so launch refuses it
    typo = _campaign(owner, name="Typo", params=("{first_name}", "{{project}}"))
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{typo['id']}/launch", json={})
    assert r.status_code == 422 and "two braces" in r.get_json()["error"]["message"] and not meta.messages
    owner.delete(f"/api/v1/wa-campaigns/campaigns/{typo['id']}")
    c = _campaign(owner)
    assert c["params"] == ["{{first_name}}", "{{project}}"] and c["template"]["category"] == "MARKETING"
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["status"] == "done" and d["counts"]["sent"] == 3 and d["total"] == 3
    texts = sorted(m["template"]["components"][0]["parameters"][0]["text"] for m in meta.messages)
    assert texts == ["Asha", "Bala", "Chetan"]
    assert all(m["template"]["components"][0]["parameters"][1]["text"] == "Ireo Victory Valley" for m in meta.messages)
    # the lead is untouched: still new, never "contacted" by a campaign
    got = owner.get(f"/api/v1/leads/{leads[0]['id']}").get_json()["data"]
    assert got["status"] == "new" and got["last_contacted_at"] is None
    conv = owner.get(f"/api/v1/whatsapp/conversation?lead_id={leads[0]['id']}").get_json()["data"]["messages"]
    assert conv[-1]["campaign"]["name"] == "Diwali offer"
    # receipts and a reply flow into the report
    wamids = [m["wa_message_id"] for m in conv]
    _hook(owner, _status_hook(wamids[-1], "delivered", "919800000001"))
    _hook(owner, _status_hook(wamids[-1], "read", "919800000001"))
    _hook(owner, _inbound("wamid.IN1", "919800000001", "Yes, can I visit Saturday?", "Asha"))
    d = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]
    assert d["counts"]["delivered"] == 1 and d["counts"]["read"] == 1 and d["counts"]["replied"] == 1
    assert d["spent"] == round(0.8631 * 1.18, 2)
    replied = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/recipients?view=replied").get_json()
    assert [x["name"] for x in replied["data"]] == ["Asha Test"] and replied["meta"]["total"] == 1
    # the same people aren't messaged again within the gap
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {}}).get_json()["data"]
    assert p["count"] == 0 and p["excluded"]["recent_campaign"] == 3


def test_stop_reply_and_metas_opt_out_stop_future_campaigns(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    a = _lead(owner, "Asha", "+91 98000 00001")
    b = _lead(owner, "Bala", "+91 98000 00002")
    _allow(owner, a["id"], b["id"])
    c = _campaign(owner, params=("{{first_name}}", "{{project}}"))
    owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    _hook(owner, _inbound("wamid.IN1", "919800000001", "STOP", "Asha"))
    with app.app_context(), bypass_scope():
        m = db.session.query(WhatsAppMessage).filter_by(lead_id=b["id"], direction="outbound").one()
    _hook(owner, _status_hook(m.wa_message_id, "failed", "919800000002", {"code": 131050, "title": "User opted out"}))
    rows = _rows(app, c["id"])
    assert rows["Asha Test"][0] == "opted_out" and rows["Bala Test"][0] == "opted_out"
    for x in (a, b):
        assert owner.get(f"/api/v1/leads/{x['id']}").get_json()["data"]["wa_marketing"] == "stopped"
    owner.put("/api/v1/wa-campaigns/settings", json={"gap_days": 0})
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"consent": "allowed_or_recent"}}).get_json()["data"]
    assert p["count"] == 0 and p["excluded"]["stopped"] == 2
    # START allows them again
    _hook(owner, _inbound("wamid.IN2", "919800000001", "start", "Asha"))
    assert owner.get(f"/api/v1/leads/{a['id']}").get_json()["data"]["wa_marketing"] == "allowed"


def test_daily_limit_quiet_hours_and_schedule(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    leads = [_lead(owner, f"P{k}", f"+91 98000 000{k:02d}") for k in range(5)]
    _allow(owner, *[x["id"] for x in leads])
    ws = _ws(app)
    # quiet all day except a window that excludes now
    with app.app_context(), bypass_scope():
        w = db.session.get(Workspace, ws)
        h = dt.datetime.now(wa_campaigns._tz(w)).hour
    owner.put("/api/v1/wa-campaigns/settings", json={"quiet_start": (h + 2) % 24, "quiet_end": (h + 3) % 24 or 24, "daily_limit": 2})
    c = _campaign(owner)
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={}).get_json()["data"]
    assert d["status"] == "sending" and d["counts"]["sent"] == 0 and "quiet hours" in d["note"]
    _all_day(owner)
    with app.app_context():
        wa_campaigns.process(ws)
    d = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]
    assert d["counts"]["sent"] == 2 and d["counts"]["waiting"] == 3 and "limit of 2" in d["note"]
    owner.put("/api/v1/wa-campaigns/settings", json={"daily_limit": 100})
    with app.app_context():
        wa_campaigns.process(ws)
    assert owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]["status"] == "done"
    assert len(meta.messages) == 5
    # scheduled for later: nothing goes until then, then the job starts it
    owner.put("/api/v1/wa-campaigns/settings", json={"gap_days": 0})
    c2 = _campaign(owner, name="Later")
    later = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2)).isoformat()
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c2['id']}/launch", json={"scheduled_at": later}).get_json()["data"]
    assert d["status"] == "scheduled" and len(meta.messages) == 5
    with app.app_context(), bypass_scope():
        db.session.get(WhatsAppCampaign, uuid.UUID(c2["id"])).scheduled_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)
        db.session.commit()
        wa_campaigns.process_all()
    assert owner.get(f"/api/v1/wa-campaigns/campaigns/{c2['id']}").get_json()["data"]["status"] == "done"
    assert len(meta.messages) == 10


def test_pause_resume_cancel_and_auto_pause(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    leads = [_lead(owner, f"P{k}", f"+91 98000 000{k:02d}") for k in range(4)]
    _allow(owner, *[x["id"] for x in leads])
    owner.put("/api/v1/wa-campaigns/settings", json={"daily_limit": 1})
    c = _campaign(owner)
    owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    assert owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/pause").get_json()["data"]["status"] == "paused"
    owner.put("/api/v1/wa-campaigns/settings", json={"daily_limit": 100})
    with app.app_context():
        wa_campaigns.process(_ws(app))
    assert len(meta.messages) == 1  # paused: nothing more went
    # WhatsApp token revoked mid-campaign: it pauses itself and says why
    meta.fail_next = {"code": 190, "message": "Error validating access token"}
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/resume").get_json()["data"]
    assert d["status"] == "paused" and "Reconnect" in d["paused_reason"]
    assert d["counts"]["waiting"] == 3  # the message that failed to go is back in the queue, not lost
    _connect(owner)
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/resume").get_json()["data"]
    assert d["status"] == "done" and d["counts"]["sent"] == 4
    # cancel skips whoever is left
    owner.put("/api/v1/wa-campaigns/settings", json={"gap_days": 0, "daily_limit": 1})
    c2 = _campaign(owner, name="Second")
    owner.post(f"/api/v1/wa-campaigns/campaigns/{c2['id']}/launch", json={})
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c2['id']}/cancel").get_json()["data"]
    assert d["status"] == "cancelled" and d["counts"]["skipped"] == 4
    # quality red pauses everything
    meta.quality = "RED"
    c3 = _campaign(owner, name="Third")
    owner.put("/api/v1/wa-campaigns/settings", json={"daily_limit": 100})
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c3['id']}/launch", json={}).get_json()["data"]
    assert d["status"] == "paused" and "quality" in d["paused_reason"]


def test_ten_failures_in_a_row_pause_the_campaign(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    leads = [_lead(owner, f"P{k}", f"+91 98000 000{k:02d}") for k in range(12)]
    _allow(owner, *[x["id"] for x in leads])
    orig = meta.post

    def failing(url, json=None, **kw):
        if url.endswith("/PNID/messages"):
            return meta._r(400, {"error": {"code": 131009, "message": "Parameter value is not valid"}})
        return orig(url, json=json, **kw)

    meta.post = failing
    for mod in (whatsapp, wa_templates):
        mod.httpx.post = failing
    c = _campaign(owner)
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={}).get_json()["data"]
    assert d["status"] == "paused" and "10 messages in a row" in d["paused_reason"]
    assert d["counts"]["failed"] == 10 and d["counts"]["waiting"] == 2


def test_photo_header_is_uploaded_once_for_the_whole_campaign(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    leads = [_lead(owner, f"P{k}", f"+91 98000 000{k:02d}") for k in range(6)]
    _allow(owner, *[x["id"] for x in leads])
    f = owner.c.post("/api/v1/files", data={"file": (io.BytesIO(b"\xff\xd8\xff photo"), "tower.jpg", "image/jpeg")}, headers=owner._h(),
                     content_type="multipart/form-data").get_json()["data"]
    c = _campaign(owner, name="Launch", template="launch_photo", params=("{{first_name}}",))
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    assert r.status_code == 422 and "photo or PDF" in r.get_json()["error"]["message"]
    owner.patch(f"/api/v1/wa-campaigns/campaigns/{c['id']}", json={"header_file_id": f["id"]})
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={}).get_json()["data"]
    assert d["counts"]["sent"] == 6 and len(meta.uploads) == 1
    assert {m["template"]["components"][0]["parameters"][0]["image"]["id"] for m in meta.messages} == {"MEDIA1"}


def test_test_message_goes_to_the_owner(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    c = _campaign(owner, params=("{{first_name}}", "{{project}}"))
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/test", json={})
    assert r.status_code == 422  # no phone on the profile yet
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/test", json={"phone": "+91 99999 11111"})
    assert r.status_code == 200, r.get_json()
    assert meta.messages[-1]["to"] == "919999911111" and "Asha" in r.get_json()["data"]["body"]
    with app.app_context(), bypass_scope():
        assert db.session.query(WhatsAppMessage).count() == 0  # not logged on anyone's record


# ---- scale -----------------------------------------------------------------------------------------------------------

def _bulk_leads(app, n, consent="allowed"):
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one().id
        rows = [{"id": uuid.uuid4(), "workspace_id": ws, "first_name": f"Buyer{k}", "last_name": "Scale", "phone": f"+91 9{k:09d}", "status": "new",
                 "source": "import", "wa_marketing": consent} for k in range(n)]
        db.session.execute(Lead.__table__.insert(), rows)
        db.session.commit()


def test_ten_thousand_people_build_launch_and_send_within_limits(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    _bulk_leads(app, 10000)
    t0 = time.monotonic()
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {}}).get_json()["data"]
    t_preview = time.monotonic() - t0
    assert p["count"] == 10000 and p["days"] == 10  # 1,000 a day by default
    c = _campaign(owner)
    t0 = time.monotonic()
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={}).get_json()["data"]
    t_launch = time.monotonic() - t0
    # launch also sends today's 1,000 straight away; the rest wait for tomorrow
    assert d["total"] == 10000 and d["counts"]["sent"] == 1000 and d["counts"]["waiting"] == 9000
    assert len({m["to"] for m in meta.messages}) == 1000  # nobody twice
    print(f"\npreview 10k: {t_preview:.2f}s, launch + 1,000 sends: {t_launch:.2f}s")
    assert t_preview < 5
    t0 = time.monotonic()
    lst = owner.get("/api/v1/wa-campaigns/campaigns").get_json()["data"]
    page = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/recipients?view=waiting&page=50").get_json()
    assert lst[0]["counts"]["waiting"] == 9000 and page["meta"]["total"] == 9000 and len(page["data"]) == 50
    assert time.monotonic() - t0 < 2


def test_overlapping_runs_never_double_send(app, meta, monkeypatch):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    _bulk_leads(app, 60)
    c = _campaign(owner)
    # hold the lock as if another worker were sending: the kick after launch must do nothing
    monkeypatch.setattr(wa_campaigns, "_lock", lambda wid, ttl: False)
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={}).get_json()["data"]
    assert d["counts"]["sent"] == 0 and meta.messages == []
    monkeypatch.setattr(wa_campaigns, "_lock", lambda wid, ttl: True)
    ws = _ws(app)
    with app.app_context():
        # two passes (as if two workers ran back to back): each row is claimed once
        wa_campaigns.process(ws, budget=0.001)
        wa_campaigns.process(ws)
    assert len(meta.messages) == 60 and len({m["to"] for m in meta.messages}) == 60


def test_utility_template_that_reads_like_marketing_is_warned_but_still_saves(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    promo = {"category": "UTILITY", "body": "Hi {{1}}, hurry! 10% off at {{2}} this week only.", "buttons": [{"type": "URL", "text": "See offers", "url": "https://acme.io/offers"}]}
    r = owner.post("/api/v1/wa-campaigns/templates/check", json=promo)
    assert r.status_code == 200
    got = {w["id"] for w in r.get_json()["data"]["warnings"]}
    assert {"offer", "urgency", "promo_button"} <= got
    assert owner.post("/api/v1/wa-campaigns/templates/check", json={**promo, "category": "MARKETING"}).get_json()["data"]["warnings"] == []
    saved = owner.post("/api/v1/wa-campaigns/templates", json={**_tpl(), **promo, "examples": ["Priya", "Ireo"]})
    assert saved.status_code == 201, saved.get_json()  # a hint, never a block


def test_read_receipt_counts_after_the_campaign_has_finished(app, meta):
    """Kamal sent a campaign to his own phone and read it: the read receipt arrives after the campaign is done."""
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    lead = _lead(owner, "Kamal", "+91 98000 00009")
    _allow(owner, lead["id"])
    c = _campaign(owner)
    d = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={}).get_json()["data"]
    assert d["status"] == "done" and d["counts"]["sent"] == 1 and d["counts"]["read"] == 0 and d["receipts_note"] is None
    wamid = owner.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"][-1]["wa_message_id"]
    # Meta can send "read" before "delivered" (or skip delivered); a late "delivered" mustn't undo it
    _hook(owner, _status_hook(wamid, "read", "919800000009"))
    _hook(owner, _status_hook(wamid, "delivered", "919800000009"))
    d = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]
    assert d["counts"]["delivered"] == 1 and d["counts"]["read"] == 1
    listed = owner.get("/api/v1/wa-campaigns/campaigns").get_json()["data"]
    assert listed[0]["counts"]["read"] == 1
    read = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/recipients?view=read").get_json()
    assert [x["name"] for x in read["data"]] == ["Kamal Test"] and read["data"][0]["read_at"]
    with app.app_context(), bypass_scope():
        assert db.session.query(WhatsAppMessage).filter_by(wa_message_id=wamid).one().status == "read"


def test_campaign_warns_when_no_receipts_ever_come_back(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    lead = _lead(owner, "Asha", "+91 98000 00008")
    _allow(owner, lead["id"])
    c = _campaign(owner)
    owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    with app.app_context(), bypass_scope():  # sent 20 minutes ago and Meta never called back
        db.session.query(WhatsAppCampaignRecipient).filter_by(campaign_id=uuid.UUID(c["id"])).update(
            {"sent_at": dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=20)})
        db.session.commit()
    d = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]
    assert d["counts"]["delivered"] == 0 and "messages" in d["receipts_note"]
    wamid = owner.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"][-1]["wa_message_id"]
    _hook(owner, _status_hook(wamid, "delivered", "919800000008"))
    assert owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]["receipts_note"] is None


# ---- uploaded lists + people ticked by hand ------------------------------------------------------------------------------

def _upload(cl, cid, text, name="numbers.csv", dry=False, agreed=False):
    data = {"file": (io.BytesIO(text.encode() if isinstance(text, str) else text), name)}
    if agreed:
        data["agreed"] = "1"
    r = cl.post(f"/api/v1/wa-campaigns/campaigns/{cid}/upload" + ("?dry_run=1" if dry else ""), data=data, content_type="multipart/form-data")
    return r


def test_uploaded_list_is_checked_deduped_and_follows_consent(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    asha = _lead(owner, "Asha", "+91 98000 00001")
    _allow(owner, asha["id"])
    farah = _lead(owner, "Farah", "+91 98000 00006")
    _allow(owner, farah["id"], status="stopped")
    c = _campaign(owner, params=("{{first_name}}", "our launch"), audience={"use_filters": False})
    csv_text = ("Name,Mobile,Consent\n"
                "Ravi Kumar,98111 00001,yes\n"
                "Sita,+91-98111-00002,\n"
                "Dup,9811100001,yes\n"       # same as Ravi
                "Bad,12345,\n"               # too short
                "Letters,call me,\n"         # not a number
                "Asha again,98000 00001,\n"  # already a lead who allowed offers
                "Farah,98000 00006,yes\n")   # asked to stop: always out
    r = _upload(owner, c["id"], csv_text, dry=True)
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["valid"] == 4 and d["repeats"] == 1 and d["invalid_count"] == 2 and d["columns"]["phone"] == "Mobile"
    assert {x["reason"] for x in d["invalid"]} == {"Too short", "Has letters in it"}
    assert any(x["in_crm"] == "Asha Test" for x in d["sample"])
    # a dry run saves nothing
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"use_filters": False}, "campaign_id": c["id"]}).get_json()["data"]
    assert p["count"] == 0 and p["uploaded"] == 0
    assert _upload(owner, c["id"], csv_text).status_code == 200
    got = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]["audience"]
    assert got["upload"] == {"files": ["numbers.csv"], "agreed": False, "count": 4} and "people" not in got["upload"]
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"use_filters": False}, "campaign_id": c["id"]}).get_json()["data"]
    # Ravi said yes in the file, Asha allowed in the CRM; Sita gave no consent; Farah stopped
    assert p["count"] == 2 and p["count_new"] == 1 and p["excluded"]["stopped"] == 1 and p["excluded"]["no_consent"] == 1
    # the same file again adds nothing
    again = _upload(owner, c["id"], csv_text)
    assert again.status_code == 400
    # owner confirms everyone in the list agreed (page sends the summary back, numbers are kept)
    owner.patch(f"/api/v1/wa-campaigns/campaigns/{c['id']}", json={"audience": {"use_filters": False, "upload": {"agreed": True}}})
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"use_filters": False, "upload": {"agreed": True}}, "campaign_id": c["id"]}).get_json()["data"]
    assert p["count"] == 3 and p["uploaded"] == 4
    r = owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["counts"]["sent"] == 3
    assert sorted(m["to"] for m in meta.messages) == ["919800000001", "919811100001", "919811100002"]
    # new numbers became clients tagged "campaign upload" with the consent on their timeline
    clients = owner.get("/api/v1/contacts?per_page=50").get_json()["data"]
    new = {x["first_name"]: x for x in clients}
    assert set(new) == {"Ravi", "Sita"} and all("campaign upload" in x["tags"] for x in new.values())
    assert new["Sita"]["wa_marketing"] == "allowed" and "you confirmed" in new["Sita"]["wa_marketing_source"]
    assert owner.get(f"/api/v1/leads/{farah['id']}").get_json()["data"]["wa_marketing"] == "stopped"


def test_excel_list_without_a_header_row(app, meta):
    from openpyxl import Workbook

    owner, _ = signup(app)
    _connect(owner)
    c = _campaign(owner)
    wb = Workbook()
    for n in ("9811100001", "9811100002", "9811100003"):
        wb.active.append([n])
    buf = io.BytesIO()
    wb.save(buf)
    d = _upload(owner, c["id"], buf.getvalue(), name="list.xlsx", dry=True).get_json()["data"]
    assert d["valid"] == 3 and d["invalid_count"] == 0
    assert _upload(owner, c["id"], "hello,world\nfoo,bar\n", dry=True).status_code == 400
    assert _upload(owner, c["id"], "x", name="list.pdf", dry=True).status_code == 400


def test_people_picked_by_hand_add_to_the_filters(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    pid, _ = _project(owner)
    a = _lead(owner, "Asha", "+91 98000 00001", project_id=pid)
    b = _lead(owner, "Bala", "+91 98000 00002")
    c = _lead(owner, "Chetan", "+91 98000 00003", tags=["broker"])
    _allow(owner, a["id"], b["id"], c["id"])
    # search the CRM: names and masked numbers for anyone who can't see numbers
    rows = owner.get("/api/v1/wa-campaigns/people?kind=leads&q=bal").get_json()
    assert [x["name"] for x in rows["data"]] == ["Bala Test"] and rows["meta"]["total"] == 1
    assert owner.get("/api/v1/wa-campaigns/people?kind=leads&consent=allowed&ids_only=1").get_json()["data"]["ids"].__len__() == 3
    # filter on the project picks Asha; Bala is ticked by hand; Chetan ticked but tagged broker stays out
    aud = {"project_ids": [pid], "picked_lead_ids": [b["id"], c["id"], a["id"]]}
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": aud}).get_json()["data"]
    assert p["count"] == 2 and p["picked"] == 3 and p["excluded"] == {"tagged": 1}
    # only the hand-picked people when filters are off
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"use_filters": False, "picked_lead_ids": [b["id"]]}}).get_json()["data"]
    assert p["count"] == 1 and p["sample"] == ["Bala Test"]
    p = owner.post("/api/v1/wa-campaigns/preview", json={"audience": {"use_filters": False}}).get_json()["data"]
    assert p["count"] == 0


def test_people_list_and_upload_are_owner_only(app, meta):
    owner, _ = signup(app)
    _connect(owner)
    _lead(owner, "Asha", "+91 98000 00001")
    c = _campaign(owner)
    rows = owner.get("/api/v1/wa-campaigns/people?kind=leads").get_json()["data"]
    assert rows[0]["phone"] == "+91 98000 00001"  # the owner sees numbers
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    assert rep.get("/api/v1/wa-campaigns/people?kind=leads").status_code == 403
    assert _upload(rep, c["id"], "Phone\n9811100001\n").status_code == 403


def test_report_chart_reasons_and_cost_estimate(app, meta):
    """The report groups why people didn't get it (with what to do), charts receipts over time and shows the likely bill."""
    owner, _ = signup(app)
    _connect(owner)
    _all_day(owner)
    leads = [_lead(owner, n, f"+91 98000 0001{k}") for k, n in enumerate(["Asha", "Bala", "Chetan", "Divya"], 1)]
    _allow(owner, *[x["id"] for x in leads])
    c = _campaign(owner)
    owner.post(f"/api/v1/wa-campaigns/campaigns/{c['id']}/launch", json={})
    wamid = {}
    with app.app_context(), bypass_scope():
        for m in db.session.query(WhatsAppMessage).filter(WhatsAppMessage.direction == "outbound"):
            wamid[str(m.lead_id)] = m.wa_message_id
    a, b, ch, dv = (wamid[x["id"]] for x in leads)
    _hook(owner, _status_hook(a, "read", "919800000011"))
    _hook(owner, _inbound("wamid.IN9", "919800000011", "Interested", "Asha"))
    _hook(owner, _status_hook(b, "failed", "919800000012", {"code": 131026, "title": "Undeliverable"}))
    _hook(owner, _status_hook(ch, "failed", "919800000013", {"code": 131026, "title": "Undeliverable"}))
    _hook(owner, _status_hook(dv, "failed", "919800000014", {"code": 131050, "title": "User opted out"}))
    d = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}").get_json()["data"]
    each = round(0.8631 * 1.18, 2)
    assert d["spent"] == each and d["estimate"] == each and d["price_each"] == each  # only Asha was delivered; nobody waiting
    i = owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/insights").get_json()["data"]
    assert [(r["status"], r["code"], r["count"]) for r in i["reasons"]] == [("failed", 131026, 2), ("opted_out", 131050, 1)]
    assert "call them" in i["reasons"][0]["tip"] and "Stopped" in i["reasons"][1]["tip"]
    assert i["timeline"]["unit"] == "hour" and len(i["timeline"]["points"]) == 1
    pt = i["timeline"]["points"][0]
    assert (pt["sent"], pt["delivered"], pt["read"], pt["replied"]) == (4, 1, 1, 1)
    # the new table filters
    names = lambda v: sorted(x["name"] for x in owner.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/recipients?view={v}").get_json()["data"])
    assert names("not_sent") == ["Bala Test", "Chetan Test"] and names("no_reply") == []
    listed = owner.get("/api/v1/wa-campaigns/campaigns").get_json()["data"][0]["counts"]
    assert (listed["failed"], listed["opted_out"], listed["skipped"]) == (2, 1, 0)
    # owner-only like the rest of the report
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    assert rep.get(f"/api/v1/wa-campaigns/campaigns/{c['id']}/insights").status_code == 403

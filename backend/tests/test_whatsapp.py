import hashlib
import hmac
import io
import json
import time

import httpx
import pytest

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Integration, WhatsAppMessage
from app.services import whatsapp
from tests.test_realestate import _project

CREDS = {"phone_number_id": "PNID", "waba_id": "WABA", "access_token": "TOKEN", "app_secret": "s3cret"}
TEMPLATES = [
    {"name": "hello_world", "language": "en_US", "status": "APPROVED", "category": "UTILITY", "components": [{"type": "BODY", "text": "Hello World!"}]},
    {"name": "site_visit_reminder", "language": "en", "status": "APPROVED", "category": "UTILITY",
     "components": [{"type": "BODY", "text": "Hi {{1}}, a reminder about your site visit to {{2}} on {{3}}."}]},
    {"name": "visit_named", "language": "en", "status": "APPROVED", "category": "UTILITY",
     "components": [{"type": "BODY", "text": "Hi {{first_name}}, see you at {{project}}."}]},
    {"name": "property_brochure", "language": "en", "status": "APPROVED", "category": "MARKETING",
     "components": [{"type": "HEADER", "format": "DOCUMENT"}, {"type": "BODY", "text": "Hi {{1}}, here are the details for {{2}} you asked about."}]},
    {"name": "book_now", "language": "en", "status": "APPROVED", "category": "MARKETING",
     "components": [{"type": "BODY", "text": "Book now"}, {"type": "BUTTONS", "buttons": [{"type": "URL", "url": "https://x.io/{{1}}"}]}]},
]


class FakeMeta:
    """Stands in for graph.facebook.com: records what we send and answers like the Cloud API."""

    def __init__(self):
        self.messages, self.uploads, self.subscribed, self.n = [], [], False, 0
        self.fail_next: dict | None = None

    def get(self, url, params=None, headers=None, **kw):
        assert headers["Authorization"] == "Bearer TOKEN"
        if url.endswith("/PNID"):
            return self._r(200, {"display_phone_number": "+91 99999 00000", "verified_name": "Acme Realty"})
        if url.endswith("/WABA/message_templates"):
            return self._r(200, {"data": TEMPLATES})
        return self._r(400, {"error": {"message": "Unsupported get request", "code": 100}})

    def post(self, url, json=None, data=None, files=None, headers=None, **kw):
        if url.endswith("/WABA/subscribed_apps"):
            self.subscribed = True
            return self._r(200, {"success": True})
        if url.endswith("/PNID/media"):
            self.uploads.append({"data": data, "filename": files["file"][0], "bytes": files["file"][1]})
            return self._r(200, {"id": f"MEDIA{len(self.uploads)}"})
        if url.endswith("/PNID/messages"):
            if self.fail_next:
                err, self.fail_next = self.fail_next, None
                return self._r(400, {"error": err})
            self.messages.append(json)
            self.n += 1
            return self._r(200, {"messages": [{"id": f"wamid.OUT{self.n}"}]})
        return self._r(404, {"error": {"message": "unknown"}})

    @staticmethod
    def _r(status, body):
        return httpx.Response(status, json=body, request=httpx.Request("GET", "https://graph.facebook.com"))


@pytest.fixture()
def meta(monkeypatch):
    m = FakeMeta()
    monkeypatch.setattr(whatsapp.httpx, "get", m.get)
    monkeypatch.setattr(whatsapp.httpx, "post", m.post)
    return m


def _connect(cl):
    r = cl.post("/api/v1/integrations/whatsapp/connect", json=CREDS)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _unit(cl):
    pid, tid = _project(cl)
    uid = cl.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"][0]["units"][0]["id"]
    return pid, uid


def _upload(cl, name="brochure.pdf", **form):
    r = cl.c.post("/api/v1/files", data={"file": (io.BytesIO(b"%PDF-1.4 test"), name, "application/pdf"), **form}, headers=cl._h(), content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _token(app):
    with app.app_context(), bypass_scope():
        return db.session.query(Integration).filter_by(provider="whatsapp").one().config["webhook_token"]


def _hook(cl, payload, secret=b"s3cret"):
    """POST to our webhook exactly as Meta does: raw JSON body signed with the app secret."""
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return cl.c.post(f"/api/v1/inbound/whatsapp/{_token(cl.app)}", data=body, content_type="application/json", headers={"X-Hub-Signature-256": sig})


def _inbound(wamid, phone, text, name="Rohit Sharma"):
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "PNID"}, "contacts": [{"wa_id": phone, "profile": {"name": name}}],
        "messages": [{"from": phone, "id": wamid, "timestamp": str(int(time.time())), "type": "text", "text": {"body": text}}]}}]}]}


def test_normalize_phone(app):
    with app.app_context():
        assert whatsapp.normalize_phone("+91 98765-43210") == "919876543210"
        assert whatsapp.normalize_phone("098765 43210") == "919876543210"
        assert whatsapp.normalize_phone("9876543210") == "919876543210"
        assert whatsapp.normalize_phone("+1 (415) 555-0100") == "14155550100"
        assert whatsapp.normalize_phone("12") is None


def test_connect_requires_real_details_verifies_and_subscribes(client, meta):
    r = client.post("/api/v1/integrations/whatsapp/connect", json={})
    assert r.status_code == 422 and set(r.get_json()["error"]["details"]) == set(CREDS)  # no sandbox: everything is required
    d = _connect(client)
    assert meta.subscribed and d["mode"] == "live" and d["account_label"] == "Acme Realty · +91 99999 00000"
    assert "/api/v1/inbound/whatsapp/" in d["webhook"]["url"] and d["webhook"]["verify_token"]
    assert "TOKEN" not in json.dumps(client.get("/api/v1/integrations").get_json())
    # reconnecting with only a new token keeps the other stored details and the webhook
    tok = _token(client.app)
    r = client.post("/api/v1/integrations/whatsapp/connect", json={"access_token": "TOKEN"})
    assert r.status_code == 200 and _token(client.app) == tok


def test_templates_brochures_and_replies_on_timeline(client, meta):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "last_name": "Sharma", "phone": "+91 98765 43210"}).get_json()["data"]
    tpls = {t["name"]: t for t in client.get("/api/v1/whatsapp/templates").get_json()["data"]}
    assert tpls["book_now"]["supported"] is False and tpls["visit_named"]["param_names"] == ["first_name", "project"]

    # positional and named templates
    t = tpls["site_visit_reminder"]
    assert client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": t["name"], "language": "en", "params": ["Rohit"]}}).status_code == 422
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": t["name"], "language": "en", "params": ["Rohit", "Victory Valley", "Sat 11am"]}})
    assert r.status_code == 201, r.get_json()
    assert r.get_json()["data"]["body"] == "Hi Rohit, a reminder about your site visit to Victory Valley on Sat 11am."
    assert meta.messages[-1]["to"] == "919876543210" and meta.messages[-1]["template"]["components"][0]["parameters"][0] == {"type": "text", "text": "Rohit"}
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": "visit_named", "language": "en", "params": ["Rohit", "Victory Valley"]}})
    assert r.status_code == 201 and r.get_json()["data"]["body"] == "Hi Rohit, see you at Victory Valley."
    assert meta.messages[-1]["template"]["components"][0]["parameters"][1] == {"type": "text", "parameter_name": "project", "text": "Victory Valley"}
    assert client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": "book_now", "language": "en"}}).status_code == 422
    sent = [l for l in client.get("/api/v1/audit-logs?action=whatsapp.message_sent").get_json()["data"]]
    assert len(sent) == 2 and sent[0]["summary"] == "Sent template “visit_named” to Rohit Sharma on WhatsApp"  # what kind, never the text

    # documents on the unit and its project; outside the 24h window a file needs the brochure template
    pid, uid = _unit(client)
    _upload(client, "Victory Valley brochure.pdf", project_id=pid, doc_kind="brochure")
    fp = _upload(client, "301 floor plan.pdf", unit_id=uid, doc_kind="floor_plan")
    docs = client.get(f"/api/v1/units/{uid}/documents").get_json()["data"]
    assert [(d["doc_kind"], d["scope"]) for d in docs] == [("floor_plan", "unit"), ("brochure", "project")]
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "file_id": fp["id"], "unit_id": uid})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "whatsapp_window_closed"
    assert client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "text": "hi"}).get_json()["error"]["code"] == "whatsapp_window_closed"
    assert client.patch("/api/v1/whatsapp/settings", json={"media_template": "hello_world|en_US"}).status_code == 422
    assert client.patch("/api/v1/whatsapp/settings", json={"media_template": "property_brochure|en"}).status_code == 200
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "file_id": fp["id"], "unit_id": uid})
    assert r.status_code == 201, r.get_json()
    m = r.get_json()["data"]
    assert m["kind"] == "template" and m["template_name"] == "property_brochure" and "Unit 301" in m["body"]
    # the file is uploaded to Meta's media store and referenced by id, never by a public link
    assert meta.uploads[-1]["bytes"] == b"%PDF-1.4 test" and meta.uploads[-1]["data"]["type"] == "application/pdf"
    assert meta.messages[-1]["template"]["components"][0] == {"type": "header", "parameters": [{"type": "document", "document": {"id": "MEDIA1", "filename": "301 floor plan.pdf"}}]}
    assert client.get(f"/api/v1/units/{uid}/history").get_json()["data"][0]["note"] == "Floor plan sent to Rohit Sharma on WhatsApp"

    # the client replies: on the lead's timeline once (Meta retries are ignored), and the 24h window opens
    for _ in range(2):
        assert _hook(client, _inbound("wamid.IN1", "919876543210", "Is the 3 BHK east facing?")).status_code == 200
    tl = client.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"]
    replies = [a for a in tl if a["type"] == "whatsapp" and a["title"].startswith("WhatsApp reply")]
    assert len(replies) == 1 and replies[0]["body"] == "Is the 3 BHK east facing?"
    conv = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]
    assert conv["window_open"] is True and conv["messages"][-1]["direction"] == "inbound"
    # one shared business number, so each outbound message names the employee who sent it
    assert conv["messages"][-1]["sender"] is None
    assert all(m["sender"]["name"] == "Asha Rao" for m in conv["messages"] if m["direction"] == "outbound")

    # inside the window documents and free text go out directly
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "file_id": fp["id"], "unit_id": uid, "caption": "Here you go"})
    assert r.status_code == 201 and r.get_json()["data"]["kind"] == "document"
    assert meta.messages[-1]["document"] == {"id": "MEDIA2", "filename": "301 floor plan.pdf", "caption": "Here you go"}
    assert client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "text": "Yes, east facing."}).status_code == 201

    # delivery receipts move status forward only
    for st in ("read", "delivered"):
        _hook(client, {"entry": [{"changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": "PNID"}, "statuses": [{"id": m["wa_message_id"], "status": st}]}}]}]})
    with client.app.app_context(), bypass_scope():
        assert db.session.query(WhatsAppMessage).filter_by(wa_message_id=m["wa_message_id"]).one().status == "read"


def test_chat_sends_photo_and_pdf_header_templates(client, meta):
    """Templates with a photo / PDF header (most CRM-written offers) can be sent from a buyer's chat with a file of your choice;
    a CRM-written one offers the file Meta approved it with. Offers never go to someone who said STOP."""
    from app.models import WhatsAppTemplate

    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "last_name": "Sharma", "phone": "+91 98765 43210"}).get_json()["data"]
    sample = _upload(client, "Ireo brochure.pdf")
    with client.app.app_context(), bypass_scope():
        ws = db.session.query(Integration).filter_by(provider="whatsapp").one().workspace_id
        db.session.add(WhatsAppTemplate(workspace_id=ws, name="property_brochure", language="en", category="MARKETING", status="approved",
                                        header_type="DOCUMENT", header_file_id=sample["id"], body="Hi {{1}}, here are the details for {{2}} you asked about."))
        db.session.commit()
    tpls = {t["name"]: t for t in client.get("/api/v1/whatsapp/templates").get_json()["data"]}
    assert tpls["property_brochure"]["header_file"] == {"id": sample["id"], "filename": "Ireo brochure.pdf", "mime_type": "application/pdf", "missing": False}
    assert tpls["hello_world"]["header_file"] is None

    send = {"lead_id": lead["id"], "template": {"name": "property_brochure", "language": "en", "params": ["Rohit", "Ireo"]}}
    assert client.post("/api/v1/whatsapp/send", json=send).status_code == 422  # a PDF header needs a file
    r = client.post("/api/v1/whatsapp/send", json={**send, "file_id": sample["id"]})
    assert r.status_code == 201, r.get_json()
    assert meta.messages[-1]["template"]["components"][0] == {"type": "header", "parameters": [{"type": "document", "document": {"id": "MEDIA1", "filename": "Ireo brochure.pdf"}}]}

    # files on the lead that can go at the top; one whose saved copy is gone is flagged, and the send says so
    other = _upload(client, "Flat comparison 1202-1203.pdf", lead_id=lead["id"])
    choices = {f["filename"]: f for f in client.get(f"/api/v1/whatsapp/header-files?lead_id={lead['id']}").get_json()["data"]}
    assert choices["Flat comparison 1202-1203.pdf"]["missing"] is False
    with client.app.app_context(), bypass_scope():
        from app.models import FileAsset
        from app.services import storage

        storage.get_storage().delete(db.session.get(FileAsset, other["id"]).storage_key)
    choices = {f["filename"]: f for f in client.get(f"/api/v1/whatsapp/header-files?lead_id={lead['id']}").get_json()["data"]}
    assert choices["Flat comparison 1202-1203.pdf"]["missing"] is True
    r = client.post("/api/v1/whatsapp/send", json={**send, "file_id": other["id"]})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "file_missing"

    # a buyer who asked to stop offers: Marketing templates are refused with the reason, Update ones still go
    assert client.post("/api/v1/wa-campaigns/consent", json={"entity_type": "lead", "ids": [lead["id"]], "status": "stopped"}).status_code == 200
    r = client.post("/api/v1/whatsapp/send", json={**send, "file_id": sample["id"]})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "whatsapp_marketing_stopped"
    assert client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": "hello_world", "language": "en_US", "params": []}}).status_code == 201


def test_webhook_security(client, meta):
    d = _connect(client)
    tok, vt = _token(client.app), d["webhook"]["verify_token"]
    assert client.get(f"/api/v1/inbound/whatsapp/{tok}?hub.mode=subscribe&hub.verify_token={vt}&hub.challenge=42").data == b"42"
    assert client.get(f"/api/v1/inbound/whatsapp/{tok}?hub.mode=subscribe&hub.verify_token=nope&hub.challenge=42").status_code == 403
    payload = _inbound("wamid.SIG", "919876543210", "hi")
    assert client.c.post(f"/api/v1/inbound/whatsapp/{tok}", json=payload).status_code == 401  # unsigned
    assert _hook(client, payload, secret=b"wrong").status_code == 401
    assert _hook(client, payload).status_code == 200
    assert client.post("/api/v1/inbound/whatsapp/not-a-real-token-at-all", json={}).status_code == 404


def test_chat_loads_newest_page_then_older_pages(client, meta):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "phone": "+91 98765 43210"}).get_json()["data"]
    for i in range(7):
        _hook(client, _inbound(f"wamid.PG{i}", "919876543210", f"Message {i}"))
    url = f"/api/v1/whatsapp/conversation?lead_id={lead['id']}"
    first = client.get(url + "&limit=3").get_json()["data"]
    assert len(first["messages"]) == 3 and first["has_more"] is True and first["connected"] is True
    seen = [m["id"] for m in first["messages"]]
    oldest, more = first["messages"][0]["id"], True
    while more:
        page = client.get(url + f"&limit=3&before={oldest}").get_json()["data"]
        assert "connected" not in page and page["messages"]
        seen = [m["id"] for m in page["messages"]] + seen
        oldest, more = page["messages"][0]["id"], page["has_more"]
    # every message once, oldest first, and no limit still gives the whole (short) chat
    full = client.get(url).get_json()["data"]
    assert seen == [m["id"] for m in full["messages"]] and len(seen) == 7 and full["has_more"] is False
    assert client.get(url + "&before=not-an-id").status_code == 400


def test_unknown_number_becomes_a_lead(client, meta):
    _connect(client)
    assert _hook(client, _inbound("wamid.NEW", "919000000001", "Price of 2 BHK?", name="Neha Kapoor")).get_json()["data"]["messages"] == 1
    leads = client.get("/api/v1/leads").get_json()["data"]
    assert leads[0]["first_name"] == "Neha" and leads[0]["source"] == "whatsapp" and leads[0]["phone"] == "+919000000001"


def test_expired_token_asks_to_reconnect(client, meta):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Asha", "phone": "9876500000"}).get_json()["data"]
    meta.fail_next = {"message": "Error validating access token", "code": 190}
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": "hello_world", "language": "en_US"}})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "whatsapp_reconnect"
    wa = next(i for i in client.get("/api/v1/integrations").get_json()["data"]["integrations"] if i["provider"] == "whatsapp")
    assert wa["status"] == "reconnect"


def test_meta_api_block_explains_and_flags_integration(client, meta):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Asha", "phone": "9876500000"}).get_json()["data"]
    meta.fail_next = {"message": "API access blocked.", "type": "OAuthException", "code": 200}
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": "hello_world", "language": "en_US"}})
    err = r.get_json()["error"]
    assert r.status_code == 409 and err["code"] == "whatsapp_blocked" and "developers.facebook.com" in err["message"]
    wa = next(i for i in client.get("/api/v1/integrations").get_json()["data"]["integrations"] if i["provider"] == "whatsapp")
    assert wa["status"] == "error" and wa["last_error"] == err["message"]
    # sending still works once Meta lifts the block, and the warning clears
    assert client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": "hello_world", "language": "en_US"}}).status_code == 201
    wa = next(i for i in client.get("/api/v1/integrations").get_json()["data"]["integrations"] if i["provider"] == "whatsapp")
    assert wa["status"] == "connected" and wa["last_error"] is None


def test_missing_permission_and_other_account_blocks(client, meta):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Asha", "phone": "9876500000"}).get_json()["data"]
    for fail, code in [({"message": "(#10) Application does not have permission for this action", "code": 10}, "whatsapp_permission"),
                       ({"message": "(#368) Temporarily blocked for policies violations", "code": 368}, "whatsapp_blocked"),
                       ({"message": "Business account locked", "code": 131031}, "whatsapp_account_locked"),
                       ({"message": "Business eligibility payment issue", "code": 131042}, "whatsapp_payment")]:
        meta.fail_next = fail
        r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "template": {"name": "hello_world", "language": "en_US"}})
        assert r.status_code == 409 and r.get_json()["error"]["code"] == code


def test_not_connected(client):
    assert client.get("/api/v1/whatsapp/templates").get_json()["error"]["code"] == "whatsapp_not_connected"


def _inbound_media(wamid, phone, kind, media):
    p = _inbound(wamid, phone, "")
    p["entry"][0]["changes"][0]["value"]["messages"][0] = {"from": phone, "id": wamid, "timestamp": str(int(time.time())), "type": kind, kind: media}
    return p


@pytest.fixture()
def meta_media(meta, monkeypatch):
    """Meta's media endpoints: GET /<media id> gives a short-lived URL, which needs the same bearer token to download."""
    files = {"IMG1": ("image/jpeg", b"\xff\xd8jpeg-bytes"), "STK1": ("image/webp", b"RIFFwebp"), "VOICE1": ("audio/ogg", b"OggS-voice"),
             "BIG1": ("video/mp4", b"x"), "EXE1": ("application/x-msdownload", b"MZ")}
    base_get, calls = meta.get, []

    def get(url, params=None, headers=None, **kw):
        assert headers["Authorization"] == "Bearer TOKEN"
        calls.append(url)
        if url.startswith("https://lookaside.example/"):
            mime, content = files[url.rsplit("/", 1)[1]]
            return httpx.Response(200, content=content, headers={"Content-Type": mime}, request=httpx.Request("GET", url))
        mid = url.rsplit("/", 1)[1]
        if mid in files:
            mime, content = files[mid]
            size = 30 * 1024 * 1024 if mid == "BIG1" else len(content)
            return meta._r(200, {"url": f"https://lookaside.example/{mid}", "mime_type": mime, "file_size": size, "id": mid})
        if mid == "GONE1":
            return meta._r(404, {"error": {"message": "Unsupported get request", "code": 100}})
        return base_get(url, params=params, headers=headers, **kw)

    monkeypatch.setattr(whatsapp.httpx, "get", get)
    return calls


def test_received_photos_stickers_and_voice_notes_show_in_the_chat(client, meta, meta_media):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "phone": "+91 98765 43210"}).get_json()["data"]
    phone = "919876543210"
    _hook(client, _inbound_media("wamid.P1", phone, "image", {"id": "IMG1", "mime_type": "image/jpeg", "caption": "This view from the balcony?"}))
    _hook(client, _inbound_media("wamid.S1", phone, "sticker", {"id": "STK1", "mime_type": "image/webp", "animated": False}))
    _hook(client, _inbound_media("wamid.V1", phone, "audio", {"id": "VOICE1", "mime_type": "audio/ogg; codecs=opus", "voice": True}))
    _hook(client, _inbound_media("wamid.B1", phone, "video", {"id": "BIG1", "mime_type": "video/mp4"}))
    _hook(client, _inbound_media("wamid.X1", phone, "document", {"id": "EXE1", "mime_type": "application/x-msdownload", "filename": "setup.exe"}))
    _hook(client, _inbound_media("wamid.G1", phone, "image", {"id": "GONE1", "mime_type": "image/jpeg"}))

    msgs = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"]
    by = {m["wa_message_id"]: m for m in msgs}
    photo = by["wamid.P1"]
    # the caption is the message text; the photo was fetched from Meta straight after the webhook
    assert photo["body"] == "This view from the balcony?" and photo["kind"] == "image"
    assert photo["media"] == {"type": "image", "status": "ready", "mime_type": "image/jpeg", "filename": photo["media"]["filename"], "size_bytes": 12, "voice": False, "reason": None}
    assert "media_id" not in photo["data"]
    assert by["wamid.S1"]["media"]["type"] == "sticker" and by["wamid.S1"]["media"]["status"] == "ready" and by["wamid.S1"]["body"] is None
    assert by["wamid.V1"]["media"]["voice"] is True and by["wamid.V1"]["media"]["mime_type"] == "audio/ogg"
    assert by["wamid.B1"]["media"]["status"] == "too_large"
    assert by["wamid.X1"]["media"]["status"] == "unsupported" and by["wamid.X1"]["media"]["filename"] == "setup.exe"
    # Meta refused a file received just now: that's not WhatsApp's 30 days, so say what really happened and offer a retry
    gone = by["wamid.G1"]["media"]
    assert gone["status"] == "error" and "30 days" not in gone["reason"] and "Reconnect WhatsApp" in gone["reason"]

    r = client.c.get(f"/api/v1/whatsapp/messages/{photo['id']}/media", headers=client._h())
    assert r.status_code == 200 and r.data == b"\xff\xd8jpeg-bytes" and r.mimetype == "image/jpeg"
    assert r.headers["Content-Disposition"].startswith("inline") and r.headers["Content-Security-Policy"] == "sandbox"
    assert client.c.get(f"/api/v1/whatsapp/messages/{photo['id']}/media?download=1", headers=client._h()).headers["Content-Disposition"].startswith("attachment")
    r = client.c.get(f"/api/v1/whatsapp/messages/{by['wamid.B1']['id']}/media", headers=client._h())
    assert r.status_code == 404 and r.get_json()["error"]["code"] == "media_too_large"

    # the timeline and notifications still say what arrived
    tl = client.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"]
    assert {a["body"] for a in tl if a["title"].startswith("WhatsApp reply")} >= {"This view from the balcony?", "[Sticker]", "[Voice note]"}
    # kept files show on the lead's Files too
    assert any(f["doc_kind"] == "whatsapp" for f in client.get(f"/api/v1/files?lead_id={lead['id']}").get_json()["data"])


def test_media_fetch_retries_when_the_chat_opens(client, meta, meta_media, monkeypatch):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Neha", "phone": "+91 98765 43211"}).get_json()["data"]
    real = whatsapp.httpx.get

    def down(url, **kw):
        raise httpx.ConnectError("meta down")

    monkeypatch.setattr(whatsapp.httpx, "get", down)
    _hook(client, _inbound_media("wamid.R1", "919876543211", "image", {"id": "IMG1", "mime_type": "image/jpeg"}))
    m = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"][-1]
    assert m["media"]["status"] == "failed"
    assert client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h()).status_code == 502
    monkeypatch.setattr(whatsapp.httpx, "get", real)
    r = client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h())
    assert r.status_code == 200 and r.data == b"\xff\xd8jpeg-bytes"


def test_lost_saved_media_is_fetched_again_or_explained(client, meta, meta_media, app, monkeypatch):
    """A sticker shown once can vanish from a server whose disk is wiped on deploy: fetch it again from Meta, or say why not."""
    from app.models import FileAsset
    from app.services import storage

    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Naina", "phone": "+91 98765 43212"}).get_json()["data"]
    _hook(client, _inbound_media("wamid.L1", "919876543212", "sticker", {"id": "STK1", "mime_type": "image/webp"}))
    _hook(client, _inbound_media("wamid.L2", "919876543212", "image", {"id": "IMG1", "mime_type": "image/jpeg"}))
    by = {m["wa_message_id"]: m for m in client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"]}

    def wipe(mid):
        with app.app_context():
            from app.core.tenant import bypass_scope
            from app.extensions import db
            from app.models import WhatsAppMessage
            with bypass_scope():
                fa = db.session.get(FileAsset, db.session.get(WhatsAppMessage, mid).file_id)
                storage.get_storage().delete(fa.storage_key)
                return fa.id

    old = wipe(by["wamid.L1"]["id"])
    r = client.c.get(f"/api/v1/whatsapp/messages/{by['wamid.L1']['id']}/media", headers=client._h())
    assert r.status_code == 200 and r.data == b"RIFFwebp" and r.mimetype == "image/webp"
    files = client.get(f"/api/v1/files?lead_id={lead['id']}").get_json()["data"]
    assert str(old) not in {f["id"] for f in files}  # the dead record is replaced, not counted twice

    # Meta won't send a day-old file again: the true reason, never "30 days"
    wipe(by["wamid.L2"]["id"])
    monkeypatch.setattr(whatsapp.httpx, "get", lambda url, **kw: meta._r(404, {"error": {"message": "gone", "code": 100}}))
    r = client.c.get(f"/api/v1/whatsapp/messages/{by['wamid.L2']['id']}/media", headers=client._h())
    assert r.status_code == 502 and "30 days" not in r.get_json()["error"]["message"] and "gone" in r.get_json()["error"]["message"]

    # a file older than Meta keeps them: now it really is the 30 days
    _age_message(app, by["wamid.L2"]["id"], days=31)
    r = client.c.get(f"/api/v1/whatsapp/messages/{by['wamid.L2']['id']}/media", headers=client._h())
    assert r.status_code == 404 and r.get_json()["error"]["code"] == "media_expired"
    assert "30 days" in r.get_json()["error"]["message"]


def _age_message(app, mid, days):
    import datetime as dt

    with app.app_context():
        from app.core.tenant import bypass_scope
        from app.extensions import db
        from app.models import WhatsAppMessage
        with bypass_scope():
            m = db.session.get(WhatsAppMessage, mid)
            m.created_at = m.created_at - dt.timedelta(days=days)
            db.session.commit()


def _set_media(app, mid, **data):
    with app.app_context():
        from app.core.tenant import bypass_scope
        from app.extensions import db
        from app.models import WhatsAppMessage
        with bypass_scope():
            m = db.session.get(WhatsAppMessage, mid)
            m.data = {**(m.data or {}), **data}
            db.session.commit()


def test_sticker_refused_for_a_bad_token_says_so_and_loads_after_reconnect(client, meta, meta_media, app, monkeypatch):
    """A day-old sticker that Meta won't hand over because the token expired must say that, not "WhatsApp keeps files for 30 days"."""
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Kavya", "phone": "+91 98765 43213"}).get_json()["data"]
    real = whatsapp.httpx.get
    monkeypatch.setattr(whatsapp.httpx, "get", lambda url, **kw: meta._r(401, {"error": {"message": "Session has expired", "code": 190}}))
    _hook(client, _inbound_media("wamid.T1", "919876543213", "sticker", {"id": "STK1", "mime_type": "image/webp"}))
    m = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"][-1]
    assert m["media"]["status"] == "error" and "access token" in m["media"]["reason"] and "30 days" not in m["media"]["reason"]
    r = client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h())
    assert r.status_code == 502 and "access token" in r.get_json()["error"]["message"]

    # Meta blocking API access (error 200) is named too
    monkeypatch.setattr(whatsapp.httpx, "get", lambda url, **kw: meta._r(400, {"error": {"message": "API access blocked.", "code": 200}}))
    r = client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h())
    assert r.status_code == 502 and "API access blocked" in r.get_json()["error"]["message"]

    # once the connection is fixed, opening the chat loads it
    monkeypatch.setattr(whatsapp.httpx, "get", real)
    r = client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h())
    assert r.status_code == 200 and r.data == b"RIFFwebp" and r.mimetype == "image/webp"


def test_day_old_media_wrongly_marked_expired_is_retried(client, meta, meta_media, app, monkeypatch):
    """Older versions called every refusal "expired"; a file that new gets a retry instead of the 30-day message."""
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Arjun", "phone": "+91 98765 43214"}).get_json()["data"]
    real, down = whatsapp.httpx.get, {"on": True}

    def get(url, **kw):
        if down["on"]:
            raise httpx.ConnectError("down")
        return real(url, **kw)

    monkeypatch.setattr(whatsapp.httpx, "get", get)
    _hook(client, _inbound_media("wamid.E1", "919876543214", "sticker", {"id": "STK1", "mime_type": "image/webp"}))
    m = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"][-1]
    _set_media(app, m["id"], media_status="expired", media_attempts=3)
    m = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"][-1]
    assert m["media"]["status"] == "error" and "30 days" not in m["media"]["reason"]
    down["on"] = False
    r = client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h())
    assert r.status_code == 200 and r.data == b"RIFFwebp"



def test_sent_photos_and_brochures_show_as_media(client, meta):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "phone": "+91 98765 43210"}).get_json()["data"]
    _hook(client, _inbound("wamid.IN9", "919876543210", "Send the brochure"))
    pid, uid = _unit(client)
    fp = _upload(client, "brochure.pdf", project_id=pid, doc_kind="brochure")
    assert client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "file_id": fp["id"], "unit_id": uid}).status_code == 201
    m = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["messages"][-1]
    assert m["media"]["type"] == "document" and m["media"]["status"] == "ready" and m["media"]["filename"] == "brochure.pdf"
    r = client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h())
    assert r.status_code == 200 and r.data == b"%PDF-1.4 test" and r.headers["Content-Disposition"].startswith("attachment")


FIXTURES = __import__("pathlib").Path(__file__).parent / "fixtures"


def test_webm_recording_becomes_an_ogg_opus_voice_note():
    from app.services import voice_notes

    ogg = voice_notes.webm_to_ogg((FIXTURES / "voice-note-chrome.webm").read_bytes())
    assert ogg.startswith(b"OggS") and ogg[28:36] == b"OpusHead" and b"OpusTags" in ogg[:200]
    assert 2.0 < voice_notes.ogg_seconds(ogg) < 3.0  # the fixture is a 2.5 s recording from Chrome
    # every page carries a correct checksum
    at = 0
    while (at := ogg.find(b"OggS", at)) >= 0:
        n = ogg[at + 26]
        size = 27 + n + sum(ogg[at + 27:at + 27 + n])
        page = bytearray(ogg[at:at + size])
        want = int.from_bytes(page[22:26], "little")
        page[22:26] = b"\0\0\0\0"
        assert voice_notes._crc(bytes(page)) == want
        at += size
    with pytest.raises(voice_notes.NotAVoiceNote):
        voice_notes.prepare(b"not audio", "audio/webm")
    with pytest.raises(voice_notes.NotAVoiceNote):
        voice_notes.prepare(b"MZ", "application/octet-stream")


def test_send_a_voice_note_from_the_chat(client, meta):
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "phone": "+91 98765 43210"}).get_json()["data"]
    rec = (FIXTURES / "voice-note-chrome.webm").read_bytes()

    def send():
        return client.c.post("/api/v1/whatsapp/send-voice", data={"lead_id": lead["id"], "file": (io.BytesIO(rec), "voice.webm", "audio/webm")},
                             headers=client._h(), content_type="multipart/form-data")

    # outside the 24-hour window WhatsApp only takes templates
    r = send()
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "whatsapp_window_closed"
    _hook(client, _inbound("wamid.HI", "919876543210", "Hello"))
    r = send()
    assert r.status_code == 201, r.get_json()
    m = r.get_json()["data"]
    assert m["kind"] == "audio" and m["media"]["type"] == "audio" and m["media"]["voice"] is True and m["media"]["mime_type"] == "audio/ogg"
    # uploaded to Meta as Ogg Opus and sent as an audio message
    assert meta.uploads[-1]["data"]["type"] == "audio/ogg" and meta.uploads[-1]["bytes"].startswith(b"OggS")
    assert meta.messages[-1]["type"] == "audio" and meta.messages[-1]["audio"] == {"id": "MEDIA1"}
    got = client.c.get(f"/api/v1/whatsapp/messages/{m['id']}/media", headers=client._h())
    assert got.status_code == 200 and got.mimetype == "audio/ogg" and got.data.startswith(b"OggS")
    tl = client.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"]
    assert any(a["title"] == "WhatsApp: sent a voice note" for a in tl)
    bad = client.c.post("/api/v1/whatsapp/send-voice", data={"lead_id": lead["id"], "file": (io.BytesIO(b"MZ"), "x.exe", "application/octet-stream")},
                        headers=client._h(), content_type="multipart/form-data")
    assert bad.status_code == 415


def test_lost_sent_voice_note_is_fetched_again_from_meta(client, meta, app, monkeypatch):
    """A note sent from the CRM keeps the id Meta gave it on upload, so if our saved copy is wiped it comes back from Meta."""
    from app.core.tenant import bypass_scope
    from app.extensions import db
    from app.models import FileAsset, WhatsAppMessage
    from app.services import storage

    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "phone": "+91 98765 43210"}).get_json()["data"]
    _hook(client, _inbound("wamid.HI", "919876543210", "Hello"))
    rec = (FIXTURES / "voice-note-chrome.webm").read_bytes()
    r = client.c.post("/api/v1/whatsapp/send-voice", data={"lead_id": lead["id"], "file": (io.BytesIO(rec), "voice.webm", "audio/webm")},
                      headers=client._h(), content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    mid = r.get_json()["data"]["id"]
    sent = meta.uploads[-1]["bytes"]
    with app.app_context(), bypass_scope():
        m = db.session.get(WhatsAppMessage, mid)
        assert m.data["media_id"] == "MEDIA1"
        storage.get_storage().delete(db.session.get(FileAsset, m.file_id).storage_key)

    base_get = meta.get

    def get(url, params=None, headers=None, **kw):
        if url.startswith("https://lookaside.example/"):
            return httpx.Response(200, content=sent, headers={"Content-Type": "audio/ogg"}, request=httpx.Request("GET", url))
        if url.endswith("/MEDIA1"):
            return meta._r(200, {"url": "https://lookaside.example/MEDIA1", "mime_type": "audio/ogg", "file_size": len(sent), "id": "MEDIA1"})
        return base_get(url, params=params, headers=headers, **kw)

    monkeypatch.setattr(whatsapp.httpx, "get", get)
    got = client.c.get(f"/api/v1/whatsapp/messages/{mid}/media", headers=client._h())
    assert got.status_code == 200 and got.data == sent


def _photo(cl, pid, name="entrance.png"):
    r = cl.c.post("/api/v1/files", data={"file": (io.BytesIO(b"\x89PNG\r\n\x1a\n test"), name, "image/png"), "project_id": pid, "doc_kind": "photo"},
                  headers=cl._h(), content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def test_photo_send_failures_are_explained(client, meta, monkeypatch):
    """Sending a society photo from a flat: known failures say what went wrong instead of the generic 'went wrong on our side'."""
    from app.models import FileAsset
    from app.services import storage

    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Naina", "last_name": "Saxena", "phone": "+91 98765 43210"}).get_json()["data"]
    pid, uid = _unit(client)
    photo = _photo(client, pid)
    send = lambda: client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "file_id": photo["id"], "unit_id": uid, "caption": "Entrance"})

    # outside 24 hours a photo goes out under the brochure template's DOCUMENT header as a document (an image part there is rejected by Meta)
    assert client.patch("/api/v1/whatsapp/settings", json={"media_template": "property_brochure|en"}).status_code == 200
    r = send()
    assert r.status_code == 201, r.get_json()
    assert meta.messages[-1]["template"]["components"][0]["parameters"][0] == {"type": "document", "document": {"id": "MEDIA1", "filename": "entrance.png"}}

    _hook(client, _inbound("wamid.IN1", "919876543210", "send photos"))
    assert send().status_code == 201 and meta.messages[-1]["image"] == {"id": "MEDIA2", "caption": "Entrance"}

    # Meta's test number only reaches numbers on its allowed list
    meta.fail_next = {"code": 131030, "message": "(#131030) Recipient phone number not in allowed list"}
    r = send()
    assert r.status_code == 422 and r.get_json()["error"]["code"] == "whatsapp_not_allowed_recipient"

    # the file is gone from storage (e.g. uploaded from another computer's checkout)
    with client.app.app_context(), bypass_scope():
        key = db.session.get(FileAsset, photo["id"]).storage_key
        storage.get_storage().delete(key)
    r = send()
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "file_missing" and "entrance.png" in r.get_json()["error"]["message"]

    # saved WhatsApp details that can't be decrypted on this server
    from app.services import integrations
    monkeypatch.setattr(integrations, "get_creds", lambda i: (_ for _ in ()).throw(ValueError("bad key")))
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "text": "hi"})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "whatsapp_reconnect"


def test_chat_attach_lists_property_documents_and_sends_one(client, meta):
    """Attach → Property document: brochures, price lists and floor plans saved on projects and flats, this lead's own project
    first, searchable, with files WhatsApp can't carry greyed out. Picking one sends it in the chat with an optional message."""
    _connect(client)
    pid, uid = _unit(client)
    other = client.post("/api/v1/projects", json={"name": "Aardvark Heights", "city": "Gurgaon"}).get_json()["data"]["id"]
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "last_name": "Sharma", "phone": "+91 98765 43210", "project_id": pid}).get_json()["data"]
    _upload(client, "Aardvark brochure.pdf", project_id=other, doc_kind="brochure")
    _upload(client, "Victory Valley price list.pdf", project_id=pid, doc_kind="price_list")
    br = _upload(client, "Victory Valley brochure.pdf", project_id=pid, doc_kind="brochure")
    fp = _upload(client, "301 floor plan.pdf", unit_id=uid, doc_kind="floor_plan")
    _upload(client, "Rohit's ID.pdf", lead_id=lead["id"])  # a file on the lead is not a property document
    r = client.c.post("/api/v1/files", data={"file": (io.BytesIO(b"PK"), "rates.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                                             "project_id": other, "doc_kind": "price_list"}, headers=client._h(), content_type="multipart/form-data")
    assert r.status_code == 201

    docs = client.get(f"/api/v1/whatsapp/documents?lead_id={lead['id']}").get_json()["data"]
    assert [(d["filename"], d["for_them"]) for d in docs] == [
        ("Victory Valley brochure.pdf", True), ("Victory Valley price list.pdf", True), ("301 floor plan.pdf", True),
        ("Aardvark brochure.pdf", False), ("rates.xlsx", False)]
    by = {d["filename"]: d for d in docs}
    assert by["301 floor plan.pdf"]["unit"]["name"] == "Tower D-13 · Unit 301" and by["301 floor plan.pdf"]["kind_label"] == "Floor plan"
    assert by["Victory Valley brochure.pdf"]["project"] == {"id": pid, "name": "Ireo Victory Valley"} and by["Victory Valley brochure.pdf"]["unit"] is None
    assert by["rates.xlsx"]["sendable"] is False and by["Aardvark brochure.pdf"]["sendable"] is True
    # a client's projects come from their deals
    contact = client.post("/api/v1/contacts", json={"first_name": "Meena", "phone": "+91 98111 22233"}).get_json()["data"]
    assert not any(d["for_them"] for d in client.get(f"/api/v1/whatsapp/documents?contact_id={contact['id']}").get_json()["data"])
    assert client.post("/api/v1/deals", json={"name": "Aardvark 2BHK", "contact_id": contact["id"], "project_id": other}).status_code == 201
    assert [d["filename"] for d in client.get(f"/api/v1/whatsapp/documents?contact_id={contact['id']}").get_json()["data"] if d["for_them"]] == ["Aardvark brochure.pdf", "rates.xlsx"]
    # search by file, project or flat
    assert [d["filename"] for d in client.get(f"/api/v1/whatsapp/documents?lead_id={lead['id']}&q=aardvark").get_json()["data"]] == ["Aardvark brochure.pdf", "rates.xlsx"]
    assert [d["filename"] for d in client.get(f"/api/v1/whatsapp/documents?lead_id={lead['id']}&q=301").get_json()["data"]] == ["301 floor plan.pdf"]

    # outside 24 hours a document needs the brochure template; the chat is told whether one is set
    conv = client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]
    assert conv["window_open"] is False and conv["doc_template"] is False
    assert client.patch("/api/v1/whatsapp/settings", json={"media_template": "property_brochure|en"}).status_code == 200
    assert client.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]["doc_template"] is True

    # once they've written, it goes as a plain document with the message underneath
    assert _hook(client, _inbound("wamid.IN9", "919876543210", "Send me the brochure please")).status_code == 200
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "file_id": br["id"], "caption": "Here's the Victory Valley brochure"})
    assert r.status_code == 201, r.get_json()
    assert meta.messages[-1]["document"] == {"id": f"MEDIA{len(meta.uploads)}", "filename": "Victory Valley brochure.pdf", "caption": "Here's the Victory Valley brochure"}
    r = client.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "file_id": fp["id"], "unit_id": uid})
    assert r.status_code == 201 and r.get_json()["data"]["kind"] == "document"


def test_attach_type_filter_finds_brochures_behind_many_other_files(client, meta):
    """The Brochures filter asks the server, so a brochure isn't lost behind a long run of photos and floor plans."""
    _connect(client)
    lead = client.post("/api/v1/leads", json={"first_name": "Rohit", "last_name": "Sharma", "phone": "+91 98765 43210"}).get_json()["data"]
    zed = client.post("/api/v1/projects", json={"name": "Zed Towers", "city": "Gurgaon"}).get_json()["data"]["id"]
    alpha = client.post("/api/v1/projects", json={"name": "Alpha Greens", "city": "Gurgaon"}).get_json()["data"]["id"]
    for n in range(65):  # more than the list shows, all sorted ahead of the brochure
        _upload(client, f"alpha plan {n:02}.pdf", project_id=alpha, doc_kind="floor_plan")
    _upload(client, "Zed brochure.pdf", project_id=zed, doc_kind="brochure")
    everything = client.get(f"/api/v1/whatsapp/documents?lead_id={lead['id']}").get_json()["data"]
    assert len(everything) == 60 and not any(d["doc_kind"] == "brochure" for d in everything)
    only = client.get(f"/api/v1/whatsapp/documents?lead_id={lead['id']}&kind=brochure").get_json()["data"]
    assert [d["filename"] for d in only] == ["Zed brochure.pdf"]
    assert client.get(f"/api/v1/whatsapp/documents?lead_id={lead['id']}&kind=nonsense").status_code == 400

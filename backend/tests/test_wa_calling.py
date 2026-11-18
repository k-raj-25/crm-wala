"""Calling on WhatsApp from a lead's page (Meta Business Calling API), gated on the 24-hour window."""
import time

import pytest

from app.services import whatsapp
from tests.test_whatsapp import CREDS, FakeMeta, _connect, _hook, _inbound  # noqa: F401  (meta fixture needs FakeMeta's module)

PHONE = "919876543210"


class CallMeta(FakeMeta):
    def __init__(self):
        super().__init__()
        self.permission = "no_permission"
        self.settings, self.calls = [], []
        self.call_error: dict | None = None

    def get(self, url, params=None, headers=None, **kw):
        if url.endswith("/PNID/call_permissions"):
            assert params == {"user_wa_id": PHONE}
            return self._r(200, {"messaging_product": "whatsapp", "permission": {"status": self.permission}})
        return super().get(url, params=params, headers=headers, **kw)

    def post(self, url, json=None, **kw):
        if url.endswith("/PNID/settings"):
            self.settings.append(json)
            return self._r(200, {"success": True})
        if url.endswith("/PNID/calls"):
            if self.call_error:
                return self._r(400, {"error": self.call_error})
            self.calls.append(json)
            return self._r(200, {"messaging_product": "whatsapp", "calls": [{"id": "wacid.1"}]} if json["action"] == "connect" else {"success": True})
        return super().post(url, json=json, **kw)


@pytest.fixture()
def meta(monkeypatch):
    m = CallMeta()
    monkeypatch.setattr(whatsapp.httpx, "get", m.get)
    monkeypatch.setattr(whatsapp.httpx, "post", m.post)
    return m


def _lead(cl):
    return cl.post("/api/v1/leads", json={"first_name": "Rohit", "last_name": "Sharma", "phone": "+91 98765 43210"}).get_json()["data"]


def _status(cl, lead):
    return cl.get("/api/v1/whatsapp/calls/status", query_string={"lead_id": lead["id"]}).get_json()["data"]


def _calls_hook(cl, calls=None, statuses=None):
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "PNID"}}
    if calls:
        value["calls"] = calls
    if statuses:
        value["statuses"] = statuses
    return _hook(cl, {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "calls", "value": value}]}]})


def test_button_follows_calling_switch_and_the_24_hour_window(client, meta):
    _connect(client)
    lead = _lead(client)
    assert _status(client, lead)["state"] == "off"  # calling isn't switched on for the number
    assert client.patch("/api/v1/whatsapp/settings", json={"calling": True}).get_json()["data"]["calling"] is True
    assert meta.settings == [{"calling": {"status": "ENABLED"}}]
    assert _status(client, lead)["state"] == "window_closed"  # they haven't written in the last 24 hours
    assert client.post("/api/v1/whatsapp/calls", json={"lead_id": lead["id"], "sdp": "v=0" + "x" * 30}).status_code == 409
    assert client.post("/api/v1/whatsapp/calls/ask", json={"lead_id": lead["id"]}).status_code == 409
    assert meta.calls == []
    _hook(client, _inbound("wamid.IN1", PHONE, "Is the 3 BHK available?"))  # they write: the window opens
    assert _status(client, lead)["state"] == "needs_permission"  # Meta says they haven't allowed calls
    # the media template setting is left alone by the calling switch
    assert "media_template" in client.get("/api/v1/whatsapp/settings").get_json()["data"]


def test_ask_permission_then_call_and_timeline(client, meta):
    _connect(client)
    client.patch("/api/v1/whatsapp/settings", json={"calling": True})
    lead = _lead(client)
    _hook(client, _inbound("wamid.IN1", PHONE, "Hi"))

    assert client.post("/api/v1/whatsapp/calls/ask", json={"lead_id": lead["id"]}).get_json()["data"]["state"] == "asked"
    sent = meta.messages[-1]
    assert sent["type"] == "interactive" and sent["interactive"]["type"] == "call_permission_request" and sent["to"] == PHONE

    # without permission Meta refuses (138006) and the CRM says what to do
    meta.call_error = {"code": 138006, "message": "no permission"}
    r = client.post("/api/v1/whatsapp/calls", json={"lead_id": lead["id"], "sdp": "v=0\r\n" + "a=x\r\n" * 10})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "whatsapp_call_no_permission"
    meta.call_error = None

    meta.permission = "temporary"  # they tapped Allow
    assert _status(client, lead)["state"] == "ready"
    r = client.post("/api/v1/whatsapp/calls", json={"lead_id": lead["id"], "sdp": "v=0\r\n" + "a=x\r\n" * 10})
    assert r.status_code == 201, r.get_json()
    cid = r.get_json()["data"]["id"]
    offer = meta.calls[-1]
    assert offer["action"] == "connect" and offer["to"] == PHONE and offer["session"]["sdp_type"] == "offer"
    assert client.post("/api/v1/whatsapp/calls", json={"lead_id": lead["id"], "sdp": "v=0\r\n" + "a=x\r\n" * 10}).status_code == 409  # one at a time

    # Meta's answer arrives on the webhook; the browser picks it up
    assert client.get(f"/api/v1/whatsapp/calls/{cid}").get_json()["data"]["sdp_answer"] is None
    _calls_hook(client, calls=[{"id": "wacid.1", "event": "connect", "direction": "BUSINESS_INITIATED", "session": {"sdp_type": "answer", "sdp": "v=0 answer"}}])
    d = client.get(f"/api/v1/whatsapp/calls/{cid}").get_json()["data"]
    assert d["sdp_answer"] == "v=0 answer" and d["status"] == "ringing"
    _calls_hook(client, statuses=[{"id": "wacid.1", "type": "call", "status": "ACCEPTED"}])
    assert client.get(f"/api/v1/whatsapp/calls/{cid}").get_json()["data"]["status"] == "in_progress"
    _calls_hook(client, calls=[{"id": "wacid.1", "event": "terminate", "status": "COMPLETED", "duration": 95, "start_time": "1"}])
    d = client.get(f"/api/v1/whatsapp/calls/{cid}").get_json()["data"]
    assert d["status"] == "completed" and d["duration_seconds"] == 95
    titles = [a["title"] for a in client.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"]]
    assert any(t.startswith("WhatsApp call by") and "(1m 35s)" in t for t in titles)


def test_hanging_up_tells_meta_and_unanswered_call_is_logged(client, meta):
    _connect(client)
    client.patch("/api/v1/whatsapp/settings", json={"calling": True})
    lead = _lead(client)
    _hook(client, _inbound("wamid.IN1", PHONE, "Hi"))
    meta.permission = "permanent"
    cid = client.post("/api/v1/whatsapp/calls", json={"lead_id": lead["id"], "sdp": "v=0\r\n" + "a=x\r\n" * 10}).get_json()["data"]["id"]
    d = client.post(f"/api/v1/whatsapp/calls/{cid}/end").get_json()["data"]
    assert d["status"] == "missed" and meta.calls[-1] == {"messaging_product": "whatsapp", "call_id": "wacid.1", "action": "terminate"}
    titles = [a["title"] for a in client.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"]]
    assert any("WhatsApp call by" in t and "no answer" in t for t in titles)


def test_client_ringing_us_is_logged_as_missed(client, meta):
    _connect(client)
    lead = _lead(client)
    _calls_hook(client, calls=[{"id": "wacid.IN", "from": PHONE, "event": "connect", "direction": "USER_INITIATED", "session": {"sdp_type": "offer", "sdp": "v=0"}}])
    _calls_hook(client, calls=[{"id": "wacid.IN", "event": "terminate", "status": "FAILED"}])
    titles = [a["title"] for a in client.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"]]
    assert "Missed whatsapp call from client" in [t.replace("WhatsApp", "whatsapp") for t in titles]


def test_permission_reply_shows_in_the_chat(client, meta):
    _connect(client)
    lead = _lead(client)
    p = _inbound("wamid.IN2", PHONE, "x")
    p["entry"][0]["changes"][0]["value"]["messages"][0] = {"from": PHONE, "id": "wamid.IN2", "timestamp": str(int(time.time())), "type": "interactive",
                                                           "interactive": {"type": "call_permission_reply", "call_permission_reply": {"response": "accept", "is_permanent": False}}}
    assert _hook(client, p).status_code == 200
    msgs = client.get("/api/v1/whatsapp/conversation", query_string={"lead_id": lead["id"]}).get_json()["data"]["messages"]
    assert msgs[-1]["body"] == "Allowed calls on WhatsApp"

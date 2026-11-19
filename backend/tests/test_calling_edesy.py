"""Edesy calling: an API key and an Indian Edesy number; JSON call instructions; one person rung at a time."""
import datetime as dt
import hashlib
import hmac
import json
import time

import httpx
import pytest
from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Call, Integration
from app.services.telephony import edesy
from tests.test_calling import CLIENT, _team, _user_id
from tests.test_phone_privacy import _member

KEY = "sk_test_123"
CREDS = {"api_key": KEY, "number": "+91 80 4719 0000"}
API = "https://voice-api.edesy.in/v1"


class FakeEdesy:
    def __init__(self):
        self.calls, self.bound, self.n, self.refuse, self.bind_status = [], [], 0, None, 200
        self.recording, self.recordings = [], {}

    def request(self, method, url, headers=None, json=None, params=None, **kw):
        req = httpx.Request(method, url)
        if (headers or {}).get("Authorization") != f"Bearer {KEY}":
            return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "Invalid API key"}}, request=req)
        if method == "GET" and url == f"{API}/calls":
            return httpx.Response(200, json={"data": [], "total": 0}, request=req)
        if method == "GET" and url == f"{API}/phone-numbers":
            return httpx.Response(200, json={"data": [{"phone_number_id": "pn_1", "number": "+918047190000"}]}, request=req)
        if method == "PUT" and url == f"{API}/phone-numbers/pn_1/inbound":
            self.bound.append(json)
            return httpx.Response(self.bind_status, json={"error": {"code": "inbound_conflict"}} if self.bind_status >= 400 else {"data": {}}, request=req)
        if method == "PATCH" and url == f"{API}/phone-numbers/pn_1":
            self.recording.append(("pn_1", json["recording_enabled"]))
            return httpx.Response(200, json={"data": {}}, request=req)
        if method == "GET" and url.startswith(f"{API}/calls/") and url.endswith("/recordings"):
            sid = url.split("/")[-2]
            return httpx.Response(200, json={"data": self.recordings.get(sid, [])}, request=req)
        if method == "GET" and url == f"{API}/recordings/RE_1/media":
            return httpx.Response(200, content=b"RIFFaudio", headers={"content-type": "audio/wav"}, request=req)
        if method == "POST" and url == f"{API}/calls":
            if self.refuse:
                return httpx.Response(self.refuse, json={"error": {"code": "X", "message": "Insufficient balance"}}, request=req)
            self.n += 1
            self.calls.append(json)
            return httpx.Response(201, json={"data": {"call_sid": f"CA_{self.n}", "status": "queued"}}, request=req)
        return httpx.Response(404, json={"error": {"message": "Not found"}}, request=req)


@pytest.fixture()
def ed(monkeypatch):
    f = FakeEdesy()
    monkeypatch.setattr(edesy.httpx, "request", f.request)
    return f


def _token(app):
    with app.app_context(), bypass_scope():
        return db.session.query(Integration).filter_by(provider="edesy").one().config["webhook_token"]


def _hook(cl, app, hook, payload, query="", form=False, secret=None):
    path = f"/api/v1/inbound/calls/{_token(app)}/{hook}" + (f"?{query}" if query else "")
    body = "&".join(f"{k}={v}" for k, v in payload.items()) if form else json.dumps(payload)
    headers = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"}
    if secret:
        ts = str(int(time.time()))
        headers.update({"X-Webhook-Timestamp": ts, "X-Webhook-Signature": "v1=" + hmac.new(secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256).hexdigest()})
    return cl.c.post(path, data=body, headers=headers)


def _connect(cl, **over):
    r = cl.post("/api/v1/integrations/edesy/connect", json={**CREDS, **over})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _call(app, sid):
    with app.app_context(), bypass_scope():
        c = db.session.query(Call).filter_by(provider="edesy", provider_call_id=sid).one()
        db.session.expunge(c)
        return c


def _vml(r):
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()["instructions"]


def test_connect_checks_the_key_and_number_and_sets_up_incoming_calls(app, ed):
    owner, _, _ = _team(app)
    assert owner.post("/api/v1/integrations/edesy/connect", json={**CREDS, "api_key": "sk_wrong"}).status_code == 422
    r = owner.post("/api/v1/integrations/edesy/connect", json={**CREDS, "number": "+91 80 1111 2222"})
    assert r.status_code == 422 and "isn't in your Edesy account" in r.get_json()["error"]["message"]
    data = _connect(owner)
    assert data["account_label"] == "Edesy · +918047190000"
    assert ed.bound[0]["target"] == "webhook" and ed.bound[0]["webhook_url"].endswith("/connect")
    s = data["calling"]
    assert [h["key"] for h in s["hooks"]] == ["connect"] and s["auto_setup"] is True and s["can_record"] is True and s["plays_recordings"] is True
    assert ed.recording == [("pn_1", True)]
    assert s["modes"] == ["phone"] and all(f.get("value") is None for f in s["fields"] if f.get("secret"))
    st = owner.get("/api/v1/calling/status").get_json()["data"]
    assert st["provider"] == "edesy" and st["can_transfer_inbound"] and not st["can_transfer_outbound"]
    # if Edesy won't bind the number (already wired elsewhere), connecting still works and Manage says to paste the URL
    ed.bind_status = 409
    assert _connect(owner)["calling"]["auto_setup"] is False


def test_rep_calls_a_lead_and_the_client_talks(app, ed):
    owner, rep, _ = _team(app)
    _connect(owner)
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)}).get_json()["data"]
    live = rep.post("/api/v1/calling/call", json={"lead_id": lead["id"]}).get_json()["data"]
    assert live["status"] == "ringing" and "9876543210" not in str(live)
    sent = ed.calls[0]
    assert sent["to"] == "+919000000002" and sent["from"] == "+918047190000" and sent["custom_parameters"]["crm_call_id"] == live["id"]
    dial = json.loads(sent["voiceml"])["instructions"][0]
    assert dial["verb"] == "dial" and dial["number"] == "+919876543210" and dial["caller_id"] == "+918047190000" and "leg=client" in dial["action"]
    _hook(owner, app, "status", {"CallSid": "CA_1", "CallStatus": "in-progress", "Direction": "outbound-api"})
    assert _call(app, "CA_1").status == "in_progress"
    _hook(owner, app, "status", {"CallSid": "CA_1", "DialCallStatus": "completed", "DialCallDuration": "75"}, "leg=client")
    c = _call(app, "CA_1")
    assert c.status == "completed" and c.duration_seconds == 75 and c.outcome == "connected"
    # the whole call ending afterwards changes nothing
    _hook(owner, app, "status", {"CallSid": "CA_1", "CallStatus": "completed", "Direction": "outbound-api", "Duration": "90"})
    assert _call(app, "CA_1").duration_seconds == 75


def test_client_not_picking_up_is_no_answer_and_a_low_wallet_says_so(app, ed):
    owner, rep, _ = _team(app)
    _connect(owner)
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)}).get_json()["data"]
    rep.post("/api/v1/calling/call", json={"lead_id": lead["id"]})
    _hook(owner, app, "status", {"CallSid": "CA_1", "CallStatus": "in-progress", "Direction": "outbound-api"})
    _hook(owner, app, "status", {"CallSid": "CA_1", "DialCallStatus": "no-answer"}, "leg=client")
    c = _call(app, "CA_1")
    assert c.status == "missed" and c.outcome == "no_answer"
    ed.refuse = 402
    r = rep.post("/api/v1/calling/call", json={"lead_id": lead["id"]})
    assert r.status_code == 409 and "wallet balance" in r.get_json()["error"]["message"]


def test_callback_rings_one_person_at_a_time_then_hangs_up(app, ed):
    owner, rep, _ = _team(app)
    _connect(owner)
    owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)})
    steps = _vml(_hook(owner, app, "connect", {"CallSid": "CA_7", "From": "+919876543210", "To": "+918047190000", "Direction": "inbound"}, form=True))
    assert [s["verb"] for s in steps] == ["say", "dial", "redirect"]
    assert steps[1]["number"] == "+919000000002" and "t=0&r=0" in steps[1]["action"] and "handover" in steps[2]["url"]
    assert str(_call(app, "CA_7").user_id) == _user_id(rep)
    # the rep doesn't pick up: Edesy reports the ring, then asks what next, and the owner is rung (no greeting again)
    _hook(owner, app, "status", {"CallSid": "CA_7", "DialCallStatus": "no-answer"}, "leg=agent&t=0&r=0")
    steps = _vml(_hook(owner, app, "handover", {"CallSid": "CA_7"}, "t=0", form=True))
    assert [s["verb"] for s in steps] == ["dial", "redirect"] and steps[0]["number"] == "+919000000001" and "r=1" in steps[0]["action"]
    assert str(_call(app, "CA_7").user_id) == _user_id(owner)
    # a late report about the rep's ring is ignored
    _hook(owner, app, "status", {"CallSid": "CA_7", "DialCallStatus": "completed", "DialCallDuration": "9"}, "leg=agent&t=0&r=0")
    assert _call(app, "CA_7").status == "ringing"
    # nobody else: hang up, missed
    steps = _vml(_hook(owner, app, "handover", {"CallSid": "CA_7", "DialCallStatus": "no-answer"}, "t=0", form=True))
    assert steps == [{"verb": "hangup"}] and _call(app, "CA_7").status == "missed"


def test_callback_answered_ends_in_either_order(app, ed):
    owner, rep, _ = _team(app)
    _connect(owner)
    owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)})
    # the client hangs up mid-call: the whole call's end comes first, then the rep's ring
    _hook(owner, app, "connect", {"CallSid": "CA_8", "From": "+919876543210", "Direction": "inbound"}, form=True)
    _hook(owner, app, "status", {"CallSid": "CA_8", "CallStatus": "completed", "Direction": "inbound", "Duration": "140"})
    assert _call(app, "CA_8").status == "ringing"
    _hook(owner, app, "status", {"CallSid": "CA_8", "DialCallStatus": "completed", "DialCallDuration": "120"}, "leg=agent&t=0&r=0")
    c = _call(app, "CA_8")
    assert c.status == "completed" and c.duration_seconds == 120 and str(c.user_id) == _user_id(rep)
    # the rep hangs up: the ring's end, then "what next?" ends the call instead of ringing the owner
    _hook(owner, app, "connect", {"CallSid": "CA_9", "From": "+919876543210", "Direction": "inbound"}, form=True)
    _hook(owner, app, "status", {"CallSid": "CA_9", "DialCallStatus": "completed", "DialCallDuration": "60"}, "leg=agent&t=0&r=0")
    assert rep.get("/api/v1/calling/active").get_json()["data"][0]["status"] == "in_progress"
    assert _vml(_hook(owner, app, "handover", {"CallSid": "CA_9"}, "t=0", form=True)) == [{"verb": "hangup"}]
    assert _call(app, "CA_9").status == "completed"


def test_ring_that_outlasted_the_ring_time_counts_as_answered(app, ed):
    owner, rep, _ = _team(app)
    _connect(owner)
    owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)})
    _hook(owner, app, "connect", {"CallSid": "CA_5", "From": "+919876543210", "Direction": "inbound"}, form=True)
    with app.app_context(), bypass_scope():
        c = db.session.query(Call).filter_by(provider_call_id="CA_5").one()
        c.data = {**c.data, "rang_at": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=3)).isoformat()}
        db.session.commit()
    # "what next?" comes before Edesy's news about the ring, 3 minutes after it started: they talked
    assert _vml(_hook(owner, app, "handover", {"CallSid": "CA_5"}, "t=0", form=True)) == [{"verb": "hangup"}]
    assert _call(app, "CA_5").status == "completed"


def test_callback_handed_to_the_manager_after_the_rep_hangs_up(app, ed):
    owner, rep, mgr = _team(app)
    _connect(owner)
    with app.app_context(), bypass_scope():
        from app.models import WorkspaceMember

        rep_m = db.session.query(WorkspaceMember).filter(WorkspaceMember.user_id == _user_id(rep)).one()
        rep_m.reports_to = _user_id(mgr)
        db.session.commit()
    owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)})
    _hook(owner, app, "connect", {"CallSid": "CA_6", "From": "+919876543210", "Direction": "inbound"}, form=True)
    _hook(owner, app, "status", {"CallSid": "CA_6", "DialCallStatus": "completed", "DialCallDuration": "30"}, "leg=agent&t=0&r=0")
    call = rep.get("/api/v1/calling/active").get_json()["data"][0]
    assert call["can_transfer"] and not call["live_transfer"]
    r = rep.post(f"/api/v1/calling/calls/{call['id']}/transfer", json={"to_user_id": _user_id(mgr)})
    assert r.status_code == 200, r.get_json()
    steps = _vml(_hook(owner, app, "handover", {"CallSid": "CA_6"}, "t=0", form=True))
    assert steps[0]["verb"] == "say" and steps[1]["number"] == "+919000000003" and "t=1&r=0" in steps[1]["action"] and "t=1" in steps[2]["url"]
    _hook(owner, app, "status", {"CallSid": "CA_6", "DialCallStatus": "completed", "DialCallDuration": "45"}, "leg=agent&t=1&r=0")
    _vml(_hook(owner, app, "handover", {"CallSid": "CA_6"}, "t=1", form=True))
    c = _call(app, "CA_6")
    assert c.status == "completed" and str(c.user_id) == _user_id(mgr) and c.duration_seconds == 75 and len(c.data["transfers"]) == 1


def test_signing_secret_is_checked_when_given(app, ed):
    owner, rep, _ = _team(app)
    _connect(owner, signing_secret="whsec")
    owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)})
    payload = {"CallSid": "CA_3", "From": "+919876543210", "Direction": "inbound"}
    assert _hook(owner, app, "connect", payload, form=True).status_code == 403
    assert _hook(owner, app, "connect", payload, form=True, secret="nope").status_code == 403
    assert _hook(owner, app, "connect", payload, form=True, secret="whsec").status_code == 200


def test_recordings_play_through_the_crm_and_follow_the_record_switch(app, ed):
    owner, rep, mgr = _team(app)
    _connect(owner)
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)}).get_json()["data"]
    rep.post("/api/v1/calling/call", json={"lead_id": lead["id"]})
    cid = rep.get(f"/api/v1/calls?lead_id={lead['id']}").get_json()["data"][0]["id"]
    # still ringing: nothing to play
    assert rep.get(f"/api/v1/calls/{cid}/recording").status_code == 404
    _hook(owner, app, "status", {"CallSid": "CA_1", "CallStatus": "in-progress", "Direction": "outbound-api"})
    _hook(owner, app, "status", {"CallSid": "CA_1", "DialCallStatus": "completed", "DialCallDuration": "75"}, "leg=client")
    row = rep.get(f"/api/v1/calls?lead_id={lead['id']}").get_json()["data"][0]
    assert row["has_recording"] is True and "recording_url" not in row
    # Edesy hasn't finished the file yet
    r = rep.get(f"/api/v1/calls/{cid}/recording")
    assert r.status_code == 404 and "isn't ready" in r.get_json()["error"]["message"] or "no recording" in r.get_json()["error"]["message"]
    ed.recordings["CA_1"] = [{"recording_sid": "RE_1", "status": "completed"}]
    r = rep.get(f"/api/v1/calls/{cid}/recording")
    assert r.status_code == 200 and r.data == b"RIFFaudio" and r.mimetype == "audio/wav" and "no-store" in r.headers["Cache-Control"]
    # someone who may not see the lead can't play it
    stranger = _member(app, owner, "sales_rep", "other@acme.io")
    assert stranger.get(f"/api/v1/calls/{cid}/recording").status_code == 404
    # the Record calls switch turns recording off and on at Edesy
    assert owner.patch("/api/v1/calling/settings", json={"record": False}).status_code == 200
    assert owner.patch("/api/v1/calling/settings", json={"record": True}).status_code == 200
    assert ed.recording[-2:] == [("pn_1", False), ("pn_1", True)]

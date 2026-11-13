"""Twilio calling: phone bridge and browser calling, set up from just the Account SID, Auth Token and number."""
import base64
import hashlib
import hmac

import httpx
import jwt
import pytest
from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Call, Integration
from app.services.telephony import twilio
from tests.conftest import signup
from tests.test_calling import (  # noqa: F401  (exo is a fixture)
    CLIENT,
    _profile,
    _team,
    _user_id,
    exo,
)
from tests.test_calling import CREDS as EXOTEL_CREDS
from tests.test_phone_privacy import _member

SID, TOKEN = "AC0123456789abcdef", "secret-token"
CREDS = {"account_sid": SID, "auth_token": TOKEN, "number": "+1 415 555 0100"}
BASE = f"https://api.twilio.com/2010-04-01/Accounts/{SID}"


class FakeTwilio:
    def __init__(self):
        self.posts, self.n = [], 0

    def request(self, method, url, auth=None, data=None, params=None, **kw):
        req = httpx.Request(method, url)
        if auth != (SID, TOKEN):
            return httpx.Response(401, json={"message": "Authenticate"}, request=req)
        if method == "GET" and url == f"{BASE}.json":
            return httpx.Response(200, json={"sid": SID, "status": "active"}, request=req)
        if method == "GET" and url == f"{BASE}/IncomingPhoneNumbers.json":
            rows = [{"sid": "PN1", "phone_number": "+14155550100"}] if params == {"PhoneNumber": "+14155550100"} else []
            return httpx.Response(200, json={"incoming_phone_numbers": rows}, request=req)
        self.posts.append((url.removeprefix(BASE), data))
        if url == f"{BASE}/Keys.json":
            return httpx.Response(201, json={"sid": "SK1", "secret": "keysecret"}, request=req)
        if url == f"{BASE}/Applications.json":
            return httpx.Response(201, json={"sid": "AP1"}, request=req)
        if url == f"{BASE}/Calls.json":
            self.n += 1
            return httpx.Response(201, json={"sid": f"CA{self.n}"}, request=req)
        return httpx.Response(200, json={}, request=req)

    def sent(self, path):
        return [d for u, d in self.posts if u == path]


@pytest.fixture()
def tw(monkeypatch):
    f = FakeTwilio()
    monkeypatch.setattr(twilio.httpx, "request", f.request)
    return f


def _token(app):
    with app.app_context(), bypass_scope():
        return db.session.query(Integration).filter_by(provider="twilio").one().config["webhook_token"]


def _hook(cl, app, hook, form, query="", sign=True):
    """POST a webhook the way Twilio does, signed with the Auth Token."""
    path = f"/api/v1/inbound/calls/{_token(app)}/{hook}" + (f"?{query}" if query else "")
    url = app.config["WEB_ORIGIN"] + path
    sig = base64.b64encode(hmac.new(TOKEN.encode(), (url + "".join(k + v for k, v in sorted(form.items()))).encode(), hashlib.sha1).digest()).decode()
    return cl.c.post(path, data=form, headers={"X-Twilio-Signature": sig} if sign else {})


def _connect(cl, **over):
    r = cl.post("/api/v1/integrations/twilio/connect", json={**CREDS, **over})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _call(app, sid):
    with app.app_context(), bypass_scope():
        c = db.session.query(Call).filter_by(provider="twilio", provider_call_id=sid).one()
        db.session.expunge(c)
        return c


def test_connect_sets_up_twilio_and_switches_calling_over_from_exotel(app, tw, exo, monkeypatch):
    # both adapters call httpx.request: send each host to its own fake
    monkeypatch.setattr(twilio.httpx, "request", lambda m, url, **kw: (tw.request if "twilio.com" in url else exo.request)(m, url, **kw))
    owner, _ = signup(app)
    assert owner.post("/api/v1/integrations/exotel/connect", json=EXOTEL_CREDS).status_code == 200
    assert owner.post("/api/v1/integrations/twilio/connect", json={**CREDS, "auth_token": "wrong"}).status_code == 422
    r = owner.post("/api/v1/integrations/twilio/connect", json={**CREDS, "number": "+1 415 555 0199"})
    assert r.status_code == 422 and "isn't in your Twilio account" in r.get_json()["error"]["message"]
    data = _connect(owner, mode="browser")
    assert data["account_label"] == "Twilio · +14155550100"
    assert data["calling"]["routing"]["mode"] == "browser" and data["calling"]["modes"] == ["phone", "browser"]
    # the number's webhooks, an API key and a TwiML app were set up in the owner's Twilio account
    num = tw.sent("/IncomingPhoneNumbers/PN1.json")[0]
    assert num["VoiceUrl"].endswith("/connect") and num["StatusCallback"].endswith("/status")
    assert tw.sent("/Applications.json")[0]["VoiceUrl"].endswith("/browser") and tw.sent("/Keys.json")
    assert [h["key"] for h in data["calling"]["hooks"]] == ["connect"]
    assert all(f.get("value") is None for f in data["calling"]["fields"] if f.get("secret"))
    # Exotel was switched off
    rows = {i["provider"]: i["status"] for i in owner.get("/api/v1/integrations").get_json()["data"]["integrations"]}
    assert rows["twilio"] == "connected" and rows["exotel"] == "not_connected"
    st = owner.get("/api/v1/calling/status").get_json()["data"]
    assert st["provider"] == "twilio" and st["mode"] == "browser"
    # reconnecting the same account reuses the key and app instead of making new ones
    _connect(owner)
    assert len(tw.sent("/Keys.json")) == 1 and len(tw.sent("/Applications.json")) == 1 and tw.sent("/Applications/AP1.json")


def test_phone_mode_rings_the_rep_then_the_client_and_logs_the_call(app, tw):
    owner, rep, _ = _team(app)
    _connect(owner)
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)}).get_json()["data"]
    live = rep.post("/api/v1/calling/call", json={"lead_id": lead["id"]}).get_json()["data"]
    assert live["status"] == "ringing" and live["via"] == "company_number" and live["live_transfer"]
    sent = tw.sent("/Calls.json")[0]
    assert sent["To"] == "+919000000002" and sent["From"] == "+14155550100"
    assert "<Number" in sent["Twiml"] and "+919876543210" in sent["Twiml"] and "leg=client" in sent["Twiml"]
    # webhooks have to be signed by Twilio
    assert _hook(owner, app, "status", {"CallSid": "CC9", "ParentCallSid": "CA1", "CallStatus": "in-progress"}, "leg=client", sign=False).status_code == 403
    _hook(owner, app, "status", {"CallSid": "CC9", "ParentCallSid": "CA1", "CallStatus": "in-progress"}, "leg=client")
    c = _call(app, "CA1")
    assert c.status == "in_progress" and c.data["client_leg"] == "CC9"
    _hook(owner, app, "status", {"CallSid": "CC9", "ParentCallSid": "CA1", "CallStatus": "completed", "CallDuration": "75"}, "leg=client")
    _hook(owner, app, "status", {"CallSid": "CA1", "RecordingUrl": "https://api.twilio.com/rec/RE1", "RecordingStatus": "completed"}, "leg=rec")
    c = _call(app, "CA1")
    assert c.status == "completed" and c.duration_seconds == 75 and c.outcome == "connected" and c.recording_url.endswith("RE1.mp3")
    # the rep's own leg ending afterwards changes nothing
    _hook(owner, app, "status", {"CallSid": "CA1", "CallStatus": "completed", "CallDuration": "90"})
    assert _call(app, "CA1").duration_seconds == 75


def test_callback_rings_one_person_at_a_time(app, tw):
    owner, rep, _ = _team(app)
    _connect(owner)
    owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)})
    r = _hook(owner, app, "connect", {"CallSid": "CA7", "From": "+919876543210", "To": "+14155550100"})
    xml = r.get_data(as_text=True)
    assert r.status_code == 200 and "<Say>" in xml and "+919000000002" in xml and "+919000000001" not in xml and "handover?t=0" in xml
    assert str(_call(app, "CA7").user_id) == _user_id(rep)
    # the rep doesn't pick up: the owner (fallback) is rung next, without the greeting again
    xml = _hook(owner, app, "handover", {"CallSid": "CA7", "DialCallStatus": "no-answer"}, "t=0").get_data(as_text=True)
    assert "+919000000001" in xml and "+919000000002" not in xml and "<Say>" not in xml
    assert str(_call(app, "CA7").user_id) == _user_id(owner)
    # nobody else: the call ends as missed
    xml = _hook(owner, app, "handover", {"CallSid": "CA7", "DialCallStatus": "no-answer"}, "t=0").get_data(as_text=True)
    assert "<Hangup/>" in xml and _call(app, "CA7").status == "missed"


def test_hand_over_moves_the_call_straight_away(app, tw):
    owner, rep, _ = _team(app)
    _connect(owner)
    owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)})
    _hook(owner, app, "connect", {"CallSid": "CA7", "From": "+919876543210"})
    call = rep.get("/api/v1/calling/active").get_json()["data"][0]
    # can't hand over before anyone has answered
    assert rep.post(f"/api/v1/calling/calls/{call['id']}/transfer", json={"to_user_id": _user_id(owner)}).status_code == 409
    _hook(owner, app, "status", {"CallSid": "CC1", "ParentCallSid": "CA7", "CallStatus": "in-progress", "To": "+919000000002"}, "leg=agent")
    r = rep.post(f"/api/v1/calling/calls/{call['id']}/transfer", json={"to_user_id": _user_id(owner)})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["moved"] is True
    moved = tw.sent("/Calls/CA7.json")[0]["Twiml"]
    assert "+919000000001" in moved and "handover?t=1" in moved
    assert rep.get("/api/v1/calling/active").get_json()["data"] == []
    assert owner.get("/api/v1/calling/active").get_json()["data"][0]["transferred_from"] == "Rep"
    # the end of the rep's ring from before the hand-over is ignored
    _hook(owner, app, "handover", {"CallSid": "CA7", "DialCallStatus": "completed", "DialCallDuration": "30"}, "t=0")
    assert _call(app, "CA7").status == "ringing"
    # the owner talks and hangs up
    _hook(owner, app, "status", {"CallSid": "CC2", "ParentCallSid": "CA7", "CallStatus": "in-progress", "To": "+919000000001"}, "leg=agent")
    _hook(owner, app, "handover", {"CallSid": "CA7", "DialCallStatus": "completed", "DialCallDuration": "50"}, "t=1")
    c = _call(app, "CA7")
    assert c.status == "completed" and str(c.user_id) == _user_id(owner) and len(c.data["transfers"]) == 1


def test_browser_calling_needs_no_mobile_and_keeps_the_number_on_the_server(app, tw):
    owner, _ = signup(app)
    _connect(owner, mode="browser")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")  # no mobile on the profile
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT, "owner_id": _user_id(rep)}).get_json()["data"]
    t = rep.get("/api/v1/calling/browser-token").get_json()["data"]
    claims = jwt.decode(t["token"], "keysecret", algorithms=["HS256"])
    assert claims["iss"] == "SK1" and claims["sub"] == SID and claims["grants"]["voice"]["outgoing"]["application_sid"] == "AP1"
    assert claims["grants"]["identity"] == t["identity"] and "@" not in t["identity"]
    live = rep.post("/api/v1/calling/call", json={"lead_id": lead["id"]}).get_json()["data"]
    assert live["via"] == "browser" and "9876543210" not in str(live) and not tw.sent("/Calls.json")
    # someone else's page can't connect this call
    xml = _hook(owner, app, "browser", {"CallSid": "CA5", "From": f"client:u{'0' * 32}", "call_id": live["id"]}).get_data(as_text=True)
    assert "<Hangup/>" in xml
    xml = _hook(owner, app, "browser", {"CallSid": "CA5", "From": f"client:{t['identity']}", "call_id": live["id"]}).get_data(as_text=True)
    assert "+919876543210" in xml and 'callerId="+14155550100"' in xml
    assert _call(app, "CA5").user_id is not None
    # a callback rings the rep in the CRM page, with the lead's name and call id but no number
    lead_owner = _user_id(rep)
    xml = _hook(owner, app, "connect", {"CallSid": "CA8", "From": "+919876543210"}).get_data(as_text=True)
    assert f"<Identity>u{lead_owner.replace('-', '')}</Identity>" in xml and 'value="Jasmine"' in xml


def test_browser_call_the_page_could_not_start_is_closed(app, tw):
    owner, _ = signup(app)
    _connect(owner, mode="browser")
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": CLIENT}).get_json()["data"]
    live = owner.post("/api/v1/calling/call", json={"lead_id": lead["id"]}).get_json()["data"]
    assert owner.post(f"/api/v1/calling/calls/{live['id']}/end").status_code == 200
    assert owner.get("/api/v1/calling/active").get_json()["data"] == []
    # switching back to phone mode turns the token off
    assert owner.patch("/api/v1/calling/settings", json={"mode": "phone"}).status_code == 200
    assert owner.get("/api/v1/calling/browser-token").status_code == 409


def test_twiml_escapes_names():
    d = twilio.Twilio()._dial(twilio.Dial(numbers=[], caller_id="+1", people=[{"client": "uabc"}], label='A & "B"', call_id="x", greeting="Hi <you>"))
    assert "&amp;" in d and "&lt;you&gt;" in d

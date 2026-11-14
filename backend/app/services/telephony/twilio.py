"""Twilio (twilio.com): calls through a Twilio number, either bridged to the employee's own mobile or talked in the CRM page.

The owner only types the Account SID, Auth Token and the Twilio number. On connect the CRM sets the rest up in their
Twilio account itself: the number's "a call comes in" and status webhooks, an API key and a TwiML app for browser calling.

Two ways to talk, chosen by the owner (routing "mode"):
- phone: Twilio rings the employee's mobile from the Twilio number; when they pick up, the client is rung and joined.
- browser: the employee talks in the CRM page with their computer's microphone (Twilio Voice JS SDK). The page asks
  the "browser" hook to connect it, and only the server ever puts the client's number into Twilio's instructions.

Incoming calls ring one person at a time: each <Dial> has an action URL (hook "handover") that Twilio asks when that
ring or conversation ends, and the answer is either the next <Dial> or <Hangup/>. A hand-over doesn't need the employee
to hang up: the client's side of the call is moved to a <Dial> of the colleague with Twilio's "update call" API.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time
from xml.sax.saxutils import escape, quoteattr

import httpx
import jwt
from flask import Request, Response

from app.core.errors import ApiError
from app.services.telephony.base import Dial, Leg, Provider

log = logging.getLogger("app.telephony.twilio")

API = "https://api.twilio.com/2010-04-01"
_STATUS = {"queued": "ringing", "initiated": "ringing", "ringing": "ringing", "in-progress": "in_progress", "answered": "in_progress",
           "completed": "completed", "busy": "missed", "no-answer": "missed", "canceled": "missed", "failed": "failed"}


def _digits(raw) -> str | None:
    from app.services.whatsapp import normalize_phone

    raw = str(raw or "")
    return normalize_phone(raw) if raw and not raw.startswith("client:") else None


def _twiml(body: str) -> Response:
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', mimetype="text/xml")


def _with(url: str, **q) -> str:
    return url + ("&" if "?" in url else "?") + "&".join(f"{k}={v}" for k, v in q.items())


class Twilio(Provider):
    key, name = "twilio", "Twilio"
    fields = [
        {"key": "account_sid", "label": "Account SID", "hint": "Starts with AC"},
        {"key": "auth_token", "label": "Auth Token", "secret": True},
        {"key": "number", "label": "Twilio number", "hint": "The number clients see and call back, with its country code, e.g. +1 415 555 0100"},
    ]
    hooks = {"connect": "Your Twilio number → Voice → A call comes in (set automatically)", "handover": "What next after each ring (internal)",
             "status": "Call status changes (set automatically)", "browser": "TwiML app for browser calling (set automatically)"}
    shown_hooks = ("connect",)
    modes = ("phone", "browser")
    one_at_a_time = True
    live_transfer = True

    # ---- REST ------------------------------------------------------------------------------------------------

    def _call(self, method: str, creds: dict, path: str, **kw) -> httpx.Response:
        try:
            url = f"{API}/Accounts/{creds['account_sid']}" + (f"/{path}" if path else ".json")
            return httpx.request(method, url, auth=(creds["account_sid"], creds["auth_token"]), timeout=15, **kw)
        except httpx.HTTPError:
            raise ApiError(502, "calling_unreachable", "Couldn't reach Twilio. Please try again in a minute.")

    @staticmethod
    def _error(r: httpx.Response) -> str:
        try:
            return r.json().get("message") or r.text[:200]
        except ValueError:
            return r.text[:200]

    def verify(self, creds: dict) -> str:
        if not creds["account_sid"].startswith("AC"):
            raise ApiError(422, "validation_error", "The Account SID starts with AC. Copy it from the Twilio console home page.", {"account_sid": "Starts with AC"})
        r = self._call("GET", creds, "")
        if r.status_code in (401, 403, 404):
            raise ApiError(422, "validation_error", "Twilio rejected the Account SID or Auth Token.", {"auth_token": self._error(r)})
        if r.status_code >= 400:
            raise ApiError(422, "validation_error", f"Twilio didn't accept these details: {self._error(r)}", {"account_sid": self._error(r)})
        if (r.json() or {}).get("status") not in (None, "active"):
            raise ApiError(422, "validation_error", "This Twilio account isn't active.", {"account_sid": "Not active"})
        num = _digits(creds["number"])
        if not num:
            raise ApiError(422, "validation_error", "Enter the Twilio number with its country code, e.g. +1 415 555 0100.", {"number": "Invalid number"})
        if not self._number_sid(creds, num):
            raise ApiError(422, "validation_error", "This number isn't in your Twilio account. Buy or move it in Twilio → Phone Numbers first.", {"number": "Not in this account"})
        return f"Twilio · +{num}"

    def _number_sid(self, creds: dict, num: str) -> str | None:
        r = self._call("GET", creds, "IncomingPhoneNumbers.json", params={"PhoneNumber": f"+{num}"})
        rows = (r.json() or {}).get("incoming_phone_numbers") or [] if r.status_code < 400 else []
        return rows[0]["sid"] if rows else None

    def _post(self, creds: dict, path: str, data: dict, what: str) -> dict:
        r = self._call("POST", creds, path, data=data)
        if r.status_code >= 400:
            raise ApiError(422, "validation_error", f"Couldn't {what} in your Twilio account: {self._error(r)}")
        return r.json() or {}

    def setup(self, creds: dict, urls: dict[str, str]) -> dict:
        num_sid = self._number_sid(creds, _digits(creds["number"]) or "")
        if not num_sid:
            raise ApiError(422, "validation_error", "This number isn't in your Twilio account.", {"number": "Not in this account"})
        self._post(creds, f"IncomingPhoneNumbers/{num_sid}.json", {"VoiceUrl": urls["connect"], "VoiceMethod": "POST",
                                                                    "StatusCallback": urls["status"], "StatusCallbackMethod": "POST"}, "set up the number")
        extra: dict = {"number_sid": num_sid}
        if not (creds.get("api_key_sid") and creds.get("api_key_secret")):
            k = self._post(creds, "Keys.json", {"FriendlyName": "CRM-Wala browser calling"}, "create an API key")
            extra.update(api_key_sid=k.get("sid"), api_key_secret=k.get("secret"))
        app = {"FriendlyName": "CRM-Wala browser calling", "VoiceUrl": urls["browser"], "VoiceMethod": "POST"}
        if creds.get("app_sid"):
            self._post(creds, f"Applications/{creds['app_sid']}.json", app, "update the TwiML app")
        else:
            extra["app_sid"] = self._post(creds, "Applications.json", app, "create a TwiML app").get("sid")
        return extra

    def authentic(self, creds: dict, req: Request, url: str) -> bool:
        """Twilio signs each webhook: base64 HMAC-SHA1 of the URL plus the sorted POST fields, keyed by the Auth Token."""
        sig = req.headers.get("X-Twilio-Signature", "")
        payload = url + "".join(k + v for k, v in sorted(req.form.items(multi=True))) if req.method == "POST" else url
        want = base64.b64encode(hmac.new(creds["auth_token"].encode(), payload.encode(), hashlib.sha1).digest()).decode()
        return bool(sig) and hmac.compare_digest(sig, want)

    def can_transfer(self, creds: dict, direction: str) -> bool:
        return True

    def start_call(self, creds: dict, *, agent: str, client: str, status_url: str, record: bool, ring_seconds: int, ref: str) -> str:
        """Ring the employee's mobile; when they answer, Twilio runs the inline instructions that ring the client."""
        dial = Dial(numbers=[client], caller_id=f"+{_digits(creds['number'])}", record=record, ring_seconds=ring_seconds,
                    status_url=_with(status_url, leg="client"), people=[{"number": client}], to_client=True)
        data = {"To": f"+{agent}", "From": dial.caller_id, "Twiml": self._dial(dial), "Timeout": str(ring_seconds),
                "StatusCallback": status_url, "StatusCallbackMethod": "POST", "StatusCallbackEvent": "completed"}
        r = self._call("POST", creds, "Calls.json", data=data)
        if r.status_code == 401:
            raise ApiError(409, "calling_reconnect", "Twilio rejected the saved Auth Token. Reconnect calling in Integrations.")
        if r.status_code >= 400:
            # e.g. a trial account calling an unverified number, or a country not allowed in Voice geo permissions
            log.warning("twilio refused call: %s", r.text[:300])
            raise ApiError(409, "calling_refused", f"Twilio refused the call: {self._error(r)}")
        sid = (r.json() or {}).get("sid")
        if not sid:
            raise ApiError(502, "calling_failed", "Twilio didn't return a call id.")
        return sid

    def move_call(self, creds: dict, call_sid: str, response: Response) -> None:
        r = self._call("POST", creds, f"Calls/{call_sid}.json", data={"Twiml": response.get_data(as_text=True)})
        if r.status_code >= 400:
            raise ApiError(502, "transfer_failed", f"Twilio couldn't hand the call over: {self._error(r)}")

    def browser_token(self, creds: dict, identity: str, ttl: int) -> str:
        if not (creds.get("api_key_sid") and creds.get("api_key_secret") and creds.get("app_sid")):
            raise ApiError(409, "calling_reconnect", "Browser calling isn't set up in Twilio yet. Reconnect Twilio in Integrations.")
        now = int(time.time())
        payload = {"jti": f"{creds['api_key_sid']}-{now}", "iss": creds["api_key_sid"], "sub": creds["account_sid"], "nbf": now - 5, "exp": now + ttl,
                   "grants": {"identity": identity, "voice": {"incoming": {"allow": True}, "outgoing": {"application_sid": creds["app_sid"]}}}}
        return jwt.encode(payload, creds["api_key_secret"], algorithm="HS256", headers={"cty": "twilio-fpa;v=1"})

    # ---- webhooks --------------------------------------------------------------------------------------------

    def parse(self, hook: str, req: Request) -> Leg | None:
        p = {**req.args.to_dict(), **req.form.to_dict()}
        leg_sid = p.get("CallSid")
        sid = p.get("ParentCallSid") or leg_sid
        if not sid:
            return None
        which = req.args.get("leg")  # agent | client | rec: which side a status callback is about
        frm, to = p.get("From") or "", p.get("To") or ""
        status = None
        if hook == "handover":
            status = _STATUS.get((p.get("DialCallStatus") or "").lower())
        elif hook == "status" and p.get("CallStatus") and which != "rec":
            status = _STATUS.get(p["CallStatus"].lower(), "completed")
        answered_number = answered_client = None
        if hook == "status" and which == "agent":
            answered_client = to[len("client:"):] if to.startswith("client:") else None
            answered_number = _digits(to)
        duration = p.get("DialCallDuration") if hook == "handover" else (p.get("CallDuration") if which in ("agent", "client") else None)
        rec = p.get("RecordingUrl") or None
        return Leg(call_sid=str(sid), from_number=_digits(frm), to_number=_digits(to), status=status, answered_number=answered_number,
                   answered_client=answered_client, duration=int(duration) if str(duration or "").isdigit() else None,
                   recording_url=f"{rec}.mp3" if rec and not rec.endswith(".mp3") else rec,
                   raw={"leg": which, "leg_sid": leg_sid, "t": req.args.get("t"), "call_id": p.get("call_id"),
                        "identity": frm[len("client:"):] if frm.startswith("client:") else None, "Direction": p.get("Direction")})

    def _dial(self, dial: Dial) -> str:
        attrs = {"callerId": dial.caller_id, "timeout": str(max(10, min(dial.ring_seconds, 60))), "answerOnBridge": "true"}
        if dial.record:
            attrs["record"] = "record-from-answer-dual"
            if dial.status_url:
                attrs["recordingStatusCallback"] = _with(dial.status_url.split("?")[0], leg="rec")
                attrs["recordingStatusCallbackEvent"] = "completed"
        if dial.action_url:
            attrs["action"], attrs["method"] = dial.action_url, "POST"
        events = "answered completed" if dial.to_client else "answered"
        cb = f' statusCallback={quoteattr(dial.status_url)} statusCallbackMethod="POST" statusCallbackEvent="{events}"' if dial.status_url else ""
        nouns = ""
        for person in dial.people or [{"number": n} for n in dial.numbers]:
            if person.get("client"):
                params = "".join(f"<Parameter name={quoteattr(k)} value={quoteattr(v)}/>" for k, v in (("call_id", dial.call_id), ("name", dial.label)) if v)
                nouns += f"<Client{cb}><Identity>{escape(person['client'])}</Identity>{params}</Client>"
            if person.get("number"):
                nouns += f"<Number{cb}>+{escape(person['number'])}</Number>"
        say = f"<Say>{escape(dial.greeting[:200])}</Say>" if dial.greeting else ""
        return say + "<Dial " + " ".join(f"{k}={quoteattr(v)}" for k, v in attrs.items()) + f">{nouns}</Dial>"

    def dial_response(self, dial: Dial) -> Response:
        return _twiml(self._dial(dial))

    def branch_response(self, go_on: bool) -> Response:
        # Only reached when there's nobody left to ring: end the call. (Ringing on is answered with dial_response.)
        return _twiml("<Hangup/>")

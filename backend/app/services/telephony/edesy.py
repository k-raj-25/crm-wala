"""Edesy Voice API (edesy.in/voice-api): Indian virtual numbers with a Twilio-like REST API and JSON call instructions
("VoiceML"). Calls cost about Rs 0.50 a minute; numbers need KYC in the Edesy portal (voice-app.edesy.in).

The owner types only an API key (sk_…) and their Edesy number. On connect the CRM points the number's
"when a call comes in" at the CRM's "connect" hook itself; if Edesy refuses (the number is already wired to something
else), the owner pastes that URL in the portal.

Outbound: POST /v1/calls rings the employee's mobile from the Edesy number; when they pick up, the inline VoiceML dials
the client, who also sees the company number. The dial's `action` (hook "status", leg=client) tells us whether and how
long the client talked.
Inbound: the number's webhook ("connect") answers with VoiceML that dials one person, then `redirect`s to "handover",
which answers with the next person to ring or a hang-up. Edesy dials one number at a time, so this rings one person
at a time like Twilio. A hand-over is blind, like Exotel: the employee hangs up and the client is rung through.

Edesy documents the dial `action` only as "notified when the dialled leg ends", so each piece of news can arrive in any
order. services/calling.py settles a call once both the person's ring and the whole call have ended, or shortly after
either one if the other never comes (see Leg.raw["leg_end"] / ["call_end"]).

Recording is an account setting on the number (recording_enabled), not per call: the CRM's "Record calls" switch turns it
on or off there (on connect it is switched on). Edesy keeps the audio and its download links expire, so the CRM never
stores a link: when someone presses Play on a call, the server asks Edesy for that call's recording and streams it.
Webhooks carry the CRM's secret token in the URL; if the owner also has Edesy's signing secret (Edesy gives it on
request), each webhook's X-Webhook-Signature is checked too.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time

import httpx
from flask import Request, Response

from app.core.errors import ApiError
from app.services.telephony.base import Dial, Leg, Provider

log = logging.getLogger("app.telephony.edesy")

API = "https://voice-api.edesy.in/v1"
_STATUS = {"initiated": "ringing", "queued": "ringing", "ringing": "ringing", "in-progress": "in_progress", "answered": "in_progress",
           "completed": "completed", "busy": "missed", "no-answer": "missed", "canceled": "missed", "failed": "failed"}
_ENDED = ("completed", "busy", "no-answer", "canceled", "failed")


def _digits(raw) -> str | None:
    from app.services.whatsapp import normalize_phone

    return normalize_phone(str(raw)) if raw else None


def _with(url: str, **q) -> str:
    return url + ("&" if "?" in url else "?") + "&".join(f"{k}={v}" for k, v in q.items())


def _voiceml(*instructions: dict) -> dict:
    return {"instructions": [x for x in instructions if x]}


class Edesy(Provider):
    key, name = "edesy", "Edesy"
    fields = [
        {"key": "api_key", "label": "API key", "secret": True, "hint": "Starts with sk_"},
        {"key": "number", "label": "Edesy number", "hint": "The virtual number clients see and call back, e.g. +91 80 4719 0000"},
        {"key": "signing_secret", "label": "Webhook signing secret", "secret": True, "optional": True,
         "hint": "Only if Edesy gave you one. The CRM then checks every call update really comes from Edesy."},
    ]
    hooks = {"connect": "Numbers → your number → When a call comes in → Webhook (POST)", "handover": "Who to ring next (internal)",
             "status": "Call status changes (internal)"}
    shown_hooks = ("connect",)
    one_at_a_time = True
    ring_end_hook = True  # each ring's end comes separately from the "what next?" redirect
    plays_recordings = True

    # ---- REST ------------------------------------------------------------------------------------------------

    def _call(self, method: str, creds: dict, path: str, **kw) -> httpx.Response:
        try:
            return httpx.request(method, f"{API}/{path}", headers={"Authorization": f"Bearer {creds['api_key']}"}, timeout=30 if "media" in path else 15, **kw)
        except httpx.HTTPError:
            raise ApiError(502, "calling_unreachable", "Couldn't reach Edesy. Please try again in a minute.")

    @staticmethod
    def _error(r: httpx.Response) -> str:
        try:
            j = r.json()
        except ValueError:
            return r.text[:200]
        err = j.get("error") if isinstance(j, dict) else None
        if isinstance(err, dict):
            return err.get("message") or err.get("code") or r.text[:200]
        return (j.get("message") if isinstance(j, dict) else None) or (err if isinstance(err, str) else None) or r.text[:200]

    def _number_row(self, creds: dict, num: str) -> tuple[bool, dict | None]:
        """(could list the account's numbers, the row for this number)."""
        r = self._call("GET", creds, "phone-numbers")
        if r.status_code >= 400:
            return False, None
        body = r.json() or {}
        rows = body.get("data") if isinstance(body, dict) else body
        if isinstance(rows, dict):
            rows = rows.get("items") or rows.get("phone_numbers") or []
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and num in {_digits(row.get(k)) for k in ("number", "phone_number", "e164", "did")}:
                return True, row
        return True, None

    def verify(self, creds: dict) -> str:
        r = self._call("GET", creds, "calls", params={"limit": 1})
        if r.status_code in (401, 403):
            raise ApiError(422, "validation_error", "Edesy rejected this API key. Create one in the Edesy portal → API Keys.", {"api_key": self._error(r)})
        if r.status_code >= 400:
            raise ApiError(422, "validation_error", f"Edesy didn't accept this API key: {self._error(r)}", {"api_key": self._error(r)})
        num = _digits(creds["number"])
        if not num:
            raise ApiError(422, "validation_error", "Enter your Edesy number with its country code, e.g. +91 80 4719 0000.", {"number": "Invalid number"})
        listed, row = self._number_row(creds, num)
        if listed and row is None:
            raise ApiError(422, "validation_error", "This number isn't in your Edesy account. Buy it in the Edesy portal → Numbers first.", {"number": "Not in this account"})
        return f"Edesy · +{num}"

    def setup(self, creds: dict, urls: dict[str, str]) -> dict:
        """Point the number's incoming calls at the CRM. Best effort: if Edesy says no, the owner pastes the URL instead."""
        _, row = self._number_row(creds, _digits(creds["number"]) or "")
        nid = (row or {}).get("phone_number_id") or (row or {}).get("id")
        if not nid:
            return {"inbound_bound": False}
        r = self._call("PUT", creds, f"phone-numbers/{nid}/inbound", json={"target": "webhook", "webhook_url": urls["connect"], "webhook_method": "POST"})
        if r.status_code >= 400:
            log.warning("edesy inbound binding refused: %s", r.text[:300])
        return {"number_id": str(nid), "inbound_bound": r.status_code < 400}

    def set_recording(self, creds: dict, on: bool) -> None:
        nid = creds.get("number_id")
        if not nid:
            raise ApiError(409, "calling_reconnect", "The CRM doesn't know this number's id in Edesy. Reconnect Edesy in Integrations.")
        r = self._call("PATCH", creds, f"phone-numbers/{nid}", json={"recording_enabled": on})
        if r.status_code >= 400:
            log.warning("edesy recording switch refused: %s", r.text[:300])
            raise ApiError(409, "calling_refused", f"Edesy wouldn't change recording: {self._error(r)}")

    def fetch_recording(self, creds: dict, call_sid: str) -> tuple[bytes, str]:
        not_ready = ApiError(404, "recording_not_ready", "There's no recording for this call yet. Edesy can take a minute after the call; try again shortly.")
        r = self._call("GET", creds, f"calls/{call_sid}/recordings")
        if r.status_code == 404:
            raise not_ready
        if r.status_code >= 400:
            raise ApiError(502, "recording_failed", f"Edesy couldn't list this call's recordings: {self._error(r)}")
        body = r.json() or {}
        rows = body.get("data") if isinstance(body, dict) else body
        if isinstance(rows, dict):
            rows = rows.get("items") or rows.get("recordings") or []
        ready = [x for x in rows if isinstance(x, dict) and x.get("status") == "completed" and (x.get("recording_sid") or x.get("id"))] if isinstance(rows, list) else []
        if not ready:
            raise not_ready
        sid = ready[-1].get("recording_sid") or ready[-1].get("id")
        m = self._call("GET", creds, f"recordings/{sid}/media", follow_redirects=True)
        if m.status_code == 404:
            raise not_ready
        if m.status_code >= 400 or not m.content:
            raise ApiError(502, "recording_failed", "Edesy couldn't send the recording. Try again in a minute.")
        kind = (m.headers.get("content-type") or ready[-1].get("mime_type") or "audio/mpeg").split(";")[0].strip()
        return m.content, kind if kind.startswith("audio/") else "audio/mpeg"

    def authentic(self, creds: dict, req: Request, url: str) -> bool:
        """With a signing secret: X-Webhook-Signature is "v1=" + hex HMAC-SHA256 of "<timestamp>.<raw body>", and the
        X-Webhook-Timestamp is at most 5 minutes old. Without one, the secret token in the URL is the check."""
        secret = creds.get("signing_secret")
        if not secret:
            return True
        ts, sig = req.headers.get("X-Webhook-Timestamp", ""), req.headers.get("X-Webhook-Signature", "")
        if not ts.isdigit() or abs(time.time() - int(ts)) > 300 or not sig.startswith("v1="):
            return False
        want = hmac.new(secret.encode(), ts.encode() + b"." + req.get_data(cache=True), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig[3:], want)

    def can_transfer(self, creds: dict, direction: str) -> bool:
        # Callbacks run through the CRM's instructions, so they can be handed on. An outgoing call ends when the employee
        # hangs up (Edesy has no documented way to move a live call), so it can't.
        return direction == "inbound"

    def start_call(self, creds: dict, *, agent: str, client: str, status_url: str, record: bool, ring_seconds: int, ref: str) -> str:
        """Ring the employee's mobile; when they answer, the inline instructions dial the client."""
        company = f"+{_digits(creds['number'])}"
        vml = _voiceml({"verb": "dial", "number": f"+{client}", "caller_id": company, "timeout": max(10, min(ring_seconds, 60)),
                        "action": _with(status_url, leg="client")}, {"verb": "hangup"})
        body = {"from": company, "to": f"+{agent}", "voiceml": json.dumps(vml), "timeout": max(10, min(ring_seconds, 60)),
                "status_callback": status_url, "status_method": "POST", "custom_parameters": {"crm_call_id": ref}}
        r = self._call("POST", creds, "calls", json=body)
        if r.status_code == 401:
            raise ApiError(409, "calling_reconnect", "Edesy rejected the saved API key. Reconnect calling in Integrations.")
        if r.status_code == 402:
            raise ApiError(409, "calling_refused", "Edesy refused the call: the wallet balance is too low. Top it up in the Edesy portal → Billing.")
        if r.status_code >= 400:
            log.warning("edesy refused call: %s", r.text[:300])
            raise ApiError(409, "calling_refused", f"Edesy refused the call: {self._error(r)}")
        data = (r.json() or {}).get("data") or {}
        sid = data.get("call_sid") or data.get("sid")
        if not sid:
            raise ApiError(502, "calling_failed", "Edesy didn't return a call id.")
        return str(sid)

    # ---- webhooks --------------------------------------------------------------------------------------------

    def parse(self, hook: str, req: Request) -> Leg | None:
        body = req.get_json(silent=True) if req.is_json else None
        p = {**req.args.to_dict(), **req.form.to_dict(), **(body if isinstance(body, dict) else {})}
        sid = p.get("CallSid") or p.get("call_sid")
        if not sid:
            return None
        which = req.args.get("leg")  # agent | client: the end of one dial; none: the whole call
        dial_status = str(p.get("DialCallStatus") or p.get("DialStatus") or "").strip().lower()
        dial_secs = p.get("DialCallDuration") or p.get("DialDuration")
        call_status = str(p.get("CallStatus") or "").strip().lower()
        raw: dict = {"leg": which, "t": req.args.get("t"), "r": req.args.get("r"), "Direction": p.get("Direction")}
        status, duration = None, None
        if hook == "handover":
            # Ask what next after a ring. Edesy may say how the dial went (Twilio style); if not, the CRM works it out.
            if dial_status:
                status = _STATUS.get(dial_status, "completed")
                raw["answered"] = dial_status in ("completed", "answered") and str(dial_secs or "1") != "0"
        elif hook == "status" and which in ("agent", "client"):
            # A dial ended: did that person (the employee on a callback, the client on an outgoing call) talk?
            talked = int(dial_secs) if str(dial_secs or "").isdigit() else None
            answered = dial_status in ("completed", "answered") and talked != 0 if dial_status else bool(talked)
            status, duration = ("completed" if answered else ("failed" if dial_status == "failed" else "missed")), talked if answered else None
            raw["leg_end"] = True
        elif hook == "status" and call_status:
            outbound = not str(p.get("Direction") or "").lower().startswith("inbound")
            secs = p.get("Duration")
            if call_status in _ENDED:
                status, raw["call_end"] = _STATUS.get(call_status, "completed"), True
                duration = int(secs) if str(secs or "").isdigit() else None
            elif call_status == "in-progress" and outbound:
                status = "in_progress"  # the employee picked up; the client is being dialled
        rec = p.get("RecordingUrl") or p.get("recording_url")
        return Leg(call_sid=str(sid), from_number=_digits(p.get("From")), to_number=_digits(p.get("To")), status=status, duration=duration,
                   recording_url=rec or None, raw=raw)

    def dial_response(self, dial: Dial) -> Response:
        number = (dial.numbers or [None])[0]
        steps: list[dict] = []
        if dial.greeting:
            steps.append({"verb": "say", "text": dial.greeting[:200], "language": "en-IN"})
        if number:
            ring = {"verb": "dial", "number": f"+{number}", "caller_id": dial.caller_id, "timeout": max(10, min(dial.ring_seconds, 60))}
            if dial.status_url:
                ring["action"] = dial.status_url
            steps.append(ring)
        steps.append({"verb": "redirect", "url": dial.action_url} if dial.action_url else {"verb": "hangup"})
        return Response(json.dumps(_voiceml(*steps)), mimetype="application/json")

    def branch_response(self, go_on: bool) -> Response:
        return Response(json.dumps(_voiceml({"verb": "hangup"})), mimetype="application/json")

"""WhatsApp calling (Meta's Business Calling API) from a lead's or client's page, while their 24-hour window is open.

How it fits together (all of it goes through the company's own WhatsApp number, so the employee never sees the client's number):
  * The owner switches calling on for the number (this module asks Meta to enable it). The Meta app must also be subscribed
    to the "calls" webhook field; see docs/WHATSAPP.md.
  * The Call-on-WhatsApp button only shows when the client wrote in the last 24 hours (the same window as free-form chat).
  * Meta also wants the client's permission before a business rings them. If they haven't given it, the rep sends WhatsApp's own
    "allow calls" request (a message the client taps Allow on). Permission is read live from Meta, never guessed.
  * The call itself is WebRTC: the rep's browser makes an SDP offer, we pass it to Meta, Meta's answer comes back on the webhook
    and the browser applies it. The audio then flows between the browser and WhatsApp directly.
  * Calls are rows in `calls` (provider "whatsapp") so they show in the Calls tab and the timeline like any other call.
A call the client starts from WhatsApp is not answered in the CRM yet; it is logged as a missed call and the owner is told.
"""
from __future__ import annotations

import datetime as dt
import logging

import httpx
from flask import g

from app.core.errors import ApiError, not_found
from app.extensions import db
from app.models import Call, Integration, WhatsAppMessage
from app.models.base import utcnow
from app.services import activities, calling, integrations, whatsapp as wa

log = logging.getLogger("app.wa_calling")

ASK_TEXT = "{name} would like to call you on WhatsApp about your property enquiry. Tap Allow to let us ring you here."
LIVE = calling.LIVE
RING_TIMEOUT = dt.timedelta(minutes=2)  # an outgoing call nobody answered is over by now even if no webhook told us


# ---- Meta calls --------------------------------------------------------------------------------------------------

def _meta(i: Integration, method: str, path: str, **kw) -> httpx.Response:
    creds = wa._creds(i)
    try:
        send = httpx.get if method == "GET" else httpx.post
        return send(wa._url(f"{creds['phone_number_id']}/{path}"), headers={"Authorization": f"Bearer {creds['access_token']}"}, timeout=20, **kw)
    except httpx.HTTPError:
        raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")


def enabled(i: Integration | None) -> bool:
    return bool(i and i.status in ("connected", "error") and (i.config or {}).get("calling"))


def set_enabled(i: Integration, on: bool) -> None:
    """Turn calling on or off for the business number, in Meta, then remember it."""
    r = _meta(i, "POST", "settings", json={"calling": {"status": "ENABLED" if on else "DISABLED"}})
    if r.status_code >= 400:
        detail = wa._meta_error(r)
        raise ApiError(422, "whatsapp_calling_not_enabled", "Meta wouldn't switch calling on for this number: "
                       f"{detail}. Calling needs a number on the Cloud API with a messaging limit of at least 2,000 contacts a day, and a token with the "
                       "whatsapp_business_management permission.")
    i.config = {**(i.config or {}), "calling": on}


def permission(i: Integration, phone: str) -> str | None:
    """'permanent', 'temporary' or 'none' from Meta, or None when Meta couldn't say (the call attempt will then tell us)."""
    try:
        r = _meta(i, "GET", "call_permissions", params={"user_wa_id": phone})
        if r.status_code >= 400:
            return None
        st = (r.json().get("permission") or {}).get("status")
    except (ValueError, ApiError):
        return None
    return {"permanent": "permanent", "temporary": "temporary", "no_permission": "none"}.get(st)


def _asked_recently(workspace_id, phone: str) -> dt.datetime | None:
    """When we last asked this client to allow calls, if the ask is still open (they haven't answered, and it's under 7 days old)."""
    since = utcnow() - dt.timedelta(days=7)
    ask = db.session.query(WhatsAppMessage.created_at).filter(
        WhatsAppMessage.workspace_id == workspace_id, WhatsAppMessage.phone == phone, WhatsAppMessage.direction == "outbound",
        WhatsAppMessage.data["call_permission_request"].astext == "true", WhatsAppMessage.created_at > since).order_by(WhatsAppMessage.created_at.desc()).first()
    return ask[0] if ask else None


def status(entity_type: str, entity) -> dict:
    """What the Call-on-WhatsApp button should do for this person. state: off | window_closed | needs_permission | asked | ready."""
    ws_id = entity.workspace_id
    phone = wa.normalize_phone(entity.phone)
    i = integrations.get(ws_id, "whatsapp")
    if not phone or not enabled(i):
        return {"state": "off"}
    if not wa.window_open(ws_id, phone):
        return {"state": "window_closed"}
    perm = permission(i, phone)
    if perm in ("permanent", "temporary", None):  # unknown: let the call try; Meta's answer explains a refusal
        return {"state": "ready", "permission": perm}
    asked = _asked_recently(ws_id, phone)
    return {"state": "asked" if asked else "needs_permission", "asked_at": asked.isoformat() if asked else None}


# ---- asking for permission ---------------------------------------------------------------------------------------

def ask_permission(entity_type: str, entity) -> WhatsAppMessage:
    """Send WhatsApp's "allow calls" request. Only possible inside the 24-hour window; Meta allows one a day and two a week."""
    ws_id = entity.workspace_id
    phone = wa.recipient_phone(entity)
    i = wa.connection(ws_id)
    if not enabled(i):
        raise ApiError(409, "whatsapp_calling_off", "WhatsApp calling isn't switched on yet. The owner can turn it on in Integrations → WhatsApp → Manage.")
    if not wa.window_open(ws_id, phone):
        raise ApiError(409, "whatsapp_window_closed", f"{entity.name} hasn't messaged you in the last 24 hours, so you can't ask to call yet.")
    body = ASK_TEXT.format(name=g.workspace.name or "We")
    r = _meta(i, "POST", "messages", json={"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone, "type": "interactive",
                                           "interactive": {"type": "call_permission_request", "action": {"name": "call_permission_request"}, "body": {"text": body[:1024]}}})
    if r.status_code >= 400:
        err = (r.json().get("error") or {}) if r.headers.get("content-type", "").startswith("application/json") else {}
        if err.get("code") in (138000, 138001, 138002, 138003, 138004, 138005, 138007, 138008, 138009) or "limit" in wa._meta_error(r).lower():
            raise ApiError(429, "whatsapp_call_ask_limit", "WhatsApp allows one call request per client a day and two a week. Try again later, "
                           "or ask them in the chat to tap the call button on your WhatsApp profile.")
        wa._raise_for(i, r)
    wamid = wa._json(r, "messages", 0, "id")
    links = activities.links_for(entity_type, entity)
    m = WhatsAppMessage(workspace_id=ws_id, direction="outbound", status="sent", kind="other", phone=phone, body="Asked for permission to call on WhatsApp",
                        user_id=g.user.id, wa_message_id=wamid, data={"call_permission_request": True}, **links)
    db.session.add(m)
    db.session.flush()
    activities.log_activity("whatsapp", "WhatsApp: asked permission to call", workspace_id=ws_id, user_id=g.user.id,
                            data={"whatsapp_message_id": str(m.id), "direction": "outbound"}, **links)
    return m


# ---- placing and ending calls ------------------------------------------------------------------------------------

def start(entity_type: str, entity, sdp_offer: str) -> Call:
    """Ring the client on WhatsApp. `sdp_offer` is the rep's browser's WebRTC offer; Meta's answer arrives later on the webhook."""
    ws_id = entity.workspace_id
    phone = wa.recipient_phone(entity)
    i = wa.connection(ws_id)
    if not enabled(i):
        raise ApiError(409, "whatsapp_calling_off", "WhatsApp calling isn't switched on yet. The owner can turn it on in Integrations → WhatsApp → Manage.")
    if not wa.window_open(ws_id, phone):
        raise ApiError(409, "whatsapp_window_closed", f"{entity.name} hasn't messaged you in the last 24 hours. WhatsApp calls open again when they write.")
    mine = db.session.query(Call.id).filter(Call.workspace_id == ws_id, Call.user_id == g.user.id, Call.provider == "whatsapp", Call.status.in_(LIVE),
                                            Call.created_at > utcnow() - RING_TIMEOUT - dt.timedelta(hours=1)).first()
    if mine:
        raise ApiError(409, "whatsapp_call_busy", "You're already on a WhatsApp call. Hang up first.")
    call = Call(workspace_id=ws_id, direction="outbound", status="ringing", phone=entity.phone, occurred_at=utcnow(), user_id=g.user.id, provider="whatsapp",
                data={"via": "whatsapp", "agents": [str(g.user.id)], "transfers": []}, **calling._entity_links(entity_type, entity))
    db.session.add(call)
    db.session.flush()
    r = _meta(i, "POST", "calls", json={"messaging_product": "whatsapp", "to": phone, "action": "connect", "session": {"sdp_type": "offer", "sdp": sdp_offer},
                                        "biz_opaque_callback_data": str(call.id)})
    if r.status_code >= 400:
        err = r.json().get("error", {}) if r.headers.get("content-type", "").startswith("application/json") else {}
        db.session.delete(call)
        db.session.flush()
        if err.get("code") == 138006:
            raise ApiError(409, "whatsapp_call_no_permission", f"{entity.name} hasn't allowed calls on WhatsApp yet. Ask them first.")
        if err.get("code") == 138037:
            raise ApiError(429, "whatsapp_call_limit", "Your WhatsApp number has reached its calling limit for today.")
        if err.get("code") in (190,) or r.status_code == 401:
            wa._raise_for(i, r)
        raise ApiError(502, "whatsapp_call_failed", f"WhatsApp wouldn't start the call: {wa._meta_error(r)}")
    try:
        call.provider_call_id = (r.json().get("calls") or [{}])[0].get("id") or r.json().get("id")
    except (ValueError, AttributeError, IndexError):
        call.provider_call_id = None
    if not call.provider_call_id:
        log.error("WhatsApp call started but Meta sent no call id: %s", r.text[:300])
        raise ApiError(502, "whatsapp_call_failed", "WhatsApp sent back an answer we couldn't read, so the call can't be tracked.")
    i.last_synced_at = utcnow()
    return call


def mine(workspace_id, call_id, user_id) -> Call:
    c = db.session.query(Call).filter(Call.id == call_id, Call.workspace_id == workspace_id, Call.provider == "whatsapp", Call.deleted_at.is_(None)).one_or_none()
    if c is None or str(c.user_id) != str(user_id):
        raise not_found("Call")
    return c


def view(c: Call) -> dict:
    """What the browser polls: the call's state and, once Meta has answered, the SDP answer to apply."""
    if c.status in LIVE and (c.occurred_at or c.created_at) < utcnow() - calling.STALE_AFTER:
        calling.finish(c, "completed" if c.status == "in_progress" else "missed")
    elif c.status == "ringing" and c.direction == "outbound" and (c.occurred_at or c.created_at) < utcnow() - RING_TIMEOUT:
        calling.finish(c, "missed")
    return {"id": str(c.id), "status": c.status, "sdp_answer": (c.data or {}).get("sdp_answer"), "duration_seconds": c.duration_seconds}


def hang_up(c: Call) -> dict:
    if c.status in LIVE:
        i = wa.connection(c.workspace_id)
        if c.provider_call_id:
            r = _meta(i, "POST", "calls", json={"messaging_product": "whatsapp", "call_id": c.provider_call_id, "action": "terminate"})
            if r.status_code >= 400:
                log.warning("WhatsApp terminate failed (%s): %s", r.status_code, r.text[:200])  # the call is over for the rep either way
        started = (c.data or {}).get("answered_at")
        if started:
            c.duration_seconds = max(0, int((utcnow() - dt.datetime.fromisoformat(started)).total_seconds()))
        calling.finish(c, "completed" if started else "missed")
    return view(c)


# ---- Meta's webhook ----------------------------------------------------------------------------------------------

def _find(ws_id, call_id) -> Call | None:
    return db.session.query(Call).filter(Call.workspace_id == ws_id, Call.provider == "whatsapp", Call.provider_call_id == call_id).first() if call_id else None


def _set(call: Call, **kw) -> None:
    call.data = {**(call.data or {}), **kw}


def on_webhook(i: Integration, v: dict) -> int:
    """Handle a "calls" webhook change: Meta's SDP answer, ringing / answered, the end of a call, and a client ringing us."""
    ws_id, n = i.workspace_id, 0
    for c in v.get("calls") or []:
        call, ev = _find(ws_id, c.get("id")), c.get("event")
        if call is None and ev == "connect" and c.get("direction") == "USER_INITIATED":
            call = _incoming(i, c)
        if call is None:
            continue
        n += 1
        if ev == "connect" and (c.get("session") or {}).get("sdp_type") == "answer":
            _set(call, sdp_answer=c["session"].get("sdp"))
        elif ev == "terminate":
            _ended(call, c)
    for s in v.get("statuses") or []:  # ringing / accepted / rejected
        call = _find(ws_id, s.get("id")) if s.get("type", "call") == "call" else None
        if call is None:
            continue
        n += 1
        st = (s.get("status") or "").upper()
        if st == "ACCEPTED" and call.status == "ringing":
            call.status = "in_progress"
            _set(call, answered_at=utcnow().isoformat())
        elif st == "REJECTED":
            calling.finish(call, "missed")
    return n


def _incoming(i: Integration, c: dict) -> Call | None:
    """The client rang the business number from WhatsApp. We can't answer in the CRM yet, so it becomes a missed call."""
    phone = wa.normalize_phone("+" + str(c.get("from", "")))
    found = wa.find_record(i.workspace_id, phone) if phone else None
    if found is None:
        return None
    etype, entity = found
    call = Call(workspace_id=i.workspace_id, direction="inbound", status="ringing", phone=entity.phone, occurred_at=utcnow(), user_id=None, provider="whatsapp",
                provider_call_id=c.get("id"), data={"via": "whatsapp", "agents": [], "transfers": []}, **calling._entity_links(etype, entity))
    db.session.add(call)
    db.session.flush()
    return call


def _ended(call: Call, c: dict) -> None:
    secs = c.get("duration")
    answered = c.get("status") == "COMPLETED" and bool(secs or c.get("start_time")) and call.direction == "outbound"
    if answered:
        call.duration_seconds = int(secs) if str(secs or "").isdigit() else call.duration_seconds
        calling.finish(call, "completed")
    else:
        calling.finish(call, "failed" if c.get("status") == "FAILED" and call.status == "ringing" and call.direction == "outbound" and c.get("errors") else "missed")

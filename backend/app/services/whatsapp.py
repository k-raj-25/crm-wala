"""WhatsApp Business via the Meta WhatsApp Cloud API.

Each workspace connects its own WhatsApp Business number (phone number ID, WhatsApp Business Account ID, a permanent access
token and the Meta app secret); nothing is shared across organisations. Connecting verifies the details with Meta and
subscribes the Meta app to the WhatsApp Business Account so replies are delivered to our webhook.

Outbound: approved templates (any time) and documents / images such as brochures and floor plans. Meta only allows
free-form messages inside the 24-hour customer-service window that opens when the client last wrote to you; outside it
a document can still go out as the header of an approved "media template" chosen in WhatsApp settings. Files are
uploaded to Meta's media store first, so storage never has to be publicly reachable.
Inbound: Meta calls /api/v1/inbound/whatsapp/<webhook_token>; replies land on the matching lead/contact timeline and
delivery receipts update message status.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import logging
import re
import secrets
import uuid
from typing import Any

import httpx
from flask import current_app, g, has_request_context

from app.core.errors import ApiError
from app.extensions import db
from app.models import Contact, FileAsset, Integration, Lead, Project, Unit, WhatsAppMessage
from app.models.base import utcnow
from app.services import activities, integrations, lead_dedupe, storage, wa_media

log = logging.getLogger("app.whatsapp")

GRAPH = "https://graph.facebook.com"
WINDOW = dt.timedelta(hours=24)
NO_META_TEXT = "Delivery failed"  # the CRM's own wording, used when Meta's failure report carried no text of its own
STATUS_RANK = {"sent": 1, "delivered": 2, "read": 3, "failed": 4}
DOC_KINDS = {"brochure": "Brochure", "floor_plan": "Floor plan", "price_list": "Price list", "photo": "Photo", "other": "Document"}
IMAGE_MAX_BYTES = 5 * 1024 * 1024  # Meta limits; documents may be up to 100 MB
DOC_MAX_BYTES = 100 * 1024 * 1024
AUDIO_MAX_BYTES = 16 * 1024 * 1024
AUDIO_MIME = ("audio/ogg", "audio/mp4", "audio/aac", "audio/mpeg", "audio/amr")  # Ogg Opus shows as a voice note in WhatsApp


# ---- connection --------------------------------------------------------------------------------------------------

def _url(path: str) -> str:
    return f"{GRAPH}/{current_app.config['WHATSAPP_GRAPH_VERSION']}/{path}"


def connection(workspace_id) -> Integration:
    i = integrations.get(workspace_id, "whatsapp")
    if i is None or i.status not in ("connected", "error") or not i.credentials_enc:
        raise ApiError(409, "whatsapp_not_connected", "Connect WhatsApp in Integrations first.")
    return i


def _get(path: str, token: str, **params) -> httpx.Response:
    try:
        return httpx.get(_url(path), params=params or None, headers={"Authorization": f"Bearer {token}"}, timeout=15)
    except httpx.HTTPError:
        raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")


def verify_and_subscribe(creds: dict) -> dict:
    """Check every detail against Meta before storing it, then subscribe the app to the WhatsApp Business Account so
    Meta starts delivering replies and delivery receipts. Returns the number's display phone and verified name."""
    tok = creds["access_token"]
    r = _get(creds["phone_number_id"], tok, fields="display_phone_number,verified_name")
    if r.status_code >= 400:
        raise ApiError(422, "validation_error", "Meta rejected the phone number ID or access token.", {"phone_number_id": _meta_error(r)})
    info = r.json()
    r = _get(f"{creds['waba_id']}/message_templates", tok, limit=1, fields="name")
    if r.status_code >= 400:
        raise ApiError(422, "validation_error", "Meta rejected the WhatsApp Business Account ID, or the token can't manage its templates "
                       "(it needs the whatsapp_business_management permission).", {"waba_id": _meta_error(r)})
    try:
        r = httpx.post(_url(f"{creds['waba_id']}/subscribed_apps"), headers={"Authorization": f"Bearer {tok}"}, timeout=15)
    except httpx.HTTPError:
        raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")
    if r.status_code >= 400:
        raise ApiError(422, "validation_error", "Meta wouldn't subscribe your app to this WhatsApp account, so replies wouldn't arrive.",
                       {"waba_id": _meta_error(r)})
    return info


def new_webhook_config() -> dict:
    return {"webhook_token": secrets.token_urlsafe(24), "verify_token": secrets.token_urlsafe(18)}


def _meta_error(r: httpx.Response) -> str:
    try:
        e = r.json().get("error", {})
        return (e.get("error_data", {}) or {}).get("details") or e.get("message") or r.text[:200]
    except ValueError:
        return r.text[:200]


# ---- phone numbers -----------------------------------------------------------------------------------------------

def normalize_phone(raw: str | None, default_cc: str | None = None) -> str | None:
    """'+91 98765-43210', '098765 43210' and '9876543210' all become '919876543210' (E.164 digits, no '+')."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("00"):
        digits = digits[2:]
    cc = default_cc or current_app.config["WHATSAPP_DEFAULT_COUNTRY_CODE"]
    if len(digits) == 11 and digits.startswith("0"):
        digits = cc + digits[1:]
    elif len(digits) == 10 and not raw.strip().startswith("+"):
        digits = cc + digits
    return digits if 8 <= len(digits) <= 15 else None


def _same_number_clause(col, phone: str):
    """Stored CRM phones are free text; compare on the last 10 digits so formatting differences don't matter."""
    from sqlalchemy import func

    return func.right(func.regexp_replace(func.coalesce(col, ""), r"\D", "", "g"), 10) == phone[-10:]


def find_record(workspace_id, phone: str) -> tuple[str, Any] | None:
    c = db.session.query(Contact).filter(Contact.workspace_id == workspace_id, Contact.deleted_at.is_(None), _same_number_clause(Contact.phone, phone)) \
        .order_by(Contact.last_activity_at.desc().nullslast()).first()
    if c:
        return "contact", c
    lead = db.session.query(Lead).filter(Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None), Lead.converted_at.is_(None), _same_number_clause(Lead.phone, phone)) \
        .order_by(Lead.last_activity_at.desc().nullslast()).first()
    return ("lead", lead) if lead else None


def window_open(workspace_id, phone: str) -> bool:
    last = db.session.query(WhatsAppMessage.created_at).filter(WhatsAppMessage.workspace_id == workspace_id, WhatsAppMessage.phone == phone,
                                                               WhatsAppMessage.direction == "inbound").order_by(WhatsAppMessage.created_at.desc()).first()
    return bool(last) and last[0] > utcnow() - WINDOW


# ---- templates ---------------------------------------------------------------------------------------------------

def _vars(text: str) -> list[str]:
    """Placeholder names in order of first appearance: ['1', '2'] for positional templates, ['first_name', ...] for named ones."""
    out: list[str] = []
    for v in re.findall(r"\{\{\s*(\w+)\s*\}\}", text or ""):
        if v not in out:
            out.append(v)
    return out


def _shape_template(t: dict) -> dict:
    comps = t.get("components", [])
    body = next((c.get("text", "") for c in comps if c.get("type") == "BODY"), "")
    header = next((c for c in comps if c.get("type") == "HEADER"), None)
    fmt = header.get("format") if header else None
    buttons = [b for c in comps if c.get("type") == "BUTTONS" for b in c.get("buttons", [])]
    # We fill body placeholders and a document/image header. Templates that also need header text or button values are listed but not sendable.
    supported = fmt in (None, "TEXT", "DOCUMENT", "IMAGE") and not (fmt == "TEXT" and _vars(header.get("text", ""))) \
        and not any(_vars(b.get("url", "")) for b in buttons)
    names = _vars(body)
    footer = next((c.get("text", "") for c in comps if c.get("type") == "FOOTER"), None)
    return {"name": t["name"], "language": t.get("language"), "category": t.get("category"), "body": body, "body_params": len(names),
            "param_names": names, "header": fmt, "header_text": header.get("text") if fmt == "TEXT" else None, "footer": footer,
            "buttons": [{"type": b.get("type"), "text": b.get("text")} for b in buttons], "supported": supported}


def list_templates(i: Integration) -> list[dict]:
    creds = _creds(i)
    out: list[dict] = []
    url, params = _url(f"{creds['waba_id']}/message_templates"), {"status": "APPROVED", "limit": 100, "fields": "name,language,status,category,components"}
    for _ in range(5):  # a few pages is plenty for a brokerage
        try:
            r = httpx.get(url, params=params, headers={"Authorization": f"Bearer {creds['access_token']}"}, timeout=15)
        except httpx.HTTPError:
            raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")
        if r.status_code >= 400:
            _raise_for(i, r)
        j = r.json()
        out += [_shape_template(t) for t in j.get("data", []) if t.get("status", "APPROVED") == "APPROVED"]
        url, params = (j.get("paging") or {}).get("next"), None
        if not url:
            break
    return out


# ---- sending -----------------------------------------------------------------------------------------------------

def _creds(i: Integration) -> dict:
    """The saved Meta details. If they can't be decrypted (the server's encryption key changed) the owner must reconnect."""
    try:
        return integrations.get_creds(i)
    except Exception:
        log.exception("WhatsApp credentials for integration %s couldn't be read", i.id)
        raise ApiError(409, "whatsapp_reconnect", "The saved WhatsApp details can't be read on this server any more. "
                       "Reconnect WhatsApp in Integrations, then send again.")


def _json(r: httpx.Response, *path):
    """A field from a successful Meta reply, or a clear error if Meta answered with something we can't read."""
    try:
        v = r.json()
        for k in path:
            v = v[k]
        return v
    except (ValueError, KeyError, IndexError, TypeError):
        log.error("Unexpected WhatsApp reply %s: %s", r.status_code, r.text[:300])
        raise ApiError(502, "whatsapp_failed", "WhatsApp sent back an answer we couldn't read, so we can't tell if it went. Check the chat before sending again.")


# Meta errors that block every message from this account, not just this one. Only the owner can clear them, in Meta.
ACCOUNT_BLOCKED_CODES = ("whatsapp_blocked", "whatsapp_permission", "whatsapp_account_locked", "whatsapp_payment")


def _account_blocker(code, detail: str) -> tuple[str, str] | None:
    if (code == 200 and "blocked" in detail.lower()) or "api access blocked" in detail.lower():
        # Meta has restricted the app (or the account that made the token): even reading the app's own details fails.
        return "whatsapp_blocked", ("Meta has blocked API access for the app your WhatsApp is connected through, so no message can go out. "
                                    "This is on Meta's side, not the CRM. Open developers.facebook.com, select your app and read the alert "
                                    "on its Dashboard, and check business.facebook.com > Business Support Home for restrictions. Fix or "
                                    "appeal what it asks, then reconnect WhatsApp in Integrations with a new System User token.")
    if code == 368:
        return "whatsapp_blocked", ("Meta has temporarily blocked your WhatsApp number for a policy violation. See WhatsApp Manager > "
                                    "Account quality for the reason and when it lifts, or request a review there.")
    if code == 131031:
        return "whatsapp_account_locked", ("Meta has locked your WhatsApp Business account, so messages can't be sent. Open "
                                           "business.facebook.com > Business Support Home to see why and request a review.")
    if code == 131042:
        return "whatsapp_payment", ("Meta won't send this message because of a payment problem on your WhatsApp account. Add or fix the "
                                    "payment method in WhatsApp Manager > Billing, then send again.")
    if code in (3, 10, 131005) or (isinstance(code, int) and 200 <= code <= 299):
        return "whatsapp_permission", (f"Your WhatsApp token is missing a permission Meta needs ({detail}). Create a System User token in "
                                       "business.facebook.com > Settings > System users with whatsapp_business_messaging and "
                                       "whatsapp_business_management, then reconnect WhatsApp in Integrations.")
    return None


def _raise_for(i: Integration, r: httpx.Response) -> None:
    try:
        err = r.json().get("error", {})
    except ValueError:
        err = {}
    code, detail = err.get("code"), _meta_error(r)
    if code == 190 or r.status_code == 401:
        i.status, i.last_error = "reconnect", "WhatsApp access token expired or was revoked. Reconnect to keep messaging."
        db.session.commit()  # keep the state change even though the request fails
        raise ApiError(409, "whatsapp_reconnect", i.last_error)
    blocker = _account_blocker(code, detail)
    if blocker:  # every send will fail until the owner fixes it in Meta, so show it on the Integrations card too
        err_code, message = blocker
        i.status, i.last_error = "error", message
        db.session.commit()
        raise ApiError(409, err_code, message)
    if code == 131047 or "re-engagement" in detail.lower():
        raise ApiError(409, "whatsapp_window_closed", "This client hasn't messaged you in the last 24 hours, so WhatsApp only allows an approved template.")
    if code == 131030:  # Meta's free test number only sends to numbers added to its allowed list
        raise ApiError(422, "whatsapp_not_allowed_recipient", "Your WhatsApp number is still Meta's test number, and this client's number isn't on its "
                       "allowed list. Add their number in Meta's WhatsApp API Setup (the \"To\" list), or connect your real business number.")
    if code == 131026:
        raise ApiError(422, "whatsapp_undeliverable", "WhatsApp couldn't deliver to this number. It may not be on WhatsApp, or their app may be too old.")
    if code in (131051, 131052, 131053):
        raise ApiError(422, "whatsapp_media_rejected", f"WhatsApp couldn't take this file: {detail}. Try a PDF, or a JPG/PNG under 5 MB.")
    if code == 133010:
        raise ApiError(409, "whatsapp_not_registered", "Your WhatsApp business number isn't registered with Meta yet. Finish registering it in Meta's WhatsApp Manager.")
    if code == 132001:
        raise ApiError(422, "whatsapp_template_missing", "That template isn't approved for this number or language.")
    if code in (4, 80007, 130429, 131048, 131056):
        raise ApiError(429, "whatsapp_rate_limited", f"WhatsApp asked us to slow down: {detail}")
    raise ApiError(502, "whatsapp_failed", f"WhatsApp didn't accept the message: {detail}")


def _post(i: Integration, payload: dict) -> str:
    creds = _creds(i)
    try:
        r = httpx.post(_url(f"{creds['phone_number_id']}/messages"), json={"messaging_product": "whatsapp", "recipient_type": "individual", **payload},
                       headers={"Authorization": f"Bearer {creds['access_token']}"}, timeout=20)
    except httpx.HTTPError:
        raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")
    if r.status_code >= 400:
        _raise_for(i, r)
    i.last_synced_at = utcnow()
    if i.status == "error":  # Meta lifted the block: clear the warning on the Integrations card
        i.status, i.last_error = "connected", None
    return _json(r, "messages", 0, "id")


def _read_file(file: FileAsset) -> bytes:
    try:
        return storage.get_storage().read(file.storage_key)
    except Exception:
        log.exception("File %s (%s) couldn't be read from storage", file.id, file.storage_key)
        raise ApiError(409, "file_missing", f"{file.filename} couldn't be found in file storage, so it wasn't sent. Delete it and upload it again.")


def _media(i: Integration, file: FileAsset, header: str | None = None) -> tuple[str, dict]:
    """Upload the file to Meta's media store and return the message part that references it.
    `header` is the template's header format: a photo going out under a DOCUMENT header is sent as a document."""
    is_image = file.mime_type in ("image/jpeg", "image/png")
    if header == "IMAGE" and not is_image:
        raise ApiError(422, "whatsapp_template_mismatch", "This template carries a photo, so it can't send a PDF. Pick a template with a document header.")
    is_audio = file.mime_type in AUDIO_MIME
    if is_audio and file.size_bytes > AUDIO_MAX_BYTES:
        raise ApiError(413, "file_too_large", "WhatsApp accepts voice notes up to 16 MB.")
    if file.size_bytes > (IMAGE_MAX_BYTES if is_image else DOC_MAX_BYTES):
        raise ApiError(413, "file_too_large", f"WhatsApp accepts {'images up to 5 MB' if is_image else 'documents up to 100 MB'}.")
    creds = _creds(i)
    content = _read_file(file)
    try:
        r = httpx.post(_url(f"{creds['phone_number_id']}/media"), headers={"Authorization": f"Bearer {creds['access_token']}"}, timeout=60,
                       data={"messaging_product": "whatsapp", "type": file.mime_type}, files={"file": (file.filename, content, file.mime_type)})
    except httpx.HTTPError:
        raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")
    if r.status_code >= 400:
        _raise_for(i, r)
    media_id = _json(r, "id")
    if is_audio:
        return "audio", {"id": media_id}
    return ("image", {"id": media_id}) if is_image and header != "DOCUMENT" else ("document", {"id": media_id, "filename": file.filename})


def _render(body: str, names: list[str], params: list[str]) -> str:
    values = dict(zip(names, params))
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: values.get(m.group(1), m.group(0)), body)


def _body_parameters(names: list[str], params: list[str]) -> list[dict]:
    if all(n.isdigit() for n in names):
        return [{"type": "text", "text": p} for p in params]
    return [{"type": "text", "parameter_name": n, "text": p} for n, p in zip(names, params)]


def recipient_phone(entity) -> str:
    phone = normalize_phone(entity.phone)
    if not phone:
        raise ApiError(422, "validation_error", f"{entity.name} doesn't have a valid mobile number.", {"phone": "Add a mobile number first"})
    return phone


def send(i: Integration, entity_type: str, entity, *, text: str | None = None, template: dict | None = None,
         file: FileAsset | None = None, caption: str | None = None, unit: Unit | None = None, automated: bool = False,
         activity_title: str | None = None, header_media: tuple[str, dict] | None = None, campaign_id=None,
         activity_data: dict | None = None, interactive: dict | None = None) -> WhatsAppMessage:
    """Send one message to a lead or contact and log it on their timeline. Exactly one of text / template / file.
    `automated` sends with no user (the chat shows "Automation") and leaves the record's last-contacted time alone.
    `header_media` is a template header already uploaded to Meta (campaigns upload their brochure once, not per person).
    `interactive` is a message with tap-to-answer buttons or a list (WhatsApp flows): {"body", "options": [{id, label}]}. Only inside the 24-hour window.
    A template may carry `button_payloads` ({button index: text}) so a tap on its quick-reply buttons comes back with our own id."""
    from app.services import sandbox

    ws_id = entity.workspace_id
    phone = recipient_phone(entity)
    practice = sandbox.is_sandbox(ws_id)  # training workspace: recorded in the CRM, never sent to Meta
    data: dict = {"practice": True} if practice else {}
    sent_media: dict = {}  # what we uploaded to Meta; its id lets the CRM ask for the file again if our copy is lost
    if template:
        params = [str(p)[:1000] for p in template.get("params") or []]
        names = template.get("param_names") or [str(n + 1) for n in range(len(params))]
        comps: list[dict] = []
        if header_media is not None and not practice:
            kind_, media = header_media
            comps.append({"type": "header", "parameters": [{"type": kind_, kind_: media}]})
        elif file is not None and not practice:
            kind_, media = _media(i, file, template.get("header"))
            sent_media = media
            comps.append({"type": "header", "parameters": [{"type": kind_, kind_: media}]})
        if params:
            comps.append({"type": "body", "parameters": _body_parameters(names, params)})
        for idx, pl in sorted((template.get("button_payloads") or {}).items(), key=lambda kv: int(kv[0])):
            comps.append({"type": "button", "sub_type": "quick_reply", "index": str(idx), "parameters": [{"type": "payload", "payload": pl}]})
        payload = {"to": phone, "type": "template", "template": {"name": template["name"], "language": {"code": template["language"]}, **({"components": comps} if comps else {})}}
        kind, body = "template", _render(template.get("body") or "", names, params) or None
        data["params"] = params
    elif file is not None and file.mime_type in AUDIO_MIME:  # a voice note recorded in the chat
        if not practice and not window_open(ws_id, phone):
            raise ApiError(409, "whatsapp_window_closed", f"{entity.name} hasn't messaged you in the last 24 hours, so WhatsApp only allows approved templates. "
                           "Voice notes can be sent once they reply.")
        kind_, media = ("audio", {}) if practice else _media(i, file)
        sent_media = media
        payload, kind, body = {"to": phone, "type": "audio", "audio": media}, "audio", None
        data.update({"type": "audio", "voice": True})
    elif file is not None:
        if not practice and not window_open(ws_id, phone):
            mt = (i.config or {}).get("media_template")
            if not mt:
                raise ApiError(409, "whatsapp_window_closed",
                               f"{entity.name} hasn't messaged you in the last 24 hours, so WhatsApp only allows approved templates. "
                               "Choose a brochure template in Integrations → WhatsApp → Manage, and files will go out with it.")
            label = unit_label(unit) if unit else file.filename
            params = [entity.first_name, label][: int(mt.get("body_params", 0))]
            return send(i, entity_type, entity, template={**mt, "params": params}, file=file, unit=unit)
        kind_, media = ("document", {"filename": file.filename}) if practice else _media(i, file)
        sent_media = dict(media)
        if caption:
            media["caption"] = caption[:1000]
        payload, kind, body = {"to": phone, "type": kind_, kind_: media}, "document", caption
    elif interactive:
        if not practice and not window_open(ws_id, phone):
            raise ApiError(409, "whatsapp_window_closed", f"{entity.name} hasn't messaged you in the last 24 hours, so WhatsApp only allows approved templates.")
        opts = interactive["options"]
        body_text = interactive["body"][:1024]
        if len(opts) <= 3:
            ia = {"type": "button", "body": {"text": body_text}, "action": {"buttons": [{"type": "reply", "reply": {"id": o["id"], "title": o["label"][:20]}} for o in opts]}}
        else:
            ia = {"type": "list", "body": {"text": body_text}, "action": {"button": "Choose", "sections": [{"title": "Options", "rows": [{"id": o["id"], "title": o["label"][:24]} for o in opts]}]}}
        payload, kind, body = {"to": phone, "type": "interactive", "interactive": ia}, "text", body_text
        data["options"] = [o["label"] for o in opts]
    elif text:
        if not practice and not window_open(ws_id, phone):
            raise ApiError(409, "whatsapp_window_closed", f"{entity.name} hasn't messaged you in the last 24 hours, so WhatsApp only allows approved templates. "
                           "Send a template; once they reply you can message freely for 24 hours.")
        payload, kind, body = {"to": phone, "type": "text", "text": {"body": text[:4096], "preview_url": True}}, "text", text[:4096]
    else:
        raise ApiError(422, "validation_error", "Nothing to send.")

    wamid = f"practice.{uuid.uuid4().hex}" if practice else _post(i, payload)
    user_id = g.user.id if has_request_context() and getattr(g, "user", None) and not automated else None
    links = activities.links_for(entity_type, entity)
    m = WhatsAppMessage(workspace_id=ws_id, direction="outbound", status="sent", kind=kind, phone=phone, body=body,
                        template_name=template["name"] if template else None, template_language=template.get("language") if template else None,
                        file_id=file.id if file else None, unit_id=unit.id if unit else None, user_id=user_id, wa_message_id=wamid, campaign_id=campaign_id,
                        data={**data, **({"filename": file.filename, "doc_kind": file.doc_kind} if file else {}),
                              **({"media_id": str(sent_media["id"])[:100], "mime_type": file.mime_type} if file and sent_media.get("id") else {})}, **links)
    db.session.add(m)
    db.session.flush()
    if kind == "audio":
        title = "WhatsApp: sent a voice note"
    elif file is not None:
        what = DOC_KINDS.get(file.doc_kind or "other", "Document").lower()
        title = f"WhatsApp: sent {what} {file.filename}" + (f" for {unit_label(unit)}" if unit else "")
    elif template:
        title = f"WhatsApp: sent template “{template['name']}”"
    else:
        title = "WhatsApp message sent"
    a = activities.log_activity("whatsapp", activity_title or title, workspace_id=ws_id, body=body, user_id=user_id,
                                data={"whatsapp_message_id": str(m.id), "direction": "outbound", **({"file_id": str(file.id)} if file else {}),
                                      **(activity_data if activity_data is not None else {"auto_welcome": True} if automated else {})}, **links)
    if automated:
        a.user_id = None
    else:
        entity.last_contacted_at = utcnow()
    if unit is not None:
        from app.services import inventory

        inventory.log_event(unit, "whatsapp", note=f"{DOC_KINDS.get(file.doc_kind or 'other', 'Document') if file else 'Message'} sent to {entity.name} on WhatsApp",
                            lead_id=entity.id if entity_type == "lead" else None, contact_id=entity.id if entity_type == "contact" else None)
    return m


def send_test(i: Integration, phone: str, template: dict, header_media: tuple[str, dict] | None = None) -> str:
    """A template to a bare number (the owner's own phone, to check a campaign before launch). Not logged on any record."""
    comps: list[dict] = []
    if header_media is not None:
        kind_, media = header_media
        comps.append({"type": "header", "parameters": [{"type": kind_, kind_: media}]})
    params = [str(p)[:1000] for p in template.get("params") or []]
    if params:
        comps.append({"type": "body", "parameters": _body_parameters(template.get("param_names") or [str(n + 1) for n in range(len(params))], params)})
    return _post(i, {"to": phone, "type": "template", "template": {"name": template["name"], "language": {"code": template["language"]},
                                                                    **({"components": comps} if comps else {})}})


def upload_media(i: Integration, file: FileAsset) -> tuple[str, dict]:
    return _media(i, file)


def phone_health(i: Integration) -> dict:
    """The number's quality rating and sending limit as Meta reports them. Missing fields come back as None."""
    creds = _creds(i)
    r = _get(creds["phone_number_id"], creds["access_token"], fields="quality_rating,messaging_limit_tier,display_phone_number")
    if r.status_code >= 400:
        _raise_for(i, r)
    j = r.json()
    return {"quality": (j.get("quality_rating") or "").upper() or None, "limit_tier": j.get("messaging_limit_tier") or None}


def unit_label(unit: Unit) -> str:
    p = db.session.get(Project, unit.project_id)
    return f"{unit.name}{f', {p.name}' if p else ''}"


def unit_documents(unit: Unit) -> list[FileAsset]:
    """Documents on the unit itself first, then the project's (brochures usually live on the project)."""
    from sqlalchemy import or_

    rows = db.session.query(FileAsset).filter(FileAsset.workspace_id == unit.workspace_id, FileAsset.deleted_at.is_(None),
                                              or_(FileAsset.unit_id == unit.id, (FileAsset.project_id == unit.project_id) & FileAsset.unit_id.is_(None))) \
        .order_by(FileAsset.unit_id.is_(None), FileAsset.created_at.desc()).limit(50).all()
    return rows


# ---- inbound webhook ---------------------------------------------------------------------------------------------

def integration_for_token(token: str) -> Integration | None:
    if not token or len(token) < 16:
        return None
    return db.session.query(Integration).filter(Integration.provider == "whatsapp", Integration.config["webhook_token"].astext == token).first()


def valid_signature(i: Integration, raw: bytes, header: str | None) -> bool:
    secret = integrations.get_creds(i).get("app_secret")
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def _inbound_text(m: dict) -> tuple[str, str]:
    t = m.get("type")
    if t == "text":
        return "text", m["text"].get("body", "")
    if t == "button":
        return "text", m["button"].get("text", "")
    if t == "interactive":
        it = m["interactive"]
        if it.get("type") == "call_permission_reply":
            r = it.get("call_permission_reply") or {}
            return "other", "Allowed calls on WhatsApp" if r.get("response") == "accept" else "Declined calls on WhatsApp"
        return "text", (it.get("button_reply") or it.get("list_reply") or {}).get("title", "")
    if t in wa_media.MEDIA_TYPES:
        media = m.get(t, {})
        label = "Voice note" if t == "audio" and media.get("voice") else "Audio" if t == "audio" else wa_media.LABELS[t]
        return t, media.get("caption") or f"[{label}{': ' + media['filename'] if media.get('filename') else ''}]"
    if t == "location":
        loc = m["location"]
        return "other", f"[Location: {loc.get('name') or ''} {loc.get('latitude')},{loc.get('longitude')}]".replace("  ", " ")
    if t == "reaction":
        return "other", f"Reacted {m['reaction'].get('emoji', '')}"
    return "other", f"[{t or 'message'}]"


def handle_webhook(i: Integration, payload: dict) -> dict:
    """Process one Meta webhook delivery. Idempotent: Meta retries, and duplicate message IDs are ignored."""
    ws_id = i.workspace_id
    phone_number_id = integrations.get_creds(i).get("phone_number_id")
    stats = {"messages": 0, "statuses": 0, "new_leads": 0}
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            v = change.get("value") or {}
            if change.get("field") == "message_template_status_update":
                from app.services import wa_templates

                stats["templates"] = stats.get("templates", 0) + wa_templates.on_status_webhook(ws_id, v)
                continue
            if change.get("field") == "calls" and (not phone_number_id or (v.get("metadata") or {}).get("phone_number_id") in (None, phone_number_id)):
                from app.services import wa_calling

                stats["calls"] = stats.get("calls", 0) + wa_calling.on_webhook(i, v)
                continue
            if change.get("field") != "messages" or (phone_number_id and (v.get("metadata") or {}).get("phone_number_id") not in (None, phone_number_id)):
                continue
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in v.get("contacts", [])}
            for m in v.get("messages", []):
                if _receive(i, m, names.get(m.get("from"))):
                    stats["messages"] += 1
            for s in v.get("statuses", []):
                stats["statuses"] += _status(ws_id, s)
    i.last_synced_at = utcnow()
    return stats


def _receive(i: Integration, m: dict, profile_name: str | None) -> bool:
    ws_id, wamid = i.workspace_id, m.get("id")
    if not wamid or db.session.query(WhatsAppMessage.id).filter_by(workspace_id=ws_id, wa_message_id=wamid).first():
        return False
    phone = normalize_phone("+" + str(m.get("from", "")))
    if not phone:
        return False
    kind, text = _inbound_text(m)
    found = find_record(ws_id, phone)
    if found is None and (same := lead_dedupe.find(ws_id, phone)) is not None:  # e.g. a converted lead: still one lead per number
        found = ("lead", same)
    created_lead = False
    if found is None:
        from app.services import audit

        # Never put the number in the name: names are shown to everyone, numbers only to those allowed to see them.
        first, _, last = (profile_name or f"WhatsApp {phone[-4:]}").partition(" ")
        lead = Lead(workspace_id=ws_id, first_name=first[:100], last_name=last[:100] or None, phone=f"+{phone}", source="whatsapp", status="new", tags=["whatsapp"])
        db.session.add(lead)
        db.session.flush()
        activities.log_activity("created", "Lead created from a WhatsApp message", workspace_id=ws_id, lead_id=lead.id, user_id=None)
        audit.record("lead.created", entity_type="lead", entity_id=lead.id, workspace_id=ws_id, actor_type="system", actor_label="WhatsApp",
                     summary=f"Lead “{lead.name}” created from WhatsApp")
        found, created_lead = ("lead", lead), True
    etype, entity = found
    links = activities.links_for(etype, entity)
    when = dt.datetime.fromtimestamp(int(m["timestamp"]), dt.timezone.utc) if str(m.get("timestamp", "")).isdigit() else utcnow()
    ctx = (m.get("context") or {}).get("id")
    media = wa_media.inbound_data(m)  # Meta sends only an ID for photos, videos, stickers, voice notes and documents
    caption = (m.get(m.get("type")) or {}).get("caption") if media else None
    msg = WhatsAppMessage(workspace_id=ws_id, direction="inbound", status="received", kind=kind, phone=phone,
                          body=(caption or None) if media else text[:4096], wa_message_id=wamid,
                          data={"type": m.get("type"), "profile_name": profile_name, **media, **({"reply_to": ctx} if ctx else {})}, **links)
    db.session.add(msg)
    db.session.flush()
    activities.log_activity("whatsapp", f"WhatsApp reply from {entity.name}", workspace_id=ws_id, body=text[:2000], user_id=None, occurred_at=when,
                            data={"whatsapp_message_id": str(msg.id), "direction": "inbound"}, **links)
    from app.services import wa_campaigns

    wa_campaigns.on_inbound(ws_id, phone, text, etype, entity, button=m.get("type") in ("button", "interactive"))
    from app.services import wa_flows

    if wa_flows.on_inbound(i, m, phone, etype, entity, text):
        return True  # a flow answered it: the rep isn't alerted for every tap (the flow tells them itself when it matters)
    from app.services import notifications

    if created_lead:
        from app.models import Workspace
        from app.services import events, lead_routing

        events.emit("lead.created", {"lead_id": str(entity.id), "name": entity.name, "email": None}, workspace_id=ws_id)
        lead_routing.assign_new(db.session.get(Workspace, ws_id), entity, via="WhatsApp", notify=False)
    owners = [entity.owner_id] if entity.owner_id else notifications.workspace_admins(ws_id)
    path = f"/app/{'contacts' if etype == 'contact' else 'leads'}/{entity.id}?tab=whatsapp"
    notifications.notify(ws_id, owners, "whatsapp_reply", f"{'New WhatsApp lead: ' if created_lead else ''}{entity.name}", text[:140], path)
    return True


def _status(ws_id, s: dict) -> int:
    new = s.get("status")
    if new not in STATUS_RANK:
        return 0
    m = db.session.query(WhatsAppMessage).filter_by(workspace_id=ws_id, wa_message_id=s.get("id")).first()
    if m is None or STATUS_RANK.get(new, 0) <= STATUS_RANK.get(m.status, 0):
        return 0
    m.status = new
    if m.campaign_id is not None:
        from app.services import wa_campaigns

        wa_campaigns.on_status(m, new, s)
    if new == "failed":
        err = (s.get("errors") or [{}])[0]
        m.error = ((err.get("error_data") or {}).get("details") or err.get("title") or NO_META_TEXT)[:400]
        activities.log_activity("whatsapp", "WhatsApp message failed to deliver", workspace_id=ws_id, body=m.error, user_id=None,
                                data={"whatsapp_message_id": str(m.id), "direction": "outbound"}, touch=False,
                                lead_id=m.lead_id, contact_id=m.contact_id, company_id=m.company_id, deal_id=m.deal_id)
    return 1


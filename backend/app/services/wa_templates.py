"""WhatsApp message templates written inside the CRM and sent to Meta for approval.

WhatsApp only lets a business message someone first (a campaign, a reminder) with a template Meta has approved. The owner
writes one here: an optional header (a line of text, a photo or a PDF), the message with numbered blanks {{1}}, {{2}}…
and a sample value for each, an optional footer and buttons. Submitting sends it to the connected WhatsApp Business
Account; Meta answers in minutes (at most a day) and tells us through the `message_template_status_update` webhook. The
list also refreshes from Meta whenever it is opened while anything is waiting, so a missed webhook never leaves a
template stuck on "In review".

Templates made in Meta's WhatsApp Manager aren't copied here: the campaign picker reads every approved template straight
from Meta (services/whatsapp.list_templates), so both kinds can be used.
"""
from __future__ import annotations

import logging
import re

import httpx

from app.core.errors import ApiError
from app.extensions import db
from app.models import FileAsset, Integration, WhatsAppTemplate
from app.models.base import utcnow
from app.services import integrations, storage
from app.services import whatsapp as wa

log = logging.getLogger("app.wa_templates")

LANGUAGES = {
    "en": "English", "en_US": "English (US)", "en_GB": "English (UK)", "hi": "Hindi", "pa": "Punjabi", "mr": "Marathi", "gu": "Gujarati",
    "bn": "Bengali", "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "ur": "Urdu",
}
CATEGORIES = ("MARKETING", "UTILITY")
HEADER_TYPES = ("TEXT", "IMAGE", "DOCUMENT")
BUTTON_TYPES = ("QUICK_REPLY", "URL", "PHONE_NUMBER")
STOP_BUTTON = "Stop promotions"
EDITABLE = ("draft", "rejected")
WAITING = ("pending", "in_appeal")
HEADER_MIME = {"IMAGE": ("image/jpeg", "image/png"), "DOCUMENT": ("application/pdf",)}


def _bad(field: str, msg: str):
    raise ApiError(422, "validation_error", msg, {field: msg})


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (title or "").lower()).strip("_")
    if s and not s[0].isalpha():
        s = "t_" + s
    return s[:512]


def variables(body: str) -> list[int]:
    return [int(n) for n in re.findall(r"\{\{\s*(\d+)\s*\}\}", body or "")]


def validate(d: dict) -> dict:
    """Check a template the way Meta does before it goes out, with messages a broker understands. Returns it tidied."""
    name = slug(d.get("name") or "")
    if not name:
        _bad("name", "Give the template a name, for example “Diwali offer”.")
    if d.get("language") not in LANGUAGES:
        _bad("language", "Pick the language the message is written in.")
    if d.get("category") not in CATEGORIES:
        _bad("category", "Pick Marketing for offers and launches, or Utility for updates about something the client asked for.")
    body = (d.get("body") or "").strip()
    if not body:
        _bad("body", "Write the message.")
    if len(body) > 1024:
        _bad("body", f"The message is {len(body)} characters; WhatsApp allows 1,024.")
    if re.search(r"\{\{\s*[^\d\s}][^}]*\}\}", body):
        _bad("body", "Blanks are numbered: {{1}}, {{2}}… Use “Add a blank” to insert one.")
    nums = variables(body)
    if nums and sorted(nums) != list(range(1, len(nums) + 1)):
        _bad("body", "Number the blanks in order without gaps or repeats: {{1}}, then {{2}}, and so on.")
    if nums and (re.match(r"^\{\{\s*\d+\s*\}\}", body) or re.search(r"\{\{\s*\d+\s*\}\}[\s.!?]*$", body)):
        _bad("body", "WhatsApp doesn't allow a blank at the very start or end of the message. Add some words around it.")
    if re.search(r"\n\s*\n\s*\n", body):
        _bad("body", "Use at most one empty line between paragraphs.")
    examples = [str(x).strip()[:200] for x in (d.get("examples") or [])][: len(nums)]
    if len(examples) < len(nums) or any(not x for x in examples):
        _bad("examples", "Give a sample for every blank, for example “Priya” for a first name. Meta checks the message with these.")
    header_type = d.get("header_type") or None
    if header_type not in (None, *HEADER_TYPES):
        _bad("header_type", "Pick no header, text, a photo or a PDF.")
    header_text = (d.get("header_text") or "").strip() or None
    if header_type == "TEXT":
        if not header_text:
            _bad("header_text", "Write the header line, or choose no header.")
        if len(header_text) > 60 or "\n" in header_text:
            _bad("header_text", "The header is one line of up to 60 characters.")
        if "{{" in header_text:
            _bad("header_text", "The header can't have blanks. Put them in the message.")
    if header_type in ("IMAGE", "DOCUMENT") and not d.get("header_file_id"):
        _bad("header_file_id", "Add the photo or PDF Meta should see as the example header. Campaigns can use a different one.")
    footer = (d.get("footer") or "").strip() or None
    if footer and (len(footer) > 60 or "{{" in footer):
        _bad("footer", "The footer is up to 60 characters, without blanks.")
    buttons = []
    for b in d.get("buttons") or []:
        t, text = b.get("type"), (b.get("text") or "").strip()
        if t not in BUTTON_TYPES:
            _bad("buttons", "Buttons can reply, open a link or call a number.")
        if not text or len(text) > 25:
            _bad("buttons", "Each button needs a label of up to 25 characters.")
        out = {"type": t, "text": text}
        if t == "URL":
            url = (b.get("url") or "").strip()
            if not re.match(r"^https://[^\s{}]+$", url) or len(url) > 2000:
                _bad("buttons", "A link button needs a full https:// address of your own website. Short links (bit.ly…) get templates rejected.")
            out["url"] = url
        if t == "PHONE_NUMBER":
            phone = wa.normalize_phone(b.get("phone"))
            if not phone:
                _bad("buttons", "A call button needs the phone number with country code, e.g. +91 98765 43210.")
            out["phone"] = f"+{phone}"
        buttons.append(out)
    if len(buttons) > 6:
        _bad("buttons", "Use at most 6 buttons.")
    if sum(b["type"] == "URL" for b in buttons) > 2 or sum(b["type"] == "PHONE_NUMBER" for b in buttons) > 1:
        _bad("buttons", "WhatsApp allows at most two link buttons and one call button.")
    if len({b["text"].lower() for b in buttons}) < len(buttons):
        _bad("buttons", "Give each button a different label.")
    return {"name": name, "language": d["language"], "category": d["category"], "body": body, "examples": examples, "header_type": header_type,
            "header_text": header_text if header_type == "TEXT" else None, "header_file_id": d.get("header_file_id") if header_type in ("IMAGE", "DOCUMENT") else None,
            "footer": footer, "buttons": buttons}


def components(t: WhatsAppTemplate, header_handle: str | None = None) -> list[dict]:
    comps: list[dict] = []
    if t.header_type == "TEXT":
        comps.append({"type": "HEADER", "format": "TEXT", "text": t.header_text})
    elif t.header_type in ("IMAGE", "DOCUMENT"):
        comps.append({"type": "HEADER", "format": t.header_type, "example": {"header_handle": [header_handle]}})
    body: dict = {"type": "BODY", "text": t.body}
    if t.examples:
        body["example"] = {"body_text": [list(t.examples)]}
    comps.append(body)
    if t.footer:
        comps.append({"type": "FOOTER", "text": t.footer})
    if t.buttons:
        btns = []
        for b in t.buttons:
            x = {"type": b["type"], "text": b["text"]}
            if b["type"] == "URL":
                x["url"] = b["url"]
            if b["type"] == "PHONE_NUMBER":
                x["phone_number"] = b["phone"]
            btns.append(x)
        comps.append({"type": "BUTTONS", "buttons": btns})
    return comps


# ---- talking to Meta ---------------------------------------------------------------------------------------------

def _call(method: str, url: str, token: str, **kw) -> httpx.Response:
    try:
        return getattr(httpx, method)(url, headers={"Authorization": f"Bearer {token}", **kw.pop("headers", {})}, timeout=30, **kw)
    except httpx.HTTPError:
        raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")


def _header_handle(i: Integration, file: FileAsset) -> str:
    """Meta wants an example of a photo / PDF header uploaded through its resumable upload API, which belongs to the Meta app."""
    creds = integrations.get_creds(i)
    token = creds["access_token"]
    r = _call("get", wa._url("app"), token)
    if r.status_code >= 400 or not r.json().get("id"):
        raise ApiError(502, "whatsapp_failed", "WhatsApp didn't let us upload the example header: " + wa._meta_error(r))
    content = storage.get_storage().read(file.storage_key)
    r = _call("post", wa._url(f"{r.json()['id']}/uploads"), token, params={"file_name": file.filename, "file_length": len(content), "file_type": file.mime_type})
    if r.status_code >= 400:
        raise ApiError(502, "whatsapp_failed", "WhatsApp didn't let us upload the example header: " + wa._meta_error(r))
    session = r.json()["id"]
    try:
        r = httpx.post(wa._url(session), headers={"Authorization": f"OAuth {token}", "file_offset": "0"}, content=content, timeout=60)
    except httpx.HTTPError:
        raise ApiError(502, "whatsapp_unreachable", "Couldn't reach WhatsApp. Please try again in a minute.")
    if r.status_code >= 400 or not r.json().get("h"):
        raise ApiError(502, "whatsapp_failed", "WhatsApp didn't accept the example header: " + wa._meta_error(r))
    return r.json()["h"]


def submit(i: Integration, t: WhatsAppTemplate) -> WhatsAppTemplate:
    """Send a draft (or a rejected template after changes) to Meta for review."""
    if t.status not in EDITABLE:
        raise ApiError(409, "template_locked", "This template is already with Meta or approved. Make a copy to change it.")
    handle = None
    if t.header_type in ("IMAGE", "DOCUMENT"):
        f = db.session.get(FileAsset, t.header_file_id) if t.header_file_id else None
        if f is None or f.deleted_at is not None:
            _bad("header_file_id", "The example header file was deleted. Add it again.")
        handle = _header_handle(i, f)
    creds = integrations.get_creds(i)
    payload = {"category": t.category, "components": components(t, handle)}
    if t.meta_id:  # Meta lets you edit a rejected template in place
        r = _call("post", wa._url(t.meta_id), creds["access_token"], json=payload)
    else:
        r = _call("post", wa._url(f"{creds['waba_id']}/message_templates"), creds["access_token"],
                  json={"name": t.name, "language": t.language, "allow_category_change": True, **payload})
    if r.status_code >= 400:
        if r.status_code == 401 or (r.json().get("error") or {}).get("code") == 190:
            wa._raise_for(i, r)
        raise ApiError(422, "template_rejected_by_meta", "Meta didn't accept the template: " + wa._meta_error(r))
    j = r.json()
    t.meta_id = str(j.get("id") or t.meta_id or "") or None
    t.status = (j.get("status") or "PENDING").lower()
    t.category = j.get("category") or t.category
    t.rejected_reason, t.submitted_at = None, utcnow()
    return t


def sync(i: Integration, workspace_id) -> int:
    """Pull the review result of every template we sent. Returns how many changed."""
    waiting = db.session.query(WhatsAppTemplate).filter(WhatsAppTemplate.workspace_id == workspace_id, WhatsAppTemplate.meta_id.isnot(None),
                                                        WhatsAppTemplate.status != "draft").all()
    if not waiting:
        return 0
    creds = integrations.get_creds(i)
    url, params, seen = wa._url(f"{creds['waba_id']}/message_templates"), {"limit": 100, "fields": "id,name,language,status,category,rejected_reason"}, {}
    for _ in range(10):
        r = _call("get", url, creds["access_token"], params=params)
        if r.status_code >= 400:
            wa._raise_for(i, r)
        j = r.json()
        for x in j.get("data", []):
            seen[str(x.get("id"))] = x
        url, params = (j.get("paging") or {}).get("next"), None
        if not url:
            break
    changed = 0
    for t in waiting:
        x = seen.get(t.meta_id)
        if x is None:
            continue
        changed += _apply(t, (x.get("status") or "").lower(), x.get("rejected_reason"), x.get("category"))
    return changed


def _apply(t: WhatsAppTemplate, status: str, reason: str | None, category: str | None = None) -> int:
    if not status or (status == t.status and (category or t.category) == t.category):
        return 0
    t.status = status
    if category:
        t.category = category
    t.rejected_reason = _reason(reason) if status == "rejected" else None
    return 1


REASONS = {
    "INVALID_FORMAT": "The format isn't allowed: check the blanks and that there are no extra spaces or lines.",
    "TAG_CONTENT_MISMATCH": "The category doesn't match the message. Offers and launches are Marketing.",
    "PROMOTIONAL": "It reads like an offer, so it must be a Marketing template.",
    "ABUSIVE_CONTENT": "Meta found content it doesn't allow.",
    "SCAM": "Meta thought it looked like a scam: avoid short links and too-good-to-be-true wording.",
    "INCORRECT_CATEGORY": "The category doesn't match the message. Offers and launches are Marketing.",
}


def _reason(code: str | None) -> str | None:
    if not code or code == "NONE":
        return "Meta didn't say why. Check the wording and the blanks, then send it again."
    return REASONS.get(code, code.replace("_", " ").capitalize())[:400]


def on_status_webhook(workspace_id, v: dict) -> int:
    """`message_template_status_update` from Meta: {event, message_template_id, reason, …}."""
    mid = str(v.get("message_template_id") or "")
    t = db.session.query(WhatsAppTemplate).filter_by(workspace_id=workspace_id, meta_id=mid).first() if mid else None
    if t is None:
        return 0
    return _apply(t, (v.get("event") or "").lower(), v.get("reason"))


def delete_at_meta(i: Integration, t: WhatsAppTemplate) -> None:
    if not t.meta_id:
        return
    creds = integrations.get_creds(i)
    r = _call("delete", wa._url(f"{creds['waba_id']}/message_templates"), creds["access_token"], params={"name": t.name, "hsm_id": t.meta_id})
    if r.status_code >= 400 and r.status_code != 404:
        raise ApiError(502, "whatsapp_failed", "WhatsApp didn't delete the template: " + wa._meta_error(r))


def serialize(t: WhatsAppTemplate, files: dict | None = None) -> dict:
    d = t.to_dict()
    d["language_label"] = LANGUAGES.get(t.language, t.language)
    d["editable"] = t.status in EDITABLE
    f = (files or {}).get(t.header_file_id)
    d["header_file"] = {"id": str(f.id), "filename": f.filename, "mime_type": f.mime_type} if f else None
    return d

""""Do it for me" for sharing with a buyer: the society page, a society or flat comparison PDF, and WhatsApp templates.

Same rules as actions.py: each tool returns a proposal of the screens' own API calls, run by the browser as the signed-in
person after Approve. Everything here goes to a client, so it always waits for a tap (no proposal here has an undo).

WhatsApp: when the company number is connected and the client wrote in the last 24 hours, the link or PDF goes from the
company number. Otherwise WhatsApp only allows an approved template, so the card hands back a WhatsApp link the person
opens on their own phone (without the client's number, which may be hidden from them) or the AI offers a template.
"""
from __future__ import annotations

from flask import g

from app.extensions import db
from app.models import WhatsAppTemplate
from app.services.ai.actions import ActionError, _add, _need, change, find_project, find_unit, proposal, record_ref, unit_label, _url

COMPANY_WA = "company"
OWN_PHONE = "own_phone"


def _person(record):
    fk, row = record_ref(record)
    if fk not in ("lead_id", "contact_id"):
        raise ActionError("This goes to a lead or a client. Which one?")
    return fk, row


def _rec(fk: str, row) -> dict:
    return {"type": fk[:-3], "id": str(row.id), "name": row.name, "url": _url(fk, row)}


def whatsapp_route(row) -> str:
    """How a free message (not a template) can reach this client right now: from the company number, or only by the person's own WhatsApp."""
    from app.services import integrations, sandbox, whatsapp

    if "whatsapp_integration" not in (getattr(g, "features", None) or ()):
        return OWN_PHONE
    if sandbox.current():
        return COMPANY_WA
    i = integrations.get(g.workspace.id, "whatsapp")
    if i is None or i.status not in ("connected", "error") or not i.credentials_enc:
        return OWN_PHONE
    phone = whatsapp.normalize_phone(getattr(row, "phone", None))
    return COMPANY_WA if phone and whatsapp.window_open(g.workspace.id, phone) else OWN_PHONE


def _email_of(row) -> str:
    if not getattr(row, "email", None):
        raise ActionError(f"{row.name} has no email address. Ask for it, or send it on WhatsApp instead.")
    return row.email


OWN_PHONE_NOTE = ("WhatsApp only lets the company number send this to clients who wrote in the last 24 hours, so approving opens their WhatsApp "
                  "chat in the CRM with the message ready to send. Or ask me to send an approved template.")


# ---- society page ---------------------------------------------------------------------------------------------------------

def propose_share_society(project: str, record: dict | str, channel: str = "whatsapp", message: str | None = None, hide_prices: bool = False) -> dict:
    """Send a client the society's public page (photos, layouts, floor plans, brochure), on WhatsApp or email."""
    _need("projects.read", "see projects")
    p = find_project(project)
    fk, row = _person(record)
    ch = "email" if str(channel).lower().startswith("e") else "whatsapp"
    first = (row.first_name or "there").split(" ")[0]
    text = (message or f"Hi {first}, here are the details of {p.name}: photos, layouts, floor plans and the brochure.").strip()
    rows = [change("project", "Society", None, p.name, input="readonly")]
    if hide_prices:
        rows.append(change("prices", "Prices", None, "Hidden on the page", input="readonly"))
    base = {fk: str(row.id), "hide_prices": bool(hide_prices)}
    extra: dict = {}
    if ch == "email":
        _need("emails.create", "send emails")
        to = _email_of(row)
        rows += [change("to", "To", None, to, input="readonly"), change("message", "Message", None, text + "\n\n{{link}}\n\n{{sender_name}}", input="textarea")]
        ops = [{"method": "POST", "path": f"/api/v1/projects/{p.id}/share", "body": {**base, "channel": "email", "to": [to], "message": "{{message}}"}}]
        desc = "Emailed from your company email with the page link. A sent email can't be taken back."
    elif whatsapp_route(row) == COMPANY_WA:
        _need("emails.create", "send messages")
        rows.append(change("message", "Message (the link is added at the end)", None, text, input="textarea"))
        ops = [{"method": "POST", "path": f"/api/v1/projects/{p.id}/share", "body": {**base, "channel": "link"}},
               {"method": "POST", "path": "/api/v1/whatsapp/send", "body": {fk: str(row.id), "text": "{{message}}\n\n{{result.0.url}}"}}]
        desc = "Goes out from the company WhatsApp number when you approve. A sent message can't be taken back."
    else:
        rows.append(change("message", "Message (the link is added at the end)", None, text, input="textarea"))
        ops = [{"method": "POST", "path": f"/api/v1/projects/{p.id}/share", "body": {**base, "channel": "whatsapp", "message": "{{message}}"}}]
        desc = OWN_PHONE_NOTE
        extra = {"open_result": "{{result.0.chat_url}}", "open_label": "Open WhatsApp chat"}
    return _add(proposal("share_society", f"Send {p.name} to {row.name}" + (" by email" if ch == "email" else " on WhatsApp"), record=_rec(fk, row), changes=rows,
                         description=desc, ops=ops, extra=extra))


# ---- comparison PDFs ----------------------------------------------------------------------------------------------------------

def propose_send_comparison(record: dict | str, projects: list[str] | None = None, flats: list[str] | None = None, channel: str = "whatsapp",
                            message: str | None = None, title: str | None = None) -> dict:
    """Make a comparison PDF of 2 to 4 societies, or of several flats, and send it to a client on WhatsApp or email."""
    fk, row = _person(record)
    ch = "email" if str(channel).lower().startswith("e") else "whatsapp"
    if projects and flats:
        raise ActionError("Compare either societies or flats, not both at once.")
    if projects:
        _need("projects.read", "see projects")
        from app.services import society_comparison as soc

        ps = [find_project(x) for x in projects]
        if len({x.id for x in ps}) < 2 or len(ps) > soc.MAX_SOCIETIES:
            raise ActionError(f"Pick 2 to {soc.MAX_SOCIETIES} different societies to compare.")
        what, path = "Society comparison", "/api/v1/comparisons/societies/share"
        body: dict = {"societies": [{"project_id": str(x.id)} for x in ps]}
        names = ", ".join(x.name for x in ps)
    elif flats:
        _need("units.read", "see flats")
        from app.services import comparison as cmp

        us = [find_unit(x) for x in flats]
        if len({u.id for u in us}) < 2 or len(us) > cmp.MAX_FLATS:
            raise ActionError(f"Pick 2 to {cmp.MAX_FLATS} different flats to compare.")
        what, path = "Flat comparison", "/api/v1/comparisons/share"
        body = {"unit_ids": [str(u.id) for u in us]}
        names = ", ".join(unit_label(u) for u in us)
    else:
        raise ActionError("Which societies (or flats) should the comparison have?")
    body.update({fk: str(row.id), "client_name": row.name, "title": title})
    first = (row.first_name or "there").split(" ")[0]
    text = (message or f"Hi {first}, here is the comparison we discussed.").strip()
    rows = [change("compare", "Compares", None, names, input="readonly")]
    extra: dict = {}
    if ch == "email":
        _need("emails.create", "send emails")
        to = _email_of(row)
        rows += [change("to", "To", None, to, input="readonly"), change("message", "Message", None, text, input="textarea")]
        ops = [{"method": "POST", "path": path, "body": {**body, "channel": "email", "to": [to], "message": "{{message}}"}}]
        desc = "The PDF is attached and emailed from your company email. A sent email can't be taken back."
    elif whatsapp_route(row) == COMPANY_WA:
        _need("emails.create", "send messages")
        rows.append(change("message", "Message with the PDF", None, text, input="textarea"))
        ops = [{"method": "POST", "path": path, "body": {**body, "channel": "whatsapp", "message": "{{message}}"}},
               {"method": "POST", "path": "/api/v1/whatsapp/send", "body": {fk: str(row.id), "file_id": "{{result.0.file_id}}", "caption": "{{message}}"}}]
        desc = "The PDF goes out from the company WhatsApp number when you approve. A sent message can't be taken back."
    else:
        rows.append(change("message", "Message (the PDF link is added)", None, text, input="textarea"))
        ops = [{"method": "POST", "path": path, "body": {**body, "channel": "whatsapp", "message": "{{message}}"}}]
        desc = OWN_PHONE_NOTE
        extra = {"open_result": "{{result.0.chat_url}}", "open_label": "Open WhatsApp chat"}
    return _add(proposal("send_comparison", f"Send a {what.lower()} to {row.name}" + (" by email" if ch == "email" else " on WhatsApp"), record=_rec(fk, row),
                         changes=rows, description=desc, ops=ops, extra=extra))


# ---- WhatsApp templates -----------------------------------------------------------------------------------------------------

def _templates() -> list[dict]:
    from app.services import whatsapp

    if "whatsapp_integration" not in (getattr(g, "features", None) or ()):
        raise ActionError("WhatsApp isn't included in this company's plan.")
    try:
        i = whatsapp.connection(g.workspace.id)
    except Exception:
        raise ActionError("The company WhatsApp number isn't connected, so templates can't be sent. The owner connects it in Settings > Integrations.")
    out = whatsapp.list_templates(i)
    saved = {(t.name, t.language): t.header_file_id for t in db.session.query(WhatsAppTemplate.name, WhatsAppTemplate.language, WhatsAppTemplate.header_file_id)
             .filter(WhatsAppTemplate.workspace_id == g.workspace.id, WhatsAppTemplate.header_file_id.isnot(None))}
    for t in out:
        t["header_file_id"] = str(saved[(t["name"], t["language"])]) if t["header"] in ("IMAGE", "DOCUMENT") and saved.get((t["name"], t["language"])) else None
    return out


def list_whatsapp_templates() -> dict:
    """Approved WhatsApp templates the assistant can send (read tool)."""
    try:
        ts = _templates()
    except ActionError as e:
        return {"error": str(e)}
    return {"templates": [{"name": t["name"], "language": t["language"], "category": t["category"], "body": t["body"], "placeholders": t["param_names"],
                           "can_send": bool(t["supported"] and (t["header"] not in ("IMAGE", "DOCUMENT") or t["header_file_id"]))} for t in ts]}


def propose_send_whatsapp_template(record: dict | str, template: str, params: list[str] | None = None, language: str | None = None) -> dict:
    """Send an approved WhatsApp template to a lead or client, filling its placeholders. Works outside the 24-hour window."""
    _need("emails.create", "send messages")
    fk, row = _person(record)
    from app.services import whatsapp

    if not whatsapp.normalize_phone(getattr(row, "phone", None)):
        raise ActionError(f"{row.name} has no valid mobile number, so WhatsApp can't reach them.")
    ts = [t for t in _templates() if t["name"] == str(template).strip() and (not language or t["language"] == language)]
    if not ts:
        raise ActionError(f"There's no approved template called “{template}”. Use list_whatsapp_templates to see them.")
    t = ts[0]
    if not t["supported"] or (t["header"] in ("IMAGE", "DOCUMENT") and not t["header_file_id"]):
        raise ActionError(f"The template {t['name']} needs a photo, PDF or button value picked on the screen. Offer to open the client's WhatsApp tab.")
    if (t.get("category") or "").upper() == "MARKETING" and getattr(row, "wa_marketing", None) == "stopped":
        raise ActionError(f"{row.name} asked not to get offers on WhatsApp, so a Marketing template can't go to them. Use an Update (utility) template.")
    vals = [str(x).strip() for x in (params or [])]
    if len(vals) != t["body_params"] or any(not v for v in vals):
        raise ActionError(f"The template {t['name']} needs {t['body_params']} value(s) for: " + (", ".join(t["param_names"]) or "nothing") + ". Ask for the missing ones.")
    preview = whatsapp._render(t["body"], t["param_names"], vals)
    rows = [change("template", "Template", None, f"{t['name']} ({t['language']})", input="readonly"), change("preview", "Message", None, preview, input="readonly")]
    body: dict = {fk: str(row.id), "template": {"name": t["name"], "language": t["language"], "params": vals}}
    if t["header_file_id"]:
        body["file_id"] = t["header_file_id"]
    return _add(proposal("send_whatsapp_template", f"Send the {t['name']} template to {row.name}", record=_rec(fk, row), changes=rows,
                         description="Goes out from the company WhatsApp number when you approve. A sent message can't be taken back.",
                         ops=[{"method": "POST", "path": "/api/v1/whatsapp/send", "body": body}]))


PROPOSERS = {"propose_share_society": propose_share_society, "propose_send_comparison": propose_send_comparison,
             "propose_send_whatsapp_template": propose_send_whatsapp_template}

_REC = {"type": "object", "description": "The person: {type: lead (clients too) | contact (a flat owner), id or name}",
        "properties": {"type": {"type": "string", "enum": ["lead", "contact"]}, "id": {"type": "string"}, "name": {"type": "string"}}}
SPECS: list[dict] = [
    {"name": "propose_share_society", "description": "Send a lead or client a society's public page (photos, layouts, floor plans, brochure) on WhatsApp or by email.",
     "input_schema": {"type": "object", "properties": {"project": {"type": "string"}, "record": _REC, "channel": {"type": "string", "enum": ["whatsapp", "email"]},
                                                       "message": {"type": "string"}, "hide_prices": {"type": "boolean"}}, "required": ["project", "record"]}},
    {"name": "propose_send_comparison", "description": "Make a comparison PDF of 2-4 societies (projects) or of several flats and send it to a lead or client on WhatsApp or by email.",
     "input_schema": {"type": "object", "properties": {"record": _REC, "projects": {"type": "array", "items": {"type": "string"}},
                                                       "flats": {"type": "array", "items": {"type": "string"}, "description": "Flat ids or 'Project Tower 1204'"},
                                                       "channel": {"type": "string", "enum": ["whatsapp", "email"]}, "message": {"type": "string"}, "title": {"type": "string"}},
                      "required": ["record"]}},
    {"name": "propose_send_whatsapp_template", "description": "Send an approved WhatsApp template to a lead or client (works even when they haven't written in 24 hours). "
                                                              "Call list_whatsapp_templates first and fill every placeholder, in order.",
     "input_schema": {"type": "object", "properties": {"record": _REC, "template": {"type": "string"}, "params": {"type": "array", "items": {"type": "string"}},
                                                       "language": {"type": "string"}}, "required": ["record", "template"]}},
]

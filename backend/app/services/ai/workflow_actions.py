"""The rest of "do it for me", from the November 2026 audit of every screen against Mira's tools: builders, WhatsApp
templates and WhatsApp Automation chats, downloads (lists, reports, attendance, comparison PDFs), bulk changes to any
list, notifications, editing notes and call logs, email templates and scheduled emails, meetings other than site visits,
towers and the project cover photo, training reminders, and syncing or disconnecting an integration.

Same rules as actions.py: nothing is written here. Each tool returns a proposal of the screens' own API calls, which the
browser runs as the signed-in person after Approve, so permissions, plan limits, validation and the audit log apply
exactly as if they had clicked through. Anything sent outside the CRM, deleted or downloaded waits for Approve.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from flask import g
from sqlalchemy import func, or_

from app.core.errors import ApiError
from app.extensions import db
from app.models import TASK_OPEN, Company, FileAsset, Task, Unit, WhatsAppFlow, WhatsAppTemplate
from app.services.ai.actions import (MAX_BULK, ActionError, _add, _jsonable, _member_options, _need, _uuid, change, find_lead, find_member,
                                     find_project, find_unit, parse_when, proposal, record_ref, status_key, unit_label, when_label)


def _feature(key: str, what: str) -> None:
    if key not in (getattr(g, "features", None) or ()):
        raise ActionError(f"{what} isn't included in this company's plan.")


def _diff(key, label, old, new):
    return change(key, label, None, None, input="readonly", display_from=old, display_to=f"{old if old not in (None, '') else 'None'} → {new}")


def _has_placeholder(v) -> bool:
    """True when a value holds a whole-string {{...}}, which an undo would blank out (see fill() in apps/web/src/lib/ai.ts)."""
    return '"{{' in json.dumps(v or {}, default=str)


# ---- builders (companies) ---------------------------------------------------------------------------------------------------

BUILDER_FIELDS = {"name": ("Name", "text"), "website": ("Website", "text"), "industry": ("Type of business", "text"), "location": ("Location", "text"),
                  "phone": ("Office phone", "text"), "description": ("Notes", "textarea"), "owner_id": ("Owner", "select"), "tags": ("Tags", "tags"),
                  "size": ("Size", "text")}
BUILDER_ALIASES = {"owner": "owner_id", "assign_to": "owner_id", "notes": "description", "about": "description", "city": "location", "address": "location",
                   "type": "industry", "url": "website", "site": "website", "mobile": "phone"}


def find_builder(ref) -> Company:
    if isinstance(ref, dict):
        ref = ref.get("id") or ref.get("name")
    q = db.session.query(Company).filter(Company.workspace_id == g.workspace.id, Company.deleted_at.is_(None))
    rid = _uuid(ref)
    if rid:
        c = q.filter(Company.id == rid).first()
        if c:
            return c
        raise ActionError("That builder doesn't exist.")
    s = str(ref or "").strip()
    if not s:
        raise ActionError("Which builder?")
    rows = q.filter(func.lower(Company.name) == s.lower()).all() or q.filter(Company.name.ilike(f"%{s}%")).order_by(Company.updated_at.desc()).limit(6).all()
    if not rows:
        raise ActionError(f"I couldn't find a builder called “{s}”.")
    if len(rows) > 1:
        raise ActionError("Several builders match: " + "; ".join(f"{c.name} (id {c.id})" for c in rows) + ". Ask which one.")
    return rows[0]


def _builder_rows(c: Company | None, fields: dict) -> tuple[list[dict], dict, dict]:
    from app.services import privacy

    rows, body, undo = [], {}, {}
    for raw, v in (fields or {}).items():
        k = BUILDER_ALIASES.get(str(raw).lower(), str(raw).lower())
        if k not in BUILDER_FIELDS:
            raise ActionError("A builder has: " + ", ".join(BUILDER_FIELDS) + f". “{raw}” isn't one of them.")
        label, kind = BUILDER_FIELDS[k]
        old = getattr(c, k) if c is not None else None
        if k == "owner_id":
            u = find_member(v)
            if c is not None and old == u.id:
                continue
            body[k], undo[k] = "{{owner_id}}", _jsonable(old)
            from app.services.ai.actions import _user_name

            rows.append(change(k, label, _jsonable(old), str(u.id), input="select", display_from=_user_name(old), display_to=u.name, options=_member_options()))
            continue
        if k == "tags":
            new = [str(t).strip()[:40] for t in (v if isinstance(v, list) else str(v).split(",")) if str(t).strip()]
        else:
            new = str(v or "").strip() or None
        if c is not None and new == old:
            continue
        body[k], undo[k] = "{{%s}}" % k, _jsonable(old)
        shown_old = privacy.mask_value(old) if k == "phone" else old
        rows.append(change(k, label, shown_old, new, input=kind, display_from=shown_old))
    return rows, body, undo


def propose_create_builder(fields: dict) -> dict:
    _need("companies.create", "add builders")
    rows, body, _ = _builder_rows(None, fields)
    if "name" not in body:
        raise ActionError("What is the builder's name?")
    name = next(r["to"] for r in rows if r["key"] == "name")
    same = db.session.query(Company.id).filter(Company.workspace_id == g.workspace.id, Company.deleted_at.is_(None), func.lower(Company.name) == str(name).lower()).first()
    return _add(proposal("create_builder", f"New builder: {name}", changes=rows, ops=[{"method": "POST", "path": "/api/v1/companies", "body": body}],
                         warning=f"A builder called {name} already exists." if same else None,
                         undo=[{"method": "DELETE", "path": "/api/v1/companies/{{result.0.id}}"}], extra={"open_result": "/app/companies/{{result.0.id}}"}))


def propose_update_builder(builder: str, changes: dict) -> dict:
    _need("companies.update", "edit builders")
    c = find_builder(builder)
    rows, body, undo = _builder_rows(c, changes)
    if not rows:
        raise ActionError("Nothing would change: the builder already has those details.")
    return _add(proposal("update_builder", f"Update {c.name}", record={"type": "company", "id": str(c.id), "name": c.name, "url": f"/app/companies/{c.id}"},
                         changes=rows, ops=[{"method": "PATCH", "path": f"/api/v1/companies/{c.id}", "body": body}],
                         undo=[{"method": "PATCH", "path": f"/api/v1/companies/{c.id}", "body": undo}]))


# ---- project documents (for template / campaign headers, email attachments, the cover photo) ----------------------------------

MIME = {"IMAGE": ("image/jpeg", "image/png"), "DOCUMENT": ("application/pdf",)}
DOC_KINDS = {"photo": "photo", "photos": "photo", "picture": "photo", "image": "photo", "brochure": "brochure", "price_list": "price_list", "price list": "price_list",
             "prices": "price_list", "floor_plan": "floor_plan", "floor plan": "floor_plan", "layout": "floor_plan", "other": "other", "document": "other"}


def find_document(project, kind: str | None = None, header: str | None = None, name: str | None = None) -> FileAsset:
    """A project's photo, brochure, price list or floor plan that is already in the CRM (newest first)."""
    p = find_project(project)
    q = db.session.query(FileAsset).filter(FileAsset.workspace_id == g.workspace.id, FileAsset.project_id == p.id, FileAsset.deleted_at.is_(None),
                                           FileAsset.status == "ready")
    if header in MIME:
        q = q.filter(FileAsset.mime_type.in_(MIME[header]))
    k = DOC_KINDS.get(str(kind or "").strip().lower()) if kind else None
    if k:
        q = q.filter(FileAsset.doc_kind == k)
    if name:
        q = q.filter(FileAsset.filename.ilike(f"%{str(name).strip()}%"))
    f = q.order_by(FileAsset.created_at.desc()).first()
    if f is None:
        have = db.session.query(FileAsset.doc_kind, func.count()).filter(FileAsset.project_id == p.id, FileAsset.deleted_at.is_(None)).group_by(FileAsset.doc_kind).all()
        what = "a photo (JPG or PNG)" if header == "IMAGE" else "a PDF" if header == "DOCUMENT" else (k or "document").replace("_", " ")
        raise ActionError(f"{p.name} has no {what}{' of that kind' if k and header else ''} in the CRM yet. "
                          + (("It has: " + ", ".join(f"{n} {(d or 'other').replace('_', ' ')}" for d, n in have) + ". ") if have else "")
                          + "Files are added on the project's page (Documents); I can't pick a file from a device.")
    return f


# ---- WhatsApp templates ---------------------------------------------------------------------------------------------------------

def _wa_gate() -> None:
    _need("campaigns.manage", "manage WhatsApp templates")
    _feature("whatsapp_integration", "WhatsApp")


def find_wa_template(ref) -> WhatsAppTemplate:
    q = db.session.query(WhatsAppTemplate).filter(WhatsAppTemplate.workspace_id == g.workspace.id)
    rid = _uuid(ref)
    if rid:
        t = q.filter(WhatsAppTemplate.id == rid).first()
        if t:
            return t
        raise ActionError("That template doesn't exist.")
    from app.services import wa_templates as tpl

    s = str(ref or "").strip()
    rows = q.filter(or_(WhatsAppTemplate.name == tpl.slug(s), WhatsAppTemplate.name.ilike(s))).all() or \
        q.filter(WhatsAppTemplate.name.ilike(f"%{tpl.slug(s) or s}%")).order_by(WhatsAppTemplate.created_at.desc()).limit(6).all()
    if not rows:
        raise ActionError(f"There's no template called “{s}”. Look them up with crm_lookup what=whatsapp_templates_all.")
    if len(rows) > 1:
        raise ActionError("Several templates match: " + "; ".join(f"{t.name} ({t.language}, {t.status}, id {t.id})" for t in rows) + ". Ask which one.")
    return rows[0]


BUTTON_TYPES = {"reply": "QUICK_REPLY", "quick_reply": "QUICK_REPLY", "quick reply": "QUICK_REPLY", "link": "URL", "url": "URL", "website": "URL",
                "call": "PHONE_NUMBER", "phone": "PHONE_NUMBER", "phone_number": "PHONE_NUMBER"}
CATEGORY = {"marketing": "MARKETING", "offer": "MARKETING", "promotion": "MARKETING", "utility": "UTILITY", "update": "UTILITY", "transactional": "UTILITY"}
LANGS = {"english": "en", "hindi": "hi", "punjabi": "pa", "marathi": "mr", "gujarati": "gu", "hinglish": "en"}


def propose_save_whatsapp_template(body: str, name: str | None = None, category: str = "MARKETING", language: str = "en", examples: list[str] | None = None,
                                   header_type: str | None = None, header_text: str | None = None, header_project: str | None = None, header_kind: str | None = None,
                                   footer: str | None = None, buttons: list[dict] | None = None, submit: bool = True, template: str | None = None) -> dict:
    """Write a WhatsApp template (or change a draft / rejected one) and, by default, send it to Meta for approval."""
    _wa_gate()
    from app.services import wa_template_rules
    from app.services import wa_templates as tpl

    t = find_wa_template(template) if template else None
    if t is not None and t.status not in tpl.EDITABLE:
        raise ActionError(f"“{t.name}” is {t.status.replace('_', ' ')}, so it can't be changed. Copy it first (propose_whatsapp_template_action copy) and change the copy.")
    cat = CATEGORY.get(str(category or "").strip().lower(), str(category or "MARKETING").strip().upper())
    lang = LANGS.get(str(language or "").strip().lower(), str(language or "en").strip())
    ht = (str(header_type).strip().upper() if header_type else None) or ("TEXT" if header_text else None)
    ht = {"PHOTO": "IMAGE", "PICTURE": "IMAGE", "PDF": "DOCUMENT", "NONE": None}.get(ht, ht)
    if header_project and ht not in ("IMAGE", "DOCUMENT"):
        ht = "DOCUMENT" if str(header_kind or "").lower() in ("brochure", "price_list", "floor_plan", "pdf") else "IMAGE"
    f = find_document(header_project, header_kind, ht) if ht in ("IMAGE", "DOCUMENT") else None
    if ht in ("IMAGE", "DOCUMENT") and f is None:
        raise ActionError("Which project's photo or PDF goes at the top? Name the project (header_project).")
    btns = []
    for b in buttons or []:
        bt = BUTTON_TYPES.get(str(b.get("type") or "reply").strip().lower(), str(b.get("type") or "").upper())
        btns.append({"type": bt, "text": str(b.get("text") or b.get("label") or "").strip(), **({"url": b.get("url")} if b.get("url") else {}),
                     **({"phone": b.get("phone")} if b.get("phone") else {})})
    d = {"name": name or (t.name if t else ""), "language": lang, "category": cat, "body": str(body or "").strip(), "examples": [str(x) for x in examples or []],
         "header_type": ht, "header_text": header_text, "header_file_id": str(f.id) if f else None, "footer": footer, "buttons": btns}
    if not d["name"]:
        d["name"] = " ".join(d["body"].split()[:4])
    try:
        clean = tpl.validate(dict(d))
    except ApiError as e:
        raise ActionError(e.message) from e
    clash = db.session.query(WhatsAppTemplate.id).filter(WhatsAppTemplate.workspace_id == g.workspace.id, WhatsAppTemplate.name == clean["name"],
                                                         WhatsAppTemplate.language == clean["language"], WhatsAppTemplate.id != (t.id if t else None)).first()
    if clash:
        raise ActionError(f"There's already a template called {clean['name']} in that language. Give it another name.")
    hints = wa_template_rules.check({k: clean.get(k) for k in ("category", "body", "header_type", "header_text", "footer")} | {"buttons": clean["buttons"]})
    payload = {**clean, "header_file_id": clean["header_file_id"], "body": "{{body}}", "submit": bool(submit)}
    rows = [change("name", "Template name", None, clean["name"], input="readonly"),
            change("category", "Kind", None, "Marketing (offers, launches)" if cat == "MARKETING" else "Utility (updates the client asked for)", input="readonly"),
            change("language", "Language", None, tpl.LANGUAGES.get(lang, lang), input="readonly"),
            change("body", "Message", t.body if t else None, clean["body"], input="textarea")]
    if clean["examples"]:
        rows.append(change("examples", "Samples for the blanks", None, ", ".join(clean["examples"]), input="readonly"))
    if ht == "TEXT":
        rows.append(change("header", "Header", None, clean["header_text"], input="readonly"))
    elif f is not None:
        rows.append(change("header", "At the top", None, f"{'Photo' if ht == 'IMAGE' else 'PDF'}: {f.filename}", input="readonly"))
    if clean["footer"]:
        rows.append(change("footer", "Footer", None, clean["footer"], input="readonly"))
    if clean["buttons"]:
        rows.append(change("buttons", "Buttons", None, " | ".join(b["text"] for b in clean["buttons"]), input="readonly"))
    rows.append(change("submit", "Then", None, "Sent to Meta for approval (usually minutes, up to a day)" if submit else "Kept as a draft", input="readonly"))
    if t is None:
        ops = [{"method": "POST", "path": "/api/v1/wa-campaigns/templates", "body": payload}]
        undo = None if submit else [{"method": "DELETE", "path": "/api/v1/wa-campaigns/templates/{{result.0.id}}"}]
    else:
        ops = [{"method": "PATCH", "path": f"/api/v1/wa-campaigns/templates/{t.id}", "body": payload}]
        old = {"name": t.name, "language": t.language, "category": t.category, "body": t.body, "examples": list(t.examples or []), "header_type": t.header_type,
               "header_text": t.header_text, "header_file_id": str(t.header_file_id) if t.header_file_id else None, "footer": t.footer, "buttons": list(t.buttons or [])}
        undo = None if submit or _has_placeholder(old) else [{"method": "PATCH", "path": f"/api/v1/wa-campaigns/templates/{t.id}", "body": old}]
    warning = ("Meta may treat this Update as Marketing: " + " ".join(f"{h['title']}: {h['why']}" for h in hints)) if hints else None
    return _add(proposal("save_whatsapp_template", f"{'Write' if t is None else 'Change'} the WhatsApp template {clean['name']}", changes=rows, ops=ops, undo=undo,
                         warning=warning, url="/app/campaigns/templates",
                         description="Meta checks every template before it can be sent. Once it's approved it can't be edited, only copied."
                         + (" Blanks like {{1}} are filled for each person when it's sent." if clean["examples"] else ""),
                         extra={"open_result": "/app/campaigns/templates"}))


def propose_whatsapp_template_action(template: str, action: str) -> dict:
    """Send a template to Meta for approval, copy it (to change an approved one), or delete it."""
    _wa_gate()
    from app.services import wa_templates as tpl

    t = find_wa_template(template)
    act = str(action or "").strip().lower()
    act = {"approve": "submit", "send_for_approval": "submit", "resubmit": "submit", "duplicate": "copy", "remove": "delete"}.get(act, act)
    base = f"/api/v1/wa-campaigns/templates/{t.id}"
    rows = [change("template", "Template", None, f"{t.name} ({t.language}, {t.status.replace('_', ' ')})", input="readonly")]
    rec = {"type": "whatsapp_template", "id": str(t.id), "name": t.name, "url": "/app/campaigns/templates"}
    if act == "submit":
        if t.status not in tpl.EDITABLE:
            raise ActionError(f"“{t.name}” is already {t.status.replace('_', ' ')}.")
        return _add(proposal("submit_whatsapp_template", f"Send {t.name} to Meta for approval", record=rec, changes=rows,
                             description="Meta usually answers within minutes, at most a day. You'll see Approved or Rejected (with the reason) on the Templates page.",
                             ops=[{"method": "POST", "path": base + "/submit", "body": {}}]))
    if act == "copy":
        return _add(proposal("copy_whatsapp_template", f"Copy the template {t.name}", record=rec, changes=rows,
                             description="Makes a draft with the same text that you can change and send for approval.",
                             ops=[{"method": "POST", "path": base + "/copy", "body": {}}], undo=[{"method": "DELETE", "path": "/api/v1/wa-campaigns/templates/{{result.0.id}}"}]))
    if act == "delete":
        return _add(proposal("delete_whatsapp_template", f"Delete the template {t.name}", record=rec, changes=rows,
                             warning="It's removed here" + (" and from Meta, so it can't be sent any more" if t.meta_id else "") + ". This can't be undone.",
                             ops=[{"method": "DELETE", "path": base}]))
    raise ActionError("For a WhatsApp template I can submit it for approval, copy it or delete it. To write or change one, use propose_save_whatsapp_template.")


# ---- WhatsApp Automation (tap-to-answer chats, /app/campaigns/flows) -------------------------------------------------------------

def find_flow(ref) -> WhatsAppFlow:
    q = db.session.query(WhatsAppFlow).filter(WhatsAppFlow.workspace_id == g.workspace.id)
    rid = _uuid(ref)
    f = q.filter(WhatsAppFlow.id == rid).first() if rid else None
    if f is None and not rid:
        s = str(ref or "").strip()
        rows = q.filter(WhatsAppFlow.name.ilike(s)).all() or q.filter(WhatsAppFlow.name.ilike(f"%{s}%")).order_by(WhatsAppFlow.updated_at.desc()).limit(6).all()
        if len(rows) > 1:
            raise ActionError("Several WhatsApp Automations match: " + "; ".join(f"{x.name} (id {x.id})" for x in rows) + ". Ask which one.")
        f = rows[0] if rows else None
    if f is None:
        raise ActionError(f"There's no WhatsApp Automation called “{ref}”. Look them up with crm_lookup what=whatsapp_automations.")
    return f


ACTION_ALIASES = {"hand_over": "handover", "hand over": "handover", "assign": "handover", "human": "handover", "alert": "notify", "notify_rep": "notify",
                  "tell_rep": "notify", "add_tag": "tag", "set_status": "status", "change_status": "status"}


def _flow_steps(steps: list[dict]) -> list[dict]:
    """The model's steps ({name, text, answers: [{label, next}], actions, followup}) in the shape the builder saves."""
    from app.services import wa_flows

    if not steps:
        raise ActionError("What should the chat say? Give the opening message and its answers, then the step each answer leads to.")
    ids = {}
    for i, s in enumerate(steps):
        sid = f"s{i + 1}"
        for key in (s.get("id"), s.get("name"), str(i + 1)):
            if key not in (None, ""):
                ids[str(key).strip().lower()] = sid
    out = []
    for i, s in enumerate(steps):
        opts = []
        for k, o in enumerate(s.get("options") or s.get("answers") or s.get("buttons") or []):
            o = o if isinstance(o, dict) else {"label": str(o)}
            nxt = o.get("next") or o.get("goes_to") or o.get("then")
            nid = ids.get(str(nxt).strip().lower()) if nxt not in (None, "") else None
            if nxt not in (None, "") and nid is None:
                raise ActionError(f"The answer “{o.get('label')}” leads to “{nxt}”, which isn't one of the steps. Use a step's name.")
            opts.append({"id": f"o{k + 1}", "label": str(o.get("label") or o.get("text") or "").strip(), "next": nid})
        acts = []
        for a in s.get("actions") or []:
            a = a if isinstance(a, dict) else {"type": str(a)}
            t = ACTION_ALIASES.get(str(a.get("type") or "").strip().lower(), str(a.get("type") or "").strip().lower())
            if t == "status":
                acts.append({"type": "status", "status": status_key(a.get("status") or a.get("value"))})
            elif t == "tag":
                acts.append({"type": "tag", "tag": a.get("tag") or a.get("value")})
            else:
                acts.append({"type": t})
        step = {"id": f"s{i + 1}", "name": s.get("name") or ("Opening message" if i == 0 else f"Step {i + 1}"), "text": s.get("text") or s.get("message") or "",
                "options": opts, "actions": acts, "pos": {"x": (i % 3) * 340, "y": (i // 3) * 300}}
        fu = s.get("followup") or s.get("follow_up")
        if isinstance(fu, dict):
            step["followup"] = {"after_hours": fu.get("after_hours") or fu.get("hours"), "text": fu.get("text") or ""}
        out.append(step)
    try:
        return wa_flows.clean_steps(out, wa_flows.lead_status_keys(g.workspace))
    except ApiError as e:
        raise ActionError(e.message) from e


def _flow_summary(steps: list[dict]) -> str:
    names = {s["id"]: s["name"] for s in steps}
    parts = []
    for s in steps:
        answers = ", ".join(f"{o['label']} → {names.get(o['next'], 'end')}" for o in s["options"])
        acts = ", ".join({"handover": "hand over to the rep", "notify": "alert the rep", "tag": f"tag {a.get('tag')}",
                          "status": f"status {a.get('status')}"}.get(a["type"], a["type"]) for a in s["actions"])
        parts.append(f"{s['name']}: “{s['text'][:80]}”" + (f" [{answers}]" if answers else "") + (f" ({acts})" if acts else ""))
    return " | ".join(parts)


def propose_save_whatsapp_automation(steps: list[dict], name: str | None = None, automation: str | None = None) -> dict:
    """Build a WhatsApp Automation chat (or replace an existing one's steps). Campaigns run it when people tap the template's reply buttons."""
    _wa_gate()
    from app.services import wa_flows

    clean = _flow_steps(steps)
    gone = wa_flows.unreachable(clean)
    f = find_flow(automation) if automation else None
    n = str(name or (f.name if f else "") or clean[0]["name"]).strip()[:120]
    rows = [change("name", "Name", f.name if f else None, n), _diff("steps", "Chat", _flow_summary(f.steps or []) if f else "None", _flow_summary(clean)),
            change("flow_steps", "Steps", None, clean, input="readonly", display_to=f"{len(clean)} step{'s' if len(clean) != 1 else ''}")]
    warning = ("No answer leads to: " + ", ".join(gone) + ". Nobody will reach those steps.") if gone else None
    desc = "Attach it to a campaign whose template has reply buttons matching the opening answers (" + ", ".join(o["label"] for o in clean[0]["options"]) + ")."
    if f is None:
        ops = [{"method": "POST", "path": "/api/v1/wa-flows", "body": {"name": "{{name}}"}},
               {"method": "PUT", "path": "/api/v1/wa-flows/{{result.0.id}}", "body": {"steps": "{{flow_steps}}"}}]
        undo = [{"method": "DELETE", "path": "/api/v1/wa-flows/{{result.0.id}}"}]
        title = f"Build the WhatsApp Automation {n}"
    else:
        path = f"/api/v1/wa-flows/{f.id}"
        ops = [{"method": "PUT", "path": path, "body": {"name": "{{name}}", "steps": "{{flow_steps}}"}}]
        undo = None if _has_placeholder(f.steps) else [{"method": "PUT", "path": path, "body": {"name": f.name, "steps": f.steps}}]
        title = f"Change the WhatsApp Automation {f.name}"
    return _add(proposal("save_whatsapp_automation", title, changes=rows, ops=ops, undo=undo, warning=warning, description=desc, url="/app/campaigns/flows",
                         extra={"open_result": "/app/campaigns/flows/{{result.0.id}}" if f is None else f"/app/campaigns/flows/{f.id}"}))


def propose_whatsapp_automation_action(automation: str, action: str, name: str | None = None) -> dict:
    _wa_gate()
    f = find_flow(automation)
    act = str(action or "").strip().lower()
    act = {"duplicate": "copy", "remove": "delete"}.get(act, act)
    path = f"/api/v1/wa-flows/{f.id}"
    rec = {"type": "whatsapp_automation", "id": str(f.id), "name": f.name, "url": f"/app/campaigns/flows/{f.id}"}
    if act == "copy":
        return _add(proposal("copy_whatsapp_automation", f"Copy the WhatsApp Automation {f.name}", record=rec, changes=[change("name", "Copy of", None, f.name, input="readonly")],
                             ops=[{"method": "POST", "path": path + "/copy", "body": {}}], undo=[{"method": "DELETE", "path": "/api/v1/wa-flows/{{result.0.id}}"}]))
    if act == "rename":
        if not name:
            raise ActionError("What's the new name?")
        return _add(proposal("update_whatsapp_automation", f"Rename the WhatsApp Automation {f.name}", record=rec, changes=[change("name", "Name", f.name, str(name).strip()[:120])],
                             ops=[{"method": "PUT", "path": path, "body": {"name": "{{name}}"}}], undo=[{"method": "PUT", "path": path, "body": {"name": f.name}}]))
    if act == "delete":
        return _add(proposal("delete_whatsapp_automation", f"Delete the WhatsApp Automation {f.name}", record=rec, changes=[change("name", "Automation", None, f.name, input="readonly")],
                             warning="Campaigns already sent keep their report. This can't be undone.", ops=[{"method": "DELETE", "path": path}]))
    raise ActionError("For a WhatsApp Automation I can copy, rename or delete it. To build or change its steps, use propose_save_whatsapp_automation.")


# ---- downloads ----------------------------------------------------------------------------------------------------------------

EXPORTS = {"leads": ("leads", "leads.read"), "clients": ("leads", "leads.read"), "contacts": ("contacts", "contacts.read"), "builders": ("companies", "companies.read"),
           "companies": ("companies", "companies.read"), "deals": ("deals", "deals.read"), "tasks": ("tasks", "tasks.read"), "notes": ("notes", "notes.read"),
           "calls": ("calls", "meetings.read"), "visits": ("meetings", "meetings.read"), "meetings": ("meetings", "meetings.read"),
           "projects": ("projects", "projects.read"), "flats": ("units", "units.read"), "units": ("units", "units.read")}
DOWNLOADS = sorted(set(EXPORTS) | {"everything", "report", "attendance", "flat_comparison", "society_comparison"})


def propose_download(what: str, report: str | None = None, days: int | None = None, format: str = "csv", month: str | None = None,
                     flats: list[str] | None = None, projects: list[str] | None = None, title: str | None = None, client_name: str | None = None) -> dict:
    """Save a file on this device: a list as CSV, everything as a ZIP, a report (CSV or PDF), the attendance register, or a comparison PDF."""
    w = str(what or "").strip().lower().replace(" ", "_")
    w = {"all": "everything", "workspace": "everything", "backup": "everything", "register": "attendance", "attendance_register": "attendance",
         "comparison": "flat_comparison", "flats_comparison": "flat_comparison", "societies": "society_comparison"}.get(w, w)
    today = dt.date.today().isoformat()
    if w in EXPORTS:
        path, perm = EXPORTS[w]
        _need("data.export", "download data")
        _need(perm, f"see {w}")
        label = {"contacts": "flat-owners", "companies": "builders", "units": "flats", "meetings": "visits"}.get(w, w)
        op = {"method": "GET", "path": f"/api/v1/{path}/export" + ("?status=converted" if w == "clients" else ""), "download": f"{label}-{today}.csv"}
        title_, rows = f"Download {label} (CSV)", [change("file", "File", None, op["download"], input="readonly")]
        desc = "Every row you can see, as a spreadsheet file (opens in Excel or Google Sheets)." + ("" if _phones_ok() else " Phone numbers stay hidden, as on the screen.")
    elif w == "everything":
        _need("data.export", "download data")
        op = {"method": "GET", "path": "/api/v1/export/workspace", "download": f"{g.workspace.slug or 'crm'}-export-{today}.zip"}
        title_, rows = "Download everything (ZIP)", [change("file", "File", None, op["download"], input="readonly")]
        desc = "A ZIP of CSV files: leads, flat owners, builders, deals, tasks and notes."
    elif w == "report":
        _need("data.export", "download data")
        _need("reports.read", "see reports")
        from app.services import reporting

        r = str(report or "").strip().lower()
        if r not in reporting.REPORT_TYPES:
            raise ActionError("Which report? " + ", ".join(reporting.REPORT_TYPES) + ".")
        ext = "pdf" if str(format or "").lower() == "pdf" else "csv"
        n = max(1, min(int(days or 30), 730))
        op = {"method": "GET", "path": f"/api/v1/reports/{r}/export.{ext}?days={n}", "download": f"{r}-report-{today}.{ext}"}
        title_ = f"Download the {r.replace('_', ' ')} report ({ext.upper()})"
        rows = [change("file", "File", None, op["download"], input="readonly"), change("period", "Period", None, f"Last {n} days", input="readonly")]
        desc = None
    elif w == "attendance":
        m = str(month or dt.date.today().strftime("%Y-%m")).strip()[:7]
        if not re.match(r"^\d{4}-\d{2}$", m):
            raise ActionError("Which month? Say it like 2026-11.")
        op = {"method": "GET", "path": f"/api/v1/attendance/register?month={m}&format=csv", "download": f"attendance-{m}.csv"}
        title_, rows = f"Download the attendance register for {m}", [change("file", "File", None, op["download"], input="readonly")]
        desc = "Each person's days: present, late, half day, leave and absent, for payroll. Managers get their team, the owner everyone."
    elif w == "flat_comparison":
        _need("units.read", "see flats")
        from app.services import comparison as cmp

        us = [find_unit(x) for x in flats or []]
        if len({u.id for u in us}) < 2 or len(us) > cmp.MAX_FLATS:
            raise ActionError(f"Pick 2 to {cmp.MAX_FLATS} different flats to compare.")
        op = {"method": "POST", "path": "/api/v1/comparisons/pdf", "body": {"unit_ids": [str(u.id) for u in us], "title": title, "client_name": client_name},
              "download": "Flat comparison.pdf"}
        title_, rows = "Download a flat comparison PDF", [change("compare", "Compares", None, ", ".join(unit_label(u) for u in us), input="readonly")]
        desc = None
    elif w == "society_comparison":
        _need("projects.read", "see projects")
        from app.services import society_comparison as soc

        ps = [find_project(x) for x in projects or []]
        if len({p.id for p in ps}) < 2 or len(ps) > soc.MAX_SOCIETIES:
            raise ActionError(f"Pick 2 to {soc.MAX_SOCIETIES} different societies to compare.")
        op = {"method": "POST", "path": "/api/v1/comparisons/societies/pdf", "body": {"societies": [{"project_id": str(p.id)} for p in ps], "title": title,
                                                                                      "client_name": client_name}, "download": "Society comparison.pdf"}
        title_, rows = "Download a society comparison PDF", [change("compare", "Compares", None, ", ".join(p.name for p in ps), input="readonly")]
        desc = None
    else:
        raise ActionError("I can download: " + ", ".join(DOWNLOADS) + ".")
    return _add(proposal("download", title_, changes=rows, ops=[op], description=desc))


def _phones_ok() -> bool:
    from app.services import privacy

    return privacy.can_view()


# ---- bulk changes to any list ---------------------------------------------------------------------------------------------------

BULK = {"lead": ("leads", "leads", "owner_id"), "client": ("leads", "leads", "owner_id"), "contact": ("contacts", "contacts", "owner_id"),
        "builder": ("companies", "companies", "owner_id"), "deal": ("deals", "deals", "owner_id"), "task": ("tasks", "tasks", "assignee_id"),
        "note": ("notes", "notes", None), "visit": ("meetings", "meetings", "organizer_id"), "meeting": ("meetings", "meetings", "organizer_id"),
        "call": ("calls", "meetings", None), "project": ("projects", "projects", "owner_id"), "flat": ("units", "units", None)}
BULK_ACTIONS = ("assign", "add_tags", "remove_tags", "delete", "complete", "reopen", "priority", "status")


def _bulk_rows(what: str, records: list, task_view: str | None):
    from app.models import Meeting
    from app.models.base import utcnow

    if what == "task" and task_view and not records:
        q = db.session.query(Task).filter(Task.workspace_id == g.workspace.id, Task.deleted_at.is_(None), Task.assignee_id == g.user.id, Task.status.in_(TASK_OPEN))
        now = utcnow()
        if task_view == "overdue":
            q = q.filter(Task.due_at < now)
        elif task_view == "today":
            from app.services import reporting

            start = reporting.day_start(now)
            q = q.filter(Task.due_at >= start, Task.due_at < start + dt.timedelta(days=1))
        return q.order_by(Task.due_at).limit(MAX_BULK + 1).all()
    if not records:
        raise ActionError("Which ones? Name them (or for tasks say overdue or today).")
    out = []
    for r in records:
        if what in ("lead", "client"):
            out.append(find_lead(r))
        elif what == "contact":
            out.append(record_ref({"type": "flat owner", "id": r, "name": r})[1])
        elif what == "builder":
            out.append(find_builder(r))
        elif what == "deal":
            from app.services.ai.more_actions import find_deal

            out.append(find_deal(r))
        elif what == "task":
            from app.services.ai.actions import find_task

            out.append(find_task(r))
        elif what == "project":
            out.append(find_project(r))
        elif what == "flat":
            out.append(find_unit(r))
        elif what in ("visit", "meeting"):
            rid = _uuid(r)
            q = db.session.query(Meeting).filter(Meeting.workspace_id == g.workspace.id, Meeting.deleted_at.is_(None))
            m = q.filter(Meeting.id == rid).first() if rid else q.filter(Meeting.title.ilike(f"%{r}%")).order_by(Meeting.starts_at.desc()).first()
            if m is None:
                raise ActionError(f"I couldn't find the meeting “{r}”.")
            out.append(m)
        elif what == "note":
            out.append(_find_note(r))
        else:
            raise ActionError("Bulk changes for calls go one by one; use propose_update_call.")
    return out


def _name(row) -> str:
    for k in ("name", "title", "tenant_name"):
        v = getattr(row, k, None)
        if v:
            return str(v)
    if isinstance(row, Unit):
        return unit_label(row)
    return (getattr(row, "body", "") or "")[:60]


def propose_bulk_update(what: str, action: str, records: list[str] | None = None, value=None, task_view: str | None = None) -> dict:
    """Change many records of one kind at once: assign, add_tags, remove_tags, delete, complete / reopen (tasks), priority (deals, tasks), status (flats)."""
    w = str(what or "").strip().lower().rstrip("s").replace("builder", "builder")
    w = {"flat owner": "contact", "companie": "builder", "company": "builder", "unit": "flat", "site_visit": "visit", "meeting": "visit"}.get(w, w)
    if w not in BULK:
        raise ActionError("Bulk changes work on: " + ", ".join(sorted({k for k in BULK if k not in ('contact', 'meeting')})) + ".")
    path, perm, owner_field = BULK[w]
    act = str(action or "").strip().lower().replace(" ", "_")
    act = {"reassign": "assign", "owner": "assign", "tag": "add_tags", "untag": "remove_tags", "remove": "delete", "done": "complete", "mark_done": "complete",
           "close": "complete", "undo_done": "reopen"}.get(act, act)
    if act not in BULK_ACTIONS:
        raise ActionError("For many records at once I can: " + ", ".join(BULK_ACTIONS) + ".")
    _need(f"{perm}.delete" if act == "delete" else f"{perm}.update", f"{'delete' if act == 'delete' else 'change'} {w}s")
    rows_ = _bulk_rows(w, list(records or []), task_view)
    if not rows_:
        raise ActionError("Nothing matches, so nothing would change.")
    if len(rows_) > MAX_BULK:
        raise ActionError(f"That's more than {MAX_BULK} at once. Narrow it down.")
    ids = [str(r.id) for r in rows_]
    bulk = f"/api/v1/{path}/bulk"
    ops, undo, changes, warning = [], [], [], None
    if act == "assign":
        if not owner_field:
            raise ActionError(f"{w.title()}s don't have an owner to change.")
        u = find_member(value)
        changes.append(change("owner", "New owner", None, str(u.id), input="select", display_from="(various)", display_to=u.name, options=_member_options()))
        ops.append({"method": "POST", "path": bulk, "body": {"ids": ids, "action": "assign", "value": "{{owner}}"}})
        undo = [{"method": "PATCH", "path": f"/api/v1/{path}/{r.id}", "body": {owner_field: str(getattr(r, owner_field)) if getattr(r, owner_field) else None}} for r in rows_]
    elif act in ("add_tags", "remove_tags"):
        if not hasattr(rows_[0], "tags"):
            raise ActionError(f"{w.title()}s don't have tags.")
        vals = [str(t).strip()[:40] for t in (value if isinstance(value, list) else str(value or "").split(",")) if str(t).strip()]
        if not vals:
            raise ActionError("Which tags?")
        changes.append(change(act, "Add tags" if act == "add_tags" else "Remove tags", None, ", ".join(vals), input="readonly"))
        ops.append({"method": "POST", "path": bulk, "body": {"ids": ids, "action": act, "value": vals}})
        undo = [{"method": "POST", "path": bulk, "body": {"ids": ids, "action": "remove_tags" if act == "add_tags" else "add_tags", "value": vals}}]
    elif act == "delete":
        ops.append({"method": "POST", "path": bulk, "body": {"ids": ids, "action": "delete"}})
        changes.append(change("delete", "Delete", None, f"{len(ids)} {w}{'s' if len(ids) != 1 else ''}", input="readonly"))
        warning, undo = f"This deletes {len(ids)} {w}{'s' if len(ids) != 1 else ''}. It can't be undone here.", None
    elif act in ("complete", "reopen"):
        if w != "task":
            raise ActionError("Only tasks can be marked done or reopened together.")
        new = "completed" if act == "complete" else "todo"
        changes.append(change("status", "Status", None, "Done" if new == "completed" else "To do", input="readonly"))
        ops = [{"method": "PATCH", "path": f"/api/v1/tasks/{r.id}", "body": {"status": new}} for r in rows_ if r.status != new]
        undo = [{"method": "PATCH", "path": f"/api/v1/tasks/{r.id}", "body": {"status": r.status}} for r in rows_ if r.status != new]
        if not ops:
            raise ActionError("They're all already " + ("done." if new == "completed" else "open."))
    elif act == "priority":
        if w not in ("deal", "task"):
            raise ActionError("Priority is set on deals and tasks.")
        p = str(value or "").strip().lower()
        if p not in ("low", "medium", "high", "urgent"):
            raise ActionError("Priority is low, medium, high or urgent.")
        changes.append(change("priority", "Priority", None, p, input="readonly"))
        if w == "deal":
            ops.append({"method": "POST", "path": bulk, "body": {"ids": ids, "action": "set", "value": {"priority": p}}})
        else:
            ops = [{"method": "PATCH", "path": f"/api/v1/tasks/{r.id}", "body": {"priority": p}} for r in rows_]
        undo = [{"method": "PATCH", "path": f"/api/v1/{path}/{r.id}", "body": {"priority": r.priority}} for r in rows_]
    elif act == "status":
        if w == "lead":
            key = status_key(value)
            changes.append(change("status", "Status", None, key, input="readonly"))
            ops.append({"method": "POST", "path": bulk, "body": {"ids": ids, "action": "set", "value": {"status": key}}})
            undo = [{"method": "PATCH", "path": f"/api/v1/leads/{r.id}", "body": {"status": r.status}} for r in rows_]
        elif w == "flat":
            s = str(value or "").strip().lower().replace(" ", "_")
            from app.services import inventory

            if s not in inventory.STATUSES:
                raise ActionError("A flat's status is one of: " + ", ".join(v["label"] for v in inventory.STATUSES.values()) + ".")
            changes.append(change("status", "Status", None, s.replace("_", " "), input="readonly"))
            ops.append({"method": "POST", "path": bulk, "body": {"ids": ids, "action": "set", "value": {"status": s}}})
            undo = [{"method": "PATCH", "path": f"/api/v1/units/{r.id}", "body": {"status": r.status}} for r in rows_]
        else:
            raise ActionError("Status is changed together on leads and flats. For deals, move them one by one (propose_update_deal).")
    items = [{"id": str(r.id), "name": _name(r)} for r in rows_]
    return _add(proposal(f"bulk_{w}", f"{act.replace('_', ' ').capitalize()}: {len(rows_)} {w}{'s' if len(rows_) != 1 else ''}", changes=changes, ops=ops,
                         undo=undo or None, items=items, warning=warning))


# ---- notifications -------------------------------------------------------------------------------------------------------------

def propose_mark_notifications_read(notifications: list[str] | None = None) -> dict:
    """Mark the user's own notifications as read: all of them, or the ones given (ids from crm_lookup what=notifications)."""
    from app.models import Notification

    q = db.session.query(Notification).filter(Notification.workspace_id == g.workspace.id, Notification.user_id == g.user.id, Notification.read_at.is_(None))
    ids = [_uuid(x) for x in notifications or [] if _uuid(x)]
    if ids:
        rows = q.filter(Notification.id.in_(ids)).all()
        if not rows:
            raise ActionError("Those notifications are already read.")
        ops = [{"method": "POST", "path": f"/api/v1/notifications/{n.id}/read", "body": {}} for n in rows]
        n = len(rows)
    else:
        n = q.count()
        if not n:
            raise ActionError("You have no unread notifications.")
        ops = [{"method": "POST", "path": "/api/v1/notifications/read-all", "body": {}}]
    return _add(proposal("notifications_read", f"Mark {n} notification{'s' if n != 1 else ''} as read", ops=ops,
                         changes=[change("count", "Unread", None, None, input="readonly", display_to=f"{n} → 0" if not ids else f"{n} fewer")]))


# ---- notes and call logs --------------------------------------------------------------------------------------------------------

def _find_note(ref, record=None):
    from app.models import Note

    q = db.session.query(Note).filter(Note.workspace_id == g.workspace.id, Note.deleted_at.is_(None))
    if record:
        fk, row = record_ref(record)
        q = q.filter(getattr(Note, fk) == row.id)
    rid = _uuid(ref)
    if rid:
        n = q.filter(Note.id == rid).first()
    elif ref:
        n = q.filter(func.lower(Note.body).like(f"%{str(ref).lower()}%")).order_by(Note.created_at.desc()).first()
    else:
        n = q.order_by(Note.created_at.desc()).first()
    if n is None:
        raise ActionError("I couldn't find that note. Tell me a few words from it, or whose note it is.")
    return n


def propose_edit_note(note: str | None = None, text: str | None = None, pinned: bool | None = None, record: dict | str | None = None) -> dict:
    """Change a note's text, or pin / unpin it. note: a few words from it or its id; record: whose note (the latest one)."""
    n = _find_note(note, record)
    _need("notes.update", "edit notes")
    body, undo, rows = {}, {}, []
    if text is not None and str(text).strip() and str(text).strip() != n.body:
        body["body"], undo["body"] = "{{body}}", n.body
        rows.append(change("body", "Note", n.body, str(text).strip(), input="textarea"))
    if pinned is not None and bool(pinned) != bool(n.pinned):
        body["pinned"], undo["pinned"] = bool(pinned), bool(n.pinned)
        rows.append(_diff("pinned", "Pinned", "Yes" if n.pinned else "No", "Yes" if pinned else "No"))
    if not body:
        raise ActionError("What should change in the note: its text, or pinning it?")
    if "{{" in (n.body or "") and "body" in undo:
        undo = {}
    return _add(proposal("update_note", "Edit a note", changes=rows, ops=[{"method": "PATCH", "path": f"/api/v1/notes/{n.id}", "body": body}],
                         undo=[{"method": "PATCH", "path": f"/api/v1/notes/{n.id}", "body": undo}] if undo else None))


def _find_call(record, call: str | None = None):
    from app.models import Call

    q = db.session.query(Call).filter(Call.workspace_id == g.workspace.id, Call.deleted_at.is_(None))
    rid = _uuid(call)
    if rid:
        c = q.filter(Call.id == rid).first()
    else:
        fk, row = record_ref(record)
        if not fk:
            raise ActionError("Whose call? Name the lead, client or deal.")
        c = q.filter(getattr(Call, fk) == row.id).order_by(func.coalesce(Call.occurred_at, Call.created_at).desc()).first()
    if c is None:
        raise ActionError("I couldn't find a call log for them.")
    return c


def propose_update_call(record: dict | str | None = None, outcome: str | None = None, notes: str | None = None, duration_minutes: float | None = None,
                        call: str | None = None) -> dict:
    """Fix the latest call log of a lead / client / deal (or one by id): outcome, notes or how long it took."""
    _need("meetings.update", "edit call logs")
    from app.services.ai.actions import CALL_OUTCOMES

    c = _find_call(record, call)
    body, undo, rows = {}, {}, []
    if outcome:
        o = str(outcome).strip().lower().replace(" ", "_").replace("-", "_")
        o = {"answered": "connected", "picked": "connected", "not_picked": "no_answer", "busy": "no_answer", "callback": "follow_up_required",
             "follow_up": "follow_up_required"}.get(o, o)
        if o not in dict(CALL_OUTCOMES):
            raise ActionError("Outcome is one of: " + ", ".join(lbl for _, lbl in CALL_OUTCOMES) + ".")
        if o != c.outcome:
            body["outcome"], undo["outcome"] = "{{outcome}}", c.outcome
            rows.append(change("outcome", "Outcome", c.outcome, o, input="select", options=CALL_OUTCOMES, display_from=dict(CALL_OUTCOMES).get(c.outcome),
                               display_to=dict(CALL_OUTCOMES)[o]))
    if notes is not None and str(notes).strip() != (c.notes or ""):
        body["notes"], undo["notes"] = "{{notes}}", c.notes
        rows.append(change("notes", "Notes", c.notes, str(notes).strip(), input="textarea"))
    if duration_minutes is not None:
        secs = int(float(duration_minutes) * 60)
        body["duration_seconds"], undo["duration_seconds"] = secs, c.duration_seconds
        rows.append(_diff("duration", "Length", f"{(c.duration_seconds or 0) // 60} min", f"{secs // 60} min"))
    if not body:
        raise ActionError("What should change on the call log: the outcome, notes or length?")
    when = when_label(c.occurred_at or c.created_at)
    return _add(proposal("update_call", f"Fix the call log from {when}", changes=rows, ops=[{"method": "PATCH", "path": f"/api/v1/calls/{c.id}", "body": body}],
                         undo=[{"method": "PATCH", "path": f"/api/v1/calls/{c.id}", "body": undo}]))


# ---- email templates and scheduled emails ---------------------------------------------------------------------------------------

def find_email_template(ref):
    from app.models import EmailTemplate

    q = db.session.query(EmailTemplate).filter(EmailTemplate.workspace_id == g.workspace.id)
    rid = _uuid(ref)
    t = q.filter(EmailTemplate.id == rid).first() if rid else (q.filter(EmailTemplate.name.ilike(str(ref or "").strip())).first()
                                                             or q.filter(EmailTemplate.name.ilike(f"%{str(ref or '').strip()}%")).first())
    if t is None:
        raise ActionError(f"There's no email template called “{ref}”. Look them up with crm_lookup what=email_templates.")
    return t


def propose_manage_email_template(action: str, template: str | None = None, name: str | None = None, subject: str | None = None, body: str | None = None) -> dict:
    """Saved email templates: add, edit (name, subject, message) or delete. Merge fields like {first_name} are filled when sent."""
    act = str(action or "").strip().lower()
    base = "/api/v1/emails/templates"
    if act in ("add", "create", "new"):
        _need("emails.create", "add email templates")
        if not (name and subject and body):
            raise ActionError("An email template needs a name, a subject and the message.")
        rows = [change("name", "Name", None, str(name).strip()[:120]), change("subject", "Subject", None, str(subject).strip()[:300]),
                change("body", "Message", None, str(body).strip(), input="textarea")]
        return _add(proposal("add_email_template", f"Save the email template {rows[0]['to']}", changes=rows, url="/app/settings/email",
                             ops=[{"method": "POST", "path": base, "body": {"name": "{{name}}", "subject": "{{subject}}", "body": "{{body}}"}}],
                             undo=[{"method": "DELETE", "path": base + "/{{result.0.id}}"}]))
    t = find_email_template(template or name)
    path = f"{base}/{t.id}"
    if act in ("edit", "update", "change", "rename"):
        _need("emails.update", "change email templates")
        new = {"name": (name if act == "rename" or (name and template) else None) or t.name, "subject": subject or t.subject, "body": body or t.body}
        rows = [change(k, lbl, getattr(t, k), new[k], input="textarea" if k == "body" else "text") for k, lbl in (("name", "Name"), ("subject", "Subject"), ("body", "Message"))
                if new[k] != getattr(t, k)]
        if not rows:
            raise ActionError("Nothing would change in that template.")
        payload = {k: ("{{%s}}" % k if any(r["key"] == k for r in rows) else new[k]) for k in ("name", "subject", "body")}
        return _add(proposal("update_email_template", f"Change the email template {t.name}", changes=rows, ops=[{"method": "PATCH", "path": path, "body": payload}],
                             undo=[{"method": "PATCH", "path": path, "body": {"name": t.name, "subject": t.subject, "body": t.body}}]))
    if act in ("delete", "remove"):
        _need("emails.delete", "delete email templates")
        return _add(proposal("delete_email_template", f"Delete the email template {t.name}", changes=[change("name", "Template", None, t.name, input="readonly")],
                             warning="This can't be undone.", ops=[{"method": "DELETE", "path": path}]))
    raise ActionError("For email templates I can add, edit or delete one.")


def propose_cancel_email(record: dict | str | None = None, email: str | None = None) -> dict:
    """Cancel an email that is scheduled and not sent yet (the next one for a lead / client, or one by id)."""
    _need("emails.update", "cancel emails")
    from app.models import Email

    q = db.session.query(Email).filter(Email.workspace_id == g.workspace.id, Email.deleted_at.is_(None), Email.status == "scheduled")
    rid = _uuid(email)
    if rid:
        e = q.filter(Email.id == rid).first()
    else:
        fk, row = record_ref(record) if record else ("", None)
        if fk:
            q = q.filter(getattr(Email, fk) == row.id)
        else:
            q = q.filter(Email.user_id == g.user.id)
        e = q.order_by(Email.scheduled_at).first()
    if e is None:
        raise ActionError("There's no scheduled email to cancel.")
    return _add(proposal("cancel_email", f"Cancel the email “{e.subject}”", changes=[change("subject", "Email", None, e.subject, input="readonly"),
                                                                                  change("when", "Was going at", None, when_label(e.scheduled_at), input="readonly")],
                         warning="It won't be sent. To send it later, write it again.", ops=[{"method": "POST", "path": f"/api/v1/emails/{e.id}/cancel", "body": {}}]))


# ---- meetings (not site visits) ------------------------------------------------------------------------------------------------

def propose_schedule_meeting(title: str, starts_at: str, duration_minutes: int = 60, record: dict | str | None = None, location: str | None = None,
                             meeting_url: str | None = None, description: str | None = None) -> dict:
    """A meeting in the calendar (office meeting, video call, builder meeting). Site visits use propose_schedule_visit."""
    _need("meetings.create", "schedule meetings")
    if not title or not str(title).strip():
        raise ActionError("What is the meeting about?")
    start = parse_when(starts_at)
    if start is None:
        raise ActionError("When is the meeting?")
    end = start + dt.timedelta(minutes=max(5, min(int(duration_minutes or 60), 600)))
    body = {"title": "{{title}}", "starts_at": "{{starts_at}}", "ends_at": end.isoformat(), "kind": "meeting", "location": location, "meeting_url": meeting_url,
            "description": description}
    rows = [change("title", "Meeting", None, str(title).strip()[:240]), change("starts_at", "When", None, start, input="datetime", display_to=when_label(start)),
            change("length", "Length", None, f"{int((end - start).total_seconds() // 60)} minutes", input="readonly")]
    rec = None
    if record:
        if isinstance(record, dict) and str(record.get("type")) in ("builder", "company"):
            c = find_builder(record)
            body["company_id"], rec = str(c.id), {"type": "company", "id": str(c.id), "name": c.name, "url": f"/app/companies/{c.id}"}
        else:
            fk, row = record_ref(record)
            body[fk] = str(row.id)
            rec = {"type": fk[:-3], "id": str(row.id), "name": row.name}
        rows.append(change("with", "With", None, rec["name"], input="readonly"))
    if location:
        rows.append(change("where", "Where", None, location, input="readonly"))
    if meeting_url:
        rows.append(change("link", "Video link", None, meeting_url, input="readonly"))
    return _add(proposal("schedule_meeting", f"Meeting: {rows[0]['to']}", record=rec, changes=rows, url="/app/calendar",
                         ops=[{"method": "POST", "path": "/api/v1/meetings", "body": {k: v for k, v in body.items() if v is not None}}],
                         undo=[{"method": "DELETE", "path": "/api/v1/meetings/{{result.0.id}}"}]))


def propose_update_meeting(meeting: str, action: str = "reschedule", starts_at: str | None = None, notes: str | None = None) -> dict:
    """Reschedule, cancel or mark done a meeting (found by its title, or the next one with a lead / client / builder)."""
    _need("meetings.update", "change meetings")
    from app.models import Meeting

    q = db.session.query(Meeting).filter(Meeting.workspace_id == g.workspace.id, Meeting.deleted_at.is_(None), Meeting.kind == "meeting")
    rid = _uuid(meeting)
    m = q.filter(Meeting.id == rid).first() if rid else (q.filter(Meeting.title.ilike(f"%{str(meeting).strip()}%"), Meeting.status == "scheduled").order_by(Meeting.starts_at).first()
                                                       or q.filter(Meeting.title.ilike(f"%{str(meeting).strip()}%")).order_by(Meeting.starts_at.desc()).first())
    if m is None:
        raise ActionError(f"I couldn't find a meeting called “{meeting}”. For a site visit use propose_update_visit.")
    act = str(action or "").strip().lower()
    path = f"/api/v1/meetings/{m.id}"
    before = {"starts_at": _jsonable(m.starts_at), "ends_at": _jsonable(m.ends_at), "status": m.status, "summary": m.summary}
    if act in ("reschedule", "move"):
        new = parse_when(starts_at)
        if new is None:
            raise ActionError("To when?")
        body = {"starts_at": "{{starts_at}}", "ends_at": (new + (m.ends_at - m.starts_at)).isoformat()}
        rows = [change("starts_at", "When", m.starts_at, new, input="datetime", display_from=when_label(m.starts_at), display_to=when_label(new))]
        title = f"Move the meeting {m.title}"
    elif act in ("cancel", "cancelled"):
        body, rows, title = {"status": "canceled"}, [_diff("status", "Status", m.status, "canceled")], f"Cancel the meeting {m.title}"
    elif act in ("done", "complete", "completed"):
        body, rows, title = {"status": "completed"}, [_diff("status", "Status", m.status, "completed")], f"Mark the meeting {m.title} as done"
        if notes:
            body["summary"] = "{{summary}}"
            rows.append(change("summary", "What happened", m.summary, str(notes).strip(), input="textarea"))
    else:
        raise ActionError("A meeting can be rescheduled, cancelled or marked as done.")
    return _add(proposal("update_meeting", title, changes=rows, ops=[{"method": "PATCH", "path": path, "body": body}],
                         undo=[{"method": "PATCH", "path": path, "body": {k: before[k] for k in body if k in before}}]))


# ---- towers and the project cover ----------------------------------------------------------------------------------------------

def _tower(p, ref):
    from app.models import Tower

    rows = db.session.query(Tower).filter(Tower.project_id == p.id).all()
    s = str(ref or "").strip().lower()
    t = next((x for x in rows if s in (str(x.id), x.name.lower(), f"tower {x.name.lower()}", x.name.lower().removeprefix("tower ").strip())), None)
    if t is None:
        raise ActionError(f"{p.name} has no tower “{ref}”. Towers: " + (", ".join(x.name for x in rows) or "none") + ".")
    return t


def propose_update_tower(project: str, tower: str, name: str | None = None, status: str | None = None, delete: bool = False) -> dict:
    """Rename a tower, set its status (active, upcoming, completed), or delete it with its flats."""
    p = find_project(project)
    t = _tower(p, tower)
    path = f"/api/v1/projects/{p.id}/towers/{t.id}"
    rec = {"type": "project", "id": str(p.id), "name": p.name, "url": f"/app/projects/{p.id}?tower={t.id}"}
    if delete:
        _need("projects.delete", "delete towers")
        n = db.session.query(func.count(Unit.id)).filter(Unit.tower_id == t.id, Unit.deleted_at.is_(None)).scalar()
        return _add(proposal("delete_tower", f"Delete tower {t.name} of {p.name}", record=rec, changes=[change("tower", "Tower", None, f"{t.name} ({n} flats)", input="readonly")],
                             warning=f"Its {n} flat{'s' if n != 1 else ''} are deleted too. This can't be undone.", ops=[{"method": "DELETE", "path": path}]))
    _need("projects.update", "change towers")
    body, undo, rows = {}, {}, []
    if name and name.strip() != t.name:
        body["name"], undo["name"] = "{{name}}", t.name
        rows.append(change("name", "Tower name", t.name, name.strip()[:80]))
    if status:
        s = str(status).strip().lower()
        s = {"ready": "completed", "done": "completed", "ongoing": "active", "under_construction": "active", "launching": "upcoming"}.get(s, s)
        if s not in ("active", "upcoming", "completed"):
            raise ActionError("A tower is active, upcoming or completed.")
        if s != t.status:
            body["status"], undo["status"] = s, t.status
            rows.append(_diff("status", "Status", t.status, s))
    if not body:
        raise ActionError("What should change on the tower: its name or status? Or should I delete it?")
    return _add(proposal("update_tower", f"Change tower {t.name} of {p.name}", record=rec, changes=rows, ops=[{"method": "PATCH", "path": path, "body": body}],
                         undo=[{"method": "PATCH", "path": path, "body": undo}]))


def propose_set_project_cover(project: str, photo: str | None = None) -> dict:
    """Make one of a project's photos (already in the CRM) its cover. photo: a few letters of the file name; default the newest photo."""
    _need("projects.update", "change projects")
    p = find_project(project)
    f = find_document(p.id, "photo", "IMAGE", photo)
    first = db.session.query(FileAsset).filter(FileAsset.project_id == p.id, FileAsset.unit_id.is_(None), FileAsset.deleted_at.is_(None),
                                               FileAsset.doc_kind == "photo").order_by(FileAsset.created_at).first()
    if first is not None and first.id == f.id:
        raise ActionError(f"{f.filename} is already the cover of {p.name}.")
    path = f"/api/v1/projects/{p.id}/cover"
    return _add(proposal("set_project_cover", f"Make {f.filename} the cover of {p.name}", record={"type": "project", "id": str(p.id), "name": p.name, "url": f"/app/projects/{p.id}"},
                         changes=[_diff("cover", "Cover photo", first.filename if first else "None", f.filename)],
                         ops=[{"method": "POST", "path": path, "body": {"file_id": str(f.id)}}],
                         undo=[{"method": "POST", "path": path, "body": {"file_id": str(first.id)}}] if first else None))


# ---- training ------------------------------------------------------------------------------------------------------------------

def propose_training_reminder(person: str) -> dict:
    """Owner only: nudge a teammate to finish their CRM training (at most once an hour each)."""
    if g.member.role.key != "owner":
        raise ActionError("Only the owner can remind people about training.")
    u = find_member(person)
    if u.id == g.user.id:
        raise ActionError("That's you. Open Training to carry on.")
    return _add(proposal("training_reminder", f"Remind {u.name} to finish their training", changes=[change("who", "Who", None, u.name, input="readonly")],
                         description="They get a notification with how many tutorials are left.", url="/app/settings/training",
                         ops=[{"method": "POST", "path": f"/api/v1/training/team/{u.id}/remind", "body": {}}]))


# ---- integrations ---------------------------------------------------------------------------------------------------------------

def propose_integration_action(integration: str, action: str) -> dict:
    """Pull new leads now (sync) or disconnect a connected integration. Connecting needs passwords or keys, typed on the Integrations page."""
    _need("integrations.manage", "manage integrations")
    from app.services import integrations as svc

    s = str(integration or "").strip().lower()
    key = next((k for k, m in svc.CATALOG.items() if s in (k, m["name"].lower()) or k.replace("_", " ") == s), None) or \
        next((k for k, m in svc.CATALOG.items() if s and (s in m["name"].lower() or s in k)), None)
    if key is None:
        raise ActionError("Integrations: " + ", ".join(m["name"] for m in svc.CATALOG.values()) + ".")
    meta = svc.CATALOG[key]
    i = svc.get(g.workspace.id, key, g.user.id)
    act = str(action or "").strip().lower()
    if act in ("sync", "pull", "refresh", "import", "fetch"):
        if i is None or i.status not in ("connected", "error"):
            raise ActionError(f"{meta['name']} isn't connected. Connecting needs its login, typed on the Integrations page (propose_navigation /app/integrations).")
        return _add(proposal("sync_integration", f"Pull from {meta['name']} now", changes=[change("what", "Integration", None, meta["name"], input="readonly")],
                             description="New leads come in now instead of at the next automatic pull.", url="/app/integrations",
                             ops=[{"method": "POST", "path": f"/api/v1/integrations/{key}/sync", "body": {}}]))
    if act in ("disconnect", "remove", "turn_off", "off"):
        if i is None or i.status == "not_connected":
            raise ActionError(f"{meta['name']} isn't connected.")
        return _add(proposal("disconnect_integration", f"Disconnect {meta['name']}", changes=[change("what", "Integration", None, meta["name"], input="readonly")],
                             warning="It stops working straight away, and its saved login is removed. Connecting again needs the login typed on the Integrations page.",
                             url="/app/integrations", ops=[{"method": "POST", "path": f"/api/v1/integrations/{key}/disconnect", "body": {}}]))
    raise ActionError("For an integration I can sync it now or disconnect it. Connecting needs its login, typed on the Integrations page.")


PROPOSERS = {"propose_create_builder": propose_create_builder, "propose_update_builder": propose_update_builder,
             "propose_save_whatsapp_template": propose_save_whatsapp_template, "propose_whatsapp_template_action": propose_whatsapp_template_action,
             "propose_save_whatsapp_automation": propose_save_whatsapp_automation, "propose_whatsapp_automation_action": propose_whatsapp_automation_action,
             "propose_download": propose_download, "propose_bulk_update": propose_bulk_update, "propose_mark_notifications_read": propose_mark_notifications_read,
             "propose_edit_note": propose_edit_note, "propose_update_call": propose_update_call, "propose_manage_email_template": propose_manage_email_template,
             "propose_cancel_email": propose_cancel_email, "propose_schedule_meeting": propose_schedule_meeting, "propose_update_meeting": propose_update_meeting,
             "propose_update_tower": propose_update_tower, "propose_set_project_cover": propose_set_project_cover, "propose_training_reminder": propose_training_reminder,
             "propose_integration_action": propose_integration_action}

_S = {"type": "string"}
_A = {"type": "array", "items": _S}
_REC = {"type": "object", "description": "{type: lead (clients too) | contact (a flat owner) | deal | builder, id or name}",
        "properties": {"type": {"type": "string", "enum": ["lead", "contact", "deal", "builder"]}, "id": _S, "name": _S}}
_BUILDER = {"type": "object", "description": "Builder fields: " + ", ".join(BUILDER_FIELDS) + " (owner: teammate name; tags: list)."}
_STEP = {"type": "object", "properties": {"name": _S, "text": _S, "answers": {"type": "array", "items": {"type": "object", "properties": {"label": _S, "next": _S}}},
                                          "actions": {"type": "array", "items": {"type": "object", "properties": {"type": {"type": "string", "enum": ["handover", "notify", "tag", "status"]},
                                                                                                                  "tag": _S, "status": _S}}},
                                          "followup": {"type": "object", "properties": {"after_hours": {"type": "integer"}, "text": _S}}}}
SPECS: list[dict] = [
    {"name": "propose_create_builder", "description": "Add a builder (developer company, the Builders list).", "input_schema": {"type": "object", "properties": {"fields": _BUILDER},
                                                                                                                              "required": ["fields"]}},
    {"name": "propose_update_builder", "description": "Change a builder's details.", "input_schema": {"type": "object", "properties": {"builder": _S, "changes": _BUILDER},
                                                                                                    "required": ["builder", "changes"]}},
    {"name": "propose_save_whatsapp_template",
     "description": "Owner only: write a WhatsApp template (or change a draft/rejected one with template=its name) and send it to Meta for approval (submit=false keeps a draft). "
                    "Blanks are {{1}}, {{2}}… in order, never first or last, each with a sample in examples. category MARKETING (offers) or UTILITY (updates asked for). "
                    "A photo or PDF at the top comes from a project's documents already in the CRM (header_project + header_kind). Buttons: reply, link (url) or call (phone).",
     "input_schema": {"type": "object", "properties": {"body": _S, "name": _S, "category": {"type": "string", "enum": ["MARKETING", "UTILITY"]}, "language": _S,
                                                       "examples": _A, "header_type": {"type": "string", "enum": ["TEXT", "IMAGE", "DOCUMENT"]}, "header_text": _S,
                                                       "header_project": _S, "header_kind": {"type": "string", "enum": ["photo", "brochure", "price_list", "floor_plan", "other"]},
                                                       "footer": _S, "buttons": {"type": "array", "items": {"type": "object", "properties": {
                                                           "type": {"type": "string", "enum": ["reply", "link", "call"]}, "text": _S, "url": _S, "phone": _S}}},
                                                       "submit": {"type": "boolean"}, "template": _S}, "required": ["body"]}},
    {"name": "propose_whatsapp_template_action", "description": "Owner only: submit a WhatsApp template to Meta for approval, copy it (to change an approved one) or delete it.",
     "input_schema": {"type": "object", "properties": {"template": _S, "action": {"type": "string", "enum": ["submit", "copy", "delete"]}}, "required": ["template", "action"]}},
    {"name": "propose_save_whatsapp_automation",
     "description": "Owner only: build a WhatsApp Automation (tap-to-answer chat run by campaigns), or replace an existing one's steps (automation=its name). "
                    "Steps in order; the first is the opening message, whose answers must match the campaign template's reply buttons. Each answer's next is another step's name "
                    "(or none to end). Actions on a step: handover (rep takes over), notify (alert the rep), tag (tag), status (lead status). Answers up to 20 characters.",
     "input_schema": {"type": "object", "properties": {"steps": {"type": "array", "items": _STEP}, "name": _S, "automation": _S}, "required": ["steps"]}},
    {"name": "propose_whatsapp_automation_action", "description": "Owner only: copy, rename or delete a WhatsApp Automation.",
     "input_schema": {"type": "object", "properties": {"automation": _S, "action": {"type": "string", "enum": ["copy", "rename", "delete"]}, "name": _S},
                      "required": ["automation", "action"]}},
    {"name": "propose_download", "description": "Download a file to this device: a list as CSV (" + ", ".join(sorted(EXPORTS)) + "), everything (ZIP), a report (report + days, "
                                                "format csv or pdf), attendance (the month's register, month YYYY-MM), flat_comparison (flats) or society_comparison (projects) PDF.",
     "input_schema": {"type": "object", "properties": {"what": {"type": "string", "enum": DOWNLOADS}, "report": _S, "days": {"type": "integer"}, "format": {"type": "string", "enum": ["csv", "pdf"]},
                                                       "month": _S, "flats": _A, "projects": _A, "title": _S, "client_name": _S}, "required": ["what"]}},
    {"name": "propose_bulk_update", "description": "Change many records of one kind at once (leads, clients, builders, deals, tasks, notes, visits, projects, flats): "
                                                   "assign (value: teammate), add_tags / remove_tags (value: list), delete, complete / reopen (tasks), priority (deals, tasks), "
                                                   "status (leads, flats). records: their names or ids; for tasks task_view overdue|today picks your own.",
     "input_schema": {"type": "object", "properties": {"what": {"type": "string", "enum": ["lead", "client", "builder", "deal", "task", "note", "visit", "project", "flat"]},
                                                       "action": {"type": "string", "enum": list(BULK_ACTIONS)}, "records": _A, "value": {},
                                                       "task_view": {"type": "string", "enum": ["overdue", "today"]}}, "required": ["what", "action"]}},
    {"name": "propose_mark_notifications_read", "description": "Mark the user's notifications as read: all, or the given ids.",
     "input_schema": {"type": "object", "properties": {"notifications": _A}}},
    {"name": "propose_edit_note", "description": "Change a note's text, or pin/unpin it. note: words from it or its id; record: whose (their latest note).",
     "input_schema": {"type": "object", "properties": {"note": _S, "text": _S, "pinned": {"type": "boolean"}, "record": _REC}}},
    {"name": "propose_update_call", "description": "Fix a call log (the latest one with a lead/client/deal, or call id): outcome, notes, duration_minutes.",
     "input_schema": {"type": "object", "properties": {"record": _REC, "outcome": {"type": "string", "enum": ["connected", "no_answer", "follow_up_required", "interested", "not_interested"]},
                                                       "notes": _S, "duration_minutes": {"type": "number"}, "call": _S}}},
    {"name": "propose_manage_email_template", "description": "Saved email templates: add (name, subject, body), edit or delete (template = its name).",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["add", "edit", "delete"]}, "template": _S, "name": _S, "subject": _S, "body": _S},
                      "required": ["action"]}},
    {"name": "propose_cancel_email", "description": "Cancel a scheduled email that hasn't gone yet (the next one to a lead/client, or by email id).",
     "input_schema": {"type": "object", "properties": {"record": _REC, "email": _S}}},
    {"name": "propose_schedule_meeting", "description": "Put a meeting in the calendar (not a site visit): office meeting, video call, builder meeting, with an optional lead/client/deal/builder.",
     "input_schema": {"type": "object", "properties": {"title": _S, "starts_at": _S, "duration_minutes": {"type": "integer"}, "record": _REC, "location": _S, "meeting_url": _S,
                                                       "description": _S}, "required": ["title", "starts_at"]}},
    {"name": "propose_update_meeting", "description": "Reschedule, cancel or mark done a meeting (not a site visit), found by its title.",
     "input_schema": {"type": "object", "properties": {"meeting": _S, "action": {"type": "string", "enum": ["reschedule", "cancel", "done"]}, "starts_at": _S, "notes": _S},
                      "required": ["meeting"]}},
    {"name": "propose_update_tower", "description": "Rename a tower, set its status (active, upcoming, completed) or delete it (delete=true, with its flats).",
     "input_schema": {"type": "object", "properties": {"project": _S, "tower": _S, "name": _S, "status": {"type": "string", "enum": ["active", "upcoming", "completed"]},
                                                       "delete": {"type": "boolean"}}, "required": ["project", "tower"]}},
    {"name": "propose_set_project_cover", "description": "Make one of a project's photos (already uploaded) its cover; photo = part of the file name, default the newest.",
     "input_schema": {"type": "object", "properties": {"project": _S, "photo": _S}, "required": ["project"]}},
    {"name": "propose_training_reminder", "description": "Owner only: remind a teammate to finish their CRM training.",
     "input_schema": {"type": "object", "properties": {"person": _S}, "required": ["person"]}},
    {"name": "propose_integration_action", "description": "Sync an integration now (e.g. pull new 99acres leads) or disconnect it. Connecting needs a login typed on the Integrations page.",
     "input_schema": {"type": "object", "properties": {"integration": _S, "action": {"type": "string", "enum": ["sync", "disconnect"]}}, "required": ["integration", "action"]}},
]

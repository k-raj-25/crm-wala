""""Do it for me" for WhatsApp campaigns (owner only, like the Campaigns page): make one with a template and an audience,
send or schedule it, pause, resume, cancel or delete it, see how campaigns did, and record a client's consent.

Same rules as actions.py: nothing is written here. Each tool returns a proposal of the Campaigns page's own API calls,
run by the browser as the signed-in person after Approve, so `campaigns.manage`, consent, quiet hours, the daily limit,
STOP handling and the audit log apply unchanged. Sending reaches many people and can't be taken back, so it always
waits for a tap, and the card says how many people will get it and roughly what it costs.
"""
from __future__ import annotations

import uuid

from flask import g

from app.extensions import db
from app.models import User, WhatsAppCampaign
from app.services.ai.actions import ActionError, _add, _need, _uuid, change, find_project, parse_when, proposal, record_ref, status_key, when_label

PAGE = "/app/campaigns"
BHKS = ["1 BHK", "2 BHK", "3 BHK", "4 BHK", "5+ BHK"]
INTENTS = ["buy", "rent", "invest", "sell", "lease"]
STATUS_LABELS = {"draft": "Draft", "scheduled": "Scheduled", "sending": "Sending", "paused": "Paused", "done": "Finished", "cancelled": "Cancelled"}


def _gate() -> None:
    _need("campaigns.manage", "run WhatsApp campaigns (only the owner can)")
    if "whatsapp_integration" not in (getattr(g, "features", None) or ()):
        raise ActionError("WhatsApp isn't included in this company's plan.")


def _list(v) -> list:
    if v in (None, ""):
        return []
    return v if isinstance(v, list) else [x.strip() for x in str(v).split(",") if x.strip()]


def _bhk(v) -> str:
    s = str(v).strip().lower().replace("bhk", "").strip()
    for b in BHKS:
        if s == b.lower().replace(" bhk", "") or s + "+" == b.lower().replace(" bhk", ""):
            return b
    raise ActionError(f"“{v}” isn't a BHK option. Options: " + ", ".join(BHKS) + ".")


def _owner_ids(names) -> list[str]:
    from app.services.ai.actions import find_member

    return [str(find_member(n).id) for n in _list(names)]


def build_audience(audience: dict | None) -> tuple[dict, list[dict]]:
    """The page's audience filters from plain words, and the card rows that describe them."""
    a = dict(audience or {})
    out: dict = {}
    rows: list[dict] = []
    ent = str(a.get("entity") or a.get("who") or "leads").strip().lower()
    out["entity"] = {"lead": "leads", "leads": "leads", "client": "leads", "clients": "leads", "flat owners": "contacts", "contacts": "contacts", "both": "both", "everyone": "both"}.get(ent)
    if not out["entity"]:
        raise ActionError("Send to leads, flat owners or both?")

    def add(key, label, values, shown=None):
        if values:
            out[key] = values
            rows.append(change(f"aud_{key}", label, None, shown or ", ".join(str(x) for x in values), input="readonly"))

    add("statuses", "Lead status", [status_key(s) for s in _list(a.get("statuses") or a.get("status") or ("client" if ent.startswith("client") else None))])
    add("sources", "Source", [str(s).strip().lower() for s in _list(a.get("sources") or a.get("source"))])
    ps = [find_project(p) for p in _list(a.get("projects") or a.get("project"))]
    add("project_ids", "Project they enquired about", [str(p.id) for p in ps], ", ".join(p.name for p in ps))
    add("areas", "Preferred area", [str(x) for x in _list(a.get("areas") or a.get("area"))])
    add("tags", "Tagged", [str(x).lower() for x in _list(a.get("tags") or a.get("tag"))])
    owners = _list(a.get("reps") or a.get("owners"))
    if owners:
        ids = _owner_ids(owners)
        names = dict(db.session.query(User.id, User.name).filter(User.id.in_([uuid.UUID(i) for i in ids])).all())
        add("owner_ids", "Rep", ids, ", ".join(names.get(uuid.UUID(i), "?") for i in ids))
    intents = [str(x).strip().lower() for x in _list(a.get("intents") or a.get("intent"))]
    for i in intents:
        if i not in INTENTS:
            raise ActionError("Looking to must be one of: " + ", ".join(INTENTS) + ".")
    add("intents", "Looking to", intents)
    add("bhks", "BHK", [_bhk(b) for b in _list(a.get("bhks") or a.get("bhk"))])
    for k, label in (("budget_min", "Budget from (₹)"), ("budget_max", "Budget up to (₹)"), ("created_days", "Came in the last (days)")):
        if a.get(k) not in (None, ""):
            try:
                v = float(str(a[k]).replace(",", ""))
            except ValueError as e:
                raise ActionError(f"{label} needs a number.") from e
            out[k] = int(v) if k == "created_days" else v
            rows.append(change(f"aud_{k}", label, None, out[k], input="readonly"))
    consent = str(a.get("consent") or "allowed").strip().lower()
    out["consent"] = "allowed_or_recent" if "recent" in consent or "wrote" in consent else "allowed"
    rows.append(change("aud_consent", "Who can get it", None, "Agreed to WhatsApp offers" + (" or wrote to us recently" if out["consent"] != "allowed" else ""), input="readonly"))
    return out, rows


def _template(name: str, language: str | None = None, media_ok: bool = False) -> dict:
    from app.services.ai.share_actions import _templates

    ts = [t for t in _templates() if t["name"] == str(name or "").strip() and (not language or t["language"] == language)]
    if not ts:
        raise ActionError(f"There's no approved template called “{name}”. Use list_whatsapp_templates to see them.")
    t = ts[0]
    if not t["supported"]:
        raise ActionError(f"The template {t['name']} needs header text or link values the CRM can't fill. Pick another one.")
    if t["header"] in ("IMAGE", "DOCUMENT") and not t["header_file_id"] and not media_ok:
        raise ActionError(f"The template {t['name']} shows a {'photo' if t['header'] == 'IMAGE' else 'PDF'} at the top. Name the project whose "
                          f"{'photo' if t['header'] == 'IMAGE' else 'brochure, price list or floor plan'} to use (header_project), or pick the file on the Campaigns page.")
    return t


def _params(t: dict, params) -> list[str]:
    from app.services import wa_campaigns as svc

    vals = [str(x).strip() for x in (params or [])]
    if len(vals) != int(t["body_params"]) or any(not v for v in vals):
        raise ActionError(f"The template {t['name']} has {t['body_params']} blank(s): " + (", ".join(t["param_names"]) or "none")
                          + ". Fill each, using fields like {{first_name}}, {{project}}, {{area}}, {{rep_name}} or {{company}} for each person's own details.")
    for v in vals:
        bad = [k for k in svc.placeholder_names(v) if k not in svc.PLACEHOLDERS]
        if bad:
            raise ActionError(f"{{{{{bad[0]}}}}} isn't a field. Use one of: " + ", ".join("{{" + k + "}}" for k in svc.PLACEHOLDERS) + ".")
    return vals


def _why_nobody(pv: dict) -> str:
    left = {k: v for k, v in (pv.get("excluded") or {}).items() if v}
    return (f" {pv.get('matched', 0)} match; left out: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in left.items()) + ".") if left else ""


def _money(v: float) -> str:
    from app.services.ai.actions import money

    return money(v) or money(0)


def propose_create_campaign(name: str, template: str, params: list[str] | None = None, audience: dict | None = None, send: str = "draft",
                            scheduled_at: str | None = None, language: str | None = None, automation: str | None = None, header_project: str | None = None,
                            header_kind: str | None = None) -> dict:
    """Make a WhatsApp campaign. send: draft (save only), now, or schedule (with scheduled_at). automation: a WhatsApp Automation
    that answers the template's reply buttons. header_project: the project whose photo / PDF goes at the top of a media template."""
    _gate()
    from app.services import whatsapp, wa_campaigns as svc

    t = _template(template, language, media_ok=bool(header_project))
    vals = _params(t, params)
    patch_extra: dict = {}
    extra_rows: list[dict] = []
    if header_project and t["header"] in ("IMAGE", "DOCUMENT"):
        from app.services.ai.workflow_actions import find_document

        f = find_document(header_project, header_kind, t["header"])
        patch_extra["header_file_id"] = str(f.id)
        extra_rows.append(change("header", "At the top", None, f.filename, input="readonly"))
    if automation:
        from app.services import wa_flows
        from app.services.ai.workflow_actions import find_flow

        fl = find_flow(automation)
        try:
            wa_flows.opening_buttons(fl.steps or [], t)
        except Exception as e:  # the page's own message about buttons that don't match
            raise ActionError(getattr(e, "message", str(e))) from e
        patch_extra["flow_id"] = str(fl.id)
        extra_rows.append(change("automation", "Replies handled by", None, f"WhatsApp Automation “{fl.name}”", input="readonly"))
    aud, aud_rows = build_audience(audience)
    pv = svc.preview(g.workspace, svc.clean_audience(aud, svc.settings_for(g.workspace)), t.get("category"))
    mode = str(send or "draft").strip().lower()
    mode = "schedule" if scheduled_at and mode != "draft" else ("now" if mode in ("now", "send", "send now", "launch", "start") else "schedule" if mode.startswith("sched") else "draft")
    when = parse_when(scheduled_at) if mode == "schedule" else None
    if mode == "schedule" and not when:
        raise ActionError("When should it go out?")
    if mode != "draft" and not pv["count"]:
        raise ActionError("Nobody in that audience can get it." + _why_nobody(pv) + " Only people who agreed to WhatsApp offers get campaigns. "
                          "Widen the filters, or save it as a draft.")
    sample = svc.fill(whatsapp._render(t["body"], t["param_names"], vals), svc.sample_context(g.workspace, g.user))
    rows = [change("name", "Campaign name", None, str(name or t["name"]).strip()[:120]),
            change("template", "Template", None, f"{t['name']} ({t['category'].title() if t.get('category') else 'template'})", input="readonly"),
            change("params", "Blanks", None, vals, input="readonly", display_to=" | ".join(vals) or "None"),
            change("sample", "Looks like", None, sample, input="readonly"), *extra_rows, *aud_rows,
            change("count", "Gets it", None, f"{pv['count']} people" + (f" (of {pv['matched']} matching)" if pv["matched"] != pv["count"] else "")
                   + (f", e.g. {', '.join(pv['sample'][:3])}" if pv["sample"] else ""), input="readonly")]
    if pv.get("cost"):
        rows.append(change("cost", "About", None, f"{_money(pv['cost'])} in WhatsApp charges" + (f", over {pv['days']} days (daily limit)" if pv["days"] > 1 else ""), input="readonly"))
    ops = [{"method": "POST", "path": "/api/v1/wa-campaigns/campaigns", "body": {"name": "{{name}}"}},
           {"method": "PATCH", "path": "/api/v1/wa-campaigns/campaigns/{{result.0.id}}", "body": {"template": {"name": t["name"], "language": t["language"]},
                                                                                                "params": "{{params}}", "audience": aud, **patch_extra}}]
    undo = None
    if mode == "draft":
        undo = [{"method": "DELETE", "path": "/api/v1/wa-campaigns/campaigns/{{result.0.id}}"}]
        desc, title = "Saved as a draft on the Campaigns page; nothing is sent.", f"Save the campaign {rows[0]['to']} as a draft"
        warning = None
    else:
        ops.append({"method": "POST", "path": "/api/v1/wa-campaigns/campaigns/{{result.0.id}}/launch", "body": {"scheduled_at": when.isoformat()} if when else {}})
        rows.append(change("when", "Sends", None, when_label(when) if when else "Now (outside quiet hours, within the daily limit)", input="readonly"))
        title = f"{'Schedule' if when else 'Send'} the campaign {rows[0]['to']} to {pv['count']} people"
        desc = "You can pause or cancel it on the Campaigns page while it sends."
        warning = f"This sends a WhatsApp message to {pv['count']} people. Sent messages can't be taken back."
    return _add(proposal("create_campaign", title, changes=rows, description=desc, warning=warning, url=PAGE, ops=ops, undo=undo,
                         extra={"open_result": PAGE + "/{{result.0.id}}"}))


def find_campaign(ref) -> WhatsAppCampaign:
    q = db.session.query(WhatsAppCampaign).filter(WhatsAppCampaign.workspace_id == g.workspace.id)
    cid = _uuid(ref)
    if cid:
        c = q.filter(WhatsAppCampaign.id == cid).first()
        if c:
            return c
        raise ActionError("That campaign doesn't exist.")
    s = str(ref or "").strip()
    if not s:
        raise ActionError("Which campaign?")
    rows = q.filter(WhatsAppCampaign.name.ilike(s)).all() or q.filter(WhatsAppCampaign.name.ilike(f"%{s}%")).order_by(WhatsAppCampaign.created_at.desc()).limit(6).all()
    if not rows:
        raise ActionError(f"There's no campaign called “{s}”. Use list_campaigns to see them.")
    if len(rows) > 1:
        raise ActionError("Several campaigns match: " + "; ".join(f"{c.name} ({STATUS_LABELS.get(c.status, c.status)}, id {c.id})" for c in rows) + ". Ask which one.")
    return rows[0]


ACTIONS = {"pause": (("sending", "scheduled"), "Pause"), "resume": (("paused",), "Resume"), "cancel": (("sending", "scheduled", "paused"), "Cancel"),
           "send": (("draft",), "Send"), "delete": (("draft", "cancelled", "done"), "Delete"), "copy": (None, "Copy"), "test": (("draft", "scheduled", "paused"), "Test")}


def propose_campaign_action(campaign: str, action: str, scheduled_at: str | None = None) -> dict:
    """Pause, resume, cancel, send (a draft, now or at scheduled_at), copy or delete a campaign."""
    _gate()
    from app.services import wa_campaigns as svc

    c = find_campaign(campaign)
    act = str(action or "").strip().lower()
    act = {"stop": "pause", "hold": "pause", "start": "resume", "continue": "resume", "launch": "send", "schedule": "send", "duplicate": "copy", "remove": "delete",
                                   "test_send": "test", "try": "test", "preview": "test"}.get(act, act)
    if act not in ACTIONS:
        raise ActionError("For a campaign I can pause, resume, cancel, send, copy, delete or test (send it to your own WhatsApp first).")
    allowed, verb = ACTIONS[act]
    if allowed and c.status not in allowed:
        raise ActionError(f"“{c.name}” is {STATUS_LABELS.get(c.status, c.status).lower()}, so it can't be {verb.lower()}{'d' if verb.endswith('e') else 'ed'} now.")
    base = f"/api/v1/wa-campaigns/campaigns/{c.id}"
    rows = [change("campaign", "Campaign", None, f"{c.name} ({STATUS_LABELS.get(c.status, c.status)})", input="readonly")]
    warning, undo, desc = None, None, None
    if act == "send":
        try:
            svc.check_ready(c)
        except Exception as e:  # ApiError with the page's own message
            raise ActionError(f"“{c.name}” isn't ready: {getattr(e, 'message', e)} Finish it on the Campaigns page.") from e
        pv = svc.preview(g.workspace, c.audience, (c.template or {}).get("category"))
        if not pv["count"]:
            raise ActionError(f"Nobody in the audience of “{c.name}” can get it." + _why_nobody(pv) + " Widen the filters on the Campaigns page.")
        when = parse_when(scheduled_at) if scheduled_at else None
        rows += [change("count", "Gets it", None, f"{pv['count']} people", input="readonly"),
                 change("when", "Sends", None, when_label(when) if when else "Now", input="readonly")]
        ops = [{"method": "POST", "path": base + "/launch", "body": {"scheduled_at": when.isoformat()} if when else {}}]
        warning = f"This sends a WhatsApp message to {pv['count']} people. Sent messages can't be taken back."
    elif act == "test":
        try:
            svc.check_ready(c)
        except Exception as e:
            raise ActionError(f"“{c.name}” isn't ready to test: {getattr(e, 'message', e)}") from e
        if not g.user.phone:
            raise ActionError("Add your mobile number to your profile first (I can do that: propose_update_settings, area my_profile), then I'll send the test.")
        rows.append(change("to", "Sent to", None, "Your own WhatsApp number (from your profile)", input="readonly"))
        ops = [{"method": "POST", "path": base + "/test", "body": {}}]
        desc = "Sends one copy to you, filled with sample details, so you can see how it looks. Nobody else gets it."
    elif act == "pause":
        ops, undo = [{"method": "POST", "path": base + "/pause"}], [{"method": "POST", "path": base + "/resume"}]
    elif act == "resume":
        ops, undo = [{"method": "POST", "path": base + "/resume"}], [{"method": "POST", "path": base + "/pause"}]
    elif act == "cancel":
        ops = [{"method": "POST", "path": base + "/cancel"}]
        warning = "Messages not sent yet are dropped. A cancelled campaign can't be restarted (copy it to send again)."
    elif act == "copy":
        ops, undo = [{"method": "POST", "path": base + "/copy"}], [{"method": "DELETE", "path": "/api/v1/wa-campaigns/campaigns/{{result.0.id}}"}]
        desc = "Makes a new draft with the same template, blanks and audience."
    else:
        ops = [{"method": "DELETE", "path": base}]
        warning = "The campaign and its report are deleted. This can't be undone."
    return _add(proposal(f"campaign_{act}", f"{verb} the campaign {c.name}", changes=rows, warning=warning, undo=undo, description=desc, url=PAGE + f"/{c.id}",
                         record={"type": "campaign", "id": str(c.id), "name": c.name, "url": PAGE + f"/{c.id}"}, ops=ops))


def list_campaigns(view: str | None = None) -> dict:
    """Campaigns with their status and how they did (read tool)."""
    try:
        _gate()
    except ActionError as e:
        return {"error": str(e)}
    from app.services import wa_campaigns as svc

    q = db.session.query(WhatsAppCampaign).filter(WhatsAppCampaign.workspace_id == g.workspace.id)
    if view == "active":
        q = q.filter(WhatsAppCampaign.status.in_(svc.ACTIVE))
    elif view == "drafts":
        q = q.filter(WhatsAppCampaign.status == "draft")
    elif view == "finished":
        q = q.filter(WhatsAppCampaign.status.in_(("done", "cancelled")))
    rows = q.order_by(WhatsAppCampaign.created_at.desc()).limit(30).all()
    n = svc.counts_many([c.id for c in rows])
    out = []
    for c in rows:
        k = n.get(c.id) or {}
        out.append({"name": c.name, "status": STATUS_LABELS.get(c.status, c.status), "template": (c.template or {}).get("name"),
                    "scheduled_for": when_label(c.scheduled_at) if c.scheduled_at else None, "people": k.get("total", 0), "sent": k.get("sent", 0),
                    "delivered": k.get("delivered", 0), "read": k.get("read", 0), "replied": k.get("replied", 0), "not_sent": k.get("not_sent", 0),
                    "url": PAGE + f"/{c.id}"})
    return {"campaigns": out, "count": len(out)}


def propose_set_wa_consent(record: dict | str, status: str, note: str | None = None) -> dict:
    """Record that a lead or client agreed to WhatsApp offers (or asked to stop). Campaigns only reach people who agreed."""
    fk, row = record_ref(record)
    if fk not in ("lead_id", "contact_id"):
        raise ActionError("Consent is kept on a lead or a client. Which one?")
    _need("leads.update" if fk == "lead_id" else "contacts.update", "change this record")
    s = str(status or "").strip().lower()
    new = "allowed" if s in ("allowed", "yes", "agreed", "allow", "opt in", "haan") else "stopped" if s in ("stopped", "stop", "no", "opt out", "nahi") else None
    if new is None:
        raise ActionError("Did they agree to WhatsApp offers (allowed) or ask to stop (stopped)?")
    old = getattr(row, "wa_marketing", None)
    if old == new:
        raise ActionError(f"{row.name} is already marked as {new}.")
    body = {"entity_type": fk[:-3] if fk == "lead_id" else "contact", "ids": [str(row.id)], "status": new} | ({"note": str(note)[:60]} if note else {})
    shown = {"allowed": "Agreed to WhatsApp offers", "stopped": "Asked to stop WhatsApp offers", None: "Not asked"}
    return _add(proposal("set_wa_consent", f"Mark {row.name}: {shown[new].lower()}", record={"type": fk[:-3], "id": str(row.id), "name": row.name},
                         changes=[change("consent", "WhatsApp offers", None, None, input="readonly", display_from=shown.get(old), display_to=f"{shown.get(old)} → {shown[new]}")],
                         ops=[{"method": "POST", "path": "/api/v1/wa-campaigns/consent", "body": body}],
                         undo=[{"method": "POST", "path": "/api/v1/wa-campaigns/consent", "body": {**body, "status": old}}]))


PROPOSERS = {"propose_create_campaign": propose_create_campaign, "propose_campaign_action": propose_campaign_action, "propose_set_wa_consent": propose_set_wa_consent}

_AUD = {"type": "object", "description": "Who gets it. Leave out what doesn't matter.",
        "properties": {"entity": {"type": "string", "enum": ["leads", "clients", "flat owners", "both"], "description": "clients = leads who bought; both = leads and flat owners"}, "statuses": {"type": "array", "items": {"type": "string"}},
                       "sources": {"type": "array", "items": {"type": "string"}}, "projects": {"type": "array", "items": {"type": "string"}},
                       "areas": {"type": "array", "items": {"type": "string"}}, "tags": {"type": "array", "items": {"type": "string"}},
                       "reps": {"type": "array", "items": {"type": "string"}}, "intents": {"type": "array", "items": {"type": "string", "enum": INTENTS}},
                       "bhks": {"type": "array", "items": {"type": "string"}}, "budget_min": {"type": "number"}, "budget_max": {"type": "number"},
                       "created_days": {"type": "integer"}, "consent": {"type": "string", "enum": ["allowed", "allowed_or_recent"]}}}
SPECS: list[dict] = [
    {"name": "propose_create_campaign",
     "description": "Owner only: make a bulk WhatsApp campaign with an approved template (call list_whatsapp_templates first) and an audience, then save it as a draft, "
                    "send it now or schedule it. Blanks can use {{first_name}}, {{project}}, {{area}}, {{rep_name}}, {{company}}. The card shows how many people get it.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}, "template": {"type": "string"}, "params": {"type": "array", "items": {"type": "string"}},
                                                       "language": {"type": "string"}, "audience": _AUD, "send": {"type": "string", "enum": ["draft", "now", "schedule"]},
                                                       "scheduled_at": {"type": "string", "description": "ISO local time, with send=schedule"},
                                                       "automation": {"type": "string", "description": "A WhatsApp Automation (name) that answers the template's reply buttons"},
                                                       "header_project": {"type": "string", "description": "For a template with a photo/PDF at the top: the project whose file to use"},
                                                       "header_kind": {"type": "string", "enum": ["photo", "brochure", "price_list", "floor_plan", "other"]}},
                      "required": ["name", "template"]}},
    {"name": "propose_campaign_action", "description": "Owner only: pause, resume, cancel, send (a draft, now or at scheduled_at), copy, delete, or test (one copy to "
                                                       "the user's own WhatsApp) a WhatsApp campaign.",
     "input_schema": {"type": "object", "properties": {"campaign": {"type": "string", "description": "Campaign name or id"},
                                                       "action": {"type": "string", "enum": ["pause", "resume", "cancel", "send", "copy", "delete", "test"]},
                                                       "scheduled_at": {"type": "string"}}, "required": ["campaign", "action"]}},
    {"name": "propose_set_wa_consent", "description": "Record that a lead or client agreed to WhatsApp offers (allowed) or asked to stop (stopped).",
     "input_schema": {"type": "object", "properties": {"record": {"type": "object", "properties": {"type": {"type": "string", "enum": ["lead", "contact"]}, "id": {"type": "string"},
                                                                                                 "name": {"type": "string"}}},
                                                       "status": {"type": "string", "enum": ["allowed", "stopped"]}, "note": {"type": "string"}}, "required": ["record", "status"]}},
]

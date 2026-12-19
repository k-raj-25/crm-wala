"""Automatic welcome WhatsApp and email for new leads.

The owner turns this on in Settings → Welcome messages (stored in `Workspace.settings["auto_welcome"]`, off by default),
chooses which leads qualify (source, project, budget, not a duplicate, not tagged do-not-contact) and writes the message
for each channel. WhatsApp only lets a business start a conversation with an approved template, so the owner picks one of
the number's approved templates and fills each of its variables; email uses the subject and body written here.

How a send happens
- Every way a lead enters the CRM ends in `events.emit("lead.created")` (manual, website form, 99acres, inbound WhatsApp)
  or `queue_import` (CSV import, only when the owner allows it). That only *queues* one `welcome_messages` row per channel.
  The (lead, channel) pair is unique, so a lead is never welcomed twice on the same channel.
- After the request that created the lead has committed, the queue is worked: inline for tests, in a short background
  thread when Celery runs eagerly (Render free tier), otherwise as a Celery task. The every-minute job picks up anything
  left over (leads from the 99acres sync job, a restart mid-way).
- Leads waiting in "Awaiting review" (lead assignment in review mode) are held until someone accepts them.
- Rules are checked at send time, so a rep assigned straight after creation (auto-assign) is the one named in the message.
- A row is marked "sending" and committed before the message goes out. If the process dies mid-send it is never retried,
  because a second welcome is worse than a missing one.
- Failures are recorded honestly (WhatsApp not connected, company email not set up, Meta's error...) on the row, on the
  lead's timeline and in the log in Settings. Nothing is ever shown as sent unless WhatsApp / the mail server accepted it.
- Welcome messages don't change the lead's status or last-contacted time, so they never count as the rep's first contact.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import uuid
from decimal import Decimal

from flask import current_app, g, has_request_context
from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert

from app.extensions import db
from app.models import Contact, Email, Lead, Project, User, WelcomeMessage, Workspace
from app.models.base import utcnow

log = logging.getLogger("app.auto_welcome")

CHANNELS = ("whatsapp", "email")
PLACEHOLDERS = {
    "first_name": "Lead's first name", "name": "Lead's full name", "project": "Project they enquired about",
    "rep_name": "Assigned rep's name", "rep_first_name": "Assigned rep's first name", "company": "Your company name",
}
# Used when the lead has no value, so a message never goes out with a blank or a raw {{placeholder}}.
FALLBACKS = {"first_name": "there", "name": "there", "project": "our projects"}
DEFAULT_TAGS = ["dnc", "do-not-contact", "spam", "broker"]
DEFAULTS = {
    "enabled": False,
    "whatsapp": {"enabled": False, "template": None, "params": []},
    "email": {
        "enabled": True,
        "subject": "Thanks for your enquiry, {{first_name}}",
        "body": "Hi {{first_name}},\n\nThank you for your interest in {{project}}. I'm {{rep_name}} from {{company}}, and I'll be helping you "
                "with your search.\n\nI'll call you shortly. Meanwhile, just reply to this email if you have any questions.\n\n"
                "Regards,\n{{rep_name}}\n{{company}}",
    },
    "rules": {
        "sources": [],          # empty: every source
        "project_ids": [],      # empty: any project, or none
        "min_budget": None,     # leads whose budget reaches this
        "allow_no_budget": True,
        "skip_duplicates": True,
        "exclude_tags": DEFAULT_TAGS,
        "include_imports": False,
    },
    "daily_limit": 200,
}
PER_RUN = 25
MAX_AGE = dt.timedelta(hours=48)       # a queued welcome older than this is too late to be a welcome
STUCK_AFTER = dt.timedelta(minutes=10)  # "sending" this long means the process died mid-send


# ---- settings ----------------------------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("auto_welcome") or {}
    return {**DEFAULTS, **saved, **{k: {**DEFAULTS[k], **(saved.get(k) or {})} for k in ("whatsapp", "email", "rules")}}


def save_settings(ws: Workspace, changes: dict) -> dict:
    cur = settings_for(ws)
    for k in ("whatsapp", "email", "rules"):
        if k in changes:
            changes = {**changes, k: {**cur[k], **changes[k]}}
    ws.settings = {**(ws.settings or {}), "auto_welcome": {**cur, **changes}}
    return settings_for(ws)


def active_channels(cfg: dict) -> list[str]:
    if not cfg["enabled"]:
        return []
    return [c for c in CHANNELS if cfg[c]["enabled"] and (c != "whatsapp" or cfg["whatsapp"].get("template"))]


# ---- queueing ----------------------------------------------------------------------------------------------------

def on_lead_created(workspace_id, lead_id, *, via: str | None = None) -> int:
    """Called from events.emit("lead.created"). Queues the welcome and arranges for it to go out once the request commits."""
    ws = db.session.get(Workspace, workspace_id)
    if ws is None:
        return 0
    n = _queue(ws.id, [lead_id], active_channels(settings_for(ws)), via)
    if n:
        _kick_after_request(ws.id)
    return n


def queue_import(workspace_id, lead_ids: list) -> int:
    """Leads from a CSV import get a welcome only when the owner allowed it: an old list shouldn't all hear from you at once."""
    ws = db.session.get(Workspace, workspace_id)
    cfg = settings_for(ws)
    if not cfg["rules"]["include_imports"]:
        return 0
    n = _queue(ws.id, lead_ids, active_channels(cfg), "import")
    if n:
        _kick_after_request(ws.id)
    return n


def _queue(workspace_id, lead_ids: list, channels: list[str], via: str | None) -> int:
    from app.services.features import ws_has

    # Starter mode: no welcome is queued on a channel whose pack is off (it would all go out, late, once turned on)
    channels = [c for c in channels if ws_has(workspace_id, "whatsapp_integration" if c == "whatsapp" else "email")]
    if not channels or not lead_ids:
        return 0
    rows = [{"id": uuid.uuid4(), "workspace_id": workspace_id, "lead_id": uuid.UUID(str(lid)), "channel": c, "status": "pending", "via": (via or "")[:20] or None}
            for lid in lead_ids for c in channels]
    stmt = insert(WelcomeMessage).values(rows).on_conflict_do_nothing(constraint="uq_welcome_messages_lead_channel").returning(WelcomeMessage.id)
    return len(db.session.execute(stmt).all())


def _kick_after_request(workspace_id) -> None:
    if not has_request_context():
        return  # job / CLI: the every-minute job sends it
    if getattr(g, "_auto_welcome_kick", None) is not None:
        return
    g._auto_welcome_kick = workspace_id
    from flask import after_this_request

    @after_this_request
    def _kick(resp):
        if resp.status_code < 400:
            try:
                kick(workspace_id)
            except Exception:  # never break the response; the periodic job will send it
                log.exception("auto welcome kick failed")
        return resp


def kick(workspace_id) -> None:
    """Work this workspace's queue now that the lead is committed, without making the person who created it wait."""
    from app.jobs import tasks

    app = current_app._get_current_object()
    if app.testing:
        tasks.send_welcome_messages(str(workspace_id))
    elif app.config.get("CELERY_ALWAYS_EAGER"):
        def run():
            with app.app_context():
                tasks.send_welcome_messages(str(workspace_id))
        threading.Thread(target=run, name="auto-welcome", daemon=True).start()
    else:
        tasks.send_welcome_messages.delay(str(workspace_id))


# ---- sending -----------------------------------------------------------------------------------------------------

def process_all(limit: int = 500) -> dict:
    """Every-minute job: each workspace with queued welcomes. Runs with RLS bypassed (inside the job wrapper)."""
    from app.services.features import only_with

    wids = only_with([w for (w,) in db.session.query(WelcomeMessage.workspace_id).filter(WelcomeMessage.status.in_(("pending", "sending"))).distinct().limit(limit)],
                     ("email", "whatsapp_integration"))
    out = {"sent": 0, "failed": 0, "skipped": 0}
    for wid in wids:
        for k, v in process(wid).items():
            out[k] = out.get(k, 0) + v
    return out


def process(workspace_id) -> dict:
    from app.core.tenant import tenant_scope

    out = {"sent": 0, "failed": 0, "skipped": 0}
    wid = uuid.UUID(str(workspace_id))
    with tenant_scope(wid):
        now = utcnow()
        db.session.query(WelcomeMessage).filter(WelcomeMessage.workspace_id == wid, WelcomeMessage.status == "sending", WelcomeMessage.updated_at < now - STUCK_AFTER) \
            .update({"status": "failed", "detail": "Interrupted while sending. Not retried, so the client never gets it twice."}, synchronize_session=False)
        db.session.commit()
        for _ in range(PER_RUN):
            # Leads waiting in "Awaiting review" keep their welcome queued until someone accepts them (or it gets too old).
            row = db.session.query(WelcomeMessage).join(Lead, Lead.id == WelcomeMessage.lead_id) \
                .filter(WelcomeMessage.workspace_id == wid, WelcomeMessage.status == "pending",
                        or_(Lead.status != "pending_review", WelcomeMessage.created_at < now - MAX_AGE)) \
                .order_by(WelcomeMessage.created_at).with_for_update(of=WelcomeMessage, skip_locked=True).first()
            if row is None:
                break
            row.status = "sending"
            db.session.commit()  # claimed: nobody else will send this one
            try:
                status, detail = _send(row)
            except Exception as e:  # anything unexpected is a failure on this row, never a crash of the batch
                db.session.rollback()
                log.exception("auto welcome send failed")
                status, detail = "failed", _clean_error(e)
                row = db.session.get(WelcomeMessage, row.id)
                _log_failure(row, detail)
            row.status, row.detail = status, (detail or None) and detail[:300]
            if status == "sent":
                row.sent_at = utcnow()
            out[status] += 1
            db.session.commit()
    return out


def _clean_error(e: Exception) -> str:
    msg = getattr(e, "message", None) or str(e) or e.__class__.__name__
    return str(msg)[:300]


def _send(row: WelcomeMessage) -> tuple[str, str | None]:
    ws = db.session.get(Workspace, row.workspace_id)
    cfg = settings_for(ws)
    lead = db.session.get(Lead, row.lead_id)
    if lead is None or lead.deleted_at is not None:
        return "skipped", "Lead was deleted"
    if not cfg["enabled"] or not cfg[row.channel]["enabled"]:
        return "skipped", "Welcome messages were turned off before it went out"
    if row.created_at < utcnow() - MAX_AGE:
        return "skipped", "Waited more than 2 days to send, so it was dropped"
    reason = ineligible(lead, cfg["rules"], row.channel)
    if reason:
        return "skipped", reason
    limit = int(cfg.get("daily_limit") or DEFAULTS["daily_limit"])
    sent_today = db.session.query(func.count(WelcomeMessage.id)).filter(WelcomeMessage.workspace_id == ws.id, WelcomeMessage.status == "sent",
                                                                        WelcomeMessage.sent_at > utcnow() - dt.timedelta(days=1)).scalar()
    if sent_today >= limit:
        return "skipped", f"Daily limit of {limit} welcome messages reached"
    rep = sender_for(lead, ws)
    ctx = context(lead, ws, rep)
    if row.channel == "whatsapp":
        return _send_whatsapp(row, lead, cfg["whatsapp"], ctx)
    return _send_email(row, lead, cfg["email"], ctx, rep)


def ineligible(lead: Lead, rules: dict, channel: str) -> str | None:
    """Why this lead shouldn't get a welcome on this channel, or None if it should."""
    if channel == "whatsapp" and not lead.phone:
        return "No mobile number"
    if channel == "email" and not lead.email:
        return "No email address"
    if lead.status in ("lost", "converted") or lead.converted_at:
        return f"Lead is already {lead.status}"
    bad = {t.lower() for t in rules.get("exclude_tags") or []} & {t.lower() for t in lead.tags or []}
    if bad:
        return f"Tagged “{min(bad)}”"
    sources = {s.lower() for s in rules.get("sources") or []}
    if sources and (lead.source or "").lower() not in sources:
        return f"Source “{lead.source or 'none'}” isn't in your list"
    projects = {str(p) for p in rules.get("project_ids") or []}
    if projects and str(lead.project_id) not in projects:
        return "Not for one of the chosen projects"
    if rules.get("min_budget"):
        budget = lead.budget_max or lead.budget_min
        if budget is None:
            if not rules.get("allow_no_budget", True):
                return "No budget on the lead"
        elif budget < Decimal(str(rules["min_budget"])):
            return "Budget below your minimum"
    if rules.get("skip_duplicates", True) and _is_duplicate(lead):
        return "Already in the CRM as another lead or client"
    return None


def _is_duplicate(lead: Lead) -> bool:
    from app.services.whatsapp import _same_number_clause, normalize_phone

    phone = normalize_phone(lead.phone) if lead.phone else None
    email = (lead.email or "").lower() or None
    if not phone and not email:
        return False
    for model in (Lead, Contact):
        conds = []
        if phone:
            conds.append(_same_number_clause(model.phone, phone))
        if email:
            conds.append(func.lower(model.email) == email)
        q = db.session.query(model.id).filter(model.workspace_id == lead.workspace_id, model.deleted_at.is_(None), or_(*conds))
        if model is Lead:
            q = q.filter(Lead.id != lead.id, Lead.created_at <= lead.created_at)
        if q.first():
            return True
    return False


def sender_for(lead: Lead, ws: Workspace) -> User:
    """The assigned rep; the owner for leads nobody has yet."""
    u = db.session.get(User, lead.owner_id) if lead.owner_id else None
    return u if u is not None and u.status == "active" else db.session.get(User, ws.owner_id)


def context(lead: Lead, ws: Workspace, rep: User | None) -> dict[str, str]:
    project = db.session.get(Project, lead.project_id).name if lead.project_id else ""
    rep_name = (rep.name if rep else "") or ws.name
    ctx = {"first_name": lead.first_name or "", "name": lead.name or "", "project": project or "", "rep_name": rep_name,
           "rep_first_name": rep_name.split()[0] if rep_name else "", "company": ws.name}
    return {k: (v.strip() or FALLBACKS.get(k, "")) for k, v in ctx.items()}


def placeholder_names(text: str) -> list[str]:
    return re.findall(r"\{\{\s*(\w+)\s*\}\}", text or "")


def fill(text: str, ctx: dict[str, str]) -> str:
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: ctx.get(m.group(1), ""), text or "")


def _send_whatsapp(row: WelcomeMessage, lead: Lead, cfg: dict, ctx: dict) -> tuple[str, str | None]:
    from app.core.errors import ApiError
    from app.services import whatsapp

    t = cfg.get("template") or {}
    params = [fill(p, ctx).strip()[:1000] or "-" for p in (cfg.get("params") or [])][: int(t.get("body_params") or len(t.get("param_names") or []))]
    try:
        i = whatsapp.connection(row.workspace_id)
        m = whatsapp.send(i, "lead", lead, template={**t, "params": params}, automated=True, activity_title="Welcome message sent on WhatsApp")
    except ApiError as e:
        db.session.rollback()
        lead = db.session.get(Lead, row.lead_id)
        _activity("whatsapp", "Welcome WhatsApp not sent", workspace_id=row.workspace_id, body=e.message, lead_id=lead.id,
                                data={"auto_welcome": True, "failed": True}, touch=False)
        return "failed", e.message
    row.data = {**(row.data or {}), "whatsapp_message_id": str(m.id)}
    return "sent", None


def _send_email(row: WelcomeMessage, lead: Lead, cfg: dict, ctx: dict, rep: User | None) -> tuple[str, str | None]:
    from app.services import mailbox

    if rep is None:
        return "failed", "No one to send it from"
    subject, body = fill(cfg.get("subject") or "", ctx).strip()[:300] or "Thanks for your enquiry", fill(cfg.get("body") or "", ctx)
    email = Email(workspace_id=row.workspace_id, direction="outbound", status="sent", subject=subject, body=body, from_address=rep.email, to_addresses=[lead.email],
                  cc_addresses=[], user_id=rep.id, thread_id=uuid.uuid4().hex[:20], attachment_file_ids=[], lead_id=lead.id)
    db.session.add(email)
    db.session.flush()
    mailbox.deliver(email, rep)  # marks it sent or failed, never raises
    row.data = {**(row.data or {}), "email_id": str(email.id)}
    ok = email.status == "sent"
    _activity("email", f"Welcome email {'sent' if ok else 'not sent'}: {subject}", workspace_id=row.workspace_id, body=body[:500] if ok else email.error,
                            lead_id=lead.id, data={"email_id": str(email.id), "to": [lead.email], "auto_welcome": True, **({} if ok else {"failed": True})},
                            touch=ok)
    return ("sent", None) if ok else ("failed", email.error or "The mail server didn't accept it")


def _activity(type_: str, title: str, **kw) -> None:
    """On the lead's timeline, by nobody: it was the automation, not whoever happened to create the lead."""
    from app.services import activities

    activities.log_activity(type_, title, **kw).user_id = None


def _log_failure(row: WelcomeMessage, detail: str) -> None:
    _activity(row.channel, f"Welcome {'WhatsApp' if row.channel == 'whatsapp' else 'email'} not sent", workspace_id=row.workspace_id,
                            body=detail, lead_id=row.lead_id, data={"auto_welcome": True, "failed": True}, touch=False)


# ---- log for Settings --------------------------------------------------------------------------------------------

def recent(workspace_id, limit: int = 50) -> list[dict]:
    rows = db.session.query(WelcomeMessage, Lead.first_name, Lead.last_name).join(Lead, Lead.id == WelcomeMessage.lead_id) \
        .filter(WelcomeMessage.workspace_id == workspace_id).order_by(WelcomeMessage.created_at.desc()).limit(limit).all()
    return [{"id": str(w.id), "lead_id": str(w.lead_id), "lead_name": f"{fn} {ln or ''}".strip(), "channel": w.channel, "status": w.status,
             "detail": w.detail, "via": w.via, "created_at": w.created_at.isoformat(), "sent_at": w.sent_at.isoformat() if w.sent_at else None}
            for w, fn, ln in rows]


def known_sources(workspace_id) -> list[str]:
    seen = [s for (s,) in db.session.query(Lead.source).filter(Lead.workspace_id == workspace_id, Lead.source.isnot(None), Lead.deleted_at.is_(None))
            .group_by(Lead.source).order_by(func.count().desc()).limit(30)]
    base = ["website_form", "99acres", "whatsapp", "import", "referral", "walk_in"]
    return list(dict.fromkeys([*seen, *base]))

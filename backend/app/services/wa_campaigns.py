"""WhatsApp campaigns: one approved template sent to a filtered group of leads and clients, now or at a set time.

Only the owner runs campaigns (permission `campaigns.manage`, which no other role has by default).

Who gets it
- The owner filters leads and/or clients (status, source, project, areas, budget, tags, rep, how recent), and/or ticks
  people by hand from the CRM, and/or uploads a CSV / Excel list of numbers; all three add up. People are
  left out, with a count per reason, when they have no usable mobile number, asked to stop WhatsApp offers, carry a
  do-not-contact tag, have a +1 (US / Canada) number (Meta blocks marketing to US numbers), already got a campaign in
  the last few days, or share a number with someone already in the list (one message per number).
- Consent: per campaign the owner picks "only people who allowed WhatsApp offers" or "also people who enquired in the
  last N days" (lead added, or wrote to us on WhatsApp). The preview shows how many each choice reaches.
- Uploaded numbers: a number already in the CRM counts as that lead / client (their consent and tags apply). A new
  number only counts as "allowed" when its row says so (a Consent column) or the owner confirms everyone in the file
  agreed. At launch each new number that gets the message is saved as a client tagged "campaign upload" (so replies,
  STOP and the chat work as for anyone else), and the consent the owner confirmed is recorded on their timeline.
- At launch the list is frozen into `whatsapp_campaign_recipients`, so editing leads later doesn't change who gets it.
  A person who asks to stop after launch is still skipped when their turn comes.

How it goes out
- A job every minute (Celery beat; `run-jobs` on hosts without a worker) works the queue, plus a kick right after
  "Send now". A Redis lock keeps one sender per workspace, and rows are claimed with SKIP LOCKED and committed as
  "sending" before the message leaves, so nobody is ever messaged twice, even if two workers overlap or one dies.
- It respects quiet hours and a daily limit in the workspace time zone (Settings on the Campaigns page), and stops for
  the run when the time budget is used, carrying on next minute.
- It pauses itself (and tells the owner) when WhatsApp needs reconnecting, the template stops being approved, Meta
  rates the number's quality red, or ten messages in a row fail. The owner can pause, resume or cancel any time.
- A brochure / photo header is uploaded to Meta once per campaign and reused for every message.

What comes back
- Delivery and read receipts, failures (with a plain reason) and replies are matched to the recipient row from the
  WhatsApp webhook. A reply of STOP or a tap on "Stop promotions" marks the person "stopped"; START allows them again.
  Meta's own "this person stopped marketing from you" error (131050) does the same.
- Campaign messages appear in the person's WhatsApp chat as "Campaign: <name>" and on their timeline, but never change
  their status or last-contacted time.
"""
from __future__ import annotations

import datetime as dt
import re
import logging
import math
import threading
import time
import uuid
from collections import Counter
from decimal import Decimal
from zoneinfo import ZoneInfo

from flask import current_app
from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert

from app.core import cache
from app.core.errors import ApiError
from app.extensions import db
from app.models import (
    Contact, FileAsset, Integration, Lead, Project, User, WhatsAppCampaign, WhatsAppCampaignRecipient, WhatsAppMessage, Workspace,
)
from app.models.base import utcnow

log = logging.getLogger("app.wa_campaigns")

DEFAULT_TAGS = ["dnc", "do-not-contact", "spam", "broker"]
DEFAULTS = {
    "daily_limit": 1000,
    "quiet_start": 9,   # first hour messages may go out (workspace time)
    "quiet_end": 21,    # messages stop at this hour
    "gap_days": 7,      # skip people who got any campaign this recently
    "exclude_tags": DEFAULT_TAGS,
    "price_marketing": 0.8631,  # Meta's India rate per delivered message, Jan 2026 (₹); owner can update it
    "price_utility": 0.115,
    "gst": 18,
}
PLACEHOLDERS = {
    "first_name": "First name", "name": "Full name", "project": "Project they enquired about", "area": "Their preferred area",
    "rep_name": "Their rep's name", "company": "Your company name",
}
FALLBACKS = {"first_name": "there", "name": "there", "project": "our projects", "area": "your area"}
STOP_WORDS = {"stop", "stop promotions", "stop all", "unsubscribe", "stop messages", "band karo", "band kro", "no more messages"}
START_WORDS = {"start", "start promotions", "subscribe", "resume"}
CONSENT = ("allowed", "allowed_or_recent")
ACTIVE = ("scheduled", "sending", "paused")
BATCH = 20
BUDGET_SECONDS = 150          # a run stops claiming new messages after this; Celery's limit is 300 s
STUCK_AFTER = dt.timedelta(minutes=10)
FAIL_STREAK = 10
REPLY_WINDOW = dt.timedelta(days=7)
MEDIA_MAX_AGE = dt.timedelta(days=25)  # Meta keeps uploaded media for 30 days
INSERT_CHUNK = 2000

ERRORS = {
    131049: "WhatsApp held it back: this person already gets many marketing messages. Not charged.",
    131050: "This person turned off marketing messages from you in WhatsApp.",
    131026: "Couldn't be delivered: the number may not be on WhatsApp, or their app is too old.",
    131047: "WhatsApp needs a template to restart this conversation.",
    131051: "WhatsApp doesn't support this message type for them.",
    131053: "WhatsApp couldn't download the header file.",
    130472: "WhatsApp is testing marketing limits on this number and held it back.",
    131021: "That's your own business number.",
}


# ---- settings ----------------------------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    return {**DEFAULTS, **((ws.settings or {}).get("wa_campaigns") or {})}


def save_settings(ws: Workspace, changes: dict) -> dict:
    ws.settings = {**(ws.settings or {}), "wa_campaigns": {**settings_for(ws), **changes}}
    return settings_for(ws)


def _tz(ws: Workspace) -> ZoneInfo:
    try:
        return ZoneInfo(ws.timezone or "Asia/Kolkata")
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def _day_start(ws: Workspace, now: dt.datetime | None = None) -> dt.datetime:
    local = (now or utcnow()).astimezone(_tz(ws))
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)


def in_quiet_hours(ws: Workspace, cfg: dict, now: dt.datetime | None = None) -> bool:
    h = (now or utcnow()).astimezone(_tz(ws)).hour
    start, end = int(cfg["quiet_start"]), int(cfg["quiet_end"])
    return not (start <= h < end) if start < end else (end <= h < start)


def sent_today(ws: Workspace) -> int:
    return db.session.query(func.count(WhatsAppCampaignRecipient.id)).filter(
        WhatsAppCampaignRecipient.workspace_id == ws.id, WhatsAppCampaignRecipient.sent_at >= _day_start(ws)).scalar() or 0


def price(cfg: dict, category: str | None) -> Decimal:
    each = Decimal(str(cfg["price_utility"] if (category or "").upper() == "UTILITY" else cfg["price_marketing"]))
    return each * (1 + Decimal(str(cfg["gst"])) / 100)


def health(i: Integration, *, fresh: bool = False) -> dict:
    """Quality rating and sending limit from Meta, cached for 30 minutes. Never raises: unknown is fine."""
    from app.services import whatsapp

    key = f"wa-health:{i.workspace_id}"
    hit = None if fresh else cache.get_json(key)
    if hit is not None:
        return hit
    try:
        h = whatsapp.phone_health(i)
    except ApiError:
        h = {"quality": None, "limit_tier": None}
    cache.set_json(key, h, ttl=1800)
    return h


# ---- consent -----------------------------------------------------------------------------------------------------

def set_consent(entity, status: str | None, source: str, *, user_id=None) -> bool:
    """Record whether this person may get WhatsApp offers. Logged on their timeline. Returns False when nothing changed."""
    from app.services import activities

    if entity.wa_marketing == status:
        return False
    entity.wa_marketing, entity.wa_marketing_at, entity.wa_marketing_source = status, utcnow() if status else None, (source[:80] if status else None)
    title = {"allowed": "Allowed WhatsApp offers", "stopped": "Stopped WhatsApp offers"}.get(status or "", "WhatsApp offers: not asked yet")
    is_lead = isinstance(entity, Lead)
    a = activities.log_activity("whatsapp", title, workspace_id=entity.workspace_id, body=source, user_id=user_id, touch=False,
                                data={"wa_marketing": status}, **({"lead_id": entity.id} if is_lead else {"contact_id": entity.id}))
    if user_id is None:
        a.user_id = None
    return True


# ---- audience ----------------------------------------------------------------------------------------------------

def clean_audience(a: dict, cfg: dict) -> dict:
    a = dict(a or {})
    out = {
        "entity": a.get("entity") if a.get("entity") in ("leads", "contacts", "both") else "leads",
        "statuses": [str(x)[:30] for x in a.get("statuses") or []][:30],
        "sources": [str(x)[:60] for x in a.get("sources") or []][:50],
        "project_ids": [str(uuid.UUID(str(x))) for x in a.get("project_ids") or []][:300],
        "areas": [str(x)[:120] for x in a.get("areas") or []][:50],
        "tags": [str(x).lower()[:60] for x in a.get("tags") or []][:50],
        "owner_ids": [str(uuid.UUID(str(x))) for x in a.get("owner_ids") or []][:100],
        "intents": [str(x)[:10] for x in a.get("intents") or []][:10],
        "bhks": [str(x)[:20] for x in a.get("bhks") or []][:20],
        "budget_min": float(a["budget_min"]) if a.get("budget_min") not in (None, "") else None,
        "budget_max": float(a["budget_max"]) if a.get("budget_max") not in (None, "") else None,
        "created_days": int(a["created_days"]) if a.get("created_days") not in (None, "", 0) else None,
        "consent": a.get("consent") if a.get("consent") in CONSENT else "allowed",
        "recent_days": max(1, min(int(a.get("recent_days") or 90), 365)),
        "exclude_tags": [str(x).lower().strip()[:60] for x in (a["exclude_tags"] if a.get("exclude_tags") is not None else cfg["exclude_tags"]) if str(x).strip()][:50],
        "skip_us": a.get("skip_us", True) is not False,
        "use_filters": a.get("use_filters", True) is not False,
        "picked_lead_ids": _ids(a.get("picked_lead_ids"), MAX_PICKED),
        "picked_contact_ids": _ids(a.get("picked_contact_ids"), MAX_PICKED),
        "upload": clean_upload(a.get("upload")),
    }
    return out


MAX_PICKED = 5000        # people ticked by hand, per kind
MAX_UPLOADED = 10000     # numbers from uploaded files, per campaign
UPLOAD_TAG = "campaign upload"
YES = {"yes", "y", "allowed", "allow", "true", "1", "opted in", "opt in", "optin", "agreed", "consent", "haan", "ha"}
NO = {"no", "n", "false", "0", "stopped", "stop", "opted out", "opt out", "optout", "unsubscribed", "nahi"}


def merge_audience(new: dict, old: dict | None) -> dict:
    """The page sends the uploaded list back as a summary ({files, agreed, count}, no people): keep the saved numbers."""
    new = dict(new or {})
    u = new.get("upload")
    saved = (old or {}).get("upload") or {}
    if isinstance(u, dict) and "people" not in u:
        new["upload"] = {**saved, "agreed": bool(u.get("agreed"))}
    elif "upload" not in new:
        new["upload"] = saved
    return new


def audience_view(a: dict) -> dict:
    """The audience as the page gets it: the uploaded numbers as a count, not thousands of rows."""
    a = dict(a or {})
    u = a.get("upload") or {}
    a["upload"] = {"files": u.get("files") or [], "agreed": bool(u.get("agreed")), "count": len(u.get("people") or [])}
    a.setdefault("use_filters", True)
    a.setdefault("picked_lead_ids", [])
    a.setdefault("picked_contact_ids", [])
    return a


def _ids(v, cap: int) -> list[str]:
    seen: dict[str, None] = {}
    for x in v or []:
        seen[str(uuid.UUID(str(x)))] = None
        if len(seen) >= cap:
            break
    return list(seen)


def clean_upload(u) -> dict:
    """{files: [names], agreed: owner confirmed everyone agreed, people: [{phone, name, consent}]}; one entry per number."""
    u = u if isinstance(u, dict) else {}
    people: dict[str, dict] = {}
    for p in u.get("people") or []:
        if not isinstance(p, dict):
            continue
        phone = re.sub(r"\D", "", str(p.get("phone") or ""))
        if not (8 <= len(phone) <= 15) or phone in people:
            continue
        consent = p.get("consent") if p.get("consent") in ("allowed", "no") else None
        people[phone] = {"phone": phone, "name": str(p.get("name") or "").strip()[:200], "consent": consent}
        if len(people) >= MAX_UPLOADED:
            break
    files = [str(f)[:120] for f in (u.get("files") or [])][:20]
    return {"files": files if people else [], "agreed": bool(u.get("agreed")) and bool(people), "people": list(people.values())}


def _lead_query(ws_id, a: dict, since: dt.datetime | None):
    q = db.session.query(Lead.id, Lead.first_name, Lead.last_name, Lead.phone, Lead.tags, Lead.wa_marketing, Lead.created_at) \
        .filter(Lead.workspace_id == ws_id, Lead.deleted_at.is_(None))
    # clients only get a campaign when their status is picked
    q = q.filter(Lead.status.in_(a["statuses"]) if a["statuses"] else Lead.status != "converted")
    if a["sources"]:
        q = q.filter(Lead.source.in_(a["sources"]))
    if a["project_ids"]:
        q = q.filter(Lead.project_id.in_(a["project_ids"]))
    if a["areas"]:
        from sqlalchemy import String, cast
        from sqlalchemy.dialects.postgresql import ARRAY

        q = q.filter(Lead.locations.overlap(cast(a["areas"], ARRAY(String))))
    if a["tags"]:
        q = q.filter(_tags_any(Lead.tags, a["tags"]))
    if a["owner_ids"]:
        q = q.filter(Lead.owner_id.in_(a["owner_ids"]))
    if a["intents"]:
        q = q.filter(Lead.intent.in_(a["intents"]))
    if a["bhks"]:
        q = q.filter(Lead.bhk.in_(a["bhks"]))
    budget = func.coalesce(Lead.budget_max, Lead.budget_min)
    if a["budget_min"] is not None:
        q = q.filter(budget >= a["budget_min"])
    if a["budget_max"] is not None:
        q = q.filter(func.coalesce(Lead.budget_min, Lead.budget_max) <= a["budget_max"])
    if since:
        q = q.filter(Lead.created_at >= since)
    return q.order_by(Lead.created_at.desc())


def _tags_any(col, tags: list[str]):
    """Tags are matched without caring about capitals."""
    from sqlalchemy import select

    t = func.unnest(col).table_valued("tag").alias("t")
    return select(1).select_from(t).where(func.lower(t.c.tag).in_(tags)).exists()


def _contact_query(ws_id, a: dict, since: dt.datetime | None):
    q = db.session.query(Contact.id, Contact.first_name, Contact.last_name, Contact.phone, Contact.tags, Contact.wa_marketing, Contact.created_at) \
        .filter(Contact.workspace_id == ws_id, Contact.deleted_at.is_(None))
    if a["tags"]:
        q = q.filter(_tags_any(Contact.tags, a["tags"]))
    if a["owner_ids"]:
        q = q.filter(Contact.owner_id.in_(a["owner_ids"]))
    if since:
        q = q.filter(Contact.created_at >= since)
    return q.order_by(Contact.created_at.desc())


def build(ws: Workspace, audience: dict) -> dict:
    """Who a campaign with this audience would reach right now: recipients for each consent choice, and why others are out."""
    from app.services.whatsapp import normalize_phone

    cfg = settings_for(ws)
    a = clean_audience(audience, cfg)
    now = utcnow()
    since = now - dt.timedelta(days=a["created_days"]) if a["created_days"] else None
    recent_cut = now - dt.timedelta(days=a["recent_days"])
    rows: list[tuple[str, tuple]] = []
    if a["use_filters"]:
        if a["entity"] in ("contacts", "both"):
            rows += [("contact", r) for r in _contact_query(ws.id, a, since)]
        if a["entity"] in ("leads", "both"):
            rows += [("lead", r) for r in _lead_query(ws.id, a, since)]
    picked_rows = _picked_rows(ws.id, a)
    picked_keys = {(e, r[0]) for e, r in picked_rows}
    rows += picked_rows
    # The same record found by a filter and ticked by hand (or in the file) is one person, not a "same number".
    seen_ids: set = set()
    deduped = []
    for etype, r in rows:
        if (etype, r[0]) not in seen_ids:
            seen_ids.add((etype, r[0]))
            deduped.append((etype, r))
    rows = deduped
    up_rows, grants = _upload_rows(ws.id, a["upload"], seen_ids)
    rows += up_rows

    # Anyone with this number who asked to stop counts for the whole number, whichever record it's on.
    stopped = set()
    for model in (Lead, Contact):
        for (p,) in db.session.query(model.phone).filter(model.workspace_id == ws.id, model.deleted_at.is_(None), model.wa_marketing == "stopped"):
            n = normalize_phone(p)
            if n:
                stopped.add(n)
    wrote_recently = {p for (p,) in db.session.query(WhatsAppMessage.phone).filter(
        WhatsAppMessage.workspace_id == ws.id, WhatsAppMessage.direction == "inbound", WhatsAppMessage.created_at >= recent_cut).distinct()}
    gap = int(cfg["gap_days"] or 0)
    had_campaign = {p for (p,) in db.session.query(WhatsAppCampaignRecipient.phone).filter(
        WhatsAppCampaignRecipient.workspace_id == ws.id, WhatsAppCampaignRecipient.sent_at >= now - dt.timedelta(days=gap)).distinct()} if gap else set()
    excluded_tags = set(a["exclude_tags"])

    out_reasons: Counter = Counter()
    picked_state: Counter = Counter()  # what happened to each person ticked by hand, so the page can say why they show as 0
    best: dict[str, dict] = {}  # phone -> candidate with the strongest consent
    rank = {"allowed": 2, "recent": 1, None: 0}
    for etype, r in rows:
        rid, first, last, raw_phone, tags, consent, created = r
        phone = normalize_phone(raw_phone) if etype != "upload" else raw_phone
        grant = (etype, rid) in grants and consent is None
        if grant:
            consent = "allowed"
        is_picked = (etype, rid) in picked_keys
        if not phone:
            out_reasons["no_phone"] += 1
            picked_state["no_phone"] += is_picked
            continue
        if consent == "stopped" or phone in stopped:
            out_reasons["stopped"] += 1
            picked_state["stopped"] += is_picked
            continue
        if excluded_tags & {t.lower() for t in tags or []}:
            out_reasons["tagged"] += 1
            picked_state["tagged"] += is_picked
            continue
        if a["skip_us"] and phone.startswith("1") and len(phone) == 11:
            out_reasons["us_number"] += 1
            picked_state["us_number"] += is_picked
            continue
        if phone in had_campaign:
            out_reasons["recent_campaign"] += 1
            picked_state["recent_campaign"] += is_picked
            continue
        level = "allowed" if consent == "allowed" else ("recent" if (created and created >= recent_cut) or phone in wrote_recently else None)
        picked_state[level or "no_consent"] += is_picked
        cand = {"lead_id": rid if etype == "lead" else None, "contact_id": rid if etype == "contact" else None,
                "name": f"{first} {last or ''}".strip()[:200], "phone": phone, "level": level, "grant": grant, "new": etype == "upload"}
        cur = best.get(phone)
        if cur is None:
            best[phone] = cand
        else:
            out_reasons["same_number"] += 1
            if rank[level] > rank[cur["level"]]:
                best[phone] = cand
    allowed = [c for c in best.values() if c["level"] == "allowed"]
    recent = [c for c in best.values() if c["level"] == "recent"]
    not_asked = len(best) - len(allowed) - len(recent)
    chosen = allowed + (recent if a["consent"] == "allowed_or_recent" else [])
    reasons = dict(out_reasons)
    left_out_consent = not_asked + (0 if a["consent"] == "allowed_or_recent" else len(recent))
    if left_out_consent:
        reasons["no_consent"] = left_out_consent
    return {"audience": a, "matched": len(rows), "recipients": chosen, "count_allowed": len(allowed), "count_allowed_or_recent": len(allowed) + len(recent),
            "excluded": reasons, "picked_state": {k: v for k, v in picked_state.items() if v}, "count_new": sum(1 for c in chosen if c["new"])}


def _picked_rows(ws_id, a: dict) -> list[tuple[str, tuple]]:
    """People the owner ticked by hand. They still go through every rule below (consent, stop, tags, +1, recent campaign)."""
    out: list[tuple[str, tuple]] = []
    for etype, model, ids in (("lead", Lead, a["picked_lead_ids"]), ("contact", Contact, a["picked_contact_ids"])):
        if not ids:
            continue
        q = db.session.query(model.id, model.first_name, model.last_name, model.phone, model.tags, model.wa_marketing, model.created_at) \
            .filter(model.workspace_id == ws_id, model.deleted_at.is_(None), model.id.in_(ids))
        out += [(etype, r) for r in q]
    return out


def _last10(col):
    return func.right(func.regexp_replace(func.coalesce(col, ""), r"\D", "", "g"), 10)


def match_numbers(ws_id, phones: list[str]) -> dict[str, tuple[str, tuple]]:
    """Uploaded number -> the CRM lead / flat owner with that number (leads first, as WhatsApp matching does)."""
    by10: dict[str, list[str]] = {}
    for p in phones:
        by10.setdefault(p[-10:], []).append(p)
    found: dict[str, tuple[str, tuple]] = {}
    keys = list(by10)
    for etype, model in (("lead", Lead), ("contact", Contact)):
        for k in range(0, len(keys), 1000):
            q = db.session.query(model.id, model.first_name, model.last_name, model.phone, model.tags, model.wa_marketing, model.created_at) \
                .filter(model.workspace_id == ws_id, model.deleted_at.is_(None), _last10(model.phone).in_(keys[k:k + 1000]))
            for r in q.order_by(model.created_at.desc()):
                d = re.sub(r"\D", "", r[3] or "")[-10:]
                for p in by10.get(d, []):
                    found.setdefault(p, (etype, r))
    return found


def _upload_rows(ws_id, up: dict, seen_ids: set) -> tuple[list[tuple[str, tuple]], set]:
    """Rows for the uploaded numbers, plus which CRM records the file says agreed (applied at launch)."""
    people = up.get("people") or []
    if not people:
        return [], set()
    found = match_numbers(ws_id, [p["phone"] for p in people])
    rows: list[tuple[str, tuple]] = []
    grants: set = set()
    for p in people:
        says_yes = p.get("consent") == "allowed" or (up.get("agreed") and p.get("consent") != "no")
        hit = found.get(p["phone"])
        if hit:
            etype, r = hit
            if says_yes:
                grants.add((etype, r[0]))
            if (etype, r[0]) not in seen_ids:
                seen_ids.add((etype, r[0]))
                rows.append(hit)
            continue
        first, _, last = (p.get("name") or "").partition(" ")
        rows.append(("upload", (p["phone"], first, last or None, p["phone"], [], "allowed" if says_yes else None, None)))
    return rows, grants


def preview(ws: Workspace, audience: dict, category: str | None = None) -> dict:
    cfg = settings_for(ws)
    b = build(ws, audience)
    n = len(b["recipients"])
    each = price(cfg, category)
    return {"audience": audience_view(b["audience"]), "matched": b["matched"], "count": n, "count_allowed": b["count_allowed"],
            "count_allowed_or_recent": b["count_allowed_or_recent"], "excluded": b["excluded"], "count_new": b["count_new"], "picked_state": b["picked_state"],
            "picked": len(b["audience"]["picked_lead_ids"]) + len(b["audience"]["picked_contact_ids"]), "uploaded": len(b["audience"]["upload"]["people"]),
            "sample": [c["name"] for c in b["recipients"][:6]], "cost": float(round(each * n, 2)), "price_each": float(round(each, 4)),
            "days": max(1, math.ceil(n / max(int(cfg["daily_limit"]), 1))) if n else 0}


# ---- context for the blanks ----------------------------------------------------------------------------------------

def placeholder_names(text: str) -> list[str]:
    from app.services.auto_welcome import placeholder_names as names

    return names(text)


def fill(text: str, ctx: dict[str, str]) -> str:
    from app.services.auto_welcome import fill as f

    return f(text, ctx)


def context(etype: str, entity, ws: Workspace) -> dict[str, str]:
    project = ""
    if etype == "lead" and entity.project_id:
        p = db.session.get(Project, entity.project_id)
        project = p.name if p else ""
    rep = db.session.get(User, entity.owner_id) if entity.owner_id else None
    rep_name = (rep.name if rep else "") or ws.name
    area = (entity.locations[0] if etype == "lead" and entity.locations else (entity.location or "").split(";")[0])
    # A client saved from an uploaded list without a name is named by their number: greet them with "there" instead.
    named = lambda v: v if re.search(r"[^\W\d_]", v or "") else ""  # noqa: E731
    ctx = {"first_name": named(entity.first_name), "name": named(entity.name), "project": project, "area": area or "", "rep_name": rep_name, "company": ws.name}
    return {k: (v.strip() or FALLBACKS.get(k, "")) for k, v in ctx.items()}


def sample_context(ws: Workspace, user: User | None) -> dict[str, str]:
    first = ((user.name if user else "") or "Priya").split()[0]
    return {"first_name": first, "name": (user.name if user else "") or "Priya Mehta", "project": "our new project", "area": "your area",
            "rep_name": (user.name if user else "") or ws.name, "company": ws.name}


# ---- launching ---------------------------------------------------------------------------------------------------

def check_ready(c: WhatsAppCampaign) -> None:
    def bad(field, msg):
        raise ApiError(422, "validation_error", msg, {field: msg})

    t = c.template or {}
    if not t.get("name"):
        bad("template", "Choose an approved template.")
    need = int(t.get("body_params") or 0)
    if len([p for p in (c.params or []) if str(p).strip()]) < need:
        bad("params", "Fill every blank in the template.")
    for p in c.params or []:
        unknown = sorted({v for v in placeholder_names(p) if v not in PLACEHOLDERS})
        if unknown:
            bad("params", f"Unknown field {{{{{unknown[0]}}}}}.")
        single = [k for k in re.findall(r"(?<!\{)\{(\w+)\}(?!\})", p) if k in PLACEHOLDERS]
        if single:
            bad("params", f"Write {{{{{single[0]}}}}} with two braces on each side, or it's sent as plain text.")
    if t.get("header") in ("IMAGE", "DOCUMENT") and not c.header_file_id:
        bad("header_file_id", "This template shows a photo or PDF at the top. Choose the file to send.")
    if c.flow_id and c.status == "draft":
        from app.models import WhatsAppFlow
        from app.services import wa_flows

        f = db.session.get(WhatsAppFlow, c.flow_id)
        if f is None or not f.steps:
            bad("flow_id", "The chosen flow was deleted. Choose another one.")
        wa_flows.opening_buttons(f.steps, t)


def _live_template(i: Integration, t: dict) -> dict:
    from app.services import whatsapp

    live = next((x for x in whatsapp.list_templates(i) if x["name"] == t.get("name") and x["language"] == t.get("language")), None)
    if live is None:
        raise ApiError(422, "whatsapp_template_missing", "That template isn't approved for this number any more. Pick another one.")
    if not live["supported"]:
        raise ApiError(422, "whatsapp_template_unsupported", "This template needs header text or link values that the CRM can't fill yet.")
    return live


def header_media(i: Integration, c: WhatsAppCampaign, *, force: bool = False) -> tuple[str, dict] | None:
    """Upload the campaign's header file to Meta once and reuse the id (re-uploaded when it gets close to Meta's 30 days)."""
    from app.services import whatsapp

    if (c.template or {}).get("header") not in ("IMAGE", "DOCUMENT"):
        return None
    hm = c.header_media or {}
    fresh = hm.get("uploaded_at") and dt.datetime.fromisoformat(hm["uploaded_at"]) > utcnow() - MEDIA_MAX_AGE
    if hm.get("part") and fresh and not force:
        return hm["kind"], dict(hm["part"])
    f = db.session.get(FileAsset, c.header_file_id) if c.header_file_id else None
    if f is None or f.deleted_at is not None:
        raise ApiError(422, "validation_error", "The campaign's header file was deleted. Choose it again.", {"header_file_id": "Missing"})
    kind, part = whatsapp.upload_media(i, f)
    c.header_media = {"kind": kind, "part": part, "uploaded_at": utcnow().isoformat()}
    return kind, part


def launch(c: WhatsAppCampaign, ws: Workspace, user: User, when: dt.datetime | None) -> int:
    from app.services import whatsapp

    if c.status != "draft":
        raise ApiError(409, "campaign_not_draft", "This campaign has already been launched.")
    check_ready(c)
    i = whatsapp.connection(ws.id)
    live = _live_template(i, c.template)
    c.template = {**c.template, **{k: live[k] for k in ("category", "body", "header", "body_params", "param_names", "buttons")}}
    check_ready(c)
    if c.flow_id:
        from app.models import WhatsAppFlow
        from app.services import wa_flows

        c.flow = wa_flows.snapshot(db.session.get(WhatsAppFlow, c.flow_id))
    if when is not None and when <= utcnow() + dt.timedelta(minutes=1):
        when = None
    if when is not None and when > utcnow() + dt.timedelta(days=60):
        raise ApiError(422, "validation_error", "Schedule it within the next 60 days.", {"scheduled_at": "Too far ahead"})
    b = build(ws, c.audience)
    people = b["recipients"]
    if not people:
        raise ApiError(422, "empty_audience", "Nobody in this audience can get the message. Widen the filters or the consent choice.")
    header_media(i, c)
    _save_uploaded(ws, user, b["audience"], people)
    c.audience = b["audience"]
    for k in range(0, len(people), INSERT_CHUNK):
        rows = [{"id": uuid.uuid4(), "workspace_id": ws.id, "campaign_id": c.id, "lead_id": p["lead_id"], "contact_id": p["contact_id"],
                 "name": p["name"] or "Client", "phone": p["phone"], "status": "queued"} for p in people[k:k + INSERT_CHUNK]]
        db.session.execute(insert(WhatsAppCampaignRecipient).values(rows).on_conflict_do_nothing(constraint="uq_wa_campaign_recipients_phone"))
    c.total = len(people)
    c.status, c.scheduled_at = ("scheduled", when) if when else ("sending", None)
    c.started_at = None if when else utcnow()
    c.launched_by, c.paused_reason = user.id, None
    return c.total


def _save_uploaded(ws: Workspace, user: User, a: dict, people: list[dict]) -> None:
    """New numbers from an uploaded file become leads, and consent the file gave is written on each person's record."""
    files = ", ".join(a["upload"]["files"])[:60] or "an uploaded list"
    source = f"Campaign list {files}" + (": you confirmed they agreed" if a["upload"]["agreed"] else "")
    from app.services import lead_dedupe

    for p in people:
        if p.get("new"):
            first, _, last = (p["name"] or "").partition(" ")
            lead = lead_dedupe.find(ws.id, p["phone"]) or Lead(workspace_id=ws.id, first_name=(first or f"+{p['phone']}")[:100], last_name=last[:100] if last else None,
                                                                phone=f"+{p['phone']}", owner_id=user.id, source="whatsapp", tags=[UPLOAD_TAG])
            db.session.add(lead)
            db.session.flush()
            p["lead_id"] = lead.id
            p["name"] = p["name"] or f"+{p['phone']}"
            set_consent(lead, "allowed", source, user_id=user.id)
        elif p.get("grant"):
            model, eid = (Lead, p["lead_id"]) if p["lead_id"] else (Contact, p["contact_id"])
            entity = db.session.get(model, eid)
            if entity is not None and entity.wa_marketing is None:
                set_consent(entity, "allowed", source, user_id=user.id)


def kick(workspace_id) -> None:
    """Start sending straight after "Send now", without making the owner wait for the next minute's job."""
    from app.jobs import tasks

    app = current_app._get_current_object()
    if app.testing:
        tasks.send_wa_campaigns(str(workspace_id))
    elif app.config.get("CELERY_ALWAYS_EAGER"):
        def run():
            with app.app_context():
                tasks.send_wa_campaigns(str(workspace_id))
        threading.Thread(target=run, name="wa-campaigns", daemon=True).start()
    else:
        tasks.send_wa_campaigns.delay(str(workspace_id))


def pause(c: WhatsAppCampaign, reason: str | None, *, notify: bool = False) -> None:
    from app.services import notifications

    c.status, c.paused_reason = "paused", (reason or None) and reason[:300]
    if notify:
        ws = db.session.get(Workspace, c.workspace_id)
        notifications.notify(c.workspace_id, [c.launched_by or ws.owner_id], "wa_campaign", f"Campaign paused: {c.name}", reason, f"/app/campaigns/{c.id}")


def cancel(c: WhatsAppCampaign) -> int:
    c.status, c.finished_at = "cancelled", utcnow()
    return db.session.query(WhatsAppCampaignRecipient).filter(WhatsAppCampaignRecipient.campaign_id == c.id, WhatsAppCampaignRecipient.status == "queued") \
        .update({"status": "skipped", "detail": "Campaign cancelled before their turn"}, synchronize_session=False)


# ---- sending -----------------------------------------------------------------------------------------------------

def process_all() -> dict:
    """Every-minute job, RLS bypassed by the job wrapper: each workspace with something due."""
    now = utcnow()
    wids = [w for (w,) in db.session.query(WhatsAppCampaign.workspace_id).filter(
        or_(WhatsAppCampaign.status == "sending", (WhatsAppCampaign.status == "scheduled") & (WhatsAppCampaign.scheduled_at <= now))).distinct().limit(200)]
    from app.services.features import only_with

    wids = only_with(wids, "whatsapp_integration")  # Starter mode: paused while WhatsApp is off, carries on when it is back
    out: Counter = Counter()
    for wid in wids:
        out.update(process(wid))
    from app.services import wa_flows

    out.update({f"followup_{k}": v for k, v in wa_flows.process_followups().items()})  # flow reminders go out even when no campaign is sending
    return dict(out)


def _lock(workspace_id, ttl: int) -> bool:
    return cache.set_once(f"wa-campaigns-lock:{workspace_id}", ttl)


def _unlock(workspace_id) -> None:
    c = cache.client()
    try:
        if c:
            c.delete(f"wa-campaigns-lock:{workspace_id}")
    except Exception:
        pass


def process(workspace_id, *, budget: float | None = None) -> dict:
    from app.core.tenant import tenant_scope

    wid = uuid.UUID(str(workspace_id))
    budget = BUDGET_SECONDS if budget is None else budget
    if not _lock(wid, int(budget) + 120):
        return {"busy": 1}
    try:
        with tenant_scope(wid):
            return _process(wid, budget)
    finally:
        _unlock(wid)


def _process(wid, budget: float) -> dict:
    from app.services import whatsapp

    out: Counter = Counter()
    t0, now = time.monotonic(), utcnow()
    ws = db.session.get(Workspace, wid)
    cfg = settings_for(ws)
    db.session.query(WhatsAppCampaignRecipient).filter(
        WhatsAppCampaignRecipient.workspace_id == wid, WhatsAppCampaignRecipient.status == "sending", WhatsAppCampaignRecipient.updated_at < now - STUCK_AFTER) \
        .update({"status": "failed", "detail": "Interrupted while sending. Not retried, so nobody gets it twice."}, synchronize_session=False)
    for c in db.session.query(WhatsAppCampaign).filter(WhatsAppCampaign.workspace_id == wid, WhatsAppCampaign.status == "scheduled", WhatsAppCampaign.scheduled_at <= now):
        c.status, c.started_at = "sending", now
    db.session.commit()
    campaigns = db.session.query(WhatsAppCampaign).filter(WhatsAppCampaign.workspace_id == wid, WhatsAppCampaign.status == "sending") \
        .order_by(WhatsAppCampaign.started_at, WhatsAppCampaign.created_at).all()
    if not campaigns:
        return dict(out)
    if in_quiet_hours(ws, cfg):
        out["quiet_hours"] += 1
        return dict(out)
    try:
        i = whatsapp.connection(wid)
    except ApiError as e:
        for c in campaigns:
            pause(c, e.message, notify=True)
        db.session.commit()
        return {"paused": len(campaigns)}
    if (health(i).get("quality") or "") == "RED":
        for c in campaigns:
            pause(c, "Meta rates your WhatsApp number's quality as low, so sending stopped to protect it. Check WhatsApp Manager, then resume.", notify=True)
        db.session.commit()
        return {"paused": len(campaigns)}
    left = int(cfg["daily_limit"]) - sent_today(ws)
    for c in campaigns:
        if left <= 0:
            out["daily_limit"] += 1
            break
        if time.monotonic() - t0 > budget:
            break
        sent, stop = _work(c, ws, i, left, t0, budget, out)
        left -= sent
        if stop:
            break
    return dict(out)


def _work(c: WhatsAppCampaign, ws: Workspace, i: Integration, left: int, t0: float, budget: float, out: Counter) -> tuple[int, bool]:
    """Send this campaign's queue until the day's limit, the time budget or a reason to stop. Returns (sent, stop the run)."""
    cid = c.id
    try:
        media = header_media(i, c)
        db.session.commit()
    except ApiError as e:
        db.session.rollback()
        c = db.session.get(WhatsAppCampaign, cid)
        pause(c, f"The header file couldn't be sent to WhatsApp: {e.message}", notify=True)
        db.session.commit()
        return 0, False
    sent, streak = 0, 0
    while sent < left and time.monotonic() - t0 <= budget:
        c = db.session.get(WhatsAppCampaign, cid)
        db.session.refresh(c)
        if c.status != "sending":
            return sent, False
        rows = db.session.query(WhatsAppCampaignRecipient).filter(WhatsAppCampaignRecipient.campaign_id == cid, WhatsAppCampaignRecipient.status == "queued") \
            .order_by(WhatsAppCampaignRecipient.created_at, WhatsAppCampaignRecipient.id).limit(min(BATCH, left - sent)) \
            .with_for_update(skip_locked=True).all()
        if not rows:
            _maybe_finish(c)
            db.session.commit()
            return sent, False
        ids = [r.id for r in rows]
        for r in rows:
            r.status = "sending"
        db.session.commit()  # claimed: no other worker will send these
        for n, rid in enumerate(ids):
            r = db.session.get(WhatsAppCampaignRecipient, rid)
            result = _send_one(r, c, ws, i, media)
            out[result] += 1
            if result == "sent":
                sent, streak = sent + 1, 0
            elif result == "failed":
                streak += 1
            elif result in ("pause", "slow_down"):
                rest = ids[n:]
                db.session.query(WhatsAppCampaignRecipient).filter(WhatsAppCampaignRecipient.id.in_(rest)) \
                    .update({"status": "queued"}, synchronize_session=False)
                db.session.commit()
                return sent, result == "slow_down"
            if streak >= FAIL_STREAK:
                rest = ids[n + 1:]
                if rest:
                    db.session.query(WhatsAppCampaignRecipient).filter(WhatsAppCampaignRecipient.id.in_(rest)) \
                        .update({"status": "queued"}, synchronize_session=False)
                c = db.session.get(WhatsAppCampaign, cid)
                pause(c, f"{FAIL_STREAK} messages in a row didn't go out. Last reason: {r.detail}", notify=True)
                db.session.commit()
                return sent, False
    return sent, False


def _send_one(r: WhatsAppCampaignRecipient, c: WhatsAppCampaign, ws: Workspace, i: Integration, media) -> str:
    from app.services import whatsapp

    etype, model, eid = ("lead", Lead, r.lead_id) if r.lead_id else ("contact", Contact, r.contact_id)
    entity = db.session.get(model, eid) if eid else None
    if entity is None or entity.deleted_at is not None:
        return _finish_row(r, "skipped", "Deleted from the CRM before their turn")
    if entity.wa_marketing == "stopped":
        return _finish_row(r, "skipped", "Asked to stop WhatsApp offers before their turn")
    ctx = context(etype, entity, ws)
    t = c.template or {}
    params = [fill(p, ctx).strip()[:1000] or "-" for p in (c.params or [])][: int(t.get("body_params") or 0)]
    if c.flow:
        from app.services import wa_flows

        t = {**t, "button_payloads": wa_flows.opening_payloads(c, r)}
    try:
        m = whatsapp.send(i, etype, entity, template={**t, "params": params}, automated=True, header_media=media, campaign_id=c.id,
                          activity_title=f"Campaign “{c.name}” sent on WhatsApp", activity_data={"campaign_id": str(c.id)})
    except ApiError as e:
        db.session.rollback()
        r = db.session.get(WhatsAppCampaignRecipient, r.id)
        c = db.session.get(WhatsAppCampaign, c.id)
        if e.code in ("whatsapp_reconnect", "whatsapp_not_connected", *whatsapp.ACCOUNT_BLOCKED_CODES):
            pause(c, e.message, notify=True)
            db.session.commit()
            return "pause"
        if e.code == "whatsapp_template_missing":
            pause(c, "The template isn't approved for this number any more, so sending stopped. Check it in WhatsApp templates.", notify=True)
            db.session.commit()
            return "pause"
        if e.code in ("whatsapp_unreachable", "whatsapp_rate_limited"):
            return "slow_down"  # try again on the next run
        return _finish_row(r, "failed", e.message)
    r.status, r.sent_at, r.whatsapp_message_id, r.detail = "sent", utcnow(), m.id, None
    db.session.commit()
    return "sent"


def _finish_row(r: WhatsAppCampaignRecipient, status: str, detail: str) -> str:
    r.status, r.detail = status, detail[:300]
    db.session.commit()
    return status


def _maybe_finish(c: WhatsAppCampaign) -> None:
    from app.services import notifications

    waiting = db.session.query(WhatsAppCampaignRecipient.id).filter(
        WhatsAppCampaignRecipient.campaign_id == c.id, WhatsAppCampaignRecipient.status.in_(("queued", "sending"))).first()
    if waiting or c.status != "sending":
        return
    c.status, c.finished_at = "done", utcnow()
    n = counts(c)
    ws = db.session.get(Workspace, c.workspace_id)
    notifications.notify(c.workspace_id, [c.launched_by or ws.owner_id], "wa_campaign", f"Campaign sent: {c.name}",
                         f"{n['sent']} sent" + (f", {n['failed'] + n['skipped']} not sent" if n["failed"] + n["skipped"] else ""), f"/app/campaigns/{c.id}")


# ---- what comes back -----------------------------------------------------------------------------------------------

def _when(s: dict) -> dt.datetime:
    ts = str(s.get("timestamp") or "")
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc) if ts.isdigit() else utcnow()


def on_status(m: WhatsAppMessage, new: str, s: dict) -> None:
    r = db.session.query(WhatsAppCampaignRecipient).filter_by(campaign_id=m.campaign_id, whatsapp_message_id=m.id).first()
    if r is None:
        return
    when = _when(s)
    if new == "delivered":
        r.delivered_at = r.delivered_at or when
    elif new == "read":
        r.delivered_at, r.read_at = r.delivered_at or when, r.read_at or when
    elif new == "failed":
        err = (s.get("errors") or [{}])[0]
        code = err.get("code")
        r.error_code = int(code) if str(code or "").isdigit() else None
        r.detail = (ERRORS.get(r.error_code) or (err.get("error_data") or {}).get("details") or err.get("title") or "Not delivered")[:300]
        r.status = "failed"
        if r.error_code == 131050:
            r.status = "opted_out"
            entity = db.session.get(Lead, r.lead_id) if r.lead_id else db.session.get(Contact, r.contact_id) if r.contact_id else None
            if entity is not None:
                set_consent(entity, "stopped", "Turned off your marketing messages in WhatsApp")


def on_inbound(ws_id, phone: str, text: str, etype: str, entity, *, button: bool = False) -> None:
    """A message from a client: STOP / START, or a reply to a campaign they got in the last week."""
    word = " ".join((text or "").lower().replace("’", "'").strip(" .!\n\t").split())
    now = utcnow()
    last = db.session.query(WhatsAppCampaignRecipient).filter(
        WhatsAppCampaignRecipient.workspace_id == ws_id, WhatsAppCampaignRecipient.phone == phone, WhatsAppCampaignRecipient.sent_at >= now - REPLY_WINDOW) \
        .order_by(WhatsAppCampaignRecipient.sent_at.desc()).first()
    if word in STOP_WORDS:
        set_consent(entity, "stopped", "Tapped “Stop promotions”" if button else f"Replied “{text.strip()[:30]}” on WhatsApp")
        if last is not None:
            last.status, last.replied_at = "opted_out", last.replied_at or now
        return
    if word in START_WORDS and entity.wa_marketing == "stopped":
        set_consent(entity, "allowed", f"Replied “{text.strip()[:30]}” on WhatsApp")
    if last is not None and last.replied_at is None:
        last.replied_at = now


# ---- reports -----------------------------------------------------------------------------------------------------

def counts(c: WhatsAppCampaign) -> dict:
    R = WhatsAppCampaignRecipient
    row = db.session.query(
        func.count(R.id), func.count(R.sent_at), func.count(R.delivered_at), func.count(R.read_at), func.count(R.replied_at),
        func.count().filter(R.status == "failed"), func.count().filter(R.status == "opted_out"), func.count().filter(R.status == "skipped"),
        func.count().filter(R.status.in_(("queued", "sending"))),
    ).filter(R.campaign_id == c.id).one()
    keys = ("total", "sent", "delivered", "read", "replied", "failed", "opted_out", "skipped", "waiting")
    return dict(zip(keys, (int(x or 0) for x in row)))


def counts_many(ids: list) -> dict:
    R = WhatsAppCampaignRecipient
    if not ids:
        return {}
    rows = db.session.query(R.campaign_id, func.count(R.id), func.count(R.sent_at), func.count(R.delivered_at), func.count(R.read_at), func.count(R.replied_at),
                            func.count().filter(R.status.in_(("failed", "opted_out", "skipped"))), func.count().filter(R.status.in_(("queued", "sending"))),
                            func.count().filter(R.status == "failed"), func.count().filter(R.status == "opted_out"), func.count().filter(R.status == "skipped")) \
        .filter(R.campaign_id.in_(ids)).group_by(R.campaign_id).all()
    keys = ("total", "sent", "delivered", "read", "replied", "not_sent", "waiting", "failed", "opted_out", "skipped")
    return {cid: dict(zip(keys, (int(x or 0) for x in rest))) for cid, *rest in rows}


# What the owner can do about each reason a message didn't go out (or stopped offers), by Meta error code first.
TIPS = {
    131049: "Nothing to fix. WhatsApp caps how many offers one person gets from all businesses. Try them again in a few days; you weren't charged.",
    131050: "They're marked Stopped and won't get campaigns again. You can still chat with them normally when they message you.",
    131026: "Check the number with the buyer or call them: it may not be on WhatsApp, or their app needs updating.",
    131047: "Send them an approved template from their WhatsApp tab to restart the chat.",
    131051: "Use a template without a video header or unusual buttons for these people.",
    131053: "Upload the header photo or PDF again (JPG or PNG, or a PDF), then copy the campaign for those people.",
    130472: "Nothing to fix: Meta is running a test on your number and held these back. Not charged.",
    131021: "Remove your own business number from the list.",
}
TIP_WORDS = [  # (words in the reason, tip) when Meta sent no code we know
    ("cancelled before", "You cancelled the campaign before their turn. Copy it to reach them later."),
    ("deleted from the crm", "They were deleted from the CRM, so the message was held back."),
    ("asked to stop", "They asked to stop offers before their turn, so they were left out."),
    ("interrupted while sending", "Open their WhatsApp tab to see whether it arrived before sending to them again."),
    ("reconnect", "Reconnect WhatsApp in Integrations, then resume or copy the campaign."),
    ("not approved", "Check the template in Campaigns, Templates. Meta may have paused or rejected it."),
    ("recipient", "Check the number is a WhatsApp number in the right country format."),
]
STATUS_TIP = {
    "failed": "Open one of these people to see their chat. If many fail the same way, check Integrations, WhatsApp.",
    "skipped": "These were never sent and not charged.",
    "opted_out": "They won't get campaigns again. Their WhatsApp offers setting now shows Stopped.",
}


def _tip(status: str, code: int | None, detail: str | None) -> str:
    if code in TIPS:
        return TIPS[code]
    low = (detail or "").lower()
    for words, tip in TIP_WORDS:
        if words in low:
            return tip
    return STATUS_TIP.get(status, STATUS_TIP["failed"])


def detail_from_meta(status: str, code: int | None) -> bool:
    """True when a failed recipient's reason is Meta's own text. A code the CRM has its own wording for (ERRORS) isn't."""
    return status == "failed" and code is not None and code not in ERRORS


def reasons(c: WhatsAppCampaign) -> list[dict]:
    """People who didn't get the message (or stopped offers) grouped by reason, biggest first, each with what to do."""
    R = WhatsAppCampaignRecipient
    rows = db.session.query(R.status, R.error_code, R.detail, func.count()).filter(
        R.campaign_id == c.id, R.status.in_(("failed", "skipped", "opted_out"))).group_by(R.status, R.error_code, R.detail).all()
    groups: dict[tuple, dict] = {}
    for status, code, detail, n in rows:
        label = ERRORS.get(code) if code in ERRORS else (detail or ("Replied STOP or tapped Stop promotions" if status == "opted_out" else "No reason given by WhatsApp"))
        key = (status, code if code in ERRORS else None, label)
        g = groups.setdefault(key, {"status": status, "code": key[1], "reason": label, "count": 0, "tip": _tip(status, code, detail),
                                                     "from_meta": detail_from_meta(status, code)})
        g["count"] += int(n)
    return sorted(groups.values(), key=lambda g: (-g["count"], g["reason"]))


def timeline(c: WhatsAppCampaign, tz: str | None) -> dict:
    """Sent, delivered, read and replied counted per hour (or per day once a campaign spans more than two days), in the workspace's time zone."""
    import zoneinfo

    R = WhatsAppCampaignRecipient
    try:
        zone = zoneinfo.ZoneInfo(tz or "Asia/Kolkata")
    except Exception:  # noqa: BLE001 - a bad zone name falls back to India
        zone = zoneinfo.ZoneInfo("Asia/Kolkata")
    cols = {"sent": R.sent_at, "delivered": R.delivered_at, "read": R.read_at, "replied": R.replied_at}
    first, last = db.session.query(func.min(R.sent_at), func.greatest(func.max(R.sent_at), func.max(R.delivered_at), func.max(R.read_at), func.max(R.replied_at))) \
        .filter(R.campaign_id == c.id).one()
    if first is None:
        return {"unit": "hour", "points": []}
    unit = "day" if (last or first) - first > dt.timedelta(hours=48) else "hour"
    out: dict[str, dict] = {}
    for key, col in cols.items():
        b = func.date_trunc(unit, func.timezone(str(zone), col))
        for at, n in db.session.query(b, func.count()).filter(R.campaign_id == c.id, col.isnot(None)).group_by(b).all():
            out.setdefault(at.isoformat(), {"at": at.isoformat(), "sent": 0, "delivered": 0, "read": 0, "replied": 0})[key] = int(n)
    # fill the gaps so the chart doesn't jump across empty hours (capped so a long campaign stays light)
    step = dt.timedelta(days=1) if unit == "day" else dt.timedelta(hours=1)
    keys = sorted(out)
    if keys:
        cur, end, filled = dt.datetime.fromisoformat(keys[0]), dt.datetime.fromisoformat(keys[-1]), []
        while cur <= end and len(filled) < 240:
            k = cur.isoformat()
            filled.append(out.get(k, {"at": k, "sent": 0, "delivered": 0, "read": 0, "replied": 0}))
            cur += step
        return {"unit": unit, "points": filled}
    return {"unit": unit, "points": []}


def next_send_note(ws: Workspace, c: WhatsAppCampaign) -> str | None:
    """Why a sending campaign isn't moving right now, in words."""
    if c.status != "sending":
        return None
    cfg = settings_for(ws)
    if in_quiet_hours(ws, cfg):
        return f"Waiting for {int(cfg['quiet_start']) % 12 or 12} {'AM' if int(cfg['quiet_start']) < 12 else 'PM'}: no messages go out in quiet hours."
    if sent_today(ws) >= int(cfg["daily_limit"]):
        return f"Today's limit of {int(cfg['daily_limit']):,} messages is used up. It carries on tomorrow."
    return None


RECEIPTS_GRACE = dt.timedelta(minutes=10)


def receipts_note(c: WhatsAppCampaign, n: dict) -> str | None:
    """Sent but no receipt has come back at all after a while: Meta isn't reaching our webhook, so Delivered and Read stay at 0."""
    if not n.get("sent") or n.get("delivered") or n.get("failed") or n.get("opted_out"):
        return None
    R = WhatsAppCampaignRecipient
    first = db.session.query(func.min(R.sent_at)).filter(R.campaign_id == c.id).scalar()
    if first is None or first > utcnow() - RECEIPTS_GRACE:
        return None
    return ("WhatsApp hasn't sent back a single delivery or read receipt for this campaign, so Delivered and Read stay at 0 even if people got it. "
            "In your Meta app, open WhatsApp › Configuration and check the webhook URL is this CRM's (Integrations › WhatsApp › Manage) "
            "and that the “messages” field is subscribed.")


def serialize(c: WhatsAppCampaign, ws: Workspace, n: dict | None = None, *, full: bool = False) -> dict:
    cfg = settings_for(ws)
    d = c.to_dict()
    d.pop("header_media", None)
    d["flow_name"] = (c.flow or {}).get("name") if c.flow else None
    if c.flow_id and not d["flow_name"]:
        from app.models import WhatsAppFlow

        f = db.session.get(WhatsAppFlow, c.flow_id)
        d["flow_name"] = f.name if f else None
    d["flow"] = bool(c.flow)  # the copy taken at launch; the page asks /flow-report for the numbers
    d["audience"] = audience_view(c.audience)
    n = n if n is not None else (counts(c) if full else None)
    d["counts"] = n
    if n is not None:
        delivered = n.get("delivered", 0)
        each = price(cfg, (c.template or {}).get("category"))
        d["spent"] = float(round(each * delivered, 2))
        # the likely final bill: delivered so far, plus sent and not yet confirmed, plus everyone still waiting their turn
        out_now = n.get("failed", 0) + n.get("opted_out", 0) if "failed" in n else n.get("not_sent", 0)
        likely = delivered + n.get("waiting", 0) + max(n.get("sent", 0) - delivered - out_now, 0)
        d["estimate"] = float(round(each * likely, 2))
        d["price_each"] = float(round(each, 2))
    d["note"] = next_send_note(ws, c) if full else None
    d["receipts_note"] = receipts_note(c, n) if full and n is not None else None
    return d

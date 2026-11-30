"""Do this next": one clear next step for every open lead, picked by fixed rules (no AI, so it is instant, free and the same every time).

Rules run in priority order and the first that fits wins. Everything is read in a few batched queries so the leads list and the
home list can ask for many leads at once.
"""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import func

from app.extensions import db
from app.models import TASK_OPEN, Call, Lead, Meeting, Task, Unit, WhatsAppMessage
from app.models.base import utcnow
from app.services import lead_visibility, reporting
from app.services.ai.actions import _tz, when_label

CLOSED = ("converted", "lost", "unqualified")
NEW_CALL_MINUTES = 15  # a fresh enquiry should hear back within this long
COOL_DAYS = 7  # an interested lead with no contact for this long needs re-engaging
VISIT_FOLLOW_UP_HOURS = 24  # after a site visit, follow up within a day
HOLD_WARN_HOURS = 24

# urgency → how the UI colours it; lower rank sorts first on the home list
URGENCY_RANK = {"now": 0, "overdue": 1, "today": 2, "soon": 3, "later": 4, "none": 5}


def _ago(d: dt.timedelta) -> str:
    m = int(d.total_seconds() // 60)
    if m < 60:
        return f"{max(1, m)} min"
    h = m // 60
    if h < 48:
        return f"{h} hour{'s' if h != 1 else ''}"
    return f"{h // 24} days"


def _day(d: dt.datetime) -> str:
    return d.astimezone(_tz()).strftime("%d %b").lstrip("0")


def _facts(ids: list[uuid.UUID], now: dt.datetime) -> dict[uuid.UUID, dict]:
    """Everything the rules need, for many leads at once."""
    f: dict[uuid.UUID, dict] = {i: {"last_touch": None, "wa_waiting": None, "missed_call": None, "last_call": None, "visit_next": None,
                                    "visit_unlogged": None, "visit_done": None, "visits": 0, "task_overdue": None, "task_count": 0, "hold": None} for i in ids}
    if not ids:
        return f
    s = db.session

    def touch(lid, when):
        if when and (f[lid]["last_touch"] is None or when > f[lid]["last_touch"]):
            f[lid]["last_touch"] = when

    # WhatsApp: the latest message each way
    for lid, direction, last in s.query(WhatsAppMessage.lead_id, WhatsAppMessage.direction, func.max(WhatsAppMessage.created_at)).filter(
            WhatsAppMessage.lead_id.in_(ids)).group_by(WhatsAppMessage.lead_id, WhatsAppMessage.direction):
        f[lid]["wa_in" if direction == "inbound" else "wa_out"] = last
        if direction == "outbound":
            touch(lid, last)
    for lid in ids:
        wi, wo = f[lid].get("wa_in"), f[lid].get("wa_out")
        if wi and (wo is None or wo < wi) and now - wi < dt.timedelta(days=3):
            f[lid]["wa_waiting"] = wi

    # Calls: the latest one, and any missed incoming call nobody returned
    calls = s.query(Call).filter(Call.lead_id.in_(ids), Call.deleted_at.is_(None), Call.status != "scheduled").order_by(Call.created_at.desc()).limit(len(ids) * 6).all()
    for c in calls:
        when = c.occurred_at or c.created_at
        if f[c.lead_id]["last_call"] is None:
            f[c.lead_id]["last_call"] = c
        if c.status in ("completed", "in_progress") and c.outcome != "no_answer":
            touch(c.lead_id, when)
    for c in calls:
        when = c.occurred_at or c.created_at
        if c.direction == "inbound" and c.status in ("missed", "failed") and now - when < dt.timedelta(days=3):
            last = f[c.lead_id]["last_touch"]
            if (last is None or last < when) and f[c.lead_id]["missed_call"] is None:
                f[c.lead_id]["missed_call"] = when

    # Site visits / meetings
    for m in s.query(Meeting).filter(Meeting.lead_id.in_(ids), Meeting.deleted_at.is_(None), Meeting.status != "canceled").order_by(Meeting.starts_at):
        x = f[m.lead_id]
        if m.kind == "site_visit":
            x["visits"] += 1
        if m.status == "completed":
            touch(m.lead_id, m.ends_at)
            if m.kind == "site_visit":
                x["visit_done"] = m  # ordered by time, so the last one wins
        elif m.starts_at >= now - dt.timedelta(hours=1):
            if x["visit_next"] is None:
                x["visit_next"] = m
        elif m.kind == "site_visit":
            x["visit_unlogged"] = m

    # Open tasks
    day_start = reporting.day_start(now)
    for t in s.query(Task).filter(Task.lead_id.in_(ids), Task.deleted_at.is_(None), Task.status.in_(TASK_OPEN)).order_by(Task.due_at.asc().nullslast()):
        x = f[t.lead_id]
        x["task_count"] += 1
        if t.due_at and t.due_at < now and x["task_overdue"] is None:
            x["task_overdue"] = t
        if t.due_at and t.due_at < day_start + dt.timedelta(days=1) and x.get("task_today") is None:
            x["task_today"] = t

    # Flats held for them
    for u in s.query(Unit).filter(Unit.hold_lead_id.in_(ids), Unit.status == "on_hold", Unit.deleted_at.is_(None)):
        f[u.hold_lead_id]["hold"] = u
    return f


def _action(kind, title, reason, urgency, cta, due=None, **extra) -> dict:
    return {"kind": kind, "title": title, "reason": reason, "urgency": urgency, "cta": cta, "due_at": due.isoformat() if due else None, **extra}


def decide(lead: Lead, x: dict, now: dt.datetime) -> dict | None:
    """The single most useful next step for this lead, or None if it is closed."""
    if lead.status in CLOSED:
        return None
    first = lead.first_name or "them"
    last_touch = max([t for t in (lead.last_contacted_at, x["last_touch"]) if t], default=None)
    day_end = reporting.day_start(now) + dt.timedelta(days=1)

    if lead.status == "pending_review":
        return _action("review", "Accept or reject this enquiry", "It came in from a property portal and is waiting for review.", "now", "open")
    if x["wa_waiting"]:
        return _action("reply_whatsapp", f"Reply to {first} on WhatsApp", f"They messaged {_ago(now - x['wa_waiting'])} ago and nobody has replied yet.", "now", "whatsapp", x["wa_waiting"])
    if x["missed_call"]:
        return _action("call_back", f"Call {first} back", f"They called {_ago(now - x['missed_call'])} ago and the call was missed.", "now", "call", x["missed_call"])
    if last_touch is None and lead.status == "new":
        waited = now - lead.created_at
        late = waited > dt.timedelta(minutes=NEW_CALL_MINUTES)
        return _action("first_call", f"Call {first} now", (f"New enquiry, waiting {_ago(waited)} without a call. Quick replies win deals." if late else
                                                            "New enquiry. Calling in the first few minutes makes a booking far more likely."),
                       "overdue" if late else "now", "call", lead.created_at)
    v = x["visit_next"]
    if v and v.starts_at < day_end:
        what = "site visit" if v.kind == "site_visit" else "meeting"
        return _action("confirm_visit", f"Confirm today's {what} with {first}", f"{v.title}, {when_label(v.starts_at)}. Send the location and a reminder.", "today", "whatsapp", v.starts_at,
                       meeting_id=str(v.id))
    if x["visit_unlogged"]:
        m = x["visit_unlogged"]
        return _action("log_visit", "Note how the site visit went", f"The visit on {_day(m.starts_at)} is still marked as scheduled. Log whether it happened and what {first} thought.",
                       "overdue", "visit_log", m.starts_at, meeting_id=str(m.id))
    h = x["hold"]
    if h and h.hold_until and h.hold_until < now + dt.timedelta(hours=HOLD_WARN_HOURS):
        return _action("hold_decision", f"Get a booking decision on flat {h.number}", f"The hold for {first} ends in {_ago(max(h.hold_until - now, dt.timedelta(minutes=1)))}. Ask for the token or release it.",
                       "today", "call", h.hold_until, unit_id=str(h.id), project_id=str(h.project_id))
    d = x["visit_done"]
    if d and (last_touch is None or last_touch <= d.ends_at + dt.timedelta(minutes=30)) and now - d.ends_at > dt.timedelta(hours=2):
        late = now - d.ends_at > dt.timedelta(hours=VISIT_FOLLOW_UP_HOURS)
        return _action("visit_follow_up", f"Follow up on {first}'s site visit", f"They visited on {_day(d.ends_at)} and nobody has spoken to them since. Ask what they liked and share the price.",
                       "overdue" if late else "today", "call", d.ends_at, meeting_id=str(d.id))
    t = x["task_overdue"]
    if t:
        return _action("task", t.title, f"This to-do was due {_ago(now - t.due_at)} ago.", "overdue", "task", t.due_at, task_id=str(t.id))
    fu = lead.next_follow_up_at
    if fu and fu < now:
        return _action("follow_up", f"Follow up with {first}", f"The follow-up was due {_ago(now - fu)} ago.", "overdue", "call", fu)
    if fu and fu < day_end:
        return _action("follow_up", f"Follow up with {first} today", "A follow-up is planned for today.", "today", "call", fu)
    t = x.get("task_today")
    if t:
        return _action("task", t.title, "This to-do is due today.", "today", "task", t.due_at, task_id=str(t.id))
    c = x["last_call"]
    if c and c.outcome == "no_answer" and (last_touch is None or last_touch <= (c.occurred_at or c.created_at)):
        return _action("retry", f"Try {first} again, or send a WhatsApp", f"The last call on {_day((c.occurred_at or c.created_at))} wasn't answered.", "soon", "whatsapp", c.occurred_at or c.created_at)
    if not (lead.budget_max or lead.budget_min) or not (lead.bhk or lead.property_type):
        missing = [w for w, ok in (("budget", lead.budget_max or lead.budget_min), ("size", lead.bhk or lead.property_type), ("preferred area", lead.location)) if not ok]
        return _action("qualify", f"Ask {first} about their {' and '.join(missing[:2])}", "Without it the CRM can't suggest the right flats.", "soon", "edit")
    if v:
        return _action("upcoming_visit", f"Site visit with {first} on {_day(v.starts_at)}", "Everything's set. Send a reminder the day before.", "later", "none", v.starts_at, meeting_id=str(v.id))
    if not x["visits"] and lead.status in ("contacted", "qualified"):
        return _action("book_visit", f"Book a site visit for {first}", "They know what they want but haven't seen a flat yet. Share 2 or 3 matching flats and offer a visit.", "soon", "visit")
    if last_touch and now - last_touch > dt.timedelta(days=COOL_DAYS):
        return _action("re_engage", f"Re-engage {first}", f"No contact for {(now - last_touch).days} days. Share something new, like a fresh flat or a price update.", "soon", "whatsapp", last_touch)
    if not fu:
        return _action("plan", f"Set the next follow-up with {first}", "Nothing is planned, so this lead could slip through.", "soon", "follow_up")
    return _action("on_track", "On track", f"Next follow-up on {_day(fu)}.", "none", "none", fu)


def for_leads(leads: list[Lead], now: dt.datetime | None = None) -> dict[uuid.UUID, dict | None]:
    now = now or utcnow()
    open_ = [l for l in leads if l.status not in CLOSED]
    facts = _facts([l.id for l in open_], now)
    return {l.id: (decide(l, facts[l.id], now) if l.id in facts else None) for l in leads}


def queue(workspace_id, owner_ids: list | None, limit: int = 20) -> list[dict]:
    """The home "Do this next" list: the most urgent step on each open lead, most urgent first."""
    q = lead_visibility.apply(db.session.query(Lead).filter(Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None), Lead.status.notin_(CLOSED)))
    if owner_ids is not None:
        q = q.filter(Lead.owner_id.in_(owner_ids))
    # Look at the leads most likely to need something first; capped so a big workspace stays fast.
    leads = q.order_by(Lead.next_follow_up_at.asc().nullslast(), Lead.last_activity_at.desc().nullslast()).limit(400).all()
    acts = for_leads(leads)
    rows = []
    for l in leads:
        a = acts.get(l.id)
        if not a or a["urgency"] in ("none", "later"):
            continue
        rows.append({**a, "lead": {"id": str(l.id), "name": l.name, "status": l.status, "score": l.score, "owner_id": str(l.owner_id) if l.owner_id else None,
                                   "hint": " · ".join(x for x in (l.bhk, l.location) if x)}})
    rows.sort(key=lambda r: (URGENCY_RANK[r["urgency"]], -(r["lead"]["score"] or 0)))
    return rows[:limit]

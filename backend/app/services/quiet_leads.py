"""Quiet leads: once a week, ask each rep to close the leads of theirs that have gone quiet.

The owner picks how many days without a response make a lead "quiet" (7 to 30) and the day of the week the check runs.
On that day each rep gets a pop-up listing their own quiet leads, ticks the ones that are dead and marks them all at once
(status "lost", with a "Dead lead" reason).

A lead is quiet when, for the chosen number of days:
- it is the rep's, open (not converted, lost, not interested or awaiting review) and at least that old;
- it has been worked at some point: a lead still "new" that nobody ever contacted or called is left alone, it hasn't had
  its chance yet;
- nobody contacted it, no call got through (unanswered attempts don't count: they are the client not responding),
  no site visit or meeting was held or is booked, and no note says the client is interested.

Settings live in `Workspace.settings["quiet_leads"]`. When a rep closes the pop-up (or marks leads) the day is remembered
in `User.preferences["quiet_leads_seen"][workspace id]`, so it shows once per check day.
"""
from __future__ import annotations

import datetime as dt
import re
import uuid

from sqlalchemy import and_, exists, func, not_, or_, select

from app.extensions import db
from app.models import Call, Lead, Meeting, Note, User, Workspace
from app.models.base import utcnow

DEFAULTS = {"enabled": True, "days": 15, "weekday": 0}  # weekday: 0 = Monday … 6 = Sunday
MIN_DAYS, MAX_DAYS = 7, 30
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
NOT_OPEN = ("converted", "lost", "unqualified", "pending_review")
DEAD_STATUS = "lost"
LIMIT = 200  # one pop-up never lists more than this; the rest show up next week

# Call attempts that didn't reach the client: these are the lead not responding, not a sign of life.
_NO_RESPONSE_STATUS = ("scheduled", "canceled", "missed", "failed", "ringing")
_NO_RESPONSE_OUTCOME = ("no_answer",)

_NEGATIVE = re.compile(r"\b(not|isn'?t|wasn'?t|no longer|never|un|dis)[\s-]*(really\s+)?(interest\w*|keen)|\bno\s+interest\b", re.I)
_POSITIVE = re.compile(
    r"\binterest(ed|ing)?\b|\bkeen\b|\blik(ed|es)\b|\bshort[\s-]?list|\bwants?\s+to\s+(visit|see|book|buy|meet)|\bwill\s+(visit|come|book)"
    r"|\bcall\s*back\b|\btoken\b|\bbooking\b|\bnegotiat", re.I)


def mentions_interest(text: str | None) -> bool:
    """True when a note says the client is interested ("very interested", "liked the 3 BHK"), not when it says they aren't."""
    if not text:
        return False
    return bool(_POSITIVE.search(_NEGATIVE.sub(" ", text)))


# ---- settings -------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    saved = {k: v for k, v in ((ws.settings or {}).get("quiet_leads") or {}).items() if k in DEFAULTS}
    out = {**DEFAULTS, **saved}
    out["days"] = min(max(int(out["days"]), MIN_DAYS), MAX_DAYS)
    out["weekday"] = int(out["weekday"]) % 7
    return out


def save_settings(ws: Workspace, changes: dict) -> dict:
    ws.settings = {**(ws.settings or {}), "quiet_leads": {**settings_for(ws), **changes}}
    return settings_for(ws)


def today_local(ws: Workspace, now: dt.datetime | None = None) -> dt.date:
    from app.services import attendance

    return (now or utcnow()).astimezone(attendance.tz(ws)).date()


# ---- finding quiet leads --------------------------------------------------------------------

def quiet_leads(ws: Workspace, user_id: uuid.UUID, days: int | None = None, now: dt.datetime | None = None) -> list[Lead]:
    """The user's own leads that have been quiet for `days` (default: the workspace setting), oldest contact first."""
    days = days or settings_for(ws)["days"]
    now = now or utcnow()
    cutoff = now - dt.timedelta(days=days)

    any_call = exists().where(Call.lead_id == Lead.id, Call.deleted_at.is_(None), Call.status.notin_(("scheduled", "canceled")))
    answered = exists().where(
        Call.lead_id == Lead.id, Call.deleted_at.is_(None), Call.status.notin_(_NO_RESPONSE_STATUS),
        or_(Call.outcome.is_(None), Call.outcome.notin_(_NO_RESPONSE_OUTCOME)),
        func.coalesce(Call.occurred_at, Call.scheduled_at, Call.created_at) >= cutoff)
    met = exists().where(Meeting.lead_id == Lead.id, Meeting.deleted_at.is_(None), Meeting.status != "canceled", Meeting.starts_at >= cutoff)
    never_approached = and_(Lead.status == "new", Lead.last_contacted_at.is_(None), not_(any_call))

    q = (select(Lead).where(
        Lead.workspace_id == ws.id, Lead.owner_id == user_id, Lead.deleted_at.is_(None), Lead.status.notin_(NOT_OPEN),
        Lead.created_at < cutoff, not_(never_approached),
        or_(Lead.last_contacted_at.is_(None), Lead.last_contacted_at < cutoff),
        not_(answered), not_(met))
        .order_by(Lead.last_contacted_at.asc().nulls_first(), Lead.created_at.asc()))
    leads = list(db.session.scalars(q).all())
    if not leads:
        return []
    notes = db.session.execute(select(Note.lead_id, Note.body).where(
        Note.lead_id.in_([lead.id for lead in leads]), Note.deleted_at.is_(None), Note.created_at >= cutoff)).all()
    keen = {lid for lid, body in notes if mentions_interest(body)}
    return [lead for lead in leads if lead.id not in keen][:LIMIT]


def last_touch(lead_ids: list[uuid.UUID]) -> dict[uuid.UUID, dt.datetime]:
    """The latest call, site visit or note on each lead, for "quiet since" in the pop-up."""
    if not lead_ids:
        return {}
    out: dict[uuid.UUID, dt.datetime] = {}
    for model, col in ((Call, func.coalesce(Call.occurred_at, Call.created_at)), (Meeting, Meeting.starts_at), (Note, Note.created_at)):
        for lid, at in db.session.execute(select(model.lead_id, func.max(col)).where(
                model.lead_id.in_(lead_ids), model.deleted_at.is_(None)).group_by(model.lead_id)):
            if at and (lid not in out or at > out[lid]):
                out[lid] = at
    return out


def serialize(leads: list[Lead]) -> list[dict]:
    touch = last_touch([lead.id for lead in leads])
    out = []
    for lead in leads:
        seen = [t for t in (lead.last_contacted_at, touch.get(lead.id)) if t]
        out.append({"id": str(lead.id), "name": lead.name, "status": lead.status, "source": lead.source,
                    "created_at": lead.created_at.isoformat(), "last_touch_at": max(seen).isoformat() if seen else None})
    return out


# ---- the weekly pop-up ----------------------------------------------------------------------

def due_for(ws: Workspace, user: User, now: dt.datetime | None = None) -> dict:
    """What the pop-up needs: whether to show it today, and the leads."""
    cfg = settings_for(ws)
    today = today_local(ws, now)
    seen = ((user.preferences or {}).get("quiet_leads_seen") or {}).get(str(ws.id))
    show = cfg["enabled"] and today.weekday() == cfg["weekday"] and seen != today.isoformat()
    items = serialize(quiet_leads(ws, user.id, cfg["days"], now)) if show else []
    return {"show": bool(items), "days": cfg["days"], "today": today.isoformat(), "items": items}


def mark_seen(ws: Workspace, user: User, now: dt.datetime | None = None) -> None:
    prefs = user.preferences or {}
    seen = {**(prefs.get("quiet_leads_seen") or {}), str(ws.id): today_local(ws, now).isoformat()}
    user.preferences = {**prefs, "quiet_leads_seen": seen}

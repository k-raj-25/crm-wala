"""First-call speed: a fresh lead should get its first call within a minute of reaching the person it belongs to.

The clock starts when a lead gets an owner: when it comes in already assigned (portal, website form, a manager adding it
for a rep, auto-assignment), or when someone assigns a lead that came in unassigned. It is not started for a lead someone
adds or takes for themselves (they are usually already talking to the client), a lead with no phone number, a closed lead,
a lead somebody has already called or contacted, or a lead more than three days old (a bulk re-assign of old leads). A lead that comes in after office hours, or on a weekly off or holiday, starts its
clock when the office opens (hours and holidays come from Settings → Attendance).

The first call attempt is any outgoing call on the lead that reaches the CRM (placed through the company number, or logged
by hand, answered or not), or an incoming call from the client that someone picks up. It counts the moment the CRM hears of
it, whoever makes it. A clock is watched with a SQLAlchemy `before_flush` hook, so every way a lead or call is saved is
covered without each caller remembering to.

Every minute a job looks for clocks that ran out. The rep and the person they report to (else the owner and admins) get an
alert. A rep on approved leave that day is excused instead, and their manager is asked to hand the lead to someone else.
At closing time managers get the day's summary when anyone missed. Settings live in `Workspace.settings["first_call"]`.
"""
from __future__ import annotations

import datetime as dt
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from app.extensions import db
from app.models import Call, FirstCall, Lead, User, Workspace, WorkspaceMember
from app.models.base import utcnow

DEFAULTS = {
    "enabled": True, "seconds": 60, "office_hours_only": True, "alert_rep": True, "alert_manager": True, "daily_summary": True,
}
SECONDS = (30, 60, 90, 120, 180, 300, 600)
CLOSED = ("converted", "lost", "unqualified")
COUNTED = ("met", "missed")  # what the "% within time" is worked out from; excused/closed/moved don't count either way
FRESH_FOR = dt.timedelta(days=3)  # an older lead handed to someone (a clean-up, a bulk re-assign) doesn't start a clock
STILL_NAG = dt.timedelta(hours=12)  # a missed lead nobody called keeps nagging its owner this long

_paused: ContextVar[bool] = ContextVar("first_call_paused", default=False)


@contextmanager
def paused():
    """No clocks for leads saved in here: imports of old leads and demo data."""
    tok = _paused.set(True)
    try:
        yield
    finally:
        _paused.reset(tok)


# ---- settings -------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    saved = {k: v for k, v in ((ws.settings or {}).get("first_call") or {}).items() if k in DEFAULTS}
    return {**DEFAULTS, **saved}


def save_settings(ws: Workspace, changes: dict) -> dict:
    keep = (ws.settings or {}).get("first_call") or {}
    ws.settings = {**(ws.settings or {}), "first_call": {**keep, **settings_for(ws), **changes}}
    return settings_for(ws)


def clock_start(ws: Workspace, at: dt.datetime, cfg: dict) -> dt.datetime:
    """When the clock starts for a lead that arrived at `at`: straight away in office hours, else when the office next opens."""
    if not cfg["office_hours_only"]:
        return at
    from app.services import attendance

    att = attendance.settings_for(ws)
    cal, zone = attendance.Calendar(att), attendance.tz(ws)
    opens, closes = attendance._hm(att["start_time"]), attendance._hm(att["end_time"])
    local = at.astimezone(zone)
    for i in range(30):
        day = local.date() + dt.timedelta(days=i)
        if not cal.working(day):
            continue
        o, c = dt.datetime.combine(day, opens, zone), dt.datetime.combine(day, closes, zone)
        if i == 0 and local >= c:
            continue
        return max(at, o.astimezone(dt.timezone.utc))
    return at  # every day off for a month: a misconfigured calendar shouldn't stop the clock for good


# ---- watching leads and calls as they are saved ---------------------------------------------

def _actor_id():
    from flask import g, has_request_context

    if not has_request_context():
        return None
    u = getattr(g, "user", None)
    return u.id if u is not None else None


def _already_called(session: Session, lead: Lead) -> bool:
    if lead.id is None:
        return False
    if session.query(FirstCall.id).filter(FirstCall.lead_id == lead.id, FirstCall.called_at.isnot(None)).first():
        return True
    return session.query(Call.id).filter(Call.lead_id == lead.id, Call.direction == "outbound",
                                         Call.status.notin_(("scheduled", "canceled"))).first() is not None


def _start(session: Session, lead: Lead, trigger: str, cache: dict) -> None:
    if lead.id is not None and trigger == "assigned":  # whoever had it before is off the hook
        for fc in session.query(FirstCall).filter(FirstCall.lead_id == lead.id, FirstCall.status == "pending"):
            fc.status, fc.reason = "moved", "Given to someone else before the first call"
    if not lead.owner_id:
        return
    ws = cache.get(lead.workspace_id) or session.get(Workspace, lead.workspace_id)
    if ws is None:
        return
    cache[lead.workspace_id] = ws
    cfg = settings_for(ws)
    if not cfg["enabled"] or not lead.phone or lead.status in CLOSED or lead.deleted_at is not None:
        return
    from app.services.features import ws_has

    if not ws_has(ws.id, "reminders"):  # Starter mode: no first-call clock without Reminders and alerts
        return
    now = utcnow()
    if lead.last_contacted_at is not None or (lead.created_at and lead.created_at < now - FRESH_FOR):
        return  # not a fresh lead any more
    if _actor_id() == lead.owner_id or _already_called(session, lead):
        return  # added or taken by the rep themselves, or somebody already rang
    start = clock_start(ws, now, cfg)
    lead.id = lead.id or uuid.uuid4()
    session.add(FirstCall(workspace_id=lead.workspace_id, lead=lead, user_id=lead.owner_id, trigger=trigger, arrived_at=now,
                          started_at=start, due_at=start + dt.timedelta(seconds=int(cfg["seconds"]))))


def _counts(call: Call) -> bool:
    if not call.lead_id or call.deleted_at is not None:
        return False
    if call.direction == "inbound":
        return call.status in ("in_progress", "completed")
    return call.status not in ("scheduled", "canceled")


def _record_call(session: Session, call: Call) -> None:
    now = utcnow()
    call.id = call.id or uuid.uuid4()
    for fc in session.query(FirstCall).filter(FirstCall.lead_id == call.lead_id, FirstCall.called_at.is_(None),
                                              FirstCall.status.in_(("pending", "missed", "excused"))):
        fc.called_at, fc.called_by, fc.call_id = now, call.user_id, call.id
        if fc.status == "pending":
            fc.status = "met" if now <= fc.due_at else "missed"


@event.listens_for(Session, "before_flush")
def _watch(session: Session, _ctx, _instances) -> None:
    if _paused.get():
        return
    cache: dict = {}
    with session.no_autoflush:
        for obj in list(session.new):
            if isinstance(obj, Lead) and obj.owner_id:
                _start(session, obj, "created", cache)
        for obj in list(session.dirty):
            if isinstance(obj, Lead):
                h = inspect(obj).attrs.owner_id.history
                if h.has_changes() and obj.owner_id not in (h.deleted or []):
                    _start(session, obj, "assigned", cache)
        for obj in list(session.new):
            if isinstance(obj, Call) and _counts(obj):
                _record_call(session, obj)
        for obj in list(session.dirty):
            if isinstance(obj, Call) and inspect(obj).attrs.status.history.has_changes() and _counts(obj):
                _record_call(session, obj)


# ---- reading clocks -------------------------------------------------------------------------

def _seconds(fc: FirstCall) -> int | None:
    return None if fc.called_at is None else max(0, int((fc.called_at - fc.started_at).total_seconds()))


def view(fc: FirstCall) -> dict:
    return {
        "status": fc.status, "user_id": str(fc.user_id) if fc.user_id else None, "arrived_at": fc.arrived_at.isoformat(),
        "started_at": fc.started_at.isoformat(), "due_at": fc.due_at.isoformat(), "called_at": fc.called_at.isoformat() if fc.called_at else None,
        "seconds": _seconds(fc), "limit": int((fc.due_at - fc.started_at).total_seconds()), "reason": fc.reason,
    }


def for_leads(lead_ids) -> dict:
    """The latest clock on each lead (moved ones skipped: the clock that replaced it is what matters)."""
    ids = [i for i in lead_ids if i]
    if not ids:
        return {}
    out: dict = {}
    for fc in (db.session.query(FirstCall).filter(FirstCall.lead_id.in_(ids), FirstCall.status != "moved").order_by(FirstCall.created_at)):
        out[fc.lead_id] = view(fc)
    return out


def waiting_for(ws_id, user_id, now: dt.datetime | None = None) -> list[dict]:
    """My fresh leads still waiting for their first call: ticking ones, then late ones nobody has called yet (for STILL_NAG after the deadline)."""
    now = now or utcnow()
    rows = (db.session.query(FirstCall, Lead).join(Lead, Lead.id == FirstCall.lead_id)
            .filter(FirstCall.workspace_id == ws_id, FirstCall.user_id == user_id, FirstCall.called_at.is_(None), Lead.deleted_at.is_(None),
                    Lead.status.notin_(CLOSED), FirstCall.status.in_(("pending", "missed")),
                    # stop nagging after a while even when the minute job hasn't marked a late clock missed yet
                    FirstCall.due_at > now - STILL_NAG)
            .order_by(FirstCall.due_at).limit(10).all())
    return [{"lead": {"id": str(lead.id), "name": lead.name, "source": lead.source}, **view(fc)} for fc, lead in rows]


# ---- the minute job: clocks that ran out ----------------------------------------------------

def _managers(ws_id, user_id) -> list:
    from app.services.attendance import approvers

    m = db.session.query(WorkspaceMember).filter_by(workspace_id=ws_id, user_id=user_id).one_or_none()
    return approvers(ws_id, m) if m else []


def _on_leave(ws: Workspace, user_id, at: dt.datetime) -> bool:
    from app.services import attendance

    d = at.astimezone(attendance.tz(ws)).date()
    return bool(attendance._leaves(ws.id, [user_id], d, d))


def _fmt(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 120 else f"{round(seconds / 60)} minutes"


def check_due(now: dt.datetime | None = None) -> dict:
    """Mark clocks that ran out as missed (or excused) and tell the rep and their manager. Safe to run every minute."""
    from app.core.tenant import tenant_scope
    from app.services.notifications import notify

    now = now or utcnow()
    todo = [(fc.id, fc.workspace_id) for fc in db.session.query(FirstCall).filter(
        ((FirstCall.status == "pending") & (FirstCall.due_at < now)) | ((FirstCall.status == "missed") & FirstCall.alerted_at.is_(None))
    ).order_by(FirstCall.due_at).limit(500)]
    from app.services.features import only_with

    on = set(only_with({wid for _, wid in todo}, "reminders"))
    todo = [(fid, wid) for fid, wid in todo if wid in on]
    out = {"missed": 0, "excused": 0, "closed": 0}
    for fid, wid in todo:
        with tenant_scope(wid):
            fc = db.session.get(FirstCall, fid)
            ws = db.session.get(Workspace, wid)
            lead = fc.lead
            cfg = settings_for(ws)
            if lead.deleted_at is not None or lead.status in CLOSED:
                fc.status, fc.reason, fc.alerted_at = "closed", "Lead closed before the call", now
                out["closed"] += 1
            elif fc.user_id and fc.status == "pending" and _on_leave(ws, fc.user_id, fc.started_at):
                fc.status, fc.reason, fc.alerted_at = "excused", "On leave", now
                rep = db.session.get(User, fc.user_id)
                if cfg["alert_manager"]:
                    notify(wid, _managers(wid, fc.user_id), "first_call", f"Fresh lead waiting: {lead.name}",
                           f"{rep.name if rep else 'Its owner'} is on leave today. Give the lead to someone who can call now.", f"/app/leads/{lead.id}",
                           exclude_user_id=fc.user_id)
                out["excused"] += 1
            else:
                fc.status, fc.alerted_at = "missed", now
                limit = _fmt(int((fc.due_at - fc.started_at).total_seconds()))
                rep = db.session.get(User, fc.user_id) if fc.user_id else None
                late = f"called {_fmt(_seconds(fc) or 0)} after it came in" if fc.called_at else "not called yet"
                if cfg["alert_rep"] and fc.user_id:
                    notify(wid, [fc.user_id], "first_call", f"Call {lead.name} now", f"This fresh lead should have had a call within {limit}. It is {late}.",
                           f"/app/leads/{lead.id}")
                if cfg["alert_manager"] and fc.user_id:
                    notify(wid, _managers(wid, fc.user_id), "first_call", f"First call missed: {lead.name}",
                           f"{rep.name if rep else 'The owner'} didn't call within {limit} ({late}).", f"/app/leads/{lead.id}", exclude_user_id=fc.user_id,
                           data={"lead_id": str(lead.id), "user_id": str(fc.user_id)})
                out["missed"] += 1
            db.session.commit()
    return out


# ---- the report -----------------------------------------------------------------------------

def report(ws_id, scope: set | None, start: dt.datetime, end: dt.datetime) -> dict:
    """Per person: fresh leads, how many were called in time, the average time to the first call, and the recent misses."""
    q = (db.session.query(FirstCall).filter(FirstCall.workspace_id == ws_id, FirstCall.started_at >= start, FirstCall.started_at < end,
                                            FirstCall.status.in_(("met", "missed", "excused", "pending"))))
    if scope is not None:
        q = q.filter(FirstCall.user_id.in_(scope or {uuid.uuid4()}))
    rows = q.all()
    names = {u.id: u.name for u in db.session.query(User.id, User.name).filter(User.id.in_({r.user_id for r in rows if r.user_id}))}
    people: dict = {}
    for r in rows:
        p = people.setdefault(r.user_id, {"user_id": str(r.user_id) if r.user_id else None, "name": names.get(r.user_id, "Former member"),
                                          "leads": 0, "met": 0, "missed": 0, "not_called": 0, "excused": 0, "pending": 0, "_secs": []})
        p["leads"] += 1
        p[r.status] += 1
        if r.status == "missed" and r.called_at is None:
            p["not_called"] += 1
        if r.called_at is not None:
            p["_secs"].append(_seconds(r))

    def finish(p: dict) -> dict:
        secs = p.pop("_secs")
        decided = p["met"] + p["missed"]
        return {**p, "avg_seconds": round(sum(secs) / len(secs)) if secs else None, "within_pct": round(100 * p["met"] / decided) if decided else None}

    rows_out = sorted((finish(p) for p in people.values()), key=lambda p: (-p["missed"], p["within_pct"] if p["within_pct"] is not None else 101, p["name"]))
    all_secs = [_seconds(r) for r in rows if r.called_at is not None]
    met, missed = sum(p["met"] for p in rows_out), sum(p["missed"] for p in rows_out)
    lead_names = _lead_names({r.lead_id for r in rows if r.status == "missed"})
    recent = sorted((r for r in rows if r.status == "missed"), key=lambda r: r.due_at, reverse=True)[:15]
    return {
        "totals": {"leads": len(rows), "met": met, "missed": missed, "not_called": sum(p["not_called"] for p in rows_out),
                   "excused": sum(p["excused"] for p in rows_out), "within_pct": round(100 * met / (met + missed)) if met + missed else None,
                   "avg_seconds": round(sum(all_secs) / len(all_secs)) if all_secs else None},
        "people": rows_out,
        "missed": [{"lead_id": str(r.lead_id), "lead_name": lead_names.get(r.lead_id, "Lead"), "user_id": str(r.user_id) if r.user_id else None,
                    "user_name": names.get(r.user_id, "Former member"), **view(r)} for r in recent],
    }


def _lead_names(ids: set) -> dict:
    if not ids:
        return {}
    return {lead.id: lead.name for lead in db.session.query(Lead).filter(Lead.id.in_(ids))}


# ---- closing-time summary for managers ------------------------------------------------------

def send_summaries(now: dt.datetime | None = None) -> dict:
    """Once a working day, at closing time, managers hear who missed first calls among the people they look after."""
    from app.core.tenant import tenant_scope
    from app.services import attendance
    from app.services.notifications import notify
    from app.services.reminders import visible_users

    now = now or utcnow()
    sent = 0
    from app.services.features import only_with

    for wid in only_with([w for (w,) in db.session.query(FirstCall.workspace_id).filter(FirstCall.started_at >= now - dt.timedelta(days=1)).distinct()], "reminders"):
        with tenant_scope(wid):
            ws = db.session.get(Workspace, wid)
            cfg = settings_for(ws)
            att = attendance.settings_for(ws)
            zone, local = attendance.tz(ws), now.astimezone(attendance.tz(ws))
            day = local.date()
            if not (cfg["enabled"] and cfg["daily_summary"]) or local.time() < attendance._hm(att["end_time"]):
                continue
            if ((ws.settings or {}).get("first_call") or {}).get("summary_sent_on") == day.isoformat():
                continue
            start = dt.datetime.combine(day, dt.time(), zone)
            members = db.session.query(WorkspaceMember).filter_by(workspace_id=wid, status="active").all()
            for m in members:
                scope = visible_users(m, set())
                if scope is not None and len(scope) <= 1:
                    continue  # nobody to look after
                rep = report(wid, scope, start, start + dt.timedelta(days=1))
                t = rep["totals"]
                if not t["missed"]:
                    continue
                worst = ", ".join(f"{p['name']} ({p['missed']})" for p in rep["people"] if p["missed"] and str(m.user_id) != p["user_id"])[:300]
                body = f"{t['missed']} of {t['met'] + t['missed']} fresh leads didn't get a call within {_fmt(int(cfg['seconds']))}."
                notify(wid, [m.user_id], "first_call_report", "Today's first-call misses", f"{body} Missed by: {worst}." if worst else body,
                       "/app/settings/first-call")
                sent += 1
            saved = (ws.settings or {}).get("first_call") or {}
            ws.settings = {**(ws.settings or {}), "first_call": {**saved, "summary_sent_on": day.isoformat()}}
            db.session.commit()
    return {"sent": sent}


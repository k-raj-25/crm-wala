"""Today's Plan: the owner's mandatory daily tasks, the clock on every task, and the daily performance report.

Mandatory daily tasks (`TaskRoutine`) are set once by the owner or an admin (the company's "CEO" in this file). On each of
its days every routine becomes an ordinary task in the Today's Plan of each person it is for (`ensure_day`), labelled
Mandatory. They can start it, pause it and mark it done, but they can't delete or change it (`guard`). One still not done
when its day ends is closed as `missed`, so it never piles up: the next day brings a fresh one.

A day is the workspace's own day, in its time zone, the same as attendance. Holidays (Settings > Attendance) and a person's
approved full-day leave get no mandatory tasks. The daily hand-out never gives a routine out after its deadline has already
passed that day, so nobody is marked late for a task they never had. When the owner saves a routine after its deadline,
though, the people it's for get it today all the same, due by the end of the day (`sync_today`): they see what the owner
just gave them, and still aren't late for it.

Every task keeps its own time: when it was first started, how long it was worked on (the clock runs while it is In progress,
and stops on pause or done), when it was finished and how late that was against its deadline. `team_report` and
`person_report` turn that into each person's day: done on time, done late, still pending, overdue and missed.
"""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from collections import defaultdict
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from flask import g, has_request_context
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload

from app.core.errors import ApiError
from app.extensions import db
from app.models import Task, TaskRoutine, User, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.models.crm import TASK_OPEN
from app.services import attendance

log = logging.getLogger("app.daily_plan")

WEEKDAYS = attendance.WEEKDAYS
CEO_ROLES = ("owner", "admin")
LATE_GRACE = dt.timedelta(minutes=1)  # done within a minute of the deadline still counts as on time
MAX_RUN = dt.timedelta(hours=12)  # a clock left running (forgotten overnight) counts at most this much
MAX_RANGE_DAYS = 92
COUNTERS = ("total", "done", "on_time", "late", "pending", "overdue", "missed", "mandatory", "mandatory_done", "own", "own_done",
            "assigned", "assigned_done", "late_seconds", "spent_seconds")


# ---- who ----------------------------------------------------------------------------------

def is_ceo(member: WorkspaceMember | None = None, permissions=None) -> bool:
    """The owner and admins: they set mandatory tasks, can change or delete them, and see everyone's performance."""
    if member is None and has_request_context():
        member = getattr(g, "member", None)
    if permissions is None:
        permissions = getattr(g, "permissions", set()) if has_request_context() else set()
    return "*" in permissions or bool(member is not None and member.role.key in CEO_ROLES)


def _does_tasks(member: WorkspaceMember) -> bool:
    p = set(member.role.permissions or [])
    return "*" in p or "tasks.update" in p


def active_members(ws_id) -> list[WorkspaceMember]:
    return (db.session.query(WorkspaceMember).options(joinedload(WorkspaceMember.role)).join(User, User.id == WorkspaceMember.user_id)
            .filter(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.status == "active", User.deleted_at.is_(None)).all())


def targets(r: TaskRoutine, members: list[WorkspaceMember]) -> set[uuid.UUID]:
    """The people a routine is for today: everyone (but the owner), people with one of its roles, or the people picked.
    Only people whose role can work on tasks get one, since they couldn't mark it done otherwise."""
    picked = set(r.user_ids or [])
    out: set[uuid.UUID] = set()
    for m in members:
        if not _does_tasks(m):
            continue
        if r.assign_mode == "people":
            if str(m.user_id) in picked:
                out.add(m.user_id)
        elif m.role.key == "owner":
            continue
        elif r.assign_mode == "roles":
            if m.role.key in (r.role_keys or []):
                out.add(m.user_id)
        else:
            out.add(m.user_id)
    return out


# ---- days ---------------------------------------------------------------------------------

def zone(ws: Workspace) -> ZoneInfo:
    return attendance.tz(ws)


def today(ws: Workspace, now: dt.datetime | None = None) -> dt.date:
    return attendance.today(ws, now)


def day_bounds(ws: Workspace, day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """The start and end of a local day, in UTC."""
    z = zone(ws)
    return (dt.datetime.combine(day, dt.time(), z).astimezone(dt.timezone.utc),
            dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), z).astimezone(dt.timezone.utc))


def at_time(ws: Workspace, day: dt.date, hhmm: str) -> dt.datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return dt.datetime.combine(day, dt.time(h, m), zone(ws)).astimezone(dt.timezone.utc)


def working_days(ws: Workspace) -> list[str]:
    """Every day but the weekly offs set in Settings > Attendance: what a new mandatory task runs on unless the owner picks."""
    off = set(attendance.settings_for(ws)["weekly_off"])
    return [d for d in WEEKDAYS if d not in off] or list(WEEKDAYS)


def next_on(ws: Workspace, r: TaskRoutine, now: dt.datetime | None = None) -> str | None:
    """The next day this routine lands in people's plans (today while its deadline is still ahead), or None when paused."""
    if not r.active or r.deleted_at or not r.days:
        return None
    now = now or utcnow()
    cal = attendance.Calendar(attendance.settings_for(ws))
    d = today(ws, now)
    for i in range(15):
        day = d + dt.timedelta(days=i)
        if WEEKDAYS[day.weekday()] in r.days and not cal.holiday(day) and (i or at_time(ws, day, r.due_time) > now):
            return day.isoformat()
    return None


# ---- the clock ----------------------------------------------------------------------------

def spent(t: Task, now: dt.datetime | None = None) -> int:
    """Seconds worked on it so far, the running clock included."""
    run = 0
    if t.timer_started_at:
        run = int(max(min((now or utcnow()) - t.timer_started_at, MAX_RUN), dt.timedelta()).total_seconds())
    return int(t.time_spent_seconds or 0) + run


def start_clock(t: Task, now: dt.datetime) -> dict:
    ch: dict = {}
    if not t.timer_started_at:
        ch["timer_started_at"] = now
    if not t.started_at:
        ch["started_at"] = now
    return ch


def stop_clock(t: Task, now: dt.datetime, until: dt.datetime | None = None) -> dict:
    if not t.timer_started_at:
        return {}
    end = min(until or now, now)
    run = max(min(end - t.timer_started_at, MAX_RUN), dt.timedelta())
    return {"time_spent_seconds": int(t.time_spent_seconds or 0) + int(run.total_seconds()), "timer_started_at": None}


def status_changes(t: Task, new: str, now: dt.datetime) -> dict:
    """Everything that changes with a new status: In progress starts the clock, To do and done stop it, done sets the time."""
    ch: dict = {"status": new}
    if new == t.status:
        return ch
    if new == "completed":
        ch["completed_at"] = now
        ch.update(stop_clock(t, now))
    elif new == "in_progress":
        ch["completed_at"] = None
        ch.update(start_clock(t, now))
    else:
        ch["completed_at"] = None
        ch.update(stop_clock(t, now))
    return ch


def portal_link(ws: Workspace, link: str | None) -> bool:
    """Is this link the 99acres site (or the workspace's own 99acres page from Attendance settings)? A mandatory task with such a
    link ticks itself when its person presses Open on it (see `opened`)."""
    if not link or not link.startswith("http"):
        return False
    hosts = {"99acres.com"}
    own = (urlparse(attendance.settings_for(ws).get("portal_url") or "").hostname or "").removeprefix("www.")
    if own:
        hosts.add(own)
    host = (urlparse(link).hostname or "").removeprefix("www.")
    return any(host == h or host.endswith("." + h) for h in hosts)


def opened(ws: Workspace, t: Task, user_id, now: dt.datetime | None = None) -> dict:
    """Its person pressed Open on a mandatory 99acres task (Kamal's feature 79: a manager's daily 99acres check). With a time to
    spend, its clock starts (In progress) and they press Done after; without one, opening 99acres is the job, so it is marked done.
    Returns the changes to make ({} for any other task, or one already done, running, or not theirs, or from another day)."""
    now = now or utcnow()
    if not (t.mandatory and t.assignee_id == user_id and t.status in TASK_OPEN and portal_link(ws, t.link)):
        return {}
    if t.routine_day and t.routine_day != today(ws, now):
        return {}
    if t.target_minutes:
        if t.status == "in_progress":
            return start_clock(t, now)
        return status_changes(t, "in_progress", now)
    return status_changes(t, "completed", now)


# ---- what a task is -----------------------------------------------------------------------

def source(t: Task) -> str:
    """mandatory (the owner's daily task) | own (they made it, or the CRM did for their own work) | assigned (someone gave it)."""
    if t.mandatory:
        return "mandatory"
    if t.created_by is None or t.created_by == t.assignee_id:
        return "own"
    return "assigned"


def outcome(t: Task, now: dt.datetime) -> str | None:
    """on_time | late | done (finished, had no deadline) | pending (deadline ahead) | overdue (deadline passed, still open) |
    missed (a mandatory task not done on its day) | None (open, no deadline)."""
    if t.status == "missed":
        return "missed"
    if t.status == "completed":
        if not t.due_at or not t.completed_at:
            return "done"
        return "late" if t.completed_at > t.due_at + LATE_GRACE else "on_time"
    if not t.due_at:
        return None
    return "overdue" if t.due_at <= now else "pending"


def timing(t: Task, now: dt.datetime) -> dict:
    """The clock and the deadline, worked out for the screens: time spent, how late (done late, or overdue so far)."""
    o = outcome(t, now)
    late = None
    if o == "late":
        late = int((t.completed_at - t.due_at).total_seconds())
    elif o == "overdue":
        late = int((now - t.due_at).total_seconds())
    return {"spent_seconds": spent(t, now), "running": bool(t.timer_started_at), "late_seconds": late, "outcome": o, "source": source(t)}


def guard(t: Task, changes: dict | None = None, *, deleting: bool = False) -> None:
    """A mandatory task from the owner: its person may start it, pause it and mark it done, on its day. Nothing else, and
    nobody else, except the owner and admins."""
    if not t.mandatory or is_ceo():
        return
    if deleting:
        raise ApiError(403, "mandatory_task", "This is a mandatory task from the owner, so it can't be deleted.")
    if t.assignee_id != g.user.id:
        raise ApiError(403, "mandatory_task", "Only the person a mandatory task is for can start it or mark it done.")
    if set(changes or {}) - {"status"}:
        raise ApiError(403, "mandatory_task", "This is a mandatory task from the owner. You can start it and mark it done, but not change it.")
    if t.status == "missed":
        raise ApiError(403, "mandatory_task", "This mandatory task was missed on its day. Only the owner can change it now.")
    if t.routine_day and t.routine_day < today(g.workspace):
        raise ApiError(403, "mandatory_task", "That day is over, so its mandatory tasks can't be changed.")


# ---- making the day's tasks -----------------------------------------------------------------

def ensure_day(ws: Workspace, day: dt.date | None = None, now: dt.datetime | None = None, force: bool = False) -> dict:
    """Give out the day's mandatory tasks and close earlier days' unfinished ones as missed. Safe to call any number of
    times: each (routine, person, day) is made once. Without `force` it does the work at most every 10 minutes per
    workspace, since the page and the menu badge call it (the background job and the owner's changes force it)."""
    now = now or utcnow()
    day = day or today(ws, now)
    if not force:
        from app.core import cache

        if not cache.set_once(f"daily-plan:{ws.id}:{day.isoformat()}", 600):
            return {"created": 0, "missed": 0}
    missed = close_missed(ws, day, now)
    return {"created": _make(ws, day, now), "missed": missed}


def _untouched(t: Task) -> bool:
    return t.status == "todo" and not t.started_at and not t.time_spent_seconds


def late_due(ws: Workspace, day: dt.date) -> dt.datetime:
    """The deadline of a copy handed out after the routine's own deadline had passed (the owner saved it late): the end of
    that day, 11:59 pm, so its person still gets it today without starting out late."""
    return day_bounds(ws, day)[1] - dt.timedelta(minutes=1)


def _make(ws: Workspace, day: dt.date, now: dt.datetime, routine_ids: set | None = None, late_ok: bool = False) -> int:
    """Today's copies for everyone who should have one and doesn't. A routine whose deadline has passed is skipped (it starts
    on its next day), unless `late_ok`: the owner just saved it, so the people it's for get it today, due by the end of the day."""
    wd = WEEKDAYS[day.weekday()]
    routines = [r for r in db.session.query(TaskRoutine).filter(TaskRoutine.workspace_id == ws.id, TaskRoutine.deleted_at.is_(None),
                                                                 TaskRoutine.active.is_(True)).order_by(TaskRoutine.position, TaskRoutine.created_at)
                if wd in (r.days or []) and (routine_ids is None or r.id in routine_ids)]
    if not routines or attendance.Calendar(attendance.settings_for(ws)).holiday(day):
        return 0
    members = active_members(ws.id)
    on_leave = {uid for (uid, _), lv in attendance._leaves(ws.id, [m.user_id for m in members], day, day).items() if not lv.half_day}
    rows = []
    for r in routines:
        due = at_time(ws, day, r.due_time)
        if due <= now and late_ok:
            due = late_due(ws, day)
        if due <= now:
            continue  # its deadline has already passed today: it starts on its next day
        for uid in sorted(targets(r, members) - on_leave, key=str):
            rows.append({"id": uuid.uuid4(), "workspace_id": ws.id, "title": r.title, "description": r.description, "assignee_id": uid,
                         "created_by": r.created_by, "due_at": due, "priority": r.priority, "status": "todo", "kind": "task", "position": 0,
                         "routine_id": r.id, "routine_day": day, "mandatory": True, "target_minutes": r.target_minutes, "link": r.link,
                         "time_spent_seconds": 0, "created_at": now, "updated_at": now})
    if not rows:
        return 0
    made = db.session.execute(insert(Task).values(rows).on_conflict_do_nothing(constraint="uq_tasks_routine_person_day").returning(Task.id)).all()
    return len(made)


def close_missed(ws: Workspace, day: dt.date, now: dt.datetime) -> int:
    """Mandatory tasks from before `day` that are still open become missed, their clock stopped at the end of their day.
    Untouched ones on a day that turned out to be the person's leave (approved after the tasks were given) or a holiday are
    taken back instead, as if never given."""
    rows = db.session.query(Task).filter(Task.workspace_id == ws.id, Task.deleted_at.is_(None), Task.mandatory.is_(True),
                                         Task.routine_day.isnot(None), Task.routine_day < day, Task.status.in_(TASK_OPEN)).all()
    if not rows:
        return 0
    cal = attendance.Calendar(attendance.settings_for(ws))
    leave = attendance._leaves(ws.id, list({t.assignee_id for t in rows if t.assignee_id}), min(t.routine_day for t in rows), day - dt.timedelta(days=1))
    n = 0
    for t in rows:
        lv = leave.get((t.assignee_id, t.routine_day))
        if _untouched(t) and (cal.holiday(t.routine_day) or (lv is not None and not lv.half_day)):
            db.session.delete(t)
            continue
        for k, v in {**stop_clock(t, now, until=day_bounds(ws, t.routine_day)[1]), "status": "missed"}.items():
            setattr(t, k, v)
        n += 1
    db.session.flush()
    return n


def sync_today(ws: Workspace, r: TaskRoutine, now: dt.datetime | None = None) -> dict:
    """After the owner makes or changes a routine, today's tasks from it follow: new title, deadline and details on the ones
    still open; people it's no longer for lose theirs if they hadn't started it; then anyone new gets theirs. Saved after
    today's deadline, the new ones are due by the end of the day instead (`late_due`), so someone the owner just added
    (a manager next to the owner, say) sees it today rather than tomorrow. Finished and missed ones stay as they were."""
    now = now or utcnow()
    day = today(ws, now)
    live = r.active and r.deleted_at is None and WEEKDAYS[day.weekday()] in (r.days or [])
    who = targets(r, active_members(ws.id)) if live else set()
    due = at_time(ws, day, r.due_time)
    out = {"removed": 0, "updated": 0, "created": 0}
    for t in db.session.query(Task).filter(Task.workspace_id == ws.id, Task.routine_id == r.id, Task.routine_day == day, Task.deleted_at.is_(None)):
        if t.status not in TASK_OPEN:
            continue
        if t.assignee_id not in who:
            if _untouched(t):
                db.session.delete(t)
                out["removed"] += 1
            continue
        t.title, t.description, t.priority, t.target_minutes, t.link = r.title, r.description, r.priority, r.target_minutes, r.link
        if t.due_at != due and not (due <= now and t.due_at == late_due(ws, day)):  # a late-given copy keeps its end-of-day deadline
            t.due_at, t.reminder_sent_at = due, None
        out["updated"] += 1
    db.session.flush()
    out["created"] = _make(ws, day, now, routine_ids={r.id}, late_ok=True) if live else 0
    out["late"] = bool(out["created"]) and due <= now
    return out


def today_counts(ws: Workspace, routine_ids: list) -> dict:
    """{routine id: {"total", "done"}} for today's tasks from each routine, for the owner's list."""
    out: dict = {}
    if not routine_ids:
        return out
    d = today(ws)
    for rid, status in db.session.query(Task.routine_id, Task.status).filter(Task.workspace_id == ws.id, Task.routine_id.in_(routine_ids),
                                                                             Task.routine_day == d, Task.deleted_at.is_(None)):
        c = out.setdefault(rid, {"total": 0, "done": 0})
        c["total"] += 1
        c["done"] += status == "completed"
    return out


def run_all(now: dt.datetime | None = None) -> dict:
    """The background job: every workspace with mandatory tasks gets today's, and yesterday's leftovers closed."""
    from app.core.tenant import tenant_scope

    now = now or utcnow()
    ids = {w for (w,) in db.session.query(TaskRoutine.workspace_id).filter(TaskRoutine.deleted_at.is_(None), TaskRoutine.active.is_(True)).distinct()}
    ids |= {w for (w,) in db.session.query(Task.workspace_id).filter(Task.mandatory.is_(True), Task.routine_day.isnot(None), Task.deleted_at.is_(None),
                                                                     Task.status.in_(TASK_OPEN), Task.routine_day < now.date()).distinct()}
    made = missed = failed = 0
    for wid in ids:
        try:
            with tenant_scope(wid):
                ws = db.session.get(Workspace, wid)
                if ws is None or ws.deleted_at is not None:
                    continue
                r = ensure_day(ws, now=now, force=True)
                db.session.commit()
                made, missed = made + r["created"], missed + r["missed"]
        except Exception:  # one workspace must never stop the others
            db.session.rollback()
            failed += 1
            log.exception("daily plan failed for workspace %s", wid)
    return {"workspaces": len(ids), "created": made, "missed": missed, "failed": failed}


# ---- reports ------------------------------------------------------------------------------

def _blank() -> dict:
    return dict.fromkeys(COUNTERS, 0)


def _count(c: dict, t: Task, now: dt.datetime) -> None:
    o, src = outcome(t, now), source(t)
    c["total"] += 1
    c[src] += 1
    if o in ("on_time", "late", "done"):
        c["done"] += 1
        c[f"{src}_done"] += 1
        if o == "late":
            c["late"] += 1
            c["late_seconds"] += int((t.completed_at - t.due_at).total_seconds())
        else:
            c["on_time"] += 1
    elif o in ("pending", "overdue", "missed"):
        c[o] += 1
    c["spent_seconds"] += spent(t, now)


def _sum(rows) -> dict:
    total = _blank()
    for c in rows:
        for k in COUNTERS:
            total[k] += c.get(k) or 0
    return total


def finish(c: dict) -> dict:
    """Adds the day's score: on time counts 1, late ½, overdue and missed 0. Tasks whose deadline is still ahead aren't
    judged yet, so a morning with nothing due yet has no score rather than a bad one."""
    judged = c["total"] - c["pending"]
    return {**c, "score": round(100 * (c["on_time"] + 0.5 * c["late"]) / judged) if judged else None}


def parse_range(ws: Workspace, start: str | None, end: str | None) -> tuple[dt.date, dt.date]:
    try:
        d2 = dt.date.fromisoformat(end) if end else today(ws)
        d1 = dt.date.fromisoformat(start) if start else d2
    except ValueError as e:
        raise ApiError(422, "validation_error", "Pick dates like 2026-11-28.", {"from": "Invalid"}) from e
    if d1 > d2:
        d1, d2 = d2, d1
    if (d2 - d1).days >= MAX_RANGE_DAYS:
        raise ApiError(422, "validation_error", "Pick up to three months at a time.", {"from": "Too long"})
    return d1, d2


def _tasks(ws: Workspace, user_ids: list | None, d1: dt.date, d2: dt.date) -> list[Task]:
    """Tasks due in the range (by their deadline's local day), for these people or everyone with a task."""
    from app.services import lead_visibility

    lo, hi = day_bounds(ws, d1)[0], day_bounds(ws, d2)[1]
    q = db.session.query(Task).filter(Task.workspace_id == ws.id, Task.deleted_at.is_(None), Task.due_at >= lo, Task.due_at < hi)
    q = q.filter(Task.assignee_id.in_(user_ids)) if user_ids is not None else q.filter(Task.assignee_id.isnot(None))
    if has_request_context():
        q = lead_visibility.apply_to_lead_id(q, Task.lead_id)
    return q.order_by(Task.due_at, Task.id).all()


def team_report(ws: Workspace, d1: dt.date, d2: dt.date, now: dt.datetime | None = None) -> dict:
    """One row per person for the range: their counts, time and score (the owner shows only if they had tasks)."""
    now = now or utcnow()
    per: dict = defaultdict(_blank)
    for t in _tasks(ws, None, d1, d2):
        _count(per[t.assignee_id], t, now)
    att: dict = {}
    if d1 == d2 and attendance.settings_for(ws)["enabled"]:
        att = {p["user_id"]: p["status"] for p in attendance.team_day(ws, None, d1, now)["people"]}
    people = []
    for m, u in attendance._members(ws.id, None):
        c = per.get(u.id)
        if m.role.key == "owner" and not c:
            continue
        people.append({"user_id": str(u.id), "name": u.name, "avatar_url": u.avatar_url, "role": m.role.name, "role_key": m.role.key,
                       "attendance": att.get(str(u.id)), **finish(c or _blank())})
    totals = finish(_sum(p for p in people))
    return {"from": d1.isoformat(), "to": d2.isoformat(), "today": today(ws, now).isoformat(), "people": people, "totals": totals}


def person_report(ws: Workspace, user: User, d1: dt.date, d2: dt.date, day: dt.date | None = None, now: dt.datetime | None = None) -> tuple[dict, list[Task]]:
    """One person's range, day by day, plus the tasks of one day of it (the last day unless `day` is given)."""
    now = now or utcnow()
    z = zone(ws)
    rows = _tasks(ws, [user.id], d1, d2)
    by_day: dict = defaultdict(_blank)
    for t in rows:
        _count(by_day[t.due_at.astimezone(z).date()], t, now)
    days, d = [], d1
    while d <= d2:
        days.append({"date": d.isoformat(), **finish(by_day.get(d) or _blank())})
        d += dt.timedelta(days=1)
    pick = day if day and d1 <= day <= d2 else d2
    out = {"user": {"id": str(user.id), "name": user.name, "avatar_url": user.avatar_url}, "from": d1.isoformat(), "to": d2.isoformat(),
           "today": today(ws, now).isoformat(), "day": pick.isoformat(), "days": days, "totals": finish(_sum(by_day.values()))}
    return out, [t for t in rows if t.due_at.astimezone(z).date() == pick]


def export_rows(ws: Workspace, d1: dt.date, d2: dt.date, now: dt.datetime | None = None) -> tuple[list[str], list[list]]:
    """The team report as a spreadsheet: one row per person per day they had tasks."""
    now = now or utcnow()
    z = zone(ws)
    per: dict = defaultdict(_blank)
    for t in _tasks(ws, None, d1, d2):
        _count(per[(t.assignee_id, t.due_at.astimezone(z).date())], t, now)
    names = {u.id: (u.name, m.role.name) for m, u in attendance._members(ws.id, None)}
    head = ["Date", "Person", "Role", "Tasks", "Done", "On time", "Late", "Late by (minutes)", "Pending", "Overdue", "Missed",
            "Mandatory done", "Mandatory tasks", "Own tasks done", "Own tasks", "Time spent (minutes)", "Score %"]
    body = []
    for (uid, day), c in sorted(per.items(), key=lambda kv: (kv[0][1], names.get(kv[0][0], ("~",))[0])):
        if uid not in names:
            continue
        f = finish(c)
        body.append([day.isoformat(), names[uid][0], names[uid][1], f["total"], f["done"], f["on_time"], f["late"], round(f["late_seconds"] / 60),
                     f["pending"], f["overdue"], f["missed"], f["mandatory_done"], f["mandatory"], f["own_done"], f["own"],
                     round(f["spent_seconds"] / 60), "" if f["score"] is None else f["score"]])
    return head, body

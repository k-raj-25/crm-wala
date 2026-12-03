from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from flask import Blueprint, g, request
from sqlalchemy import and_, or_

from app.core import search_expr
from app.core.auth import protect
from app.core.crud import CrudResource, users_map
from app.core.errors import ApiError
from app.core.responses import ok
from app.extensions import db
from app.models import Company, Contact, Deal, Lead, Task
from app.models.base import utcnow
from app.models.crm import TASK_OPEN
from app.schemas.common import Schema, parse
from app.schemas.crm import TaskIn, TaskPatch
from app.services import activities, attendance, audit, daily_plan, events, notifications
from app.services.related import attach_related

bp = Blueprint("tasks", __name__, url_prefix="/api/v1/tasks")


def _day_bounds():
    """Now, and the start and end of today in the workspace's own time zone (an Indian team's "today" starts at midnight IST)."""
    now = utcnow()
    start, end = daily_plan.day_bounds(g.workspace, daily_plan.today(g.workspace, now))
    return now, start, end


def _minutes(seconds) -> int | str:
    return round(seconds / 60) if seconds else ""


class TaskResource(CrudResource):
    name, entity_type, model = "tasks", "task", Task
    create_schema, patch_schema = TaskIn, TaskPatch
    owner_field = "assignee_id"
    search_cols = [search_expr.TASKS]
    sort_fields = {"created_at": Task.created_at, "due_at": Task.due_at, "priority": Task.priority, "status": Task.status, "title": Task.title, "position": Task.position}
    default_sort = "due_at"
    filters = {
        "status": ("in", Task.status), "assignee_id": ("in", Task.assignee_id), "priority": ("in", Task.priority), "kind": ("in", Task.kind),
        "due_at": ("date", Task.due_at), "lead_id": ("eq", Task.lead_id), "contact_id": ("eq", Task.contact_id),
        "company_id": ("eq", Task.company_id), "deal_id": ("eq", Task.deal_id),
    }
    refs = {"assignee_id": "member", "lead_id": Lead, "contact_id": Contact, "company_id": Company, "deal_id": Deal}
    export_columns = [
        ("Title", lambda o: o.title), ("Status", lambda o: o.status), ("Priority", lambda o: o.priority), ("Type", lambda o: o.kind),
        ("Due", (lambda o: o.due_at.isoformat() if o.due_at else "")), ("Assignee", lambda o: o._owner_name), ("Assignee email", lambda o: o._owner_email), ("Description", lambda o: o.description),
        ("Lead", lambda o: o._related.get(("lead", o.lead_id))), ("Contact", lambda o: o._related.get(("contact", o.contact_id))),
        ("Company", lambda o: o._related.get(("company", o.company_id))), ("Deal", lambda o: o._related.get(("deal", o.deal_id))),
        ("Completed on", (lambda o: o.completed_at.isoformat() if o.completed_at else "")), ("Created by", lambda o: o._creator), ("Created", lambda o: o.created_at.isoformat()),
        ("Mandatory", lambda o: o.mandatory), ("Started", (lambda o: o.started_at.isoformat() if o.started_at else "")),
        ("Time spent (minutes)", lambda o: _minutes(daily_plan.spent(o))), ("Late by (minutes)", lambda o: _minutes(daily_plan.timing(o, utcnow())["late_seconds"])),
    ]

    def export_prepare(self, rows):
        """Who each task is about, by name (a lead is only named when this person may see it)."""
        from app.core.crud import users_map
        from app.services import lead_visibility

        related: dict = {}
        for kind, model in (("lead", Lead), ("contact", Contact), ("company", Company), ("deal", Deal)):
            ids = {getattr(o, f"{kind}_id") for o in rows} - {None}
            if not ids:
                continue
            q = db.session.query(model).filter(model.id.in_(ids))
            for r in (lead_visibility.apply(q) if kind == "lead" else q).all():
                related[(kind, r.id)] = r.name
        creators = users_map({o.created_by for o in rows})
        for o in rows:
            o._related, o._creator = related, (creators.get(o.created_by) or {}).get("name")

    def extra_filters(self, q):
        now, _start, end = _day_bounds()
        view = request.args.get("view")
        open_ = Task.status.in_(TASK_OPEN)
        if view == "today":  # still to come today; one whose deadline has passed is overdue, as its label says
            q = q.where(open_, Task.due_at >= now, Task.due_at < end)
        elif view == "overdue":
            q = q.where(open_, Task.due_at < now)
        elif view == "upcoming":
            q = q.where(open_, Task.due_at >= end)
        elif view == "no_date":
            q = q.where(open_, Task.due_at.is_(None))
        elif view == "open":
            q = q.where(open_)
        return q

    def default_sort_override(self):
        return None

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        now = utcnow()
        creators = users_map({o.created_by for o in objs})
        for o, d in zip(objs, out):
            d["assignee"] = d.pop("owner")
            d.update(daily_plan.timing(o, now))  # time spent, how late, on time / late / overdue / missed, mandatory / own / assigned
            d["created_by_name"] = (creators.get(o.created_by) or {}).get("name")
        attach_related(objs, out)
        return out

    def label(self, o):
        return o.title

    def prepare_create(self, data):
        data["assignee_id"] = data.get("assignee_id") or g.user.id
        data["created_by"] = g.user.id
        now = utcnow()
        if data["status"] == "completed":
            data["completed_at"] = now
        elif data["status"] == "in_progress":
            data["started_at"] = data["timer_started_at"] = now
        return data

    def after_create(self, t, data):
        activities.log_activity("task", f"Task created: {t.title}", lead_id=t.lead_id, contact_id=t.contact_id, company_id=t.company_id,
                                deal_id=t.deal_id, data={"task_id": str(t.id)})
        if t.assignee_id != g.user.id:
            notifications.notify(g.workspace.id, [t.assignee_id], "task_assigned", f"New task: {t.title}", f"{g.user.name} assigned you a task.",
                                 "/app/tasks", exclude_user_id=g.user.id)

    def prepare_update(self, t, changes):
        daily_plan.guard(t, changes)  # a mandatory task: its person can only start it and mark it done
        if t.routine_id and changes.get("assignee_id") and changes["assignee_id"] != t.assignee_id and db.session.query(Task.id).filter(
                Task.routine_id == t.routine_id, Task.routine_day == t.routine_day, Task.assignee_id == changes["assignee_id"]).first():
            raise ApiError(409, "already_has_it", "They already have this mandatory task for that day.")
        if "status" in changes and changes["status"] != t.status:
            changes.update(daily_plan.status_changes(t, changes["status"], utcnow()))  # the clock and the time it was done
        if "due_at" in changes:
            changes["reminder_sent_at"] = None
        return changes

    def before_delete(self, t):
        daily_plan.guard(t, deleting=True)

    def bulk(self):
        """Mandatory tasks can't be handed to someone else or deleted in bulk either, except by the owner and admins."""
        body = request.get_json(silent=True) or {}
        if body.get("action") in ("assign", "delete") and isinstance(body.get("ids"), list) and not daily_plan.is_ceo():
            try:
                ids = [uuid.UUID(str(i)) for i in body["ids"][:500]]
            except ValueError:
                ids = []
            if ids and db.session.query(Task.id).filter(Task.workspace_id == g.workspace.id, Task.id.in_(ids), Task.mandatory.is_(True), Task.deleted_at.is_(None)).first():
                raise ApiError(403, "mandatory_task", "Mandatory tasks from the owner can't be deleted or given to someone else. Leave them out and try again.")
        return super().bulk()

    def after_update(self, t, before, changes):
        if "status" in changes and before["status"] != "completed" and t.status == "completed":
            activities.log_activity("task_completed", f"Task completed: {t.title}", lead_id=t.lead_id, contact_id=t.contact_id,
                                    company_id=t.company_id, deal_id=t.deal_id, data={"task_id": str(t.id)})
            events.emit("task.completed", {"task_id": str(t.id), "title": t.title, "assignee_id": str(t.assignee_id) if t.assignee_id else None})
            _tell_owner_done(t)
        if "assignee_id" in changes and t.assignee_id and before["assignee_id"] != str(t.assignee_id):
            notifications.notify(g.workspace.id, [t.assignee_id], "task_assigned", f"Task assigned: {t.title}", f"{g.user.name} assigned you a task.",
                                 "/app/tasks", exclude_user_id=g.user.id)


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _tell_owner_done(t: Task) -> None:
    """A sales rep or manager (anyone but the owner and admins) finished one of their own tasks: tell the owner and admins
    "Priya Sharma (Manager) has completed their 2nd task today", counting what they finished today in the workspace's day."""
    if t.assignee_id != g.user.id or daily_plan.is_ceo():
        return
    member = getattr(g, "member", None)
    role = member.role.name if member is not None and member.role is not None else "Team member"
    _now, start, end = _day_bounds()
    n = db.session.query(Task.id).filter(Task.workspace_id == g.workspace.id, Task.assignee_id == t.assignee_id, Task.status == "completed",
                                         Task.deleted_at.is_(None), Task.completed_at >= start, Task.completed_at < end).count()
    n = max(n, 1)
    who = g.user.name or "A team member"
    notifications.notify(g.workspace.id, notifications.workspace_admins(g.workspace.id), "task_completed",
                         f"{who} ({role}) has completed their {_ordinal(n)} task today", t.title, "/app/tasks?tab=performance",
                         {"task_id": str(t.id), "user_id": str(t.assignee_id), "count": n}, exclude_user_id=g.user.id)


res = TaskResource()
res.register(bp)


@bp.get("/summary")
@protect("tasks.read")
def summary():
    _ensure_today()
    now, start, end = _day_bounds()
    base = db.session.query(Task).filter(Task.workspace_id == g.workspace.id, Task.deleted_at.is_(None))
    if request.args.get("mine") == "true":
        base = base.filter(Task.assignee_id == g.user.id)
    open_ = base.filter(Task.status.in_(TASK_OPEN))
    return ok({
        "today": open_.filter(Task.due_at >= now, Task.due_at < end).count(),
        "overdue": open_.filter(Task.due_at < now).count(),
        "upcoming": open_.filter(Task.due_at >= end).count(),
        "no_date": open_.filter(Task.due_at.is_(None)).count(),
        "completed": base.filter(Task.status == "completed").count(),
        "missed": base.filter(Task.status == "missed", Task.due_at >= start - dt.timedelta(days=7)).count(),
    })


def _ensure_today() -> None:
    """Hand out today's mandatory tasks (and close yesterday's) if the background job hasn't yet. Cheap: once per 10 minutes."""
    r = daily_plan.ensure_day(g.workspace)
    if r["created"] or r["missed"]:
        db.session.commit()


@bp.get("/day")
@protect("tasks.read")
def day_board():
    """One day of Today's Plan for the board: tasks due that day and tasks finished that day. Today also brings what is
    still open from earlier days (overdue), open tasks with no date and anything in progress. `assignee_id` as in the list."""
    _ensure_today()
    ws, now = g.workspace, utcnow()
    t = daily_plan.today(ws, now)
    try:
        day = dt.date.fromisoformat(request.args["date"]) if request.args.get("date") else t
    except ValueError:
        raise ApiError(422, "validation_error", "Pick a date like 2026-11-28.", {"date": "Invalid"})
    start, end = daily_plan.day_bounds(ws, day)
    conds = [and_(Task.due_at >= start, Task.due_at < end), and_(Task.completed_at >= start, Task.completed_at < end)]
    if day == t:
        conds += [and_(Task.status.in_(TASK_OPEN), Task.due_at < start), and_(Task.status.in_(TASK_OPEN), Task.due_at.is_(None)), Task.status == "in_progress"]
    q = res.apply_filters(res.base_query()).where(or_(*conds)).order_by(Task.mandatory.desc(), Task.due_at.asc().nulls_last(), Task.created_at, Task.id)
    rows = db.session.scalars(q.limit(600)).unique().all()
    return ok(res.serialize_many(list(rows)), {"date": day.isoformat(), "today": t.isoformat(), "timezone": ws.timezone, "can_manage": daily_plan.is_ceo()})


class TimerIn(Schema):
    action: Literal["start", "pause"]


@bp.post("/<uuid:ident>/timer")
@protect("tasks.update")
def timer(ident):
    """Start (or resume) a task's clock, which also moves it to In progress, or pause it. Done stops it for good."""
    t = res.get_or_404(ident)
    action = parse(TimerIn).action
    daily_plan.guard(t, {"status": "in_progress"})
    if t.status in ("completed", "missed"):
        raise ApiError(409, "task_closed", "This task is already finished. Reopen it first.")
    now = utcnow()
    before = {"status": t.status, "time_spent_seconds": t.time_spent_seconds}
    if action == "start":  # a paused task is still In progress, so resuming only restarts its clock
        ch = daily_plan.start_clock(t, now) if t.status == "in_progress" else daily_plan.status_changes(t, "in_progress", now)
    else:
        ch = daily_plan.stop_clock(t, now)
    for k, v in ch.items():
        setattr(t, k, v)
    if ch:
        audit.record("task.timer", entity_type="task", entity_id=t.id, summary=f"{'Started' if action == 'start' else 'Paused'} task “{t.title}”",
                     before=before, after={"status": t.status, "time_spent_seconds": t.time_spent_seconds})
    db.session.commit()
    return ok(res.serialize(t))


@bp.post("/<uuid:ident>/opened")
@protect("tasks.update")
def opened(ident):
    """Its person pressed Open on a task. A mandatory task whose link is 99acres ticks itself: marked done, or with a time to spend
    its clock starts. The press also counts as Open 99acres on today's attendance, so a manager's register shows it too.
    `ticked` says what happened: done | started | None (any other task: nothing changes)."""
    t = res.get_or_404(ident)
    now = utcnow()
    ch = daily_plan.opened(g.workspace, t, g.user.id, now)
    ticked = None
    if ch:
        before = {"status": t.status, "assignee_id": str(t.assignee_id) if t.assignee_id else None, "time_spent_seconds": t.time_spent_seconds}
        for k, v in ch.items():
            setattr(t, k, v)
        ticked = "done" if t.status == "completed" else "started"
        audit.record("task.opened", entity_type="task", entity_id=t.id,
                     summary=f"Opened 99acres from “{t.title}”" + (" and it was marked done" if ticked == "done" else ", clock started"),
                     before=before, after={"status": t.status, "time_spent_seconds": t.time_spent_seconds})
        if ticked == "done":
            res.after_update(t, before, ch)
        try:
            with db.session.begin_nested():
                attendance.portal_opened(g.workspace, g.user.id, now)
        except ApiError:
            pass  # not checked in today (or attendance off): the task still counts
    db.session.commit()
    return ok({**res.serialize(t), "ticked": ticked})


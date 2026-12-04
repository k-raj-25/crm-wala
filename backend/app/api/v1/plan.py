"""Today's Plan, the owner's side: mandatory daily tasks (routines) and the daily performance report.

Routines are set by the owner and admins only. The report is for everyone about themselves; the owner and admins can also
see the whole team and any one person. See services/daily_plan.py for how the day's tasks are made and counted."""
from __future__ import annotations

import csv
import io
import re
import uuid
from typing import Literal

from flask import Blueprint, Response, g, request
from pydantic import Field, field_validator

from app.core.auth import protect
from app.core.crud import _csv_safe, users_map
from app.core.errors import ApiError, forbidden, not_found
from app.core.responses import created, no_content, ok
from app.extensions import db
from app.models import Role, TaskRoutine, User, WorkspaceMember
from app.models.base import utcnow
from app.schemas.common import Schema, parse, patchify, provided
from app.services import attendance, audit, daily_plan

bp = Blueprint("plan", __name__, url_prefix="/api/v1/plan")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _ceo_only() -> None:
    if not daily_plan.is_ceo():
        raise forbidden("Only the owner and admins can do this", "permission_denied")


# ---- mandatory daily tasks --------------------------------------------------------------------

class RoutineIn(Schema):
    title: str = Field(min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=5000)
    assign_mode: Literal["everyone", "roles", "people"] = "everyone"
    role_keys: list[str] = Field(default_factory=list, max_length=30)
    user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    days: list[Day] | None = Field(default=None, max_length=7)
    due_time: str = "11:00"
    target_minutes: int | None = Field(default=None, ge=1, le=600)
    priority: Literal["low", "medium", "high", "urgent"] = "high"
    link: str | None = Field(default=None, max_length=500)
    active: bool = True

    @field_validator("due_time")
    @classmethod
    def _time(cls, v: str) -> str:
        if not TIME.match(v or "") or v < "01:00":
            raise ValueError("Pick a time from 01:00 to 23:59, like 11:00")
        return v

    @field_validator("link")
    @classmethod
    def _link(cls, v: str | None) -> str | None:
        if v and not (re.match(r"^https?://[^\s/]+\.[^\s]+$", v) or re.match(r"^/app(/[^\s]*)?$", v)):
            raise ValueError("Use a web address starting with https://, or a CRM page like /app/leads")
        return v


RoutinePatch = patchify(RoutineIn, "RoutinePatch")


def _roles() -> list[Role]:
    """The roles a mandatory task can go to: any but the owner's, that can work on tasks."""
    rows = db.session.query(Role).filter((Role.workspace_id.is_(None)) | (Role.workspace_id == g.workspace.id)).order_by(Role.rank.desc(), Role.name).all()
    return [r for r in rows if r.key != "owner" and ("*" in (r.permissions or []) or "tasks.update" in (r.permissions or []))]


def _check(data: dict) -> dict:
    """Who it's for must make sense (a role or a person picked), and the days are kept in week order."""
    if "days" in data:
        if data["days"] is None:
            data["days"] = daily_plan.working_days(g.workspace)
        if not data["days"]:
            raise ApiError(422, "validation_error", "Pick at least one day.", {"days": "Pick a day"})
        data["days"] = sorted(set(data["days"]), key=daily_plan.WEEKDAYS.index)
    if "role_keys" in data:
        known = {r.key for r in _roles()}
        data["role_keys"] = [k for k in dict.fromkeys(data["role_keys"]) if k in known]
    if "user_ids" in data:
        ids = list(dict.fromkeys(data["user_ids"]))
        found = {m for (m,) in db.session.query(WorkspaceMember.user_id).filter(WorkspaceMember.workspace_id == g.workspace.id, WorkspaceMember.user_id.in_(ids),
                                                                            WorkspaceMember.status == "active")} if ids else set()
        if len(found) != len(ids):
            raise ApiError(422, "validation_error", "One of those people isn't in the team.", {"user_ids": "Not a team member"})
        data["user_ids"] = [str(i) for i in ids]
    return data


def _view(r: TaskRoutine, counts: dict, names: dict) -> dict:
    d = r.to_dict()
    d["people"] = [{"id": uid, "name": (names.get(uuid.UUID(uid)) or {}).get("name") or "Former member"} for uid in (r.user_ids or [])]
    d["today"] = counts.get(r.id) or {"total": 0, "done": 0}
    d["next_on"] = daily_plan.next_on(g.workspace, r)
    d["created_by_name"] = (names.get(r.created_by) or {}).get("name")
    return d


def _views(rows: list[TaskRoutine]) -> list[dict]:
    counts = daily_plan.today_counts(g.workspace, [r.id for r in rows])
    names = users_map({uuid.UUID(u) for r in rows for u in (r.user_ids or [])} | {r.created_by for r in rows})
    return [_view(r, counts, names) for r in rows]


def _routine(rid) -> TaskRoutine:
    r = db.session.query(TaskRoutine).filter(TaskRoutine.id == rid, TaskRoutine.workspace_id == g.workspace.id, TaskRoutine.deleted_at.is_(None)).one_or_none()
    if r is None:
        raise not_found("Mandatory task")
    return r


@bp.get("/routines")
@protect("tasks.read")
def list_routines():
    _ceo_only()
    rows = db.session.query(TaskRoutine).filter(TaskRoutine.workspace_id == g.workspace.id, TaskRoutine.deleted_at.is_(None)).order_by(
        TaskRoutine.position, TaskRoutine.created_at).all()
    cfg = attendance.settings_for(g.workspace)
    return ok(_views(rows), {"roles": [{"key": r.key, "name": r.name} for r in _roles()], "working_days": daily_plan.working_days(g.workspace),
                             "end_time": cfg["end_time"], "portal_url": cfg["portal_url"], "timezone": g.workspace.timezone,
                             "today": daily_plan.today(g.workspace).isoformat()})


@bp.post("/routines")
@protect("tasks.read")
def create_routine():
    _ceo_only()
    data = _check(parse(RoutineIn).model_dump())
    if data["assign_mode"] == "roles" and not data["role_keys"]:
        raise ApiError(422, "validation_error", "Pick at least one role.", {"role_keys": "Pick a role"})
    if data["assign_mode"] == "people" and not data["user_ids"]:
        raise ApiError(422, "validation_error", "Pick at least one person.", {"user_ids": "Pick someone"})
    last = db.session.query(TaskRoutine.position).filter(TaskRoutine.workspace_id == g.workspace.id).order_by(TaskRoutine.position.desc()).first()
    r = TaskRoutine(workspace_id=g.workspace.id, created_by=g.user.id, position=(last[0] + 1) if last else 0, **data)
    db.session.add(r)
    db.session.flush()
    made = daily_plan.sync_today(g.workspace, r)
    audit.record("task_routine.created", entity_type="task_routine", entity_id=r.id, summary=f"Added mandatory daily task “{r.title}”", after=r.to_dict())
    db.session.commit()
    return created({**_views([r])[0], "made_today": made["created"], "made_late": made["late"]})


@bp.patch("/routines/<uuid:rid>")
@protect("tasks.read")
def update_routine(rid):
    _ceo_only()
    r = _routine(rid)
    ch = _check(provided(parse(RoutinePatch)))
    for k in ("title", "due_time", "priority", "assign_mode", "active"):
        if k in ch and ch[k] is None:
            ch.pop(k)
    mode = ch.get("assign_mode", r.assign_mode)
    if mode == "roles" and not ch.get("role_keys", r.role_keys):
        raise ApiError(422, "validation_error", "Pick at least one role.", {"role_keys": "Pick a role"})
    if mode == "people" and not ch.get("user_ids", r.user_ids):
        raise ApiError(422, "validation_error", "Pick at least one person.", {"user_ids": "Pick someone"})
    before = r.to_dict()
    for k, v in ch.items():
        setattr(r, k, v)
    db.session.flush()
    made = daily_plan.sync_today(g.workspace, r)
    b, a = audit.diff(before, r.to_dict())
    if a:
        audit.record("task_routine.updated", entity_type="task_routine", entity_id=r.id, summary=f"Changed mandatory daily task “{r.title}”", before=b, after=a)
    db.session.commit()
    return ok({**_views([r])[0], "made_today": made["created"], "made_late": made["late"]})


@bp.delete("/routines/<uuid:rid>")
@protect("tasks.read")
def delete_routine(rid):
    """Stops it from now on. Today's copies nobody has started go too; finished, started and past ones stay in the reports."""
    _ceo_only()
    r = _routine(rid)
    r.deleted_at = utcnow()
    db.session.flush()
    daily_plan.sync_today(g.workspace, r)
    audit.record("task_routine.deleted", entity_type="task_routine", entity_id=r.id, summary=f"Removed mandatory daily task “{r.title}”", before=r.to_dict())
    db.session.commit()
    return no_content()


# ---- daily performance --------------------------------------------------------------------------

def _person(user_id: str | None) -> User:
    """Me, or (owner and admins only) anyone in the team."""
    if not user_id or user_id == "me" or user_id == str(g.user.id):
        return g.user
    if not daily_plan.is_ceo():
        raise forbidden("Only the owner and admins can see someone else's performance", "permission_denied")
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        raise ApiError(422, "validation_error", "Pick a team member.", {"user_id": "Invalid"})
    m = db.session.query(WorkspaceMember).filter_by(workspace_id=g.workspace.id, user_id=uid).one_or_none()
    if m is None:
        raise not_found("Team member")
    return m.user


@bp.get("/report")
@protect("tasks.read")
def report():
    """`user_id` (me, or anyone for the owner and admins): that person's days. No `user_id` from the owner or an admin: the
    whole team. `from`/`to` (default today), `day` picks which day's tasks come with a person's report."""
    from app.api.v1.tasks import res

    ws = g.workspace
    r = daily_plan.ensure_day(ws)
    if r["created"] or r["missed"]:
        db.session.commit()
    d1, d2 = daily_plan.parse_range(ws, request.args.get("from"), request.args.get("to"))
    uid = request.args.get("user_id")
    if not uid and daily_plan.is_ceo():
        return ok({"scope": "team", "timezone": ws.timezone, **daily_plan.team_report(ws, d1, d2)}, {"can_view_team": True})
    user = _person(uid)
    day = None
    if request.args.get("day"):
        day, _ = daily_plan.parse_range(ws, request.args["day"], request.args["day"])
    out, tasks = daily_plan.person_report(ws, user, d1, d2, day)
    return ok({"scope": "person", "timezone": ws.timezone, **out, "tasks": res.serialize_many(tasks)}, {"can_view_team": daily_plan.is_ceo()})


@bp.get("/report/export")
@protect("tasks.read", allow_restricted=True)
def export_report():
    _ceo_only()
    d1, d2 = daily_plan.parse_range(g.workspace, request.args.get("from"), request.args.get("to"))
    head, body = daily_plan.export_rows(g.workspace, d1, d2)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    w.writerows([[_csv_safe(v) for v in row] for row in body])
    audit.record("task_report.exported", entity_type="task", summary=f"Downloaded the daily task report {d1.isoformat()} to {d2.isoformat()}")
    db.session.commit()
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="daily-plan-{d1.isoformat()}-to-{d2.isoformat()}.csv"'})

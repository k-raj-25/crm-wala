"""Attendance: check in / out, my month, leave requests, and the team board and monthly register for managers and the owner."""
from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Literal

from flask import Blueprint, Response, g, request
from pydantic import Field, field_validator

from app.core.auth import protect
from app.core.errors import ApiError, forbidden, not_found
from app.core.responses import created, ok
from app.extensions import db
from app.models import LeaveRequest, WorkspaceMember
from app.schemas.common import Schema, parse
from app.services import attendance as svc, audit, locations

bp = Blueprint("attendance", __name__, url_prefix="/api/v1/attendance")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _scope() -> set | None:
    return svc.scope_for(g.member, g.permissions)


def _can_view_team(scope) -> bool:
    return scope is None or bool(scope)


def _date(v: str | None, field: str = "date") -> dt.date:
    if not v:
        return svc.today(g.workspace)
    try:
        return dt.date.fromisoformat(v)
    except ValueError as e:
        raise ApiError(422, "validation_error", "Pick a date.", {field: "Invalid"}) from e


def _uid(v: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(v) if v else None
    except ValueError as e:
        raise ApiError(422, "validation_error", "Pick a team member.", {"user_id": "Invalid"}) from e


def _member(user_id) -> WorkspaceMember:
    m = db.session.query(WorkspaceMember).filter_by(workspace_id=g.workspace.id, user_id=user_id).one_or_none()
    if m is None:
        raise not_found("Team member")
    return m


def _settings_view() -> dict:
    scope = _scope()
    return {"settings": svc.settings_for(g.workspace), "leave_kinds": svc.LEAVE_KINDS, "modes": svc.MODES, "timezone": g.workspace.timezone,
            "can_edit": "*" in g.permissions or "settings.manage" in g.permissions, "can_view_team": _can_view_team(scope)}


# ---- settings ---------------------------------------------------------------------------------

@bp.get("/settings")
@protect()
def get_settings():
    return ok(_settings_view())


class AllowancesIn(Schema):
    casual: int | None = Field(default=None, ge=0, le=60)
    sick: int | None = Field(default=None, ge=0, le=60)
    earned: int | None = Field(default=None, ge=0, le=60)
    comp_off: int | None = Field(default=None, ge=0, le=60)


class HolidayIn(Schema):
    date: dt.date
    name: str = Field(min_length=1, max_length=60)


class SettingsIn(Schema):
    enabled: bool | None = None
    start_time: str | None = None
    end_time: str | None = None
    grace_minutes: int | None = Field(default=None, ge=0, le=180)
    half_day_hours: float | None = Field(default=None, ge=0, le=12)
    weekly_off: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] | None = Field(default=None, max_length=6)
    location: Literal["off", "ask", "require"] | None = None
    allowances: AllowancesIn | None = None
    holidays: list[HolidayIn] | None = Field(default=None, max_length=60)
    track_every: Literal[0, 15, 30, 60] | None = None
    track_when: Literal["always", "checked_in"] | None = None
    portal_minutes: Literal[0, 5, 10, 15] | None = None
    portal_url: str | None = Field(default=None, max_length=300)

    @field_validator("start_time", "end_time")
    @classmethod
    def _time(cls, v: str | None) -> str | None:
        if v is not None and not TIME.match(v):
            raise ValueError("Use a time like 09:30")
        return v

    @field_validator("portal_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip() or svc.PORTAL_URL
        if not re.match(r"^https://[^\s/]+\.[^\s]+$", v):
            raise ValueError("Use a web address starting with https://")
        return v


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    if "weekly_off" in ch:
        ch["weekly_off"] = sorted(set(ch["weekly_off"]), key=svc.WEEKDAYS.index)
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.attendance_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Attendance settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_settings_view())


# ---- me ---------------------------------------------------------------------------------------

@bp.get("/today")
@protect()
def my_today():
    cfg = svc.settings_for(g.workspace)
    day = svc.today_for(g.workspace, g.member)
    return ok({"enabled": cfg["enabled"], "location": cfg["location"], "timezone": g.workspace.timezone, "start_time": cfg["start_time"], "end_time": cfg["end_time"],
               "today": day, "can_view_team": _can_view_team(_scope()), "portal": svc.portal_time(g.workspace, g.member, day)})


class LocIn(Schema):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0)


class CheckIn(Schema):
    mode: Literal["office", "field", "remote"] = "office"
    location: LocIn | None = None
    note: str | None = Field(default=None, max_length=300)


class CheckOut(Schema):
    location: LocIn | None = None
    note: str | None = Field(default=None, max_length=300)


@bp.post("/check-in")
@protect()
def check_in():
    if g.workspace.sandbox_of:  # a training workspace is deleted later: the day must be recorded in the real CRM
        raise ApiError(409, "training_workspace", "Check in from the real CRM, not your training workspace.")
    d = parse(CheckIn)
    loc = d.location.model_dump() if d.location else None
    svc.check_in(g.workspace, g.user.id, d.mode, loc, d.note)
    locations.record_check(g.workspace, g.member, loc, "check_in")
    audit.record("attendance.checked_in", entity_type="user", entity_id=g.user.id, summary=f"{g.user.name} checked in ({svc.MODES.get(d.mode, d.mode)})")
    db.session.commit()
    return ok(svc.today_for(g.workspace, g.member))


@bp.post("/portal-opened")
@protect()
def portal_opened():
    """The rep pressed Open 99acres on the 99acres time screen."""
    svc.portal_opened(g.workspace, g.user.id)
    db.session.commit()
    return ok(svc.today_for(g.workspace, g.member))


@bp.post("/check-out")
@protect()
def check_out():
    d = parse(CheckOut)
    loc = d.location.model_dump() if d.location else None
    svc.check_out(g.workspace, g.user.id, loc, d.note)
    locations.record_check(g.workspace, g.member, loc, "check_out")
    audit.record("attendance.checked_out", entity_type="user", entity_id=g.user.id, summary=f"{g.user.name} checked out")
    db.session.commit()
    return ok(svc.today_for(g.workspace, g.member))


@bp.get("/month")
@protect()
def month():
    """Someone's month, day by day: my own, or (for a manager) one of my people's."""
    uid = _uid(request.args.get("user_id")) or g.user.id
    if uid != g.user.id:
        scope = _scope()
        if scope is not None and uid not in scope:
            raise forbidden("You can only see the attendance of people who report to you.", "permission_denied")
    m = _member(uid)
    start, end = svc.month_bounds(request.args.get("month"), g.workspace)
    data = svc.person_month(g.workspace, m, start, end)
    return ok({**data, "from": start.isoformat(), "to": end.isoformat(), "user": {"id": str(uid), "name": m.user.name},
               "balances": svc.balances(g.workspace, uid, start.year)})


# ---- team -------------------------------------------------------------------------------------

def _team_scope() -> set | None:
    scope = _scope()
    if not _can_view_team(scope):
        raise forbidden("Only managers and the owner can see the team's attendance.", "permission_denied")
    return scope


@bp.get("/team")
@protect()
def team():
    return ok(svc.team_day(g.workspace, _team_scope(), _date(request.args.get("date"))))


@bp.get("/register")
@protect()
def register():
    scope = _team_scope()
    start, end = svc.month_bounds(request.args.get("month"), g.workspace)
    data = svc.register(g.workspace, scope, start, end)
    if request.args.get("format") == "csv":
        return Response(svc.register_csv(g.workspace, data), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="attendance-{start:%Y-%m}.csv"'})
    return ok(data)


class CorrectIn(Schema):
    status: Literal["present", "half_day", "absent", "leave", "off"] | None = None
    check_in_at: dt.datetime | None = None
    check_out_at: dt.datetime | None = None
    reason: str = Field(min_length=2, max_length=300)


@bp.put("/days/<uuid:user_id>/<day>")
@protect()
def correct(user_id, day):
    scope = _scope()
    if not svc.can_manage(scope, g.user.id, user_id):
        raise forbidden("Only their manager or the owner can change someone's attendance.", "permission_denied")
    d = _date(day)
    if d > svc.today(g.workspace):
        raise ApiError(422, "validation_error", "You can't mark a day that hasn't happened yet. Use leave for days ahead.", {"date": "In the future"})
    body = parse(CorrectIn)
    changes = body.model_dump(exclude_unset=True, exclude={"reason"})
    for k in ("check_in_at", "check_out_at"):  # a plain "2026-10-25T09:30" is in the workspace's time zone
        if changes.get(k) and changes[k].tzinfo is None:
            changes[k] = changes[k].replace(tzinfo=svc.tz(g.workspace))
    m = _member(user_id)
    svc.correct(g.workspace, g.user.id, user_id, d, changes, body.reason)
    audit.record("attendance.corrected", entity_type="user", entity_id=user_id, summary=f"Attendance for {m.user.name} on {d:%d %b %Y} changed: {body.reason}")
    db.session.commit()
    return ok(svc.person_month(g.workspace, m, d, d)["days"][0])


# ---- leave ------------------------------------------------------------------------------------

class LeaveIn(Schema):
    kind: Literal["casual", "sick", "earned", "comp_off", "unpaid"]
    start_date: dt.date
    end_date: dt.date | None = None
    half_day: bool = False
    reason: str | None = Field(default=None, max_length=500)


@bp.get("/leave")
@protect()
def list_leave():
    """mine: my requests. team: requests from the people I can approve for (pending first)."""
    scope = _scope()
    which = request.args.get("scope", "mine")
    q = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == g.workspace.id)
    if which == "team":
        if not _can_view_team(scope):
            raise forbidden("Only managers and the owner can see the team's leave.", "permission_denied")
        if scope is not None:
            q = q.filter(LeaveRequest.user_id.in_(scope), LeaveRequest.user_id != g.user.id)
        if request.args.get("status") in ("pending", "approved", "rejected", "cancelled"):
            q = q.filter(LeaveRequest.status == request.args["status"])
        if uid := _uid(request.args.get("user_id")):
            q = q.filter(LeaveRequest.user_id == uid)
    else:
        q = q.filter(LeaveRequest.user_id == g.user.id)
    rows = q.order_by((LeaveRequest.status == "pending").desc(), LeaveRequest.start_date.desc()).limit(200).all()
    pending = 0
    if _can_view_team(scope):
        pq = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == g.workspace.id, LeaveRequest.status == "pending", LeaveRequest.user_id != g.user.id)
        if scope is not None:
            pq = pq.filter(LeaveRequest.user_id.in_(scope))
        pending = pq.count()
    return ok(svc.leave_rows(rows, scope, g.user.id), {"pending_for_me": pending,
                                                      "balances": svc.balances(g.workspace, g.user.id, svc.today(g.workspace).year)})


@bp.post("/leave")
@protect()
def request_leave():
    d = parse(LeaveIn)
    lv = svc.request_leave(g.workspace, g.member, d.kind, d.start_date, d.end_date or d.start_date, d.half_day, d.reason)
    audit.record("leave.requested", entity_type="leave_request", entity_id=lv.id,
                 summary=f"{g.user.name} asked for {svc.LEAVE_KINDS[lv.kind].lower()} {lv.start_date:%d %b %Y}" + (f" to {lv.end_date:%d %b %Y}" if lv.end_date != lv.start_date else ""))
    db.session.commit()
    return created(svc.leave_rows([lv], _scope(), g.user.id)[0])


def _leave(leave_id) -> LeaveRequest:
    lv = db.session.query(LeaveRequest).filter_by(id=leave_id, workspace_id=g.workspace.id).one_or_none()
    if lv is None:
        raise not_found("Leave request")
    return lv


class DecideIn(Schema):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


@bp.post("/leave/<uuid:leave_id>/decide")
@protect()
def decide(leave_id):
    lv = _leave(leave_id)
    scope = _scope()
    if not svc.can_manage(scope, g.user.id, lv.user_id):
        raise forbidden("Only their manager or the owner can approve this.", "permission_denied")
    d = parse(DecideIn)
    svc.decide(g.workspace, lv, g.user.id, d.approve, d.note)
    audit.record("leave.approved" if d.approve else "leave.rejected", entity_type="leave_request", entity_id=lv.id,
                 summary=f"{'Approved' if d.approve else 'Turned down'} leave from {lv.start_date:%d %b %Y}")
    db.session.commit()
    return ok(svc.leave_rows([lv], scope, g.user.id)[0])


@bp.post("/leave/<uuid:leave_id>/cancel")
@protect()
def cancel(leave_id):
    lv = _leave(leave_id)
    if lv.user_id != g.user.id:
        raise forbidden("You can only cancel your own leave.", "permission_denied")
    if lv.status not in ("pending", "approved") or (lv.status == "approved" and lv.start_date <= svc.today(g.workspace)):
        raise ApiError(409, "cannot_cancel", "Only pending leave, or approved leave that hasn't started, can be cancelled.")
    lv.status = "cancelled"
    audit.record("leave.cancelled", entity_type="leave_request", entity_id=lv.id, summary=f"{g.user.name} cancelled leave from {lv.start_date:%d %b %Y}")
    db.session.commit()
    return ok(svc.leave_rows([lv], _scope(), g.user.id)[0])

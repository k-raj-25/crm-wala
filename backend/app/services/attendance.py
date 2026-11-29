"""Employee attendance: check-in / check-out, the day's status, leave requests and the monthly register.

Everyone checks in and out from the CRM (on the phone at a site, or at the office). The browser's location is saved with
each check-in when the person allows it, so a manager can see a field rep really was at the site. A day with no row is
worked out from the calendar: a weekly off, a holiday, approved leave, or absent once the day is over.

Settings live in `Workspace.settings["attendance"]` (owner/admin, Settings → Attendance). Who sees whose attendance and
who approves leave follows the same rule as the reminder log (see `reminders.visible_users`): the owner and admins see
everyone, people others report to see those people, and a manager nobody reports to sees the members ranked below them.
"""
from __future__ import annotations

import csv
import datetime as dt
import decimal
import io
from zoneinfo import ZoneInfo

from app.core.errors import ApiError
from app.extensions import db
from app.models import AttendanceDay, LeaveRequest, Meeting, Role, User, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.services.notifications import notify
from app.services.reminders import visible_users

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
LEAVE_KINDS = {"casual": "Casual leave", "sick": "Sick leave", "earned": "Earned leave", "comp_off": "Comp off", "unpaid": "Unpaid leave"}
MODES = {"office": "At the office", "field": "In the field / at a site", "remote": "Working from home"}
PORTAL_URL = "https://www.99acres.com/"
PORTAL_EXEMPT = ("owner", "admin", "manager")  # 99acres time is for the people working leads, not the people running the team
OVERRIDES = ("present", "half_day", "absent", "leave", "off")
DEFAULTS = {
    "enabled": True, "start_time": "10:00", "end_time": "19:00", "grace_minutes": 15, "half_day_hours": 4.0,
    "weekly_off": ["sun"], "location": "ask",  # off|ask|require
    "allowances": {"casual": 12, "sick": 6, "earned": 12, "comp_off": 0},  # days a year; unpaid has no limit
    "holidays": [],  # [{"date": "2026-11-08", "name": "Diwali"}]
    "track_every": 30, "track_when": "always",  # location every N minutes while the CRM is open (0 = off), see services/locations.py
    "portal_minutes": 0, "portal_url": PORTAL_URL,  # 99acres time: minutes a rep spends on 99acres after the day's check-in before the CRM opens (0 = off)
}
# A day's code in the register, and what it counts as.
CODES = {
    "present": ("P", 1.0), "late": ("L", 1.0), "half_day": ("H", 0.5), "absent": ("A", 0.0), "leave": ("LV", 0.0), "half_leave": ("HL", 0.5),
    "holiday": ("HO", 0.0), "off": ("WO", 0.0), "not_in": ("–", 0.0), "upcoming": ("", 0.0), "before_join": ("", 0.0),
}


# ---- settings -------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("attendance") or {}
    return {**DEFAULTS, **saved, "allowances": {**DEFAULTS["allowances"], **(saved.get("allowances") or {})}}


def save_settings(ws: Workspace, changes: dict) -> dict:
    cur = settings_for(ws)
    if "allowances" in changes:
        changes = {**changes, "allowances": {**cur["allowances"], **{k: v for k, v in changes["allowances"].items() if k in LEAVE_KINDS and v is not None}}}
    if "holidays" in changes:
        changes = {**changes, "holidays": sorted(({"date": str(h["date"]), "name": h["name"]} for h in changes["holidays"]), key=lambda h: h["date"])}
    ws.settings = {**(ws.settings or {}), "attendance": {**cur, **changes}}
    return settings_for(ws)


def tz(ws: Workspace) -> ZoneInfo:
    try:
        return ZoneInfo(ws.timezone or "Asia/Kolkata")
    except Exception:  # noqa: BLE001 - a bad saved zone shouldn't break attendance
        return ZoneInfo("Asia/Kolkata")


def today(ws: Workspace, now: dt.datetime | None = None) -> dt.date:
    return (now or utcnow()).astimezone(tz(ws)).date()


def _hm(s: str) -> dt.time:
    h, m = s.split(":")
    return dt.time(int(h), int(m))


class Calendar:
    """Weekly offs and holidays for one workspace, so a date can be looked up without re-reading settings."""

    def __init__(self, cfg: dict):
        self.off = {WEEKDAYS.index(d) for d in cfg["weekly_off"] if d in WEEKDAYS}
        self.holidays = {h["date"]: h["name"] for h in cfg["holidays"]}

    def holiday(self, d: dt.date) -> str | None:
        return self.holidays.get(d.isoformat())

    def weekly_off(self, d: dt.date) -> bool:
        """One of the team's weekly offs (a holiday on that weekday keeps its holiday name instead)."""
        return d.weekday() in self.off and not self.holiday(d)

    def working(self, d: dt.date) -> bool:
        return d.weekday() not in self.off and not self.holiday(d)


def leave_days(cal: Calendar, start: dt.date, end: dt.date, half_day: bool) -> float:
    if half_day:
        return 0.5 if cal.working(start) else 0.0
    return float(sum(1 for i in range((end - start).days + 1) if cal.working(start + dt.timedelta(days=i))))


# ---- a day's status ---------------------------------------------------------------------------

def _hours(row: AttendanceDay | None, now: dt.datetime, t: dt.date) -> float | None:
    if not row or not row.check_in_at:
        return None
    end = row.check_out_at or (now if row.day == t else None)  # still at work today: hours so far
    return round(max((end - row.check_in_at).total_seconds(), 0) / 3600, 2) if end else None


def day_view(ws: Workspace, cfg: dict, cal: Calendar, d: dt.date, row: AttendanceDay | None, leave: LeaveRequest | None,
             joined: dt.date | None, now: dt.datetime, visits: int = 0) -> dict:
    zone, t = tz(ws), today(ws, now)
    late = False
    if row and row.check_in_at:
        start = dt.datetime.combine(d, _hm(cfg["start_time"]), zone) + dt.timedelta(minutes=int(cfg["grace_minutes"]))
        late = row.check_in_at > start
    hours = _hours(row, now, t)
    holiday = cal.holiday(d)
    if row and row.status:
        status = row.status
    elif leave:
        status = "half_leave" if leave.half_day else "leave"
    elif row and row.check_in_at:
        done = row.check_out_at is not None
        status = "half_day" if done and hours is not None and hours < float(cfg["half_day_hours"]) else ("late" if late else "present")
    elif joined and d < joined:
        status = "before_join"
    elif holiday:
        status = "holiday"
    elif not cal.working(d):
        status = "off"
    elif d < t:
        status = "absent"
    elif d == t:
        status = "not_in"
    else:
        status = "upcoming"
    return {
        "date": d.isoformat(), "status": status, "code": CODES[status][0], "late": late, "holiday": holiday,
        # the screens draw a weekly off the same way every time, even if someone checked in or took leave on it
        "weekly_off": cal.weekly_off(d),
        "check_in_at": row.check_in_at.isoformat() if row and row.check_in_at else None,
        "check_out_at": row.check_out_at.isoformat() if row and row.check_out_at else None,
        "check_in_loc": row.check_in_loc if row else None, "check_out_loc": row.check_out_loc if row else None,
        "mode": row.mode if row and row.check_in_at else None, "note": row.note if row else None, "hours": hours,
        "missed_check_out": bool(row and row.check_in_at and not row.check_out_at and d < t),
        "corrected": bool(row and (row.status or row.edited_by)), "edits": (row.data or {}).get("edits", []) if row else [],
        "leave": {"id": str(leave.id), "kind": leave.kind, "label": LEAVE_KINDS[leave.kind], "half_day": leave.half_day} if leave else None,
        "site_visits": visits, "portal_opened_at": (row.data or {}).get("portal_opened_at") if row else None,
    }


def _rows(ws_id, user_ids, start: dt.date, end: dt.date) -> dict[tuple, AttendanceDay]:
    q = db.session.query(AttendanceDay).filter(AttendanceDay.workspace_id == ws_id, AttendanceDay.user_id.in_(user_ids),
                                               AttendanceDay.day >= start, AttendanceDay.day <= end)
    return {(r.user_id, r.day): r for r in q}


def _leaves(ws_id, user_ids, start: dt.date, end: dt.date) -> dict[tuple, LeaveRequest]:
    out: dict[tuple, LeaveRequest] = {}
    q = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == ws_id, LeaveRequest.user_id.in_(user_ids), LeaveRequest.status == "approved",
                                              LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)
    for lv in q:
        d = max(lv.start_date, start)
        while d <= min(lv.end_date, end):
            out[(lv.user_id, d)] = lv
            d += dt.timedelta(days=1)
    return out


def _visits(ws: Workspace, user_ids, start: dt.date, end: dt.date) -> dict[tuple, int]:
    zone = tz(ws)
    lo = dt.datetime.combine(start, dt.time(), zone)
    hi = dt.datetime.combine(end + dt.timedelta(days=1), dt.time(), zone)
    out: dict[tuple, int] = {}
    q = db.session.query(Meeting.organizer_id, Meeting.starts_at).filter(
        Meeting.workspace_id == ws.id, Meeting.organizer_id.in_(user_ids), Meeting.kind == "site_visit", Meeting.deleted_at.is_(None),
        Meeting.status != "canceled", Meeting.starts_at >= lo, Meeting.starts_at < hi)
    for uid, at in q:
        k = (uid, at.astimezone(zone).date())
        out[k] = out.get(k, 0) + 1
    return out


def _members(ws_id, scope: set | None) -> list[tuple[WorkspaceMember, User]]:
    q = (db.session.query(WorkspaceMember, User).join(User, User.id == WorkspaceMember.user_id)
         .filter(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.status == "active", User.deleted_at.is_(None)))
    if scope is not None:
        q = q.filter(WorkspaceMember.user_id.in_(scope))
    return q.order_by(User.name).all()


def _joined(ws: Workspace, m: WorkspaceMember) -> dt.date:
    return m.created_at.astimezone(tz(ws)).date()


def month_bounds(month: str | None, ws: Workspace) -> tuple[dt.date, dt.date]:
    if month:
        try:
            y, mo = (int(x) for x in month.split("-"))
            start = dt.date(y, mo, 1)
        except ValueError as e:
            raise ApiError(422, "validation_error", "Pick a month like 2026-10.", {"month": "Invalid"}) from e
    else:
        start = today(ws).replace(day=1)
    end = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return start, end


def summarize(days: list[dict]) -> dict:
    counted = [d for d in days if d["status"] not in ("upcoming", "before_join")]
    worked = [d["hours"] for d in counted if d["hours"] is not None]
    return {
        "present": sum(CODES[d["status"]][1] for d in counted),
        "late": sum(1 for d in counted if d["late"]),
        "half_days": sum(1 for d in counted if d["status"] == "half_day"),
        "absent": sum(1 for d in counted if d["status"] == "absent"),
        "leave": sum(1 if d["status"] == "leave" else 0.5 for d in counted if d["status"] in ("leave", "half_leave")),
        "offs": sum(1 for d in counted if d["status"] in ("off", "holiday")),
        "missed_check_out": sum(1 for d in counted if d["missed_check_out"]),
        "hours": round(sum(worked), 1), "avg_hours": round(sum(worked) / len(worked), 1) if worked else None,
    }


def person_month(ws: Workspace, member: WorkspaceMember, start: dt.date, end: dt.date, now: dt.datetime | None = None) -> dict:
    now = now or utcnow()
    cfg = settings_for(ws)
    cal = Calendar(cfg)
    uid = member.user_id
    rows, leaves, visits = _rows(ws.id, [uid], start, end), _leaves(ws.id, [uid], start, end), _visits(ws, [uid], start, end)
    joined = _joined(ws, member)
    days = []
    d = start
    while d <= end:
        days.append(day_view(ws, cfg, cal, d, rows.get((uid, d)), leaves.get((uid, d)), joined, now, visits.get((uid, d), 0)))
        d += dt.timedelta(days=1)
    return {"days": days, "summary": summarize(days)}


def today_for(ws: Workspace, member: WorkspaceMember, now: dt.datetime | None = None) -> dict:
    now = now or utcnow()
    t = today(ws, now)
    return person_month(ws, member, t, t, now)["days"][0]


# ---- 99acres time ----------------------------------------------------------------------------

def portal_time(ws: Workspace, member: WorkspaceMember, day: dict, now: dt.datetime | None = None) -> dict | None:
    """The 99acres time for this person today: from the day's first check-in, the CRM stays closed for `portal_minutes` while they
    work 99acres. It runs on the clock, so it carries on if they close the CRM, and a check-in again after a check-out doesn't restart it.
    None when it's off, they're exempt, or they haven't checked in today. We can only see that the time passed (and when they pressed
    Open 99acres), not what they did on 99acres."""
    cfg = settings_for(ws)
    minutes = int(cfg.get("portal_minutes") or 0)
    if not cfg["enabled"] or minutes <= 0 or member.role.key in PORTAL_EXEMPT or not day.get("check_in_at"):
        return None
    now = now or utcnow()
    until = dt.datetime.fromisoformat(day["check_in_at"]) + dt.timedelta(minutes=minutes)
    return {"minutes": minutes, "url": cfg.get("portal_url") or PORTAL_URL, "until": until.isoformat(), "locked": now < until,
            "seconds_left": max(0, int((until - now).total_seconds())),
            "opened_at": day.get("portal_opened_at")}


def portal_opened(ws: Workspace, user_id, now: dt.datetime | None = None) -> None:
    """Notes the first time today they pressed Open 99acres, so their manager sees it next to the check-in."""
    now = now or utcnow()
    row = db.session.query(AttendanceDay).filter_by(workspace_id=ws.id, user_id=user_id, day=today(ws, now)).one_or_none()
    if row is None or not row.check_in_at:
        raise ApiError(409, "not_checked_in", "You haven't checked in today.")
    if not (row.data or {}).get("portal_opened_at"):
        row.data = {**(row.data or {}), "portal_opened_at": now.isoformat()}
    db.session.flush()


# ---- check in / out ---------------------------------------------------------------------------

def _loc(loc: dict | None) -> dict | None:
    if not loc or loc.get("lat") is None or loc.get("lng") is None:
        return None
    return {"lat": round(float(loc["lat"]), 6), "lng": round(float(loc["lng"]), 6),
            "accuracy": None if loc.get("accuracy") is None else round(float(loc["accuracy"]))}


def check_in(ws: Workspace, user_id, mode: str, loc: dict | None, note: str | None, now: dt.datetime | None = None) -> AttendanceDay:
    now = now or utcnow()
    cfg = settings_for(ws)
    if not cfg["enabled"]:
        raise ApiError(409, "attendance_off", "Attendance is turned off for this workspace.")
    loc = _loc(loc)
    if cfg["location"] == "require" and loc is None:
        raise ApiError(422, "location_required", "Your company asks for your location when you check in. Allow location in the browser and try again.")
    d = today(ws, now)
    row = db.session.query(AttendanceDay).filter_by(workspace_id=ws.id, user_id=user_id, day=d).one_or_none()
    if row and row.check_in_at and not row.check_out_at:
        raise ApiError(409, "already_checked_in", "You're already checked in.")
    if row and row.status in ("absent", "leave", "off"):
        raise ApiError(409, "day_marked", "Your manager has marked today as a day off for you. Ask them to change it first.")
    if row is None:
        row = AttendanceDay(workspace_id=ws.id, user_id=user_id, day=d, data={})
        db.session.add(row)
    if row.check_out_at:  # back at work after checking out: the day carries on from the first check-in
        row.check_out_at, row.check_out_loc = None, None
        row.data = {**(row.data or {}), "resumed_at": now.isoformat()}
    else:
        row.check_in_at, row.check_in_loc = now, loc
    row.mode = mode
    if note:
        row.note = note[:300]
    db.session.flush()
    return row


def check_out(ws: Workspace, user_id, loc: dict | None, note: str | None, now: dt.datetime | None = None) -> AttendanceDay:
    now = now or utcnow()
    d = today(ws, now)
    # a late shift can check out after midnight: close yesterday's day if today has none open
    row = (db.session.query(AttendanceDay).filter(AttendanceDay.workspace_id == ws.id, AttendanceDay.user_id == user_id,
                                                  AttendanceDay.day.in_([d, d - dt.timedelta(days=1)]), AttendanceDay.check_in_at.isnot(None),
                                                  AttendanceDay.check_out_at.is_(None)).order_by(AttendanceDay.day.desc()).first())
    if row is None:
        raise ApiError(409, "not_checked_in", "You haven't checked in today.")
    row.check_out_at, row.check_out_loc = now, _loc(loc)
    if note:
        row.note = f"{row.note} · {note}"[:300] if row.note else note[:300]
    db.session.flush()
    return row


# ---- managers ---------------------------------------------------------------------------------

def scope_for(member: WorkspaceMember, permissions) -> set | None:
    return visible_users(member, permissions)


def can_manage(scope: set | None, me, target) -> bool:
    """Correct someone's day or decide their leave: the owner/admins for anyone, a manager for their people (not themselves)."""
    return scope is None or (target in scope and target != me)


def team_day(ws: Workspace, scope: set | None, d: dt.date, now: dt.datetime | None = None) -> dict:
    now = now or utcnow()
    cfg, members = settings_for(ws), _members(ws.id, scope)
    cal = Calendar(cfg)
    ids = [m.user_id for m, _ in members]
    rows, leaves, visits = _rows(ws.id, ids, d, d), _leaves(ws.id, ids, d, d), _visits(ws, ids, d, d)
    people = []
    for m, u in members:
        v = day_view(ws, cfg, cal, d, rows.get((u.id, d)), leaves.get((u.id, d)), _joined(ws, m), now, visits.get((u.id, d), 0))
        people.append({"user_id": str(u.id), "name": u.name, "avatar_url": u.avatar_url, "role": m.role.name, **v})
    counts = {k: 0 for k in ("in", "late", "not_in", "absent", "leave", "off", "checked_out")}
    for p in people:
        s = p["status"]
        if s in ("present", "late", "half_day"):
            counts["in"] += 1
        counts["late"] += p["late"]
        counts["checked_out"] += bool(p["check_out_at"])
        if s in ("not_in", "absent", "leave", "off"):
            counts[s] += 1
        elif s == "half_leave":
            counts["leave"] += 1
        elif s == "holiday":
            counts["off"] += 1
    return {"date": d.isoformat(), "holiday": cal.holiday(d), "working_day": cal.working(d), "counts": counts, "people": people}


def register(ws: Workspace, scope: set | None, start: dt.date, end: dt.date, now: dt.datetime | None = None) -> dict:
    now = now or utcnow()
    cfg, members = settings_for(ws), _members(ws.id, scope)
    cal = Calendar(cfg)
    ids = [m.user_id for m, _ in members]
    rows, leaves, visits = _rows(ws.id, ids, start, end), _leaves(ws.id, ids, start, end), _visits(ws, ids, start, end)
    dates = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
    people = []
    for m, u in members:
        joined = _joined(ws, m)
        days = [day_view(ws, cfg, cal, d, rows.get((u.id, d)), leaves.get((u.id, d)), joined, now, visits.get((u.id, d), 0)) for d in dates]
        people.append({"user_id": str(u.id), "name": u.name, "avatar_url": u.avatar_url, "role": m.role.name, "summary": summarize(days),
                       "days": [{k: x[k] for k in ("date", "status", "code", "late", "hours", "check_in_at", "check_out_at", "missed_check_out", "corrected", "site_visits")}
                                | {"leave": x["leave"]["label"] if x["leave"] else None} for x in days]})
    return {"from": start.isoformat(), "to": end.isoformat(), "working_days": sum(cal.working(d) for d in dates),
            "dates": [{"date": d.isoformat(), "working": cal.working(d), "holiday": cal.holiday(d), "weekly_off": cal.weekly_off(d)}
                      for d in dates], "people": people}


def register_csv(ws: Workspace, data: dict) -> str:
    zone = tz(ws)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Name", "Role", *[d["date"][8:] for d in data["dates"]], "Present", "Late", "Half days", "Absent", "Leave", "Hours"])
    for p in data["people"]:
        s = p["summary"]
        w.writerow([p["name"], p["role"], *[d["code"] for d in p["days"]], s["present"], s["late"], s["half_days"], s["absent"], s["leave"], s["hours"]])
    w.writerow([])
    w.writerow(["Name", "Date", "Status", "Check in", "Check out", "Hours", "Site visits"])
    for p in data["people"]:
        for d in p["days"]:
            if d["check_in_at"] or d["status"] in ("absent", "leave", "half_leave", "half_day"):
                fmt = lambda v: dt.datetime.fromisoformat(v).astimezone(zone).strftime("%H:%M") if v else ""  # noqa: E731
                w.writerow([p["name"], d["date"], d["status"].replace("_", " "), fmt(d["check_in_at"]), fmt(d["check_out_at"]), d["hours"] or "", d["site_visits"] or ""])
    return out.getvalue()


def correct(ws: Workspace, editor_id, user_id, d: dt.date, changes: dict, reason: str) -> AttendanceDay:
    """A manager fixes someone's day: a forgotten check-out, a wrong time, or marks the day present / absent / off."""
    row = db.session.query(AttendanceDay).filter_by(workspace_id=ws.id, user_id=user_id, day=d).one_or_none()
    if row is None:
        row = AttendanceDay(workspace_id=ws.id, user_id=user_id, day=d, mode="office", data={})
        db.session.add(row)
    before = {"status": row.status, "check_in_at": row.check_in_at.isoformat() if row.check_in_at else None,
              "check_out_at": row.check_out_at.isoformat() if row.check_out_at else None}
    for k in ("check_in_at", "check_out_at"):
        if k in changes:
            setattr(row, k, changes[k])
    if "status" in changes:
        row.status = changes["status"]
    if row.check_in_at and row.check_out_at and row.check_out_at < row.check_in_at:
        raise ApiError(422, "validation_error", "Check-out can't be before check-in.", {"check_out_at": "Before check-in"})
    row.edited_by, row.edited_at = editor_id, utcnow()
    after = {"status": row.status, "check_in_at": row.check_in_at.isoformat() if row.check_in_at else None,
             "check_out_at": row.check_out_at.isoformat() if row.check_out_at else None}
    editor = db.session.get(User, editor_id)
    edits = [*(row.data or {}).get("edits", []), {"by": editor.name if editor else None, "at": utcnow().isoformat(), "reason": reason[:300], "before": before, "after": after}]
    row.data = {**(row.data or {}), "edits": edits[-20:]}
    db.session.flush()
    return row


# ---- leave ------------------------------------------------------------------------------------

def balances(ws: Workspace, user_id, year: int) -> list[dict]:
    cfg = settings_for(ws)
    used: dict[str, float] = {k: 0.0 for k in LEAVE_KINDS}
    pending: dict[str, float] = {k: 0.0 for k in LEAVE_KINDS}
    q = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == ws.id, LeaveRequest.user_id == user_id,
                                              LeaveRequest.status.in_(("approved", "pending")),
                                              LeaveRequest.start_date >= dt.date(year, 1, 1), LeaveRequest.start_date <= dt.date(year, 12, 31))
    for lv in q:
        (used if lv.status == "approved" else pending)[lv.kind] += float(lv.days)
    out = []
    for k, label in LEAVE_KINDS.items():
        allowed = None if k == "unpaid" else float(cfg["allowances"].get(k) or 0)
        if allowed == 0 and not used[k] and not pending[k]:
            continue  # a kind the company doesn't give, and nobody has asked for
        out.append({"kind": k, "label": label, "allowed": allowed, "used": used[k], "pending": pending[k],
                    "left": None if allowed is None else allowed - used[k]})
    return out


def approvers(ws_id, member: WorkspaceMember) -> list:
    """Who is asked to approve: the person they report to, else the owner and admins."""
    if member.reports_to:
        return [member.reports_to]
    q = (db.session.query(WorkspaceMember.user_id).join(WorkspaceMember.role)
         .filter(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.status == "active"))
    return [uid for (uid,) in q.filter(Role.key.in_(("owner", "admin")))]


def request_leave(ws: Workspace, member: WorkspaceMember, kind: str, start: dt.date, end: dt.date, half_day: bool, reason: str | None) -> LeaveRequest:
    if end < start:
        raise ApiError(422, "validation_error", "The last day can't be before the first.", {"end_date": "Before the first day"})
    if (end - start).days > 90:
        raise ApiError(422, "validation_error", "Ask for 90 days or fewer at a time.", {"end_date": "Too long"})
    if half_day and end != start:
        raise ApiError(422, "validation_error", "A half day is for one date only.", {"half_day": "One date only"})
    clash = db.session.query(LeaveRequest).filter(LeaveRequest.workspace_id == ws.id, LeaveRequest.user_id == member.user_id,
                                                  LeaveRequest.status.in_(("approved", "pending")), LeaveRequest.start_date <= end,
                                                  LeaveRequest.end_date >= start).first()
    if clash:
        raise ApiError(409, "leave_overlaps", f"You already have {LEAVE_KINDS[clash.kind].lower()} {clash.status} for some of these days.")
    cal = Calendar(settings_for(ws))
    days = leave_days(cal, start, end, half_day)
    if days == 0:
        raise ApiError(422, "validation_error", "Those days are all weekly offs or holidays already.", {"start_date": "No working days"})
    if kind != "unpaid":
        bal = next((b for b in balances(ws, member.user_id, start.year) if b["kind"] == kind), None)
        left = (bal["left"] - bal["pending"]) if bal else 0.0
        if days > left:
            raise ApiError(422, "not_enough_leave", f"You have {max(left, 0):g} {LEAVE_KINDS[kind].lower()} day(s) left this year. Ask for unpaid leave for the rest.")
    lv = LeaveRequest(workspace_id=ws.id, user_id=member.user_id, kind=kind, start_date=start, end_date=end, half_day=half_day,
                      days=decimal.Decimal(str(days)), reason=(reason or "").strip()[:500] or None, status="pending")
    db.session.add(lv)
    db.session.flush()
    when = start.strftime("%d %b") if start == end else f"{start:%d %b} – {end:%d %b}"
    notify(ws.id, approvers(ws.id, member), "leave", f"{member.user.name} asked for {LEAVE_KINDS[kind].lower()}",
           f"{when} · {days:g} day(s){' · ' + lv.reason if lv.reason else ''}", "/app/attendance?tab=leave", {"leave_id": str(lv.id)},
           exclude_user_id=member.user_id)
    return lv


def decide(ws: Workspace, lv: LeaveRequest, decider_id, approve: bool, note: str | None) -> LeaveRequest:
    if lv.status != "pending":
        raise ApiError(409, "already_decided", f"This request was already {lv.status}.")
    lv.status = "approved" if approve else "rejected"
    lv.decided_by, lv.decided_at, lv.decision_note = decider_id, utcnow(), (note or "").strip()[:300] or None
    who = db.session.get(User, decider_id)
    when = lv.start_date.strftime("%d %b") if lv.start_date == lv.end_date else f"{lv.start_date:%d %b} – {lv.end_date:%d %b}"
    notify(ws.id, [lv.user_id], "leave", f"Your leave for {when} was {'approved' if approve else 'turned down'}",
           f"By {who.name if who else 'your manager'}{' · ' + lv.decision_note if lv.decision_note else ''}", "/app/attendance?tab=leave",
           {"leave_id": str(lv.id)}, exclude_user_id=decider_id)
    return lv


def leave_rows(rows: list[LeaveRequest], scope: set | None, me) -> list[dict]:
    ids = {r.user_id for r in rows} | {r.decided_by for r in rows if r.decided_by}
    names = {u.id: u.name for u in db.session.query(User.id, User.name).filter(User.id.in_(ids))} if ids else {}
    return [{
        "id": str(r.id), "user_id": str(r.user_id), "user_name": names.get(r.user_id, "Former member"), "kind": r.kind, "label": LEAVE_KINDS[r.kind],
        "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(), "half_day": r.half_day, "days": float(r.days),
        "reason": r.reason, "status": r.status, "decided_by": names.get(r.decided_by) if r.decided_by else None,
        "decided_at": r.decided_at.isoformat() if r.decided_at else None, "decision_note": r.decision_note, "created_at": r.created_at.isoformat(),
        "can_decide": r.status == "pending" and can_manage(scope, me, r.user_id), "mine": r.user_id == me,
    } for r in rows]

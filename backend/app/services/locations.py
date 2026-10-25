"""Location tracking: where each person was while they had the CRM open, for the owner.

Browsers only share a location while the site is open and the person has allowed it, so the web app asks for one about
every 30 minutes (`track_every` in the attendance settings) while a tab is open, and posts it here. Check-ins and
check-outs with a location are saved as pings too, so the day's trail starts and ends where they did. When the browser
can't say (blocked, no signal, the person said no) a row with no lat/lng is kept, so the owner sees the gap and why.

Only the owner and admins see the pings (`visible_users(...) is None`). The owner is never tracked. Rows older than
`KEEP_DAYS` are dropped as new ones come in.
"""
from __future__ import annotations

import datetime as dt
import math

from sqlalchemy import func

from app.core.errors import ApiError
from app.extensions import db
from app.models import AttendanceDay, LocationPing, User, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.services import attendance

EVERY = (0, 15, 30, 60)  # minutes; 0 = off
WHEN = ("always", "checked_in")  # whenever the CRM is open, or only between check-in and check-out
STATUSES = ("ok", "denied", "unavailable", "declined")
KEEP_DAYS = 90
SLACK = dt.timedelta(minutes=3)  # a second tab, or a timer firing a little early, doesn't make a second ping


def settings(ws: Workspace) -> dict:
    cfg = attendance.settings_for(ws)
    return {"every": int(cfg.get("track_every", 30)), "when": cfg.get("track_when", "always")}


def tracked(member: WorkspaceMember) -> bool:
    return member.role.key != "owner"


def _checked_in(ws: Workspace, user_id, now: dt.datetime) -> bool:
    d = attendance.today(ws, now)
    return db.session.query(AttendanceDay.id).filter(
        AttendanceDay.workspace_id == ws.id, AttendanceDay.user_id == user_id, AttendanceDay.day.in_([d, d - dt.timedelta(days=1)]),
        AttendanceDay.check_in_at.isnot(None), AttendanceDay.check_out_at.is_(None)).first() is not None


def _last(ws_id, user_id, ok_only: bool = False) -> LocationPing | None:
    q = db.session.query(LocationPing).filter(LocationPing.workspace_id == ws_id, LocationPing.user_id == user_id)
    if ok_only:
        q = q.filter(LocationPing.status == "ok")
    return q.order_by(LocationPing.at.desc()).first()


def status_for(ws: Workspace, member: WorkspaceMember, now: dt.datetime | None = None) -> dict:
    """What the browser should do: whether to ask for a location now, and when to ask next."""
    now = now or utcnow()
    cfg = settings(ws)
    on = cfg["every"] > 0 and tracked(member)
    reason = None if on else ("off" if cfg["every"] <= 0 else "owner")
    if on and cfg["when"] == "checked_in" and not _checked_in(ws, member.user_id, now):
        on, reason = False, "not_checked_in"
    last = _last(ws.id, member.user_id) if cfg["every"] > 0 else None
    found = _last(ws.id, member.user_id, ok_only=True) if last and last.status != "ok" else last
    next_at = (last.at + dt.timedelta(minutes=cfg["every"])) if last else now
    return {"on": on, "reason": reason, "every_minutes": cfg["every"], "when": cfg["when"], "last_at": last.at.isoformat() if last else None,
            "last_found_at": found.at.isoformat() if found else None,
            "next_at": max(next_at, now).isoformat() if on else None, "due": on and next_at - SLACK <= now}


def _row(ws_id, user_id, loc: dict | None, status: str, source: str, now: dt.datetime) -> LocationPing:
    ok = status == "ok" and loc and loc.get("lat") is not None and loc.get("lng") is not None
    p = LocationPing(workspace_id=ws_id, user_id=user_id, at=now, status="ok" if ok else (status if status != "ok" else "unavailable"), source=source,
                     lat=round(float(loc["lat"]), 6) if ok else None, lng=round(float(loc["lng"]), 6) if ok else None,
                     accuracy=int(round(loc["accuracy"])) if ok and loc.get("accuracy") is not None else None)
    db.session.add(p)
    db.session.query(LocationPing).filter(LocationPing.workspace_id == ws_id, LocationPing.user_id == user_id,
                                          LocationPing.at < now - dt.timedelta(days=KEEP_DAYS)).delete(synchronize_session=False)
    return p


def record_check(ws: Workspace, member: WorkspaceMember, loc: dict | None, source: str, now: dt.datetime | None = None) -> None:
    """A check-in or check-out with a location goes on the day's trail too (when tracking is on)."""
    if loc and settings(ws)["every"] > 0 and tracked(member):
        _row(ws.id, member.user_id, loc, "ok", source, now or utcnow())


def ping(ws: Workspace, member: WorkspaceMember, loc: dict | None, status: str, now: dt.datetime | None = None) -> dict:
    now = now or utcnow()
    st = status_for(ws, member, now)
    if not st["on"]:
        raise ApiError(409, "tracking_off", "Location isn't being recorded for you right now.")
    saved = False
    if st["due"]:
        _row(ws.id, member.user_id, loc, status, "auto", now)
        db.session.flush()
        saved = True
    return {**status_for(ws, member, now), "saved": saved}


# ---- the owner's view -------------------------------------------------------------------------

def _view(p: LocationPing | None) -> dict | None:
    if p is None:
        return None
    return {"id": str(p.id), "at": p.at.isoformat(), "lat": float(p.lat) if p.lat is not None else None, "lng": float(p.lng) if p.lng is not None else None,
            "accuracy": p.accuracy, "status": p.status, "source": p.source}


def _latest(ws_id, ok_only: bool) -> dict:
    """Each person's newest ping (or newest one with a location), in one query."""
    q = db.session.query(LocationPing).filter(LocationPing.workspace_id == ws_id)
    if ok_only:
        q = q.filter(LocationPing.status == "ok")
    rows = q.distinct(LocationPing.user_id).order_by(LocationPing.user_id, LocationPing.at.desc()).all()
    return {r.user_id: r for r in rows}


def _day_bounds(ws: Workspace, d: dt.date) -> tuple[dt.datetime, dt.datetime]:
    zone = attendance.tz(ws)
    start = dt.datetime.combine(d, dt.time(0), zone)
    return start, start + dt.timedelta(days=1)


def team(ws: Workspace, now: dt.datetime | None = None) -> dict:
    now = now or utcnow()
    cfg = settings(ws)
    members = attendance._members(ws.id, None)
    last_ok, last_any = _latest(ws.id, True), _latest(ws.id, False)
    start, end = _day_bounds(ws, attendance.today(ws, now))
    counts = dict(db.session.query(LocationPing.user_id, func.count()).filter(
        LocationPing.workspace_id == ws.id, LocationPing.status == "ok", LocationPing.at >= start, LocationPing.at < end).group_by(LocationPing.user_id).all())
    fresh = dt.timedelta(minutes=max(cfg["every"], 15) + 15)  # a ping is due every 30 min; give it a little longer before calling them gone
    people = []
    for m, u in members:
        if not tracked(m) and m.user_id not in last_any:
            continue
        ok, anyp = last_ok.get(u.id), last_any.get(u.id)
        if anyp is None:
            state = "never"
        elif anyp.status != "ok" and now - anyp.at <= fresh:
            state = "blocked" if anyp.status == "denied" else "no_fix"
        elif now - anyp.at <= fresh:
            state = "live"
        else:
            state = "away"
        people.append({"user_id": str(u.id), "name": u.name, "avatar_url": u.avatar_url, "role": m.role.name, "state": state,
                       "last": _view(ok), "last_try": _view(anyp), "today": counts.get(u.id, 0)})
    order = {"live": 0, "blocked": 1, "no_fix": 1, "away": 2, "never": 3}
    people.sort(key=lambda p: (order[p["state"]], -(dt.datetime.fromisoformat(p["last"]["at"]).timestamp() if p["last"] else 0), p["name"]))
    return {"every_minutes": cfg["every"], "when": cfg["when"], "timezone": ws.timezone, "people": people,
            "counts": {k: sum(1 for p in people if p["state"] == k) for k in ("live", "blocked", "no_fix", "away", "never")}}


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = (math.radians(float(x)) for x in (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def stops(pings: list[LocationPing]) -> list[dict]:
    """Group the day's pings into places: pings in a row within ~150 m (or the phone's accuracy) of each other are one stop,
    so a rep who sat in the office all day is one row, not twenty. Pings the browser couldn't answer are their own rows."""
    out: list[dict] = []
    for p in pings:
        cur = out[-1] if out else None
        if p.status != "ok":
            if cur and cur["kind"] == "missed" and cur["status"] == p.status:
                cur["to"], cur["count"] = p.at.isoformat(), cur["count"] + 1
            else:
                out.append({"kind": "missed", "status": p.status, "from": p.at.isoformat(), "to": p.at.isoformat(), "count": 1})
            continue
        pt = (float(p.lat), float(p.lng))
        if cur and cur["kind"] == "stop" and km((cur["lat"], cur["lng"]), pt) * 1000 <= max(150, min(500, (cur["accuracy"] or 0) + (p.accuracy or 0))):
            n = cur["count"]
            cur["lat"], cur["lng"] = (cur["lat"] * n + pt[0]) / (n + 1), (cur["lng"] * n + pt[1]) / (n + 1)
            cur["to"], cur["count"] = p.at.isoformat(), n + 1
            cur["accuracy"] = min(x for x in (cur["accuracy"], p.accuracy) if x is not None) if (cur["accuracy"] or p.accuracy) is not None else None
            if p.source != "auto":
                cur["sources"].append(p.source)
            continue
        out.append({"kind": "stop", "id": str(p.id), "from": p.at.isoformat(), "to": p.at.isoformat(), "lat": pt[0], "lng": pt[1], "accuracy": p.accuracy,
                    "count": 1, "sources": [p.source] if p.source != "auto" else []})
    prev = None
    for i, st in enumerate(x for x in out if x["kind"] == "stop"):
        st["n"] = i + 1
        st["lat"], st["lng"] = round(st["lat"], 6), round(st["lng"], 6)
        st["km_from_last"] = round(km((prev["lat"], prev["lng"]), (st["lat"], st["lng"])), 2) if prev else None
        prev = st
    return out


def history(ws: Workspace, user_id, d: dt.date) -> dict:
    start, end = _day_bounds(ws, d)
    rows = (db.session.query(LocationPing).filter(LocationPing.workspace_id == ws.id, LocationPing.user_id == user_id,
                                                  LocationPing.at >= start, LocationPing.at < end).order_by(LocationPing.at).all())
    items = stops(rows)
    places = [x for x in items if x["kind"] == "stop"]
    distinct = sum(1 for x in places if x["km_from_last"] is None or x["km_from_last"] >= 0.15)  # back at the same spot after a gap isn't a new place
    # the days in the last two weeks that have something, so the owner can jump to them
    since = attendance.today(ws) - dt.timedelta(days=13)
    zone = attendance.tz(ws)
    days = sorted({at.astimezone(zone).date().isoformat() for (at,) in db.session.query(LocationPing.at).filter(
        LocationPing.workspace_id == ws.id, LocationPing.user_id == user_id, LocationPing.at >= _day_bounds(ws, since)[0]).all()}, reverse=True)
    user = db.session.get(User, user_id)
    return {"date": d.isoformat(), "user": {"id": str(user_id), "name": user.name if user else "Former member"},
            "pings": [_view(r) for r in rows], "timeline": items, "places": distinct,
            "found": sum(1 for r in rows if r.status == "ok"), "missed": sum(1 for r in rows if r.status != "ok"),
            "km": round(sum(p["km_from_last"] or 0 for p in places), 1), "days_with_pings": days}

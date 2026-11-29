"""Follow-up reminder pop-ups.

Shortly before a site visit, meeting, follow-up, task or scheduled call, the person it belongs to gets a pop-up in the CRM
with a soft chime. Its Dismiss button only unlocks after a few seconds. The owner sets all of this per workspace in
Settings → Reminders (stored in `Workspace.settings["reminders"]`).

Every pop-up shown and every button pressed on it goes into `reminder_logs`. The owner and admins see everyone's log,
anyone with people reporting to them (`WorkspaceMember.reports_to`) sees those people, and a manager nobody reports to
sees the members ranked below them.
"""
from __future__ import annotations

import datetime as dt
import uuid

from app.extensions import db
from app.models import TASK_OPEN, Call, Meeting, Project, ReminderLog, Task, Unit, User, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.services.related import attach_related

KINDS = {"site_visit": "Site visits", "meeting": "Meetings", "follow_up": "Follow-ups", "task": "Tasks and deadlines", "call": "Scheduled calls"}
SOUNDS = ("chime", "bell", "soft")
DEFAULTS = {
    "enabled": True, "lead_minutes": 10, "dismiss_after_seconds": 5, "snooze_minutes": 10,
    "sound": True, "sound_name": "chime", "volume": 60, "kinds": {k: True for k in KINDS},
}
ACTIONS = ("shown", "dismissed", "snoozed", "opened", "done")
CLOSING = {"dismissed", "opened", "done"}
# A reminder someone missed (away, offline) still pops up for this long after its time.
MISSED_WINDOW = dt.timedelta(minutes=60)
OWNER_FIELD = {Meeting: "organizer_id", Task: "assignee_id", Call: "user_id"}  # whose reminder it is
PATHS = {"lead": "leads", "contact": "contacts", "company": "companies", "deal": "deals"}


def settings_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("reminders") or {}
    return {**DEFAULTS, **saved, "kinds": {**DEFAULTS["kinds"], **(saved.get("kinds") or {})}}


def save_settings(ws: Workspace, changes: dict) -> dict:
    cur = settings_for(ws)
    if "kinds" in changes:
        changes = {**changes, "kinds": {**cur["kinds"], **{k: bool(v) for k, v in changes["kinds"].items() if k in KINDS}}}
    ws.settings = {**(ws.settings or {}), "reminders": {**cur, **changes}}
    return settings_for(ws)


def _title(obj, rec: dict | None) -> str:
    if isinstance(obj, Call):
        return f"Call {rec['label']}" if rec else "Scheduled call"
    return obj.title


def _item(kind: str, obj, at: dt.datetime, now: dt.datetime, related: list, where: str | None, unit_link: str | None = None) -> dict:
    rec = related[0] if related else None
    link = unit_link or (f"/app/{PATHS[rec['type']]}/{rec['id']}" if rec else ("/app/tasks" if kind in ("task", "follow_up") else "/app/calendar"))
    return {
        "key": f"{kind}:{obj.id}:{at.isoformat()}", "type": kind, "id": str(obj.id), "title": _title(obj, rec),
        "at": at.isoformat(), "missed": at < now, "where": where, "record": rec, "link": link,
        "notes": (getattr(obj, "description", None) or getattr(obj, "notes", None) or "")[:300] or None,
    }


def _candidates(ws: Workspace, user_id, now: dt.datetime, cfg: dict) -> list[tuple[str, object, dt.datetime]]:
    lo, hi = now - MISSED_WINDOW, now + dt.timedelta(minutes=int(cfg["lead_minutes"]))
    kinds = {k for k, on in cfg["kinds"].items() if on}
    out: list[tuple[str, object, dt.datetime]] = []
    mk = [k for k in ("meeting", "site_visit") if k in kinds]
    if mk:
        for m in db.session.query(Meeting).filter(Meeting.workspace_id == ws.id, Meeting.organizer_id == user_id, Meeting.deleted_at.is_(None),
                                                  Meeting.status == "scheduled", Meeting.kind.in_(mk), Meeting.starts_at >= lo, Meeting.starts_at <= hi):
            out.append((m.kind, m, m.starts_at))
    tk = [k for k in ("follow_up", "task") if k in kinds]
    if tk:
        for t in db.session.query(Task).filter(Task.workspace_id == ws.id, Task.assignee_id == user_id, Task.deleted_at.is_(None),
                                               Task.status.in_(TASK_OPEN), Task.due_at >= lo, Task.due_at <= hi):
            kind = "follow_up" if t.kind == "follow_up" else "task"
            if kind in tk:
                out.append((kind, t, t.due_at))
    if "call" in kinds:
        for c in db.session.query(Call).filter(Call.workspace_id == ws.id, Call.user_id == user_id, Call.deleted_at.is_(None),
                                               Call.status == "scheduled", Call.scheduled_at >= lo, Call.scheduled_at <= hi):
            out.append(("call", c, c.scheduled_at))
    return out


def _latest_actions(ws_id, user_id, item_ids: list) -> dict[tuple, ReminderLog]:
    """The last button pressed (not "shown") for each (item, time) this person was reminded about."""
    latest: dict[tuple, ReminderLog] = {}
    if not item_ids:
        return latest
    rows = (db.session.query(ReminderLog).filter(ReminderLog.workspace_id == ws_id, ReminderLog.user_id == user_id,
                                                 ReminderLog.item_id.in_(item_ids), ReminderLog.action != "shown")
            .order_by(ReminderLog.created_at))
    for r in rows:
        latest[(r.item_id, r.due_at)] = r
    return latest


def due(ws: Workspace, user_id, now: dt.datetime | None = None) -> list[dict]:
    now = now or utcnow()
    cfg = settings_for(ws)
    if not cfg["enabled"]:
        return []
    cands = _candidates(ws, user_id, now, cfg)
    latest = _latest_actions(ws.id, user_id, [o.id for _, o, _ in cands])
    keep = []
    for kind, obj, at in cands:
        last = latest.get((obj.id, at))
        if last and (last.action in CLOSING or (last.action == "snoozed" and last.snooze_until and last.snooze_until > now)):
            continue
        keep.append((kind, obj, at))
    keep.sort(key=lambda x: x[2])
    rel = [{} for _ in keep]
    attach_related([o for _, o, _ in keep], rel)
    projects = {p.id: p.name for p in db.session.query(Project.id, Project.name).filter(
        Project.id.in_({o.project_id for k, o, _ in keep if k in ("meeting", "site_visit") and o.project_id}))}
    unit_ids = {o.unit_id for k, o, _ in keep if isinstance(o, Task) and o.unit_id}
    units = {u.id: u for u in db.session.query(Unit.id, Unit.project_id, Unit.number).filter(Unit.id.in_(unit_ids))} if unit_ids else {}
    out = []
    for (kind, obj, at), r in zip(keep, rel):
        where = None
        unit = units.get(getattr(obj, "unit_id", None)) if isinstance(obj, Task) else None
        unit_link = f"/app/projects/{unit.project_id}?unit={unit.id}" if unit else None
        if kind in ("meeting", "site_visit"):
            where = " · ".join(x for x in (projects.get(obj.project_id), obj.location) if x) or None
        out.append(_item(kind, obj, at, now, r["related"], where, unit_link))
    return out


def _find(ws_id, kind: str, item_id) -> tuple[object, dt.datetime] | None:
    if kind in ("meeting", "site_visit"):
        m = db.session.query(Meeting).filter_by(id=item_id, workspace_id=ws_id).one_or_none()
        return (m, m.starts_at) if m else None
    if kind in ("follow_up", "task"):
        t = db.session.query(Task).filter_by(id=item_id, workspace_id=ws_id).one_or_none()
        return (t, t.due_at) if t and t.due_at else None
    if kind == "call":
        c = db.session.query(Call).filter_by(id=item_id, workspace_id=ws_id).one_or_none()
        return (c, c.scheduled_at) if c and c.scheduled_at else None
    return None


def log(ws: Workspace, user_id, kind: str, item_id, action: str, seconds_open: int | None = None) -> ReminderLog | None:
    """Record a pop-up being shown or a button on it. A repeat "shown" (another tab, a reload) is not logged twice."""
    found = _find(ws.id, kind, item_id)
    if found is None:
        return None
    obj, at = found
    if getattr(obj, OWNER_FIELD[type(obj)]) != user_id:
        return None  # only your own reminders
    if action == "shown":
        prev = (db.session.query(ReminderLog).filter_by(workspace_id=ws.id, user_id=user_id, item_id=obj.id, due_at=at)
                .order_by(ReminderLog.created_at.desc()).first())
        if prev and prev.action == "shown":
            return prev
    rel = [{}]
    attach_related([obj], rel)
    rec = rel[0]["related"][0] if rel[0]["related"] else None
    cfg = settings_for(ws)
    row = ReminderLog(
        workspace_id=ws.id, user_id=user_id, item_type=kind, item_id=obj.id, due_at=at, title=_title(obj, rec)[:240],
        action=action, seconds_open=None if seconds_open is None else max(0, min(int(seconds_open), 86_400)),
        snooze_until=utcnow() + dt.timedelta(minutes=int(cfg["snooze_minutes"])) if action == "snoozed" else None,
        data={"record": rec} if rec else {},
    )
    db.session.add(row)
    return row


# ---- who can read whose log ----------------------------------------------------------------

def visible_users(member: WorkspaceMember, permissions) -> set | None:
    """None = everyone (owner, admin). Otherwise the user ids this person may see, which is empty for a plain rep."""
    if "*" in permissions or member.role.key in ("owner", "admin"):
        return None
    members = db.session.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == member.workspace_id).all()
    under: set = set()
    frontier = {member.user_id}
    while frontier:  # people who report to me, and the people who report to them
        nxt = {m.user_id for m in members if m.reports_to in frontier and m.user_id not in under and m.user_id != member.user_id}
        under |= nxt
        frontier = nxt
    if not under and member.role.key == "manager":
        under = {m.user_id for m in members if m.role.rank < member.role.rank}
    return under | {member.user_id} if under else set()


def view_rows(rows: list[ReminderLog]) -> list[dict]:
    names = {u.id: u.name for u in db.session.query(User.id, User.name).filter(User.id.in_({r.user_id for r in rows}))}
    return [{
        "id": str(r.id), "user_id": str(r.user_id), "user_name": names.get(r.user_id, "Former member"), "type": r.item_type,
        "item_id": str(r.item_id), "title": r.title, "due_at": r.due_at.isoformat(), "action": r.action, "seconds_open": r.seconds_open,
        "snooze_until": r.snooze_until.isoformat() if r.snooze_until else None, "record": (r.data or {}).get("record"),
        "created_at": r.created_at.isoformat(),
    } for r in rows]


def list_query(ws_id, scope: set | None, user_id=None, action: str | None = None, search: str | None = None):
    q = db.session.query(ReminderLog).filter(ReminderLog.workspace_id == ws_id)
    if scope is not None:
        q = q.filter(ReminderLog.user_id.in_(scope or {uuid.uuid4()}))
    if user_id:
        q = q.filter(ReminderLog.user_id == user_id)
    if action:
        q = q.filter(ReminderLog.action == action)
    if search:
        q = q.filter(ReminderLog.title.ilike(f"%{search}%"))
    return q


def people(ws_id, scope: set | None) -> list[dict]:
    """The members whose log this person can filter by."""
    q = db.session.query(User.id, User.name).join(WorkspaceMember, WorkspaceMember.user_id == User.id).filter(WorkspaceMember.workspace_id == ws_id)
    if scope is not None:
        q = q.filter(User.id.in_(scope))
    return [{"id": str(r.id), "name": r.name} for r in q.order_by(User.name)]

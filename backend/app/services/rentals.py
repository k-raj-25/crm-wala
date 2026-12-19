"""Rental agreements and their expiry alerts.

An agreement says who rents which flat (or any property typed in), the rent, and the day it ends. One person looks after
it (`owner_id`, "Looked after by"); a rep adds agreements for themselves, a manager for the people who report to them.

Before an agreement ends, the person looking after it is reminded on the days the owner picks in Settings → Rentals
(60, 30, 15 and 7 days before by default), on the day it ends, and once more the day after if it ended with nothing
decided. Each reminder is a notification plus a "Renewal" follow-up task due that morning, so it shows in their Daily
Plan and as a reminder pop-up. If the agreement is still undecided a set number of days before the end (15 by default),
the person they report to (else the owner and admins) is told as well, and again if it ends undecided.

"Decided" means someone marked it Renewed (which starts the next agreement) or Not renewing. That stops the reminders and
closes the open follow-up task.

The check runs every hour and does each workspace once the office has opened (hours from Settings → Attendance), on
working days only. A reminder already sent is remembered on the agreement (`alerts`), so running it again never repeats
one, and an agreement added late only gets the most urgent reminder it has reached. Moving the end date starts the
reminders over. Settings live in `Workspace.settings["rentals"]`.
"""
from __future__ import annotations

import datetime as dt
import decimal
import uuid

from app.core.errors import ApiError, forbidden
from app.extensions import db
from app.models import Contact, Lead, Project, RentalAgreement, Task, Tower, Unit, User, Workspace, WorkspaceMember
from app.models.base import utcnow

DEFAULTS = {
    "enabled": True, "days": [60, 30, 15, 7], "on_expiry": True, "overdue": True, "create_task": True,
    "tell_manager": True, "escalate_days": 15,
}
DAY_OPTIONS = (90, 60, 45, 30, 15, 7, 3, 1)
ESCALATE_OPTIONS = (30, 15, 7, 3, 0)
STATUSES = {"pending": "Not decided", "renewed": "Renewed", "not_renewing": "Not renewing"}
KIND_WORD = {"office": "Office", "shop": "Shop", "villa": "Villa", "plot": "Plot"}
OVERDUE_FOR = 60  # an agreement that ended longer ago than this (old ones typed in) gets no "ended" reminder


# ---- settings -------------------------------------------------------------------------------

def settings_for(ws: Workspace) -> dict:
    saved = {k: v for k, v in ((ws.settings or {}).get("rentals") or {}).items() if k in DEFAULTS}
    out = {**DEFAULTS, **saved}
    out["days"] = sorted({int(d) for d in out["days"] if 0 < int(d) <= 365}, reverse=True)
    return out


def save_settings(ws: Workspace, changes: dict) -> dict:
    keep = (ws.settings or {}).get("rentals") or {}
    ws.settings = {**(ws.settings or {}), "rentals": {**keep, **settings_for(ws), **changes}}
    return settings_for(ws)


# ---- who sees what ----------------------------------------------------------------------------

def scope(member: WorkspaceMember, permissions) -> set | None:
    """None = every agreement (owner, admin). Otherwise the people whose agreements this person sees: themselves, and
    the people who report to them."""
    from app.services.reminders import visible_users

    s = visible_users(member, permissions)
    return None if s is None else (s | {member.user_id})


def visible(q, sc: set | None, user_id):
    if sc is None:
        return q
    return q.filter((RentalAgreement.owner_id.in_(sc)) | (RentalAgreement.created_by == user_id))


def check_owner(sc: set | None, owner_id) -> None:
    if owner_id is None or sc is None or owner_id in sc:
        return
    raise forbidden("You can only give agreements to yourself or the people who report to you.", "permission_denied")


# ---- reading --------------------------------------------------------------------------------

def today(ws: Workspace) -> dt.date:
    from app.services import attendance

    return utcnow().astimezone(attendance.tz(ws)).date()


def days_left(ag: RentalAgreement, on: dt.date) -> int:
    return (ag.end_date - on).days


def _money(v) -> float | None:
    return None if v is None else float(v)


def rows(items: list[RentalAgreement], ws: Workspace) -> list[dict]:
    on = today(ws)
    users = {u.id: u.name for u in db.session.query(User.id, User.name).filter(User.id.in_({i.owner_id for i in items} | {i.decided_by for i in items}))}
    contacts = {c.id: c.name for c in db.session.query(Contact).filter(Contact.id.in_({c for i in items for c in (i.tenant_contact_id, i.landlord_contact_id) if c}))}
    leads = {lead.id: lead.name for lead in db.session.query(Lead).filter(Lead.id.in_({i.tenant_lead_id for i in items if i.tenant_lead_id}))}
    out = []
    for i in items:
        left = days_left(i, on)
        out.append({
            "id": str(i.id), "unit_id": str(i.unit_id) if i.unit_id else None, "project_id": str(i.project_id) if i.project_id else None,
            "property_label": i.property_label, "tenant_name": i.tenant_name,
            "tenant_contact": {"id": str(i.tenant_contact_id), "name": contacts.get(i.tenant_contact_id)} if i.tenant_contact_id else None,
            "tenant_lead": {"id": str(i.tenant_lead_id), "name": leads.get(i.tenant_lead_id)} if i.tenant_lead_id else None,
            "landlord_name": i.landlord_name,
            "landlord_contact": {"id": str(i.landlord_contact_id), "name": contacts.get(i.landlord_contact_id)} if i.landlord_contact_id else None,
            "monthly_rent": _money(i.monthly_rent), "deposit": _money(i.deposit),
            "start_date": i.start_date.isoformat() if i.start_date else None, "end_date": i.end_date.isoformat(), "days_left": left,
            "owner_id": str(i.owner_id) if i.owner_id else None, "owner_name": users.get(i.owner_id),
            "renewal_status": i.renewal_status, "renewal_note": i.renewal_note,
            "decided_at": i.decided_at.isoformat() if i.decided_at else None, "decided_by_name": users.get(i.decided_by),
            "renewed_from_id": str(i.renewed_from_id) if i.renewed_from_id else None, "renewed_to_id": str(i.renewed_to_id) if i.renewed_to_id else None,
            "escalated": i.escalated_at is not None, "reminders_sent": sorted(i.alerts or {}, key=lambda k: (k == "overdue", -int(k) if k.isdigit() else 0)),
            "notes": i.notes, "created_at": i.created_at.isoformat() if i.created_at else None,
        })
    return out


# ---- writing --------------------------------------------------------------------------------

FIELDS = ("unit_id", "property_label", "tenant_name", "tenant_contact_id", "tenant_lead_id", "landlord_name", "landlord_contact_id",
          "monthly_rent", "deposit", "start_date", "end_date", "owner_id", "notes")


def _unit_label(u: Unit) -> str:
    tower = db.session.get(Tower, u.tower_id)
    project = db.session.get(Project, u.project_id)
    return " · ".join(x for x in (f"{KIND_WORD.get(u.kind, 'Flat')} {u.number}", tower.name if tower else None, project.name if project else None) if x)


def _ref(model, ws_id, ident, what: str):
    if ident is None:
        return None
    row = db.session.query(model).filter_by(id=ident, workspace_id=ws_id).one_or_none()
    if row is None or getattr(row, "deleted_at", None) is not None:
        raise ApiError(422, "validation_error", f"That {what} wasn't found.", {what: "Not found"})
    return row


def apply(ag: RentalAgreement, ws: Workspace, data: dict) -> None:
    """Set fields from a create or edit, filling the flat's name, project, tenant and rent from the flat when they're blank."""
    data = {k: v for k, v in data.items() if k in FIELDS}
    unit = _ref(Unit, ws.id, data.get("unit_id"), "unit_id") if "unit_id" in data else None
    for k, model in (("tenant_contact_id", Contact), ("landlord_contact_id", Contact), ("tenant_lead_id", Lead)):
        if data.get(k):
            _ref(model, ws.id, data[k], k)
    if data.get("owner_id"):
        if not db.session.query(WorkspaceMember).filter_by(workspace_id=ws.id, user_id=data["owner_id"], status="active").one_or_none():
            raise ApiError(422, "validation_error", "Pick someone in your team.", {"owner_id": "Not a team member"})
    old_end = ag.end_date
    for k, v in data.items():
        setattr(ag, k, v)
    if "unit_id" in data:
        ag.project_id = unit.project_id if unit else None
        if unit:
            if not data.get("property_label"):
                ag.property_label = _unit_label(unit)
            if not ag.tenant_contact_id and unit.occupant_contact_id:
                ag.tenant_contact_id = unit.occupant_contact_id
            if not ag.landlord_contact_id and unit.owner_contact_id:
                ag.landlord_contact_id = unit.owner_contact_id
            if ag.monthly_rent is None and unit.monthly_rent is not None:
                ag.monthly_rent = unit.monthly_rent
    if not ag.tenant_name and ag.tenant_contact_id:
        ag.tenant_name = db.session.get(Contact, ag.tenant_contact_id).name
    if not ag.tenant_name and ag.tenant_lead_id:
        ag.tenant_name = db.session.get(Lead, ag.tenant_lead_id).name
    if not ag.tenant_name:
        raise ApiError(422, "validation_error", "Who is the tenant?", {"tenant_name": "Required"})
    if not ag.end_date:
        raise ApiError(422, "validation_error", "When does the agreement end?", {"end_date": "Required"})
    if ag.start_date and ag.end_date <= ag.start_date:
        raise ApiError(422, "validation_error", "The end date has to be after the start date.", {"end_date": "Before the start"})
    if old_end is not None and ag.end_date != old_end:  # a new end date: its reminders start over
        ag.alerts, ag.escalated_at = {}, None


def _close_task(ag: RentalAgreement, now: dt.datetime) -> None:
    t = db.session.get(Task, ag.task_id) if ag.task_id else None
    if t is not None and t.status != "completed" and t.deleted_at is None:
        t.status, t.completed_at = "completed", now


def decide(ag: RentalAgreement, status: str, user_id, note: str | None) -> None:
    """Mark it not renewing (or back to not decided). Renewing goes through `renew`, which makes the next agreement."""
    now = utcnow()
    ag.renewal_status, ag.renewal_note = status, note
    ag.decided_at, ag.decided_by = (None, None) if status == "pending" else (now, user_id)
    if status != "pending":
        _close_task(ag, now)


def renew(ag: RentalAgreement, ws: Workspace, user_id, end_date: dt.date, monthly_rent: decimal.Decimal | None, start_date: dt.date | None,
          note: str | None) -> RentalAgreement:
    """Mark it renewed and start the next agreement for the same flat, tenant and person, with its own reminders."""
    if ag.renewal_status == "renewed" and ag.renewed_to_id:
        raise ApiError(409, "already_renewed", "This agreement was already renewed.")
    start = start_date or (ag.end_date + dt.timedelta(days=1))
    if end_date <= start:
        raise ApiError(422, "validation_error", "The new end date has to be after the new start date.", {"end_date": "Too early"})
    nxt = RentalAgreement(
        workspace_id=ws.id, unit_id=ag.unit_id, project_id=ag.project_id, property_label=ag.property_label, tenant_name=ag.tenant_name,
        tenant_contact_id=ag.tenant_contact_id, tenant_lead_id=ag.tenant_lead_id, landlord_name=ag.landlord_name,
        landlord_contact_id=ag.landlord_contact_id, monthly_rent=ag.monthly_rent if monthly_rent is None else monthly_rent, deposit=ag.deposit,
        start_date=start, end_date=end_date, owner_id=ag.owner_id, created_by=user_id, renewed_from_id=ag.id, notes=ag.notes,
    )
    nxt.id = uuid.uuid4()
    db.session.add(nxt)
    decide(ag, "renewed", user_id, note)
    ag.renewed_to_id = nxt.id
    return nxt


# ---- the hourly check -----------------------------------------------------------------------

def stage(ag: RentalAgreement, on: dt.date, cfg: dict) -> str | None:
    """The most urgent reminder this agreement has reached today: "60", "30"... days before, "0" on the day, "overdue"."""
    left = days_left(ag, on)
    if left < 0:
        return "overdue" if cfg["overdue"] and left >= -OVERDUE_FOR else None
    if left == 0 and cfg["on_expiry"]:
        return "0"
    reached = [d for d in cfg["days"] if left <= d]
    return str(min(reached)) if reached else None


def _when(left: int) -> str:
    if left > 1:
        return f"ends in {left} days"
    if left == 1:
        return "ends tomorrow"
    if left == 0:
        return "ends today"
    return "ended yesterday" if left == -1 else f"ended {-left} days ago"


def _what(ag: RentalAgreement) -> str:
    return f"{ag.tenant_name}" + (f", {ag.property_label}" if ag.property_label else "")


def _follow_up(ag: RentalAgreement, ws: Workspace, left: int, due: dt.datetime, now: dt.datetime) -> None:
    """One open renewal task per agreement: made at the first reminder, brought back to the top at each later one."""
    where = f" ({ag.property_label})" if ag.property_label else ""
    title = f"Rent renewal for {ag.tenant_name}{where}, {_when(left)}"[:240]
    desc = (f"The rent agreement {_when(left)} ({ag.end_date:%d %b %Y}). Talk to the tenant and the landlord, then open Rentals "
            "and mark it Renewed or Not renewing.")
    t = db.session.get(Task, ag.task_id) if ag.task_id else None
    if t is not None and t.status != "completed" and t.deleted_at is None:
        t.title, t.description, t.due_at, t.reminder_sent_at = title, desc, due, None
        t.assignee_id = ag.owner_id
    else:
        t = Task(workspace_id=ws.id, title=title, description=desc, assignee_id=ag.owner_id, due_at=due, kind="follow_up",
                 contact_id=ag.tenant_contact_id, lead_id=ag.tenant_lead_id)
        t.id = uuid.uuid4()
        db.session.add(t)
        ag.task_id = t.id
    t.priority = "high" if left <= 7 else "medium"


def _people(ws_id, ag: RentalAgreement) -> tuple[list, list]:
    """(who looks after it, their manager). An agreement nobody looks after goes to the owner and admins."""
    from app.services.attendance import approvers
    from app.services.notifications import workspace_admins

    if not ag.owner_id:
        return workspace_admins(ws_id), []
    m = db.session.query(WorkspaceMember).filter_by(workspace_id=ws_id, user_id=ag.owner_id, status="active").one_or_none()
    if m is None:  # they left: the owner and admins pick it up
        return workspace_admins(ws_id), []
    return [ag.owner_id], [u for u in approvers(ws_id, m) if u != ag.owner_id]


def _ready(ws: Workspace, now: dt.datetime) -> tuple[bool, dt.date, dt.datetime]:
    """Is it a working day and has the office opened? Also today's date and opening time, where the task is due."""
    from app.services import attendance

    att = attendance.settings_for(ws)
    zone = attendance.tz(ws)
    local = now.astimezone(zone)
    opens = dt.datetime.combine(local.date(), attendance._hm(att["start_time"]), zone)
    return attendance.Calendar(att).working(local.date()) and local >= opens, local.date(), opens.astimezone(dt.timezone.utc)


def process(ws: Workspace, now: dt.datetime | None = None) -> dict:
    """Send today's reminders for one workspace. Safe to run as often as you like: each reminder goes once."""
    from app.services.notifications import notify

    now = now or utcnow()
    cfg = settings_for(ws)
    out = {"reminded": 0, "escalated": 0}
    ready, on, opens = _ready(ws, now)
    if not cfg["enabled"] or not ready:
        return out
    horizon = on + dt.timedelta(days=max(cfg["days"] + [cfg["escalate_days"], 0]))
    ids = [i for (i,) in db.session.query(RentalAgreement.id).filter(
        RentalAgreement.workspace_id == ws.id, RentalAgreement.deleted_at.is_(None), RentalAgreement.renewal_status == "pending",
        RentalAgreement.end_date <= horizon, RentalAgreement.end_date >= on - dt.timedelta(days=OVERDUE_FOR)).order_by(RentalAgreement.end_date)]
    for aid in ids:
        ag = db.session.query(RentalAgreement).filter_by(id=aid).with_for_update(skip_locked=True).one_or_none()
        if ag is None or ag.renewal_status != "pending":
            continue
        left, key = days_left(ag, on), stage(ag, on, cfg)
        mine, managers = _people(ws.id, ag)
        link = f"/app/rentals?open={ag.id}"
        sent = dict(ag.alerts or {})
        if key and key not in sent:
            notify(ws.id, mine, "rental_expiry", f"Rent agreement {_when(left)}: {ag.tenant_name}",
                   f"{_what(ag)}, {ag.end_date:%d %b %Y}. Talk to them about renewing, then mark it Renewed or Not renewing.", link,
                   data={"rental_id": str(ag.id)})
            if cfg["create_task"]:
                _follow_up(ag, ws, left, max(now, opens), now)
            for k in [str(d) for d in cfg["days"] if left <= d] + (["0"] if left <= 0 else []) + [key]:
                sent.setdefault(k, now.isoformat())  # the earlier reminders it skipped won't come later either
            ag.alerts = sent
            out["reminded"] += 1
            if key == "overdue" and cfg["tell_manager"] and managers:
                owner = db.session.get(User, ag.owner_id) if ag.owner_id else None
                notify(ws.id, managers, "rental_escalation", f"Rent agreement ended undecided: {ag.tenant_name}",
                       f"{_what(ag)} {_when(left)} and {owner.name if owner else 'nobody'} hasn't marked it renewed or not renewing.", link,
                       exclude_user_id=ag.owner_id, data={"rental_id": str(ag.id)})
                ag.escalated_at = ag.escalated_at or now
        if cfg["tell_manager"] and managers and ag.escalated_at is None and 0 <= left <= int(cfg["escalate_days"]):
            owner = db.session.get(User, ag.owner_id) if ag.owner_id else None
            notify(ws.id, managers, "rental_escalation", f"Renewal not decided: {ag.tenant_name}",
                   f"{_what(ag)} {_when(left)} ({ag.end_date:%d %b}). {owner.name if owner else 'Its owner'} hasn't marked it renewed or not renewing yet.",
                   link, exclude_user_id=ag.owner_id, data={"rental_id": str(ag.id)})
            ag.escalated_at = now
            out["escalated"] += 1
        db.session.commit()
    return out


def process_all(now: dt.datetime | None = None) -> dict:
    from app.core.tenant import tenant_scope

    out = {"workspaces": 0, "reminded": 0, "escalated": 0}
    wids = [w for (w,) in db.session.query(RentalAgreement.workspace_id).filter(
        RentalAgreement.deleted_at.is_(None), RentalAgreement.renewal_status == "pending").distinct()]
    from app.services.features import only_with

    for wid in only_with(wids, "rentals"):
        with tenant_scope(wid):
            ws = db.session.get(Workspace, wid)
            if ws is None:
                continue
            r = process(ws, now)
            out["workspaces"] += 1
            out["reminded"] += r["reminded"]
            out["escalated"] += r["escalated"]
    return out


# ---- spreadsheet export ---------------------------------------------------------------------

EXPORT_HEADERS = ["Property", "Project", "Tenant name", "Landlord name", "Monthly rent", "Deposit", "Start date", "End date", "Owner", "Owner email",
                  "Renewal status", "Renewal note", "Decided on", "Decided by", "Notes", "Created"]


def export_table(items: list[RentalAgreement]) -> tuple[list[str], list[list]]:
    """Header + rows for a CSV. The first columns match the import screen, so an exported file can be imported again."""
    from app.core.crud import _csv_safe

    users = {u.id: u for u in db.session.query(User).filter(User.id.in_(({i.owner_id for i in items} | {i.decided_by for i in items}) - {None}))} if items else {}
    projects = {p.id: p.name for p in db.session.query(Project.id, Project.name).filter(Project.id.in_({i.project_id for i in items} - {None}))} if items else {}
    body = []
    for i in items:
        o, d = users.get(i.owner_id), users.get(i.decided_by)
        body.append([_csv_safe(v) for v in (
            i.property_label, projects.get(i.project_id), i.tenant_name, i.landlord_name, i.monthly_rent, i.deposit, i.start_date, i.end_date,
            o.name if o else None, o.email if o else None, i.renewal_status, i.renewal_note, i.decided_at.isoformat() if i.decided_at else None,
            d.name if d else None, i.notes, i.created_at.isoformat() if i.created_at else None)])
    return EXPORT_HEADERS, body

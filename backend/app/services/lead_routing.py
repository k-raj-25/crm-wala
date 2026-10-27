"""Who handles a lead that arrives on its own (99acres and other portals, the website form, a new WhatsApp chat).

The owner chooses in Settings > Lead assignment:
- "auto" (the default, also for workspaces that never opened the setting): the lead goes straight to a rep, who is notified
- "review": portal enquiries wait in "Awaiting review" and other new leads stay unassigned until someone picks an owner

How the rep is chosen, first match wins:
1. the same buyer enquired before and that lead's owner is still here and not on leave today: keep the buyer with them
2. the enquiry names a project whose owner is in the rotation and not on leave today
3. otherwise the person in the rotation with the fewest open leads; on a tie, whoever got their last new lead longest ago

The rotation is the people the owner ticked, or the sales reps (and custom roles ranked like them) when nobody is ticked;
a firm with no reps falls back to its managers, then to the owner and admins. People on approved leave today are skipped unless
everyone is away. An owner-built automation that assigns on "Lead created" runs first and wins.
"""
from __future__ import annotations

import uuid

from sqlalchemy import func

from app.extensions import db
from app.models import Lead, Project, Role, User, Workspace, WorkspaceMember
from app.services import activities, audit, notifications

MODES = ("auto", "review")
DEFAULTS = {"mode": "auto", "pool": []}
OPEN = ("pending_review", "new", "contacted", "qualified")
SELLS, MANAGES, ADMINS = 40, 60, 80  # role ranks: Sales Representative, Manager, Admin


def settings_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("lead_routing") or {}
    out = {**DEFAULTS, **saved}
    if out["mode"] not in MODES:
        out["mode"] = DEFAULTS["mode"]
    return out


def save_settings(ws: Workspace, changes: dict) -> dict:
    if "pool" in changes:
        members = {str(u) for (u,) in db.session.query(WorkspaceMember.user_id).filter_by(workspace_id=ws.id, status="active")}
        changes = {**changes, "pool": [str(u) for u in dict.fromkeys(changes["pool"]) if str(u) in members]}
    ws.settings = {**(ws.settings or {}), "lead_routing": {**settings_for(ws), **changes}}
    return settings_for(ws)


def auto(ws: Workspace) -> bool:
    return settings_for(ws)["mode"] == "auto"


def _members(ws_id) -> list[tuple[uuid.UUID, int]]:
    """(user_id, role rank) of everyone active who can work leads."""
    return db.session.query(WorkspaceMember.user_id, Role.rank).join(Role, Role.id == WorkspaceMember.role_id).filter(
        WorkspaceMember.workspace_id == ws_id, WorkspaceMember.status == "active", Role.rank >= SELLS, Role.key != "viewer").all()


def rotation(ws: Workspace) -> list[uuid.UUID]:
    members = _members(ws.id)
    chosen = {str(u) for u in settings_for(ws)["pool"]}
    if chosen:
        ticked = [u for u, _ in members if str(u) in chosen]
        if ticked:
            return ticked
    for below in (MANAGES, ADMINS):  # sales reps; else managers too; else the owner and admins
        if found := [u for u, rank in members if rank < below]:
            return found
    return [u for u, _ in members]


def _on_leave(ws: Workspace, user_ids) -> set:
    from app.models import LeaveRequest
    from app.services.attendance import today

    if not user_ids:
        return set()
    d = today(ws)
    return {u for (u,) in db.session.query(LeaveRequest.user_id).filter(
        LeaveRequest.workspace_id == ws.id, LeaveRequest.user_id.in_(list(user_ids)), LeaveRequest.status == "approved",
        LeaveRequest.start_date <= d, LeaveRequest.end_date >= d)}


def pick(ws: Workspace, lead: Lead) -> tuple[uuid.UUID | None, str | None]:
    """(user id, why) for a new lead, or (None, None) when there is nobody who can take it."""
    members = {u for u, _ in _members(ws.id)}
    pool = rotation(ws)
    away = _on_leave(ws, members)

    dup = (lead.custom or {}).get("possible_duplicate_of")
    if dup:
        prev = db.session.query(Lead.owner_id).filter(Lead.workspace_id == ws.id, Lead.id == dup).scalar()
        if prev in members and prev not in away:
            return prev, "already handles this buyer"
    if lead.project_id:
        po = db.session.query(Project.owner_id).filter(Project.workspace_id == ws.id, Project.id == lead.project_id).scalar()
        if po in pool and po not in away:
            return po, "looks after this project"
    if not pool:
        return None, None
    free = [u for u in pool if u not in away] or pool  # everyone away: still better than a lead nobody sees
    load = dict(db.session.query(Lead.owner_id, func.count()).filter(Lead.workspace_id == ws.id, Lead.deleted_at.is_(None), Lead.id != lead.id,
                                                                    Lead.status.in_(OPEN), Lead.owner_id.in_(free)).group_by(Lead.owner_id).all())
    latest = dict(db.session.query(Lead.owner_id, func.max(Lead.created_at)).filter(Lead.workspace_id == ws.id, Lead.id != lead.id,
                                                                                   Lead.owner_id.in_(free)).group_by(Lead.owner_id).all())
    uid = min(free, key=lambda u: (load.get(u, 0), latest[u].timestamp() if u in latest else 0, str(u)))
    return uid, "next in the rotation (fewest open leads)"


def assign_new(ws: Workspace, lead: Lead, *, via: str, notify: bool = True) -> uuid.UUID | None:
    """Give a just-arrived lead an owner when the workspace assigns automatically. Leaves a lead that already has an owner
    (an automation got there first) alone. Logs it on the lead's timeline and notifies the rep. Returns the owner or None."""
    if lead.owner_id is not None:
        return lead.owner_id
    if not auto(ws):
        return None
    uid, why = pick(ws, lead)
    if uid is None:
        return None
    lead.owner_id = uid
    if lead.status == "pending_review":
        lead.status = "new"
    user = db.session.get(User, uid)
    name = user.name if user else "a teammate"
    activities.log_activity("assigned", f"Assigned to {name} automatically", workspace_id=ws.id, lead_id=lead.id, user_id=None,
                            body=f"{name} {why}.", data={"auto": True, "owner_id": str(uid), "reason": why, "via": via})
    audit.record("lead.assigned", entity_type="lead", entity_id=lead.id, workspace_id=ws.id, actor_type="system", actor_label="Lead assignment",
                 summary=f"Lead “{lead.name}” from {via} assigned to {name} ({why})")
    if notify:  # WhatsApp sends its own "New WhatsApp lead" to the owner
        notifications.notify(ws.id, [uid], "task_assigned", f"New lead for you: {lead.name}", f"From {via}. Call them soon, a fresh enquiry goes cold fast.",
                             f"/app/leads/{lead.id}")
    return uid

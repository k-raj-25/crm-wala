"""Which projects a manager or sales rep may open (Settings > Project access).

The owner assigns each project to the managers and sales reps who work on it (`project_assignments`). While the setting is on
(the default), managers and reps:

- see only their assigned projects: the Projects list, project pages and their towers, the Map, search, society sharing;
- still see every flat on the Inventory page, but a flat of a project not assigned to them is read-only: they can open its
  details, not edit it, change its status, add remarks or delete it. A flat assigned to them by name stays theirs to work on.

The owner and admins always see and change everything. Outside a signed-in request (background jobs, imports) nothing is narrowed.
Managers do not inherit the projects of the people under them: each person gets their own list.
"""
from __future__ import annotations

import uuid

from flask import g, has_request_context
from sqlalchemy import select

from app.extensions import db
from app.models import Project, ProjectAssignment, Unit, Workspace, WorkspaceMember
from app.services import lead_visibility
from app.services.features import ws_has

SETTING = "project_access"
NOT_YOURS = "This flat is in a project that isn't assigned to you. You can see its details but can't change anything."


def settings_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get(SETTING) or {}
    return {"enabled": saved.get("enabled", True) is not False}


def save_settings(ws: Workspace, enabled: bool) -> dict:
    ws.settings = {**(ws.settings or {}), SETTING: {"enabled": bool(enabled)}}
    return settings_for(ws)


def is_limited(ws: Workspace, member: WorkspaceMember, permissions=()) -> bool:
    """True for managers and sales reps while the owner has the setting on (never in a rep's own practice workspace).
    Off in Starter mode: without the Advanced team controls pack nobody can assign projects, so everyone sees them all."""
    return ws.sandbox_of is None and settings_for(ws)["enabled"] and ws_has(ws.id, "advanced_permissions") and lead_visibility.group_of(member, permissions) is not None


def limited_user() -> uuid.UUID | None:
    """The signed-in person's user id when their projects are limited; None when they see every project."""
    if not has_request_context():
        return None
    member, ws = getattr(g, "member", None), getattr(g, "workspace", None)
    if member is None or ws is None:
        return None
    if not hasattr(g, "_project_limit"):
        g._project_limit = member.user_id if is_limited(ws, member, getattr(g, "permissions", ())) else None
    return g._project_limit


def assigned_select(user_id):
    return select(ProjectAssignment.project_id).where(ProjectAssignment.workspace_id == g.workspace.id, ProjectAssignment.user_id == user_id)


def assigned_ids() -> set[uuid.UUID] | None:
    """The project ids this person may open, or None for every project."""
    uid = limited_user()
    if uid is None:
        return None
    if not hasattr(g, "_project_ids"):
        g._project_ids = set(db.session.scalars(assigned_select(uid)))
    return g._project_ids


def clause(col=None):
    """A SQL condition on a project id column, or None when this person sees every project."""
    uid = limited_user()
    if uid is None:
        return None
    return (Project.id if col is None else col).in_(assigned_select(uid))


def apply(q, col=None):
    c = clause(col)
    if c is None:
        return q
    return q.where(c) if hasattr(q, "where") and not hasattr(q, "filter") else q.filter(c)


def can_open(project_id) -> bool:
    ids = assigned_ids()
    return ids is None or project_id in ids


def ensure_open(project_id) -> None:
    """A project this person may not open looks like one that doesn't exist."""
    if not can_open(project_id):
        from app.core.errors import not_found

        raise not_found("Project")


def can_edit_unit(unit: Unit) -> bool:
    uid = limited_user()
    return uid is None or unit.assigned_to_id == uid or can_open(unit.project_id)


def ensure_unit_editable(unit: Unit) -> None:
    if not can_edit_unit(unit):
        from app.core.errors import forbidden

        raise forbidden(NOT_YOURS, "project_not_assigned")


def ensure_project_editable(project_id) -> None:
    """Adding flats or towers to a project needs the project to be one of yours."""
    if not can_open(project_id):
        from app.core.errors import forbidden

        raise forbidden("This project isn't assigned to you.", "project_not_assigned")


def projects_of(user_ids) -> dict[uuid.UUID, list[uuid.UUID]]:
    out: dict = {}
    for pid, uid in db.session.query(ProjectAssignment.project_id, ProjectAssignment.user_id).filter(
            ProjectAssignment.workspace_id == g.workspace.id, ProjectAssignment.user_id.in_(list(user_ids))):
        out.setdefault(uid, []).append(pid)
    return out


def set_projects(user_id, project_ids) -> tuple[set, set]:
    """Give this person exactly these projects. Returns (added, removed) project ids."""
    want = set(project_ids)
    have = {pid for (pid,) in db.session.query(ProjectAssignment.project_id).filter(
        ProjectAssignment.workspace_id == g.workspace.id, ProjectAssignment.user_id == user_id)}
    added, removed = want - have, have - want
    if removed:
        db.session.query(ProjectAssignment).filter(ProjectAssignment.workspace_id == g.workspace.id, ProjectAssignment.user_id == user_id,
                                                   ProjectAssignment.project_id.in_(removed)).delete(synchronize_session=False)
    for pid in added:
        db.session.add(ProjectAssignment(workspace_id=g.workspace.id, project_id=pid, user_id=user_id))
    return added, removed


def assign(project_id, user_id) -> None:
    """Add one person to a project (the rep who creates a project gets it)."""
    exists = db.session.query(ProjectAssignment.id).filter(ProjectAssignment.project_id == project_id, ProjectAssignment.user_id == user_id).first()
    if not exists:
        db.session.add(ProjectAssignment(workspace_id=g.workspace.id, project_id=project_id, user_id=user_id))
    if hasattr(g, "_project_ids"):
        g._project_ids.add(project_id)

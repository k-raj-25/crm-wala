"""Settings > Project access: the owner assigns projects to each manager and sales rep (see services/project_access.py)."""
from __future__ import annotations

import uuid

from flask import Blueprint, g
from pydantic import Field

from app.core.auth import protect
from app.core.errors import bad_request, forbidden, not_found
from app.core.responses import ok
from app.extensions import db
from app.models import Project, WorkspaceMember
from app.schemas.common import Schema, parse
from app.services import audit, lead_visibility
from app.services import project_access as svc

bp = Blueprint("project_access", __name__, url_prefix="/api/v1/project-access")


def _owner() -> None:
    if g.member.role.key != "owner":
        raise forbidden("Only the owner can choose who sees which projects.", "owner_only")


def _people() -> list[WorkspaceMember]:
    """Managers and sales reps: the people whose projects are limited (the owner and admins always see every project)."""
    rows = db.session.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == g.workspace.id, WorkspaceMember.status == "active").all()
    return [m for m in rows if lead_visibility.group_of(m) is not None]


def _view() -> dict:
    people = sorted(_people(), key=lambda m: (-m.role.rank, (m.user.name or "").lower()))
    mine = svc.projects_of([m.user_id for m in people])
    projects = db.session.query(Project.id, Project.name).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None)).order_by(Project.name).all()
    can_edit = g.member.role.key == "owner"
    return {
        "settings": svc.settings_for(g.workspace), "can_edit": can_edit,
        "limited": svc.is_limited(g.workspace, g.member, g.permissions),
        "people": [{"user_id": str(m.user_id), "name": m.user.name, "role": m.role.name, "group": lead_visibility.group_of(m),
                    "project_ids": [str(p) for p in mine.get(m.user_id, [])]} for m in people] if can_edit else [],
        "projects": [{"id": str(i), "name": n} for i, n in projects] if can_edit else [],
    }


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_view())


class SettingsIn(Schema):
    enabled: bool


@bp.put("/settings")
@protect()
def put_settings():
    _owner()
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, parse(SettingsIn).enabled)
    audit.record("workspace.project_access_updated", entity_type="workspace", entity_id=g.workspace.id,
                 summary="Managers and sales reps now see only their assigned projects" if after["enabled"] else "Managers and sales reps now see every project",
                 before=before, after=after)
    db.session.commit()
    return ok(_view())


class PersonProjectsIn(Schema):
    project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)


@bp.put("/people/<uuid:user_id>")
@protect()
def put_person(user_id):
    """Give one manager or sales rep exactly these projects."""
    _owner()
    m = next((p for p in _people() if p.user_id == user_id), None)
    if m is None:
        raise not_found("Team member")
    ids = list(dict.fromkeys(parse(PersonProjectsIn).project_ids))
    found = {i for (i,) in db.session.query(Project.id).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None), Project.id.in_(ids))}
    if len(found) != len(ids):
        raise bad_request("One of these projects no longer exists. Refresh and try again.", "invalid_project")
    added, removed = svc.set_projects(user_id, ids)
    if added or removed:
        audit.record("workspace.project_access_assigned", entity_type="workspace", entity_id=g.workspace.id,
                     summary=f"{m.user.name}: {len(ids)} project{'s' if len(ids) != 1 else ''} assigned",
                     before={"user_id": str(user_id), "removed": [str(i) for i in removed]}, after={"user_id": str(user_id), "added": [str(i) for i in added]})
    db.session.commit()
    return ok(_view())

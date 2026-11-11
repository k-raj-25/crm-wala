"""Settings > Lead visibility: the owner decides how many leads managers and sales reps get to see (see services/lead_visibility.py)."""
from __future__ import annotations

from typing import Literal

from flask import Blueprint, g
from sqlalchemy import func

from app.core.auth import protect
from app.core.errors import forbidden
from app.core.responses import ok
from app.extensions import db
from app.models import Role, WorkspaceMember
from app.schemas.common import Schema, parse
from app.services import audit, lead_visibility as svc

bp = Blueprint("lead_visibility", __name__, url_prefix="/api/v1/lead-visibility")

NAMES = {"own": "their own leads and unassigned leads", "team": "their team's leads and unassigned leads", "all": "every lead"}


def _view() -> dict:
    ws = g.workspace
    ranks = db.session.query(Role.rank, func.count()).join(WorkspaceMember, WorkspaceMember.role_id == Role.id).filter(
        WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active").group_by(Role.rank).all()
    people = {"manager": 0, "rep": 0}
    for rank, n in ranks:
        if rank < svc.ADMIN_RANK:
            people["manager" if rank >= svc.MANAGER_RANK else "rep"] += n
    return {"settings": svc.settings_for(ws), "defaults": svc.DEFAULTS, "people": people,
            "mine": svc.level_for(ws, g.member, g.permissions), "can_edit": g.member.role.key == "owner"}


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_view())


class SettingsIn(Schema):
    manager: Literal["own", "team", "all"] | None = None
    rep: Literal["own", "team", "all"] | None = None


@bp.put("/settings")
@protect()
def put_settings():
    if g.member.role.key != "owner":
        raise forbidden("Only the owner can change who sees which leads.", "owner_only")
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.lead_visibility_updated", entity_type="workspace", entity_id=g.workspace.id,
                 summary=f"Lead visibility: managers see {NAMES[after['manager']]}; sales reps see {NAMES[after['rep']]}", before=before, after=after)
    db.session.commit()
    return ok(_view())

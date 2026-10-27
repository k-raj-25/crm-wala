"""Settings > Lead assignment: give new portal / website / WhatsApp leads to a rep straight away, or review portal leads first."""
from __future__ import annotations

import uuid
from typing import Literal

from flask import Blueprint, g
from sqlalchemy import func

from app.core.auth import protect
from app.core.responses import ok
from app.extensions import db
from app.models import Lead, Role, User, WorkspaceMember
from app.schemas.common import Schema, parse
from app.services import audit, lead_routing as svc

bp = Blueprint("lead_routing", __name__, url_prefix="/api/v1/lead-routing")


def _view() -> dict:
    ws = g.workspace
    rows = db.session.query(WorkspaceMember.user_id, User.name, Role.name, Role.rank).join(User, User.id == WorkspaceMember.user_id).join(
        Role, Role.id == WorkspaceMember.role_id).filter(WorkspaceMember.workspace_id == ws.id, WorkspaceMember.status == "active",
                                                         Role.rank >= svc.SELLS, Role.key != "viewer").order_by(Role.rank, User.name).all()
    ids = [r[0] for r in rows]
    rotation, away = set(svc.rotation(ws)), svc._on_leave(ws, ids)
    load = dict(db.session.query(Lead.owner_id, func.count()).filter(Lead.workspace_id == ws.id, Lead.deleted_at.is_(None), Lead.status.in_(svc.OPEN),
                                                                    Lead.owner_id.in_(ids)).group_by(Lead.owner_id).all()) if ids else {}
    people = [{"id": str(u), "name": name, "role": role, "open_leads": load.get(u, 0), "on_leave": u in away, "in_rotation": u in rotation}
              for u, name, role, _ in rows]
    return {"settings": svc.settings_for(ws), "people": people, "can_edit": "*" in g.permissions or "settings.manage" in g.permissions}


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_view())


class SettingsIn(Schema):
    mode: Literal["auto", "review"] | None = None
    pool: list[uuid.UUID] | None = None


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.lead_routing_updated", entity_type="workspace", entity_id=g.workspace.id,
                 summary="New leads: " + ("assigned automatically" if after["mode"] == "auto" else "portal leads reviewed first"), before=before, after=after)
    db.session.commit()
    return ok(_view())

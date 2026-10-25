"""Location tracking: the browser posts where it is about every 30 minutes while the CRM is open; the owner sees the team."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from app.core.auth import protect
from app.core.errors import ApiError, forbidden, not_found
from app.core.responses import ok
from app.extensions import db
from app.models import WorkspaceMember
from app.schemas.common import Schema, parse
from app.services import attendance, locations as svc
from app.services.reminders import visible_users

bp = Blueprint("locations", __name__, url_prefix="/api/v1/locations")


def _owner_only() -> None:
    if visible_users(g.member, g.permissions) is not None:
        raise forbidden("Only the owner and admins can see where the team is.", "permission_denied")


@bp.get("/status")
@protect()
def status():
    return ok({**svc.status_for(g.workspace, g.member), "can_view_team": visible_users(g.member, g.permissions) is None})


class PingIn(Schema):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0, le=1_000_000)
    status: Literal["ok", "denied", "unavailable", "declined"] = "ok"


@bp.post("/ping")
@protect()
def ping():
    d = parse(PingIn)
    loc = {"lat": d.lat, "lng": d.lng, "accuracy": d.accuracy} if d.lat is not None and d.lng is not None else None
    out = svc.ping(g.workspace, g.member, loc, d.status if loc or d.status != "ok" else "unavailable")
    db.session.commit()
    return ok(out)


@bp.get("/team")
@protect()
def team():
    _owner_only()
    return ok(svc.team(g.workspace))


@bp.get("/history/<uuid:user_id>")
@protect()
def history(user_id: uuid.UUID):
    _owner_only()
    if db.session.query(WorkspaceMember.id).filter_by(workspace_id=g.workspace.id, user_id=user_id).first() is None:
        raise not_found("Team member")
    raw = request.args.get("date")
    try:
        d = dt.date.fromisoformat(raw) if raw else attendance.today(g.workspace)
    except ValueError as e:
        raise ApiError(422, "validation_error", "Pick a date.", {"date": "Invalid"}) from e
    return ok(svc.history(g.workspace, user_id, d))

"""First-call speed: settings (owner), my fresh leads waiting for a call, and the report for managers."""
from __future__ import annotations

import datetime as dt
import uuid

from flask import Blueprint, g, request
from pydantic import Field

from app.core.auth import protect
from app.core.errors import ApiError
from app.core.responses import ok
from app.extensions import db
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.services import audit, first_call as svc
from app.services.reminders import people, visible_users

bp = Blueprint("first_call", __name__, url_prefix="/api/v1/first-call")


def _view() -> dict:
    scope = visible_users(g.member, g.permissions)
    return {"settings": svc.settings_for(g.workspace), "seconds_options": list(svc.SECONDS),
            "can_edit": "*" in g.permissions or "settings.manage" in g.permissions, "sees_team": scope is None or len(scope) > 1}


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_view())


class SettingsIn(Schema):
    enabled: bool | None = None
    seconds: int | None = Field(default=None, ge=15, le=3600)
    office_hours_only: bool | None = None
    alert_rep: bool | None = None
    alert_manager: bool | None = None
    daily_summary: bool | None = None


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.first_call_updated", entity_type="workspace", entity_id=g.workspace.id, summary="First-call speed settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_view())


@bp.get("/waiting")
@protect()
def waiting():
    """My fresh leads still waiting for their first call, for the "Call now" pop-up."""
    return ok({"now": utcnow().isoformat(), "items": svc.waiting_for(g.workspace.id, g.user.id)})


@bp.get("/report")
@protect("leads.read")
def report():
    """Per person: fresh leads, % called in time, average time to first call. Managers see their people, reps themselves."""
    scope = visible_users(g.member, g.permissions)
    if scope is not None and not scope:
        scope = {g.user.id}
    a = request.args
    try:
        days = min(max(int(a.get("days", 7)), 1), 90)
        uid = uuid.UUID(a["user_id"]) if a.get("user_id") else None
    except ValueError as e:
        raise ApiError(422, "validation_error", "Pick a period and a team member.", {"days": "Invalid"}) from e
    if uid and (scope is None or uid in scope):
        scope = {uid}
    end = utcnow()
    data = svc.report(g.workspace.id, scope, end - dt.timedelta(days=days), end)
    whole = visible_users(g.member, g.permissions)
    return ok({**data, "days": days, "settings": svc.settings_for(g.workspace),
               "team": people(g.workspace.id, whole) if whole is None or len(whole) > 1 else []})

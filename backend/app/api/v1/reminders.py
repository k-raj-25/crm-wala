"""Follow-up reminder pop-ups: settings (owner), what is due for me, logging the buttons pressed, and the log for managers."""
from __future__ import annotations

import uuid
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from app.core.auth import protect
from app.core.errors import ApiError, forbidden, not_found
from app.core.responses import created, ok
from app.extensions import db
from app.schemas.common import Schema, parse
from app.services import audit, reminders as svc

bp = Blueprint("reminders", __name__, url_prefix="/api/v1/reminders")
MAX_PER_PAGE = 100


def _can_edit() -> bool:
    return "*" in g.permissions or "settings.manage" in g.permissions


def _settings_view() -> dict:
    scope = svc.visible_users(g.member, g.permissions)
    return {"settings": svc.settings_for(g.workspace), "kinds": svc.KINDS, "sounds": list(svc.SOUNDS),
            "can_edit": _can_edit(), "can_view_log": scope is None or bool(scope)}


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_settings_view())


class KindsIn(Schema):
    site_visit: bool | None = None
    meeting: bool | None = None
    follow_up: bool | None = None
    task: bool | None = None
    call: bool | None = None


class SettingsIn(Schema):
    enabled: bool | None = None
    lead_minutes: int | None = Field(default=None, ge=0, le=240)
    dismiss_after_seconds: int | None = Field(default=None, ge=0, le=60)
    snooze_minutes: int | None = Field(default=None, ge=1, le=120)
    sound: bool | None = None
    sound_name: Literal["chime", "bell", "soft"] | None = None
    volume: int | None = Field(default=None, ge=5, le=100)
    kinds: KindsIn | None = None


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.reminders_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Reminder pop-up settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_settings_view())


@bp.get("/due")
@protect()
def due():
    return ok({"settings": svc.settings_for(g.workspace), "items": svc.due(g.workspace, g.user.id)})


class LogIn(Schema):
    type: Literal["site_visit", "meeting", "follow_up", "task", "call"]
    id: uuid.UUID
    action: Literal["shown", "dismissed", "snoozed", "opened", "done"]
    seconds_open: int | None = Field(default=None, ge=0)


@bp.post("/log")
@protect()
def log():
    d = parse(LogIn)
    row = svc.log(g.workspace, g.user.id, d.type, d.id, d.action, d.seconds_open)
    if row is None:
        raise not_found("Reminder")
    db.session.commit()
    return created(svc.view_rows([row])[0])


@bp.get("/log")
@protect()
def list_log():
    scope = svc.visible_users(g.member, g.permissions)
    if scope is not None and not scope:
        raise forbidden("Only managers and the owner can see the reminder log.", "permission_denied")
    a = request.args
    try:
        uid = uuid.UUID(a["user_id"]) if a.get("user_id") else None
    except ValueError as e:
        raise ApiError(422, "validation_error", "Pick a team member.", {"user_id": "Invalid"}) from e
    action = a.get("action") if a.get("action") in svc.ACTIONS else None
    q = svc.list_query(g.workspace.id, scope, uid, action, (a.get("q") or "").strip() or None)
    page, per = max(int(a.get("page", 1)), 1), min(max(int(a.get("per_page", 30)), 1), MAX_PER_PAGE)
    total = q.count()
    rows = q.order_by(svc.ReminderLog.created_at.desc()).limit(per).offset((page - 1) * per).all()
    people = svc.people(g.workspace.id, scope)
    return ok(svc.view_rows(rows), {"page": page, "per_page": per, "total": total, "pages": max((total + per - 1) // per, 1), "people": people})

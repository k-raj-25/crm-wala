"""Motivation: the owner's switches and monthly targets, each person's own switches, my month, the leaderboard and
teammates' fresh wins. The celebration for a won deal comes back with the deal move itself (see deals.move)."""
from __future__ import annotations

import uuid

from flask import Blueprint, g, request
from pydantic import Field

from app.core.auth import protect
from app.core.errors import forbidden
from app.core.responses import ok
from app.extensions import db
from app.schemas.common import Schema, parse, provided
from app.services import audit, motivation as svc

bp = Blueprint("motivation", __name__, url_prefix="/api/v1/motivation")


def _view() -> dict:
    admin = svc.is_admin(g.permissions)
    return {"settings": svc.settings_for(g.workspace), "mine": svc.personal_for(g.user), "effective": svc.effective(g.workspace, g.user),
            "can_edit": admin, "members": svc.members(g.workspace) if admin else [], "currency": g.workspace.currency}


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_view())


class TargetIn(Schema):
    value: int = Field(default=0, ge=0, le=10**12)
    deals: int = Field(default=0, ge=0, le=10_000)


class SlabIn(Schema):
    from_: int = Field(alias="from", ge=0, le=10**12)
    rate: float = Field(ge=0, le=50)


class SettingsIn(Schema):
    celebrate: bool | None = None
    sound: bool | None = None
    team_wins: bool | None = None
    leaderboard: bool | None = None
    target_value: int | None = Field(default=None, ge=0, le=10**12)
    target_deals: int | None = Field(default=None, ge=0, le=10_000)
    targets: dict[uuid.UUID, TargetIn | None] | None = None
    commission_rate: float | None = Field(default=None, ge=0, le=50)
    commission_slabs: list[SlabIn] | None = Field(default=None, max_length=svc.MAX_SLABS)


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    data = parse(SettingsIn)
    ch = {k: v for k, v in data.model_dump(exclude_none=True).items() if k not in ("targets", "commission_slabs")}
    if data.commission_slabs is not None:
        ch["commission_slabs"] = [{"from": x.from_, "rate": x.rate} for x in data.commission_slabs]
    if data.targets is not None:
        ids = {m["id"] for m in svc.members(g.workspace)}
        ch["targets"] = {str(k): (v.model_dump() if v else None) for k, v in data.targets.items() if str(k) in ids}
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.motivation_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Motivation settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_view())


class MineIn(Schema):
    celebrate: bool | None = None
    sound: bool | None = None
    team_wins: bool | None = None


@bp.put("/me")
@protect()
def put_mine():
    """Only the switches sent change; one sent as null follows the company again."""
    svc.save_personal(g.user, provided(parse(MineIn)))
    db.session.commit()
    return ok(_view())


@bp.get("/my-month")
@protect()
def my_month():
    return ok(svc.my_month(g.workspace, g.user))


@bp.get("/leaderboard")
@protect()
def leaderboard():
    if not svc.settings_for(g.workspace)["leaderboard"] and not svc.is_admin(g.permissions):
        raise forbidden("Your owner shows the leaderboard only to managers.", "leaderboard_off")
    return ok(svc.leaderboard(g.workspace, g.user))


@bp.get("/team-wins")
@protect()
def team_wins():
    if not svc.effective(g.workspace, g.user)["team_wins"]:
        return ok({"items": [], "enabled": False})
    return ok({"items": svc.team_wins(g.workspace, g.user, svc.parse_since(request.args.get("since"))), "enabled": True})

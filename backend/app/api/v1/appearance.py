"""Appearance: the company look the owner sets for everyone, and each person's own changes when the owner allows them.
Light or dark is always each person's own choice."""
from __future__ import annotations

from typing import Literal

from flask import Blueprint, g

from app.core.auth import protect
from app.core.errors import forbidden
from app.core.responses import ok
from app.extensions import db
from app.schemas.common import Schema, parse, provided
from app.services import appearance as svc, audit

bp = Blueprint("appearance", __name__, url_prefix="/api/v1/appearance")


def _view() -> dict:
    return svc.view(g.workspace, g.user, g.member)


class LookIn(Schema):
    look: Literal["glass", "simple", "ai"] | None = None
    mode: Literal["system", "light", "dark"] | None = None
    accent: Literal["blue", "violet", "teal", "rose", "amber"] | None = None
    text: Literal["normal", "large", "xl"] | None = None
    density: Literal["normal", "compact", "roomy"] | None = None
    contrast: Literal["normal", "high"] | None = None
    bold: bool | None = None
    motion: Literal["full", "reduced"] | None = None


class CompanyIn(LookIn):
    allow_personal: bool | None = None


@bp.get("")
@protect()
def get_appearance():
    return ok(_view())


@bp.put("")
@protect()
def put_company():
    if not svc.is_owner(g.member):
        raise forbidden("Only the owner can change how the CRM looks for everyone.", "owner_only")
    ch = parse(CompanyIn).model_dump(exclude_none=True)
    before = svc.company_for(g.workspace)
    after = svc.save_company(g.workspace, ch)
    svc.save_personal(g.user, dict.fromkeys(ch))  # an older pick of the owner's own would hide the change on their screen
    audit.record("workspace.appearance_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Appearance updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_view())


@bp.put("/me")
@protect()
def put_mine():
    """Only the keys sent change; a key sent as null goes back to the company's choice."""
    ch = provided(parse(LookIn))
    if not svc.view(g.workspace, g.user, g.member)["can_personalise"] and any(k not in svc.ALWAYS_MINE for k in ch):
        raise forbidden("Your owner has set how the CRM looks for everyone. You can still pick light or dark.", "personal_appearance_off")
    svc.save_personal(g.user, ch)
    db.session.commit()
    return ok(_view())


@bp.delete("/me")
@protect()
def reset_mine():
    svc.reset_personal(g.user)
    db.session.commit()
    return ok(_view())

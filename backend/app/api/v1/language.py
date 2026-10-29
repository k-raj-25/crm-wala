"""Language of the screens: each person's own pick, and the owner's starting language for the company."""
from __future__ import annotations

from typing import Literal

from flask import Blueprint, g

from app.core.auth import protect
from app.core.errors import forbidden
from app.core.responses import ok
from app.extensions import db
from app.schemas.common import Schema, parse
from app.services import appearance, audit, language as svc

bp = Blueprint("language", __name__, url_prefix="/api/v1/language")

Lang = Literal["en", "hi", "hi-Latn", "pa"]


def _view() -> dict:
    return svc.view(g.workspace, g.user, appearance.is_owner(getattr(g, "member", None)))


class MineIn(Schema):
    language: Lang | None = None  # null = follow the company's starting language


class CompanyIn(Schema):
    language: Lang


@bp.get("")
@protect(workspace=False, allow_restricted=True)
def get_language():
    return ok(_view())


@bp.put("/me")
@protect(workspace=False, allow_restricted=True)
def put_mine():
    svc.save_mine(g.user, parse(MineIn).language)
    db.session.commit()
    return ok(_view())


@bp.put("")
@protect(allow_restricted=True)
def put_company():
    if not appearance.is_owner(g.member):
        raise forbidden("Only the owner can set the company's starting language.", "owner_only")
    before = svc.company(g.workspace)
    svc.save_company(g.workspace, parse(CompanyIn).language)
    audit.record("workspace.language_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Starting language updated",
                 before={"language": before}, after={"language": svc.company(g.workspace)})
    db.session.commit()
    return ok(_view())

"""Training: the first-day tour, the tutorials everyone can take, and the owner's choice of which ones the team must finish."""
from __future__ import annotations

import uuid
from typing import Literal

from flask import Blueprint, g
from pydantic import Field

from app.core.auth import protect
from app.core.errors import bad_request, forbidden, not_found
from app.core.responses import ok
from app.extensions import db
from app.models import WorkspaceMember
from app.schemas.common import Schema, parse
from app.services import audit, language, notifications, training as svc
from app.services.appearance import is_owner

bp = Blueprint("training", __name__, url_prefix="/api/v1/training")


def _owner_only() -> None:
    if not is_owner(g.member):
        raise forbidden("Only the owner can choose the team's training and see everyone's progress.", "owner_only")


def _tutorial(tid: str) -> dict:
    if tid not in svc.BY_ID:
        raise not_found("Tutorial")
    return svc.BY_ID[tid]


@bp.get("/me")
@protect(allow_restricted=True)
def me():
    return ok(svc.mine(g.workspace, g.user, g.member))


@bp.get("/library")
@protect(allow_restricted=True)
def library():
    return ok(svc.library(language.for_request()))


@bp.post("/tutorials/<tid>/start")
@protect(allow_restricted=True)
def start(tid: str):
    _tutorial(tid)
    svc.start(g.workspace, g.user, tid)
    db.session.commit()
    return ok(svc.mine(g.workspace, g.user, g.member))


class AnswersIn(Schema):
    answers: list[int] = Field(max_length=10)


@bp.post("/tutorials/<tid>/check")
@protect(allow_restricted=True)
def check(tid: str):
    t = _tutorial(tid)
    d = parse(AnswersIn)
    if len(d.answers) != len(t["quiz"]):
        raise bad_request("Answer every question.", "answers_missing")
    out = svc.check(g.workspace, g.user, tid, d.answers, language.for_request())
    db.session.commit()
    return ok({**out, "me": svc.mine(g.workspace, g.user, g.member)})


class TourIn(Schema):
    done: bool = True


@bp.post("/tour")
@protect(allow_restricted=True)
def tour():
    svc.set_tour(g.user, parse(TourIn).done)
    db.session.commit()
    return ok(svc.mine(g.workspace, g.user, g.member))


# ---- the owner's side -------------------------------------------------------------------------------------------------

class SettingsIn(Schema):
    enabled: bool | None = None
    tutorials: list[str] | None = Field(default=None, max_length=len(svc.TUTORIALS))
    roles: list[str] | None = Field(default=None, max_length=20)
    mode: Literal["gate", "remind"] | None = None
    everyone: bool | None = None


@bp.get("/settings")
@protect()
def get_settings():
    _owner_only()
    return ok({"settings": svc.settings_for(g.workspace), "library": svc.library(language.for_request()), "team": svc.team(g.workspace)})


@bp.put("/settings")
@protect()
def put_settings():
    _owner_only()
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    unknown = [t for t in ch.get("tutorials", []) if t not in svc.BY_ID]
    if unknown:
        raise bad_request(f"Unknown tutorial: {', '.join(unknown)}", "unknown_tutorial")
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.training_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Training updated",
                 before=before, after=after)
    db.session.commit()
    return ok({"settings": after, "team": svc.team(g.workspace)})


@bp.post("/team/<uuid:user_id>/remind")
@protect()
def remind(user_id: uuid.UUID):
    _owner_only()
    m = db.session.query(WorkspaceMember).filter_by(workspace_id=g.workspace.id, user_id=user_id, status="active").one_or_none()
    if m is None:
        raise not_found("Team member")
    if not svc.can_nudge(g.workspace, user_id):
        raise bad_request("You reminded them less than an hour ago.", "reminded_recently")
    row = next((r for r in svc.team(g.workspace) if r["user_id"] == user_id), None)
    left = (row["total"] - row["done"]) if row else 0
    body = f"{left} tutorial{'s' if left != 1 else ''} left. Each takes about two minutes." if left else "Take a look at the tutorials in Training."
    notifications.notify(g.workspace.id, [user_id], "training", f"{g.user.name} asked you to finish your CRM training", body, "/app/training")
    db.session.commit()
    return ok({"team": svc.team(g.workspace)})

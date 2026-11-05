"""Training: the first-day tour, the tutorials everyone can take, the owner's choice of which ones the team must finish, and the
training workspace (a practice copy with dummy data, services/sandbox.py) where people train and do practice tasks.

Inside a training workspace `g.workspace` is the practice one; progress always lives in the company's workspace (`_home`)."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from flask import Blueprint, current_app, g, jsonify, make_response
from pydantic import Field

from app.core.auth import encode_access, protect
from app.core.errors import ApiError, bad_request, forbidden, not_found
from app.core.responses import ok
from app.core.tenant import bypass_scope, set_tenant, tenant_scope
from app.extensions import db
from app.models import Workspace, WorkspaceMember
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.services import audit, language, notifications, sandbox, training as svc
from app.services import features as feature_service
from app.services.appearance import is_owner

bp = Blueprint("training", __name__, url_prefix="/api/v1/training")


def _owner_only() -> None:
    if g.workspace.sandbox_of:
        raise forbidden("The team's training is set from the company's CRM, not a training workspace.", "training_workspace")
    if not is_owner(g.member):
        raise forbidden("Only the owner can choose the team's training and see everyone's progress.", "owner_only")


def _tutorial(tid: str) -> dict:
    if tid not in svc.BY_ID:
        raise not_found("Tutorial")
    return svc.BY_ID[tid]


def _home() -> tuple[Workspace, WorkspaceMember, Workspace | None]:
    """(company workspace, the person's membership there, their training workspace if this request comes from inside it)."""
    ws = g.workspace
    if not ws.sandbox_of:
        return ws, g.member, None
    with bypass_scope():
        home = db.session.get(Workspace, ws.sandbox_of)
        member = db.session.query(WorkspaceMember).filter_by(workspace_id=home.id, user_id=g.user.id, status="active").one()
    return home, member, ws


def _mine(home, member, box, new=None) -> dict:
    return svc.mine(home, g.user, member, features=feature_service.workspace_features(home), sandbox_ws=box, new=new, lang=language.for_request())


@bp.get("/me")
@protect(allow_restricted=True)
def me():
    home, member, box = _home()
    with tenant_scope(home.id):
        new = []
        if box is not None:
            new = svc.check_missions(home, g.user, member, box, feature_service.workspace_features(home))
            if not box.last_activity_at or utcnow() - box.last_activity_at > dt.timedelta(minutes=5):
                box.last_activity_at = utcnow()
        out = _mine(home, member, box, new)
    db.session.commit()
    return ok(out)


@bp.get("/library")
@protect(allow_restricted=True)
def library():
    return ok(svc.library(language.for_request()))


@bp.get("/timeline")
@protect(allow_restricted=True)
def my_timeline():
    home, _, _ = _home()
    with tenant_scope(home.id):
        return ok(svc.timeline(home.id, g.user.id, language.for_request()))


@bp.post("/tutorials/<tid>/start")
@protect(allow_restricted=True)
def start(tid: str):
    _tutorial(tid)
    home, member, box = _home()
    with tenant_scope(home.id):
        svc.start(home, g.user, tid)
        db.session.commit()
        return ok(_mine(home, member, box))


class AnswersIn(Schema):
    answers: list[int] = Field(max_length=10)


@bp.post("/tutorials/<tid>/check")
@protect(allow_restricted=True)
def check(tid: str):
    t = _tutorial(tid)
    d = parse(AnswersIn)
    if len(d.answers) != len(t["quiz"]):
        raise bad_request("Answer every question.", "answers_missing")
    home, member, box = _home()
    with tenant_scope(home.id):
        out = svc.check(home, g.user, tid, d.answers, language.for_request(), member, feature_service.workspace_features(home))
        db.session.commit()
        new = out.pop("new")
        return ok({**out, "me": _mine(home, member, box, new)})


# ---- the training workspace -------------------------------------------------------------------------------------------

def _go(workspace_id, body: dict):
    """Answer with the session (this device) moved to another workspace, and a fresh access cookie for it."""
    sandbox.switch_session(workspace_id)
    db.session.commit()
    resp = make_response(jsonify({"data": body}))
    resp.set_cookie("crm_access", encode_access(g.user, workspace_id, g.session.id, g.impersonator_id), httponly=True,
                    samesite="Lax", secure=current_app.config["COOKIE_SECURE"], max_age=current_app.config["ACCESS_TOKEN_MINUTES"] * 60,
                    domain=current_app.config["COOKIE_DOMAIN"])
    return resp


@bp.post("/practice/start")
@protect(allow_restricted=True)
def practice_start():
    """Open (making it the first time) the person's training workspace, and move this session into it."""
    home, member, box = _home()
    if g.impersonator_id:
        raise forbidden("Support can't open someone's training workspace.", "impersonating")
    if box is None:
        if not svc.settings_for(home)["practice"]:
            raise ApiError(409, "practice_off", "The owner has switched the training workspace off.")
        with tenant_scope(home.id):
            box, made = sandbox.create(home, g.user, member)
            if made:
                svc.log(home.id, g.user.id, "workspace_opened")
            box.last_activity_at = utcnow()
            body = _mine(home, member, box)
        return _go(box.id, {"workspace_id": str(box.id), "made": made, "me": body})
    with tenant_scope(home.id):
        return ok({"workspace_id": str(box.id), "made": False, "me": _mine(home, member, box)})


@bp.post("/practice/leave")
@protect(allow_restricted=True)
def practice_leave():
    """Back to the company's CRM for now. The training workspace stays as it is for next time."""
    home, member, box = _home()
    set_tenant(home.id)
    return _go(home.id, {"workspace_id": str(home.id), "me": _mine(home, member, None)})


@bp.post("/practice/finish")
@protect(allow_restricted=True)
def practice_finish():
    """Done training: record the finish, delete the training workspace and everything in it, and go back to the company's CRM.
    Calling it again (another tab, a double tap) finds nothing to delete and just answers with where they are."""
    home, member, box = _home()
    if box is None:
        box = sandbox.find(home.id, g.user.id)
    with tenant_scope(home.id):
        st = _mine(home, member, box if box is not None and box.id == g.workspace.id else None)
        if st["required"] and st["pending"]:
            raise ApiError(409, "training_not_done", "Finish every tutorial and practice task first.")
        new = svc.finish(home, g.user, member, feature_service.workspace_features(home))
        deleted = False
        if box is not None:
            g.session.workspace_id = home.id
            deleted = sandbox.delete(box)
            if deleted:
                new.append(svc.log(home.id, g.user.id, "workspace_deleted", data={"why": "finished"}))
        set_tenant(home.id)
        body = {"deleted": deleted, "me": _mine(home, member, None, new)}
    return _go(home.id, body)


class TourIn(Schema):
    done: bool = True


@bp.post("/tour")
@protect(allow_restricted=True)
def tour():
    done = parse(TourIn).done
    home, member, box = _home()
    with tenant_scope(home.id):
        if done and not (g.user.preferences or {}).get("tour_done_at"):
            svc.log(home.id, g.user.id, "tour_done")
        svc.set_tour(g.user, done)
        db.session.commit()
        return ok(_mine(home, member, box))


# ---- the owner's side -------------------------------------------------------------------------------------------------

class SettingsIn(Schema):
    enabled: bool | None = None
    tutorials: list[str] | None = Field(default=None, max_length=len(svc.TUTORIALS))
    roles: list[str] | None = Field(default=None, max_length=20)
    mode: Literal["gate", "remind"] | None = None
    everyone: bool | None = None
    practice: bool | None = None
    missions: list[str] | None = Field(default=None, max_length=len(svc.MISSIONS))


@bp.get("/settings")
@protect()
def get_settings():
    _owner_only()
    lang = language.for_request()
    return ok({"settings": svc.settings_for(g.workspace), "library": svc.library(lang), "team": svc.team(g.workspace),
               "missions": [{"id": m["id"], "title": svc.tr(m["title"], lang), "hint": svc.tr(m["hint"], lang), "points": m["points"], "icon": m["icon"]}
                            for m in svc.MISSIONS]})


@bp.put("/settings")
@protect()
def put_settings():
    _owner_only()
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    unknown = [t for t in ch.get("tutorials", []) if t not in svc.BY_ID]
    if unknown:
        raise bad_request(f"Unknown tutorial: {', '.join(unknown)}", "unknown_tutorial")
    if [m for m in ch.get("missions", []) if m not in svc.MISSION_BY_ID]:
        raise bad_request("Unknown practice task", "unknown_mission")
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


@bp.get("/team/<uuid:user_id>/timeline")
@protect()
def team_timeline(user_id: uuid.UUID):
    """Every training step one person took, newest first (owner only)."""
    _owner_only()
    if not db.session.query(WorkspaceMember.id).filter_by(workspace_id=g.workspace.id, user_id=user_id).first():
        raise not_found("Team member")
    return ok(svc.timeline(g.workspace.id, user_id, language.for_request()))

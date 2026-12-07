"""Client feedback after site visits: the list of pending and filled-in feedback, the survey, the next follow-up and the
workspace's suggested questions. See services/visit_feedback.py for when feedback is made and how reminders go out."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from app.core.auth import protect, require
from app.core.crud import ensure_ref, users_map
from app.core.errors import ApiError, not_found
from app.core.responses import ok
from app.extensions import db
from app.models import FileAsset, Meeting, VisitFeedback
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.services import audit, inventory, lead_visibility
from app.services import visit_feedback as svc
from app.services.related import attach_related

bp = Blueprint("visit_feedback", __name__, url_prefix="/api/v1/visit-feedback")


class Answer(Schema):
    question: str = Field(min_length=1, max_length=300)
    answer: str | None = Field(default=None, max_length=2000)


class FeedbackIn(Schema):
    rating: int = Field(ge=1, le=5)  # how happy the client was overall
    property_rating: int | None = Field(default=None, ge=1, le=5)
    location_rating: int | None = Field(default=None, ge=1, le=5)
    liked: str | None = Field(default=None, max_length=2000)
    disliked: str | None = Field(default=None, max_length=2000)
    interest: Literal["buy", "rent", "both", "undecided", "not_interested"] | None = None
    concerns: str | None = Field(default=None, max_length=2000)
    next_action: Literal["another_visit", "call_back", "send_details", "negotiate", "book", "think", "none"] | None = None
    answers: list[Answer] = Field(default_factory=list, max_length=30)
    confirmation_file_id: uuid.UUID | None = None
    confirmation_kind: Literal["signature", "photo"] | None = None
    follow_up_at: dt.datetime | None = None
    follow_up_note: str | None = Field(default=None, max_length=2000)


class FollowUpIn(Schema):
    follow_up_at: dt.datetime
    note: str | None = Field(default=None, max_length=2000)


class QuestionsIn(Schema):
    questions: list[str] = Field(max_length=30)


def _query():
    q = db.session.query(VisitFeedback).filter(VisitFeedback.workspace_id == g.workspace.id)
    return lead_visibility.apply_to_lead_id(q, VisitFeedback.lead_id)


def _get(fid) -> VisitFeedback:
    fb = _query().filter(VisitFeedback.id == fid).one_or_none()
    if fb is None:
        raise not_found("Feedback")
    return fb


def _serialize(rows: list[VisitFeedback]) -> list[dict]:
    meetings = {m.id: m for m in db.session.query(Meeting).filter(Meeting.id.in_({r.meeting_id for r in rows}))} if rows else {}
    units, projects = inventory.labels_for({r.unit_id for r in rows}, {r.project_id for r in rows})
    users = users_map({r.rep_id for r in rows} | {r.completed_by for r in rows})
    live = svc.open_follow_ups(rows)
    out = []
    for r in rows:
        d = r.to_dict()
        m = meetings.get(r.meeting_id)
        s = svc.stage(r, live)
        d.update(stage=s, stage_label=svc.STAGES[s], rep=users.get(r.rep_id), completed_by_user=users.get(r.completed_by),
                 visit={"id": str(m.id), "title": m.title, "starts_at": m.starts_at.isoformat(), "location": m.location} if m else None,
                 unit={"id": str(r.unit_id), "label": units.get(r.unit_id)} if r.unit_id else None,
                 project={"id": str(r.project_id), "name": projects.get(r.project_id)} if r.project_id else None)
        out.append(d)
    attach_related(rows, out)
    return out


@bp.get("")
@protect("meetings.read")
def list_feedback():
    q = _query()
    a = request.args
    if a.get("status") in ("pending", "completed"):
        q = q.filter(VisitFeedback.status == a["status"])
    for k in ("lead_id", "contact_id", "deal_id", "unit_id", "project_id", "meeting_id", "rep_id"):
        if a.get(k):
            try:
                q = q.filter(getattr(VisitFeedback, k) == uuid.UUID(a[k]))
            except ValueError:
                raise ApiError(400, "bad_request", f"Invalid {k}") from None
    if a.get("mine") in ("1", "true"):
        q = q.filter(VisitFeedback.rep_id == g.user.id)
    rows = q.order_by(VisitFeedback.status.desc(), VisitFeedback.created_at.desc()).limit(min(int(a.get("limit", 100) or 100), 300)).all()
    items = _serialize(rows)
    if a.get("stage") in svc.STAGES:
        items = [i for i in items if i["stage"] == a["stage"]]
    counts = {k: 0 for k in svc.STAGES}
    for i in items:
        counts[i["stage"]] += 1
    return ok(items, meta={"counts": counts})


@bp.get("/options")
@protect("meetings.read")
def options():
    return ok({"questions": svc.questions(g.workspace), "stages": svc.STAGES, "interest": svc.INTEREST, "next_actions": svc.NEXT_ACTIONS})


@bp.put("/questions")
@protect("settings.manage")
def save_questions():
    body = parse(QuestionsIn, request.get_json(silent=True))
    saved = svc.save_questions(g.workspace, body.questions)
    audit.record("settings.visit_feedback_questions", entity_type="workspace", entity_id=g.workspace.id, summary=f"Visit feedback questions saved ({len(saved)})")
    db.session.commit()
    return ok({"questions": saved})


@bp.get("/<uuid:fid>")
@protect("meetings.read")
def get_feedback(fid):
    return ok(_serialize([_get(fid)])[0])


@bp.put("/<uuid:fid>")
@protect("meetings.update")
def submit(fid):
    fb = _get(fid)
    body = parse(FeedbackIn, request.get_json(silent=True))
    data = body.model_dump()
    data["answers"] = [a for a in data["answers"] if a["answer"]]
    if body.confirmation_file_id:
        ensure_ref(FileAsset, body.confirmation_file_id, "confirmation_file_id")
        data["confirmation_kind"] = body.confirmation_kind or "photo"
    else:
        data.pop("confirmation_file_id"), data.pop("confirmation_kind")
    if body.follow_up_at:
        require("tasks.create")
        if body.follow_up_at.tzinfo is None:
            data["follow_up_at"] = body.follow_up_at.replace(tzinfo=dt.timezone.utc)
        if data["follow_up_at"] < utcnow() - dt.timedelta(minutes=5):
            raise ApiError(422, "validation_error", "Pick a follow-up date in the future")
    svc.submit(fb, data, g.user.id)
    db.session.commit()
    return ok(_serialize([fb])[0])


@bp.post("/<uuid:fid>/follow-up")
@protect("tasks.create")
def follow_up(fid):
    fb = _get(fid)
    body = parse(FollowUpIn, request.get_json(silent=True))
    when = body.follow_up_at if body.follow_up_at.tzinfo else body.follow_up_at.replace(tzinfo=dt.timezone.utc)
    if when < utcnow() - dt.timedelta(minutes=5):
        raise ApiError(422, "validation_error", "Pick a follow-up date in the future")
    svc.schedule_follow_up(fb, when, body.note)
    db.session.commit()
    return ok(_serialize([fb])[0])

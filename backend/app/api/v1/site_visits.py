"""Properties > Map (projects on a map, the office pin) and Client mode's signed site-visit sheets."""
from __future__ import annotations

import uuid

from flask import Blueprint, g, request
from pydantic import Field, field_validator

from app.core.auth import protect, require
from app.core.errors import bad_request, not_found
from app.core.responses import created, ok
from app.extensions import db
from app.models import Project
from app.schemas.common import Schema, parse
from app.services import audit
from app.services import site_visits as svc

bp = Blueprint("site_visits", __name__, url_prefix="/api/v1/site-visits")


class OfficeIn(Schema):
    name: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=300)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class SocietyRating(Schema):
    project_id: uuid.UUID
    ratings: dict[str, int] = Field(default_factory=dict)

    @field_validator("ratings")
    @classmethod
    def _ratings(cls, v: dict[str, int]) -> dict[str, int]:
        return {k: max(1, min(5, int(n))) for k, n in v.items() if k in svc.ASPECTS and n}


class SignoffIn(Schema):
    lead_id: uuid.UUID | None = None
    meeting_id: uuid.UUID | None = None
    client_name: str = Field(min_length=1, max_length=120)
    client_phone: str | None = Field(default=None, max_length=40)
    societies: list[SocietyRating] = Field(min_length=1, max_length=6)
    preferred_project_id: uuid.UUID | None = None
    satisfaction: int | None = Field(default=None, ge=1, le=5)
    requests: list[str] = Field(default_factory=list, max_length=10)
    notes: str | None = Field(default=None, max_length=2000)
    signature: str = Field(min_length=30, max_length=svc.MAX_SIGNATURE)

    @field_validator("requests")
    @classmethod
    def _requests(cls, v: list[str]) -> list[str]:
        return [t.strip()[:60] for t in v if t and t.strip()]


@bp.get("/map")
@protect("projects.read")
def map_view():
    return ok(svc.map_data(g.workspace))


class AutoPinIn(Schema):
    project_id: uuid.UUID | None = None


@bp.post("/auto-pin")
@protect("projects.read")
def auto_pin():
    """Put projects on the map from their address (a few per call). With project_id: look that one up again, unless a person pinned it."""
    d = parse(AutoPinIn)
    if d.project_id:
        require("projects.update")
        p = db.session.query(Project).filter(Project.workspace_id == g.workspace.id, Project.id == d.project_id, Project.deleted_at.is_(None)).one_or_none()
        if p is None:
            raise not_found("Project")
        p.pin_status = None  # "Find again" also replaces a pin a person placed
    out = svc.auto_pin(g.workspace, d.project_id)
    db.session.commit()
    return ok(out)


class LinkIn(Schema):
    url: str = Field(min_length=8, max_length=1000)


@bp.post("/resolve-link")
@protect("projects.read")
def resolve_link():
    """Turn a Google Maps share link into a pin. Only Google's own hosts are followed."""
    at = svc.resolve_link(parse(LinkIn).url)
    if not at:
        raise bad_request("We couldn't find the place in that link. In Google Maps, long-press the gate, copy the numbers shown and paste them here.", "no_location")
    return ok({"latitude": at[0], "longitude": at[1]})


@bp.put("/office")
@protect("settings.manage")
def set_office():
    body = request.get_json(silent=True)
    o = svc.save_office(g.workspace, None if body is None or body == {} or body.get("clear") else parse(OfficeIn).model_dump())
    audit.record("workspace.office_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Office location on the map", after={"office": o})
    db.session.commit()
    return ok({"office": o})


@bp.get("/signoffs")
@protect("meetings.read")
def list_signoffs():
    lead_id = request.args.get("lead_id")
    try:
        lead_id = uuid.UUID(lead_id) if lead_id else None
    except ValueError:
        lead_id = None
    return ok(svc.list_signoffs(lead_id))


@bp.get("/signoffs/<uuid:sid>")
@protect("meetings.read")
def get_signoff(sid):
    r = svc.get_signoff(sid)
    if r is None:
        raise not_found("Signed visit")
    return ok(svc.serialize(r))


@bp.post("/signoffs")
@protect("meetings.create")
def create_signoff():
    r = svc.create_signoff(parse(SignoffIn))
    db.session.commit()
    return created(svc.serialize(r))

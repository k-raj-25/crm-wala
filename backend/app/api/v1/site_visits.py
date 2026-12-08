"""Properties > Map (projects on a map, the office pin) and Client mode's signed site-visit sheets."""
from __future__ import annotations

import uuid

from flask import Blueprint, Response, g, request
from pydantic import Field, field_validator

from app.api.v1.comparisons import SendIn, _check_send, _disposition, _send
from app.core.auth import protect, require
from app.core.errors import bad_request, not_found
from app.core.responses import created, ok
from app.extensions import db, limiter
from app.models import Project
from app.schemas.common import Schema, parse
from app.services import audit
from app.services import site_visits as svc
from app.services import visit_report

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
    names = ", ".join(x.get("name") or "" for x in r.societies or [])
    audit.record("site_visit.signed", entity_type="site_visit_signoff", entity_id=r.id,
                 summary=f"{r.client_name or 'Client'} signed a site visit sheet" + (f" ({names})" if names else ""),
                 after={"lead_id": r.lead_id, "contact_id": r.contact_id, "societies": names or None})
    db.session.commit()
    return created(svc.serialize(r))


# ---- branded report for the client (PDF, download or WhatsApp / email) ---------------------------------------------

class ReportIn(Schema):
    photo_ids: list[uuid.UUID] = Field(default_factory=list, max_length=visit_report.MAX_PHOTOS)
    include_signature: bool = False


class ReportShareIn(ReportIn, SendIn):
    client_name: str | None = Field(default=None, max_length=120)


def _signoff(sid):
    r = svc.get_signoff(sid)
    if r is None:
        raise not_found("Signed visit")
    return r


def _report(r, d: ReportIn) -> bytes:
    return visit_report.render_pdf(r, photos=visit_report.chosen_photos(r, d.photo_ids), include_signature=d.include_signature)


@bp.get("/signoffs/<uuid:sid>/report-photos")
@protect("meetings.read")
def report_photos(sid):
    return ok(visit_report.photo_options(_signoff(sid)))


@bp.post("/signoffs/<uuid:sid>/report.pdf")
@protect("meetings.read")
@limiter.limit("120 per hour")
def report_pdf(sid):
    """Preview / download. Not saved anywhere until it is shared."""
    r = _signoff(sid)
    pdf = _report(r, parse(ReportIn))
    disp = _disposition(visit_report.filename(r))
    if request.args.get("download"):  # previews aren't logged, only downloads
        audit.record("site_visit.report_downloaded", entity_type="site_visit_signoff", entity_id=r.id,
                     summary=f"Downloaded the site visit report PDF for {r.client_name or 'a client'}")
        db.session.commit()
    return Response(pdf, mimetype="application/pdf", headers={"Content-Disposition": disp if request.args.get("download") else disp.replace("attachment", "inline", 1)})


@bp.post("/signoffs/<uuid:sid>/share")
@protect("meetings.read")
@limiter.limit("60 per hour")
def share_report(sid):
    """Saves the report on the lead / client, then emails it or returns the WhatsApp link, like comparisons."""
    r = _signoff(sid)
    d = parse(ReportShareIn)
    if not d.lead_id and not d.contact_id:  # filed under the sheet's own lead / client unless another is picked
        d.lead_id, d.contact_id = r.lead_id, (None if r.lead_id else r.contact_id)
    d.client_name = d.client_name or r.client_name
    rel = _check_send(d)
    pdf = _report(r, d)
    signed = r.signed_at.astimezone(visit_report._zone(g.workspace)) if r.signed_at else None
    day = f" on {signed:%d %b}".replace(" 0", " ") if signed else ""
    names = ", ".join(s.get("name") or "" for s in r.societies or [])
    return _send(d, rel, pdf, visit_report.filename(r), what="Site visit report", things=names,
                 lead_in=f"here is the report of your site visit{day} ({names}). Thank you for your time!",
                 action="visit_report.shared", data={"signoff_id": str(r.id)})

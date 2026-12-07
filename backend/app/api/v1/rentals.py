"""Rental agreements: the list (expiring soon first), add / edit, renew or not, and the reminder settings (owner)."""
from __future__ import annotations

import datetime as dt
import decimal
import uuid

from flask import Blueprint, g, request
from pydantic import Field

from app.core.auth import protect
from app.core.errors import ApiError, not_found
from app.core.responses import created, ok
from app.extensions import db
from app.models import RentalAgreement
from app.models.base import utcnow
from app.schemas.common import Schema, parse, provided
from app.services import audit, rentals as svc
from app.services.reminders import people

bp = Blueprint("rentals", __name__, url_prefix="/api/v1/rentals")

VIEWS = ("expiring", "all", "renewed", "not_renewing")
Money = decimal.Decimal


def _scope():
    return svc.scope(g.member, g.permissions)


def _get(ident) -> RentalAgreement:
    q = svc.visible(db.session.query(RentalAgreement).filter(RentalAgreement.id == ident, RentalAgreement.workspace_id == g.workspace.id,
                                                             RentalAgreement.deleted_at.is_(None)), _scope(), g.user.id)
    ag = q.one_or_none()
    if ag is None:
        raise not_found("Rental agreement")
    return ag


def _one(ag: RentalAgreement) -> dict:
    return svc.rows([ag], g.workspace)[0]


@bp.get("")
@protect("units.read")
def list_rentals():
    """expiring: not decided and ending within the furthest reminder (or already ended), soonest first."""
    a, sc = request.args, _scope()
    cfg = svc.settings_for(g.workspace)
    on = svc.today(g.workspace)
    window = on + dt.timedelta(days=max(cfg["days"] + [cfg["escalate_days"], 30]))
    base = svc.visible(db.session.query(RentalAgreement).filter(RentalAgreement.workspace_id == g.workspace.id, RentalAgreement.deleted_at.is_(None)), sc, g.user.id)
    try:
        if a.get("owner_id"):
            base = base.filter(RentalAgreement.owner_id == uuid.UUID(a["owner_id"]))
        if a.get("unit_id"):
            base = base.filter(RentalAgreement.unit_id == uuid.UUID(a["unit_id"]))
    except ValueError as e:
        raise ApiError(422, "validation_error", "That filter isn't valid.") from e
    if term := (a.get("q") or "").strip()[:80]:
        like = f"%{term}%"
        base = base.filter(RentalAgreement.tenant_name.ilike(like) | RentalAgreement.property_label.ilike(like) | RentalAgreement.landlord_name.ilike(like))
    expiring = (RentalAgreement.renewal_status == "pending") & (RentalAgreement.end_date <= window)
    counts = {"expiring": base.filter(expiring).count(), "overdue": base.filter(RentalAgreement.renewal_status == "pending", RentalAgreement.end_date < on).count(),
              "all": base.count(), "renewed": base.filter(RentalAgreement.renewal_status == "renewed").count(),
              "not_renewing": base.filter(RentalAgreement.renewal_status == "not_renewing").count()}
    view = a.get("view") if a.get("view") in VIEWS else "expiring"
    q = base.filter(expiring) if view == "expiring" else base if view == "all" else base.filter(RentalAgreement.renewal_status == view)
    order = [RentalAgreement.end_date] if view == "expiring" else [(RentalAgreement.renewal_status != "pending"), RentalAgreement.end_date.desc() if view != "all" else RentalAgreement.end_date]
    items = q.order_by(*order).limit(300).all()
    return ok({"items": svc.rows(items, g.workspace), "counts": counts, "view": view, "window_days": (window - on).days, "today": on.isoformat(),
               "team": people(g.workspace.id, sc) if sc is None or len(sc) > 1 else [],
               "can_edit_settings": "*" in g.permissions or "settings.manage" in g.permissions})


@bp.get("/export")
@protect("units.read", allow_restricted=True)
def export_rentals():
    from csv import writer
    from io import StringIO

    from flask import Response

    from app.core.auth import require

    require("data.export")
    items = svc.visible(db.session.query(RentalAgreement).filter(RentalAgreement.workspace_id == g.workspace.id, RentalAgreement.deleted_at.is_(None)),
                        _scope(), g.user.id).order_by(RentalAgreement.end_date).limit(50000).all()
    headers, body = svc.export_table(items)
    buf = StringIO()
    w = writer(buf)
    w.writerow(headers)
    w.writerows(body)
    audit.record("rental.exported", entity_type="rental_agreement", summary=f"Exported {len(items)} rental agreements to CSV")
    db.session.commit()
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="rentals.csv"'})


@bp.get("/<uuid:ident>")
@protect("units.read")
def get_rental(ident):
    return ok(_one(_get(ident)))


class RentalIn(Schema):
    unit_id: uuid.UUID | None = None
    property_label: str | None = Field(default=None, max_length=200)
    tenant_name: str | None = Field(default=None, max_length=160)
    tenant_contact_id: uuid.UUID | None = None
    tenant_lead_id: uuid.UUID | None = None
    landlord_name: str | None = Field(default=None, max_length=160)
    landlord_contact_id: uuid.UUID | None = None
    monthly_rent: Money | None = Field(default=None, ge=0, le=Money("999999999999"))
    deposit: Money | None = Field(default=None, ge=0, le=Money("999999999999"))
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    owner_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=4000)


@bp.post("")
@protect("units.create")
def create_rental():
    d = parse(RentalIn)
    data = provided(d)
    data["owner_id"] = data.get("owner_id") or g.user.id
    svc.check_owner(_scope(), data["owner_id"])
    if data.get("unit_id"):  # a flat of a project that isn't yours is read-only
        from app.models import Unit
        from app.services import project_access

        u = db.session.get(Unit, data["unit_id"])
        if u is not None:
            project_access.ensure_unit_editable(u)
    ag = RentalAgreement(workspace_id=g.workspace.id, created_by=g.user.id)
    svc.apply(ag, g.workspace, data)
    db.session.add(ag)
    db.session.flush()
    audit.record("rental.created", entity_type="rental_agreement", entity_id=ag.id, summary=f"Rental agreement added: {ag.tenant_name}")
    db.session.commit()
    return created(_one(ag))


@bp.patch("/<uuid:ident>")
@protect("units.update")
def update_rental(ident):
    ag = _get(ident)
    data = provided(parse(RentalIn))
    if "owner_id" in data:
        svc.check_owner(_scope(), data["owner_id"])
    before = {k: str(getattr(ag, k)) for k in data}
    svc.apply(ag, g.workspace, data)
    audit.record("rental.updated", entity_type="rental_agreement", entity_id=ag.id, summary=f"Rental agreement changed: {ag.tenant_name}",
                 before=before, after={k: str(getattr(ag, k)) for k in data})
    db.session.commit()
    return ok(_one(ag))


class DecideIn(Schema):
    renewal_status: str = Field(pattern="^(pending|not_renewing)$")
    note: str | None = Field(default=None, max_length=300)


@bp.post("/<uuid:ident>/decide")
@protect("units.update")
def decide(ident):
    ag = _get(ident)
    d = parse(DecideIn)
    if ag.renewal_status == "renewed":
        raise ApiError(409, "already_renewed", "This agreement was renewed. Change the new agreement instead.")
    svc.decide(ag, d.renewal_status, g.user.id, d.note)
    audit.record("rental.decided", entity_type="rental_agreement", entity_id=ag.id, summary=f"{ag.tenant_name}: {svc.STATUSES[d.renewal_status]}")
    db.session.commit()
    return ok(_one(ag))


class RenewIn(Schema):
    end_date: dt.date
    start_date: dt.date | None = None
    monthly_rent: Money | None = Field(default=None, ge=0, le=Money("999999999999"))
    note: str | None = Field(default=None, max_length=300)


@bp.post("/<uuid:ident>/renew")
@protect("units.update")
def renew(ident):
    ag = _get(ident)
    d = parse(RenewIn)
    nxt = svc.renew(ag, g.workspace, g.user.id, d.end_date, d.monthly_rent, d.start_date, d.note)
    audit.record("rental.renewed", entity_type="rental_agreement", entity_id=ag.id, summary=f"{ag.tenant_name}: renewed until {d.end_date:%d %b %Y}")
    db.session.commit()
    return created({"previous": _one(ag), "agreement": _one(nxt)})


@bp.delete("/<uuid:ident>")
@protect("units.delete")
def delete_rental(ident):
    ag = _get(ident)
    ag.deleted_at = utcnow()
    audit.record("rental.deleted", entity_type="rental_agreement", entity_id=ag.id, summary=f"Rental agreement removed: {ag.tenant_name}")
    db.session.commit()
    return ok({"deleted": True})


# ---- settings --------------------------------------------------------------------------------

def _settings_view() -> dict:
    return {"settings": svc.settings_for(g.workspace), "day_options": list(svc.DAY_OPTIONS), "escalate_options": list(svc.ESCALATE_OPTIONS),
            "can_edit": "*" in g.permissions or "settings.manage" in g.permissions}


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_settings_view())


class SettingsIn(Schema):
    enabled: bool | None = None
    days: list[int] | None = Field(default=None, max_length=8)
    on_expiry: bool | None = None
    overdue: bool | None = None
    create_task: bool | None = None
    tell_manager: bool | None = None
    escalate_days: int | None = Field(default=None, ge=0, le=90)


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    if "days" in ch:
        ch["days"] = sorted({d for d in ch["days"] if 1 <= d <= 365}, reverse=True)
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.rentals_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Rent agreement reminder settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_settings_view())

"""Broker Requirements: log and track queries from brokers outside the CRM (a flat looking for a buyer or tenant, or a
client looking for a flat), with status, follow-up date, an updates log and matches against our leads, flats and other brokers."""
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
from app.models import BrokerRequirement, Lead, Unit
from app.models.base import utcnow
from app.schemas.common import Schema, parse, provided
from app.services import audit, broker_requirements as svc
from app.services.reminders import people

bp = Blueprint("broker_requirements", __name__, url_prefix="/api/v1/broker-requirements")

VIEWS = ("open", "due", "closed", "all")
Money = decimal.Decimal
BR = BrokerRequirement


def _scope():
    return svc.scope(g.member, g.permissions)


def _base():
    return svc.visible(db.session.query(BR).filter(BR.workspace_id == g.workspace.id, BR.deleted_at.is_(None)), _scope(), g.user.id)


def _get(ident) -> BrokerRequirement:
    r = _base().filter(BR.id == ident).one_or_none()
    if r is None:
        raise not_found("Broker requirement")
    return r


def _one(r: BrokerRequirement) -> dict:
    return svc.rows([r], g.workspace)[0]


@bp.get("")
@protect("leads.read")
def list_requirements():
    """view: open (default) | due (follow-up today or earlier) | closed | all; kind: has_property | needs_property; status; owner_id; q."""
    a, sc = request.args, _scope()
    base = _base()
    try:
        if a.get("owner_id"):
            base = base.filter(BR.owner_id == uuid.UUID(a["owner_id"]))
    except ValueError as e:
        raise ApiError(422, "validation_error", "That filter isn't valid.") from e
    if term := (a.get("q") or "").strip()[:80]:
        like = f"%{term}%"
        base = base.filter(BR.broker_name.ilike(like) | BR.broker_firm.ilike(like) | BR.broker_phone.ilike(like) | BR.location.ilike(like)
                           | BR.client_name.ilike(like) | BR.details.ilike(like) | BR.bhk.ilike(like))
    on = svc.today(g.workspace)
    is_open, due = BR.status.in_(svc.OPEN), BR.status.in_(svc.OPEN) & (BR.follow_up_date <= on)
    kind = a.get("kind") if a.get("kind") in svc.KINDS else None
    by_kind = base.filter(BR.kind == kind) if kind else base
    counts = {"open": by_kind.filter(is_open).count(), "due": by_kind.filter(due).count(), "closed": by_kind.filter(~is_open).count(), "all": by_kind.count(),
              "has_property": base.filter(is_open, BR.kind == "has_property").count(), "needs_property": base.filter(is_open, BR.kind == "needs_property").count()}
    view = a.get("view") if a.get("view") in VIEWS else "open"
    q = by_kind.filter(is_open) if view == "open" else by_kind.filter(due) if view == "due" else by_kind.filter(~is_open) if view == "closed" else by_kind
    if a.get("status") in svc.STATUSES:
        q = q.filter(BR.status == a["status"])
    if view in ("open", "due"):
        order = [BR.follow_up_date.is_(None), BR.follow_up_date, BR.created_at.desc()]
    else:
        order = [BR.updated_at.desc()]
    items = q.order_by(*order).limit(500).all()
    return ok({"items": svc.rows(items, g.workspace), "counts": counts, "view": view, "today": on.isoformat(),
               "statuses": [{"key": k, "label": v} for k, v in svc.STATUSES.items()],
               "team": people(g.workspace.id, sc) if sc is None or len(sc) > 1 else []})


@bp.get("/<uuid:ident>")
@protect("leads.read")
def get_requirement(ident):
    return ok(_one(_get(ident)))


class RequirementIn(Schema):
    kind: str | None = Field(default=None, pattern="^(has_property|needs_property)$")
    deal: str | None = Field(default=None, pattern="^(sale|rent)$")
    broker_name: str | None = Field(default=None, max_length=160)
    broker_phone: str | None = Field(default=None, max_length=40)
    broker_firm: str | None = Field(default=None, max_length=160)
    client_name: str | None = Field(default=None, max_length=160)
    property_type: str | None = Field(default=None, pattern="^(apartment|villa|plot|office|shop|other)$")
    bhk: str | None = Field(default=None, max_length=20)
    area_sqft: Money | None = Field(default=None, ge=0, le=Money("99999999"))
    location: str | None = Field(default=None, max_length=300)
    project_id: uuid.UUID | None = None
    price_min: Money | None = Field(default=None, ge=0, le=Money("999999999999"))
    price_max: Money | None = Field(default=None, ge=0, le=Money("999999999999"))
    details: str | None = Field(default=None, max_length=4000)
    commission: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, pattern="^(new|working|shared|closed|dropped)$")
    follow_up_date: dt.date | None = None
    follow_up_time: dt.time | None = None
    payment_terms: str | None = Field(default=None, pattern="^(cheque|cash)$")
    owner_id: uuid.UUID | None = None


@bp.post("")
@protect("leads.create")
def create_requirement():
    data = provided(parse(RequirementIn))
    data["owner_id"] = data.get("owner_id") or g.user.id
    data.setdefault("deal", "sale")
    svc.check_owner(_scope(), data["owner_id"])
    r = BR(workspace_id=g.workspace.id, created_by=g.user.id, status=data.pop("status", None) or "new", updates=[], shared=[])
    svc.apply(r, g.workspace, data)
    db.session.add(r)
    db.session.flush()
    svc.log(r, "Added")
    svc.sync_task(r, g.workspace)
    audit.record("broker_requirement.created", entity_type="broker_requirement", entity_id=r.id, summary=f"Broker requirement added: {r.broker_name} · {svc.title(r)}")
    db.session.commit()
    return created(_one(r))


@bp.patch("/<uuid:ident>")
@protect("leads.update")
def update_requirement(ident):
    r = _get(ident)
    data = provided(parse(RequirementIn))
    if "owner_id" in data:
        if data["owner_id"] is None:
            data.pop("owner_id")
        else:
            svc.check_owner(_scope(), data["owner_id"])
    before = {k: str(getattr(r, k)) for k in data}
    svc.apply(r, g.workspace, data)
    if any(k in data and str(data[k]) != before.get(k) for k in ("follow_up_date", "follow_up_time")):
        svc.log(r, svc.follow_up_text(r))
    if "payment_terms" in data and str(data["payment_terms"]) != before.get("payment_terms"):
        svc.log(r, f"Payment terms: {svc.PAYMENT_TERMS[r.payment_terms]}" if r.payment_terms else "Payment terms cleared")
    svc.sync_task(r, g.workspace)
    audit.record("broker_requirement.updated", entity_type="broker_requirement", entity_id=r.id, summary=f"Broker requirement changed: {r.broker_name}",
                 before=before, after={k: str(getattr(r, k)) for k in data})
    db.session.commit()
    return ok(_one(r))


class UpdateIn(Schema):
    text: str = Field(min_length=1, max_length=1000)
    follow_up_date: dt.date | None = None
    follow_up_time: dt.time | None = None


@bp.post("/<uuid:ident>/updates")
@protect("leads.update")
def add_update(ident):
    """Write down what happened ("Broker says client wants a higher floor"), and optionally the next follow-up date."""
    r = _get(ident)
    d = parse(UpdateIn)
    svc.log(r, d.text.strip())
    if d.follow_up_date:
        r.follow_up_date = d.follow_up_date
        r.follow_up_time = d.follow_up_time
        svc.log(r, svc.follow_up_text(r))
    if r.status == "new":
        svc.set_status(r, "working")
    r.updated_at = utcnow()
    svc.sync_task(r, g.workspace)
    db.session.commit()
    return ok(_one(r))


@bp.get("/<uuid:ident>/matches")
@protect("leads.read")
def get_matches(ident):
    return ok(svc.matches(_get(ident)))


class ShareIn(Schema):
    type: str = Field(pattern="^(lead|unit|broker)$")
    id: uuid.UUID


@bp.post("/<uuid:ident>/shared")
@protect("leads.update")
def mark_shared(ident):
    r = _get(ident)
    d = parse(ShareIn)
    if d.type == "lead":
        x = db.session.query(Lead).filter_by(id=d.id, workspace_id=g.workspace.id).one_or_none()
        label = x.name if x else None
    elif d.type == "unit":
        x = db.session.query(Unit).filter_by(id=d.id, workspace_id=g.workspace.id).one_or_none()
        label = svc._unit_labels([x]).get(x.id) if x else None
    else:
        x = _base().filter(BR.id == d.id).one_or_none()
        label = f"{x.broker_name} · {svc.title(x)}" if x else None
    if x is None or getattr(x, "deleted_at", None) is not None:
        raise not_found("That match")
    svc.share(r, d.type, str(d.id), label or "")
    r.updated_at = utcnow()
    svc.sync_task(r, g.workspace)
    audit.record("broker_requirement.shared", entity_type="broker_requirement", entity_id=r.id, summary=f"{r.broker_name}: shared {label}")
    db.session.commit()
    return ok(_one(r))


@bp.delete("/<uuid:ident>")
@protect("leads.delete")
def delete_requirement(ident):
    r = _get(ident)
    r.deleted_at = utcnow()
    svc.sync_task(r, g.workspace)
    audit.record("broker_requirement.deleted", entity_type="broker_requirement", entity_id=r.id, summary=f"Broker requirement removed: {r.broker_name}")
    db.session.commit()
    return ok({"deleted": True})

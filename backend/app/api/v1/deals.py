from __future__ import annotations

import datetime as dt
import decimal
import uuid

from flask import Blueprint, g, request
from sqlalchemy import func, or_

from app.core import search_expr
from app.core.auth import protect, require
from app.core.crud import CrudResource, users_map
from app.core.errors import ApiError, bad_request
from app.core.responses import ok
from app.extensions import db
from app.models import Company, Deal, Lead, Pipeline, PipelineStage, Project, Unit, Workspace
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.schemas.crm import DealIn, DealPatch
from app.services import activities, analytics, audit, events, inventory, lead_visibility, motivation, notifications, scoring, visit_feedback
from app.services.tags import ensure_tags

bp = Blueprint("deals", __name__, url_prefix="/api/v1/deals")


def default_pipeline() -> Pipeline:
    p = db.session.query(Pipeline).filter_by(workspace_id=g.workspace.id, is_default=True, deleted_at=None).first()
    if p is None:
        p = db.session.query(Pipeline).filter_by(workspace_id=g.workspace.id, deleted_at=None).order_by(Pipeline.position).first()
    if p is None:
        raise ApiError(409, "no_pipeline", "Create a pipeline first")
    return p


def _stage(stage_id, pipeline_id=None) -> PipelineStage:
    q = db.session.query(PipelineStage).filter(PipelineStage.id == stage_id, PipelineStage.workspace_id == g.workspace.id)
    if pipeline_id:
        q = q.filter(PipelineStage.pipeline_id == pipeline_id)
    s = q.one_or_none()
    if s is None:
        raise ApiError(422, "validation_error", "Stage not found in that pipeline", {"stage_id": "Not found"})
    return s


def _next_position(stage_id) -> float:
    m = db.session.query(func.max(Deal.position)).filter(Deal.stage_id == stage_id, Deal.workspace_id == g.workspace.id).scalar()
    return float(m or 0) + 1000.0


def apply_stage(deal: Deal, stage: PipelineStage) -> None:
    deal.stage_id, deal.pipeline_id = stage.id, stage.pipeline_id
    deal.stage = stage
    deal.stage_entered_at = utcnow()
    deal.probability = stage.probability
    if stage.kind == "won":
        deal.status, deal.closed_at, deal.probability = "won", utcnow(), 100
    elif stage.kind == "lost":
        deal.status, deal.closed_at, deal.probability = "lost", utcnow(), 0
    else:
        deal.status, deal.closed_at, deal.lost_reason = "open", None, None


def sync_lead(deal: Deal, was_won: bool = False, lead_id: uuid.UUID | None = None) -> None:
    """Keep the lead's status in step with its deals: a won deal makes the lead a client. Call after every change of a deal's stage.
    `was_won`: this deal was a sale until now. Only then does a client go back to being a lead. `lead_id`: the lead it belonged to before."""
    db.session.flush()
    lead_id = lead_id or deal.lead_id
    lead = db.session.get(Lead, lead_id) if lead_id else None
    if lead is None or lead.deleted_at is not None:
        return
    deals = {s for (s,) in db.session.query(Deal.status).filter(Deal.lead_id == lead.id, Deal.deleted_at.is_(None))}
    old, new = lead.status, lead.status
    if "won" in deals:
        new = "converted"
    elif old == "converted" and not was_won:
        return
    elif "open" in deals or not deals:
        if old in ("converted", "lost", "unqualified") and (deals or old == "converted"):
            keys = [s["key"] for s in (db.session.get(Workspace, lead.workspace_id).settings or {}).get("lead_statuses", [])]
            new = "qualified" if "qualified" in keys else "new"
    elif old != "unqualified":
        new = "lost"
    if new == old:
        return
    lead.status = new
    lead.converted_at = (deal.closed_at or utcnow()) if new == "converted" else None
    lead.lost_reason = deal.lost_reason if new == "lost" else None
    activities.log_activity("converted" if new == "converted" else "status_changed", "Became a client" if new == "converted" else f"Status changed from {old} to {new}",
                            workspace_id=lead.workspace_id, lead_id=lead.id, deal_id=deal.id, data={"from": old, "to": new}, body=lead.lost_reason)


def create_deal_record(**kw) -> Deal:
    pipeline = db.session.get(Pipeline, kw.pop("pipeline_id", None)) if kw.get("pipeline_id") else default_pipeline()
    stage = _stage(kw.pop("stage_id"), pipeline.id) if kw.get("stage_id") else db.session.query(PipelineStage).filter_by(
        pipeline_id=pipeline.id).order_by(PipelineStage.position).first()
    kw.pop("pipeline_id", None), kw.pop("stage_id", None)
    currency = kw.pop("currency", None) or pipeline.currency
    deal = Deal(workspace_id=g.workspace.id, pipeline_id=pipeline.id, stage_id=stage.id, currency=currency, **kw)
    deal.owner_id = deal.owner_id or g.user.id
    apply_stage(deal, stage)
    deal.position = _next_position(stage.id)
    db.session.add(deal)
    db.session.flush()
    activities.log_activity("created", f"Deal created in {stage.name}", deal_id=deal.id, lead_id=deal.lead_id, company_id=deal.company_id,
                            data={"value": float(deal.value)})
    events.emit("deal.created", {"deal_id": str(deal.id), "name": deal.name, "value": float(deal.value), "owner_id": str(deal.owner_id)})
    analytics.track("deal_created")
    sync_lead(deal)
    return deal


def close_sale(lead: Lead, unit: Unit | None = None, value=None) -> tuple[Deal, dict | None]:
    """The unit is sold (or rented) to this lead: wins their open deal, or a new one when there is none, which makes the lead a client."""
    require("deals.close")
    open_deals = db.session.query(Deal).filter(Deal.lead_id == lead.id, Deal.deleted_at.is_(None), Deal.status == "open")
    if unit:
        open_deals = open_deals.filter(or_(Deal.unit_id == unit.id, Deal.unit_id.is_(None))).order_by(Deal.unit_id.is_(None))
    deal = open_deals.order_by(Deal.probability.desc(), Deal.created_at).first()
    price = value
    if price is None and unit:  # the flat's own price, whatever the lead first asked for
        price = (unit.monthly_rent if unit.status in ("for_rent", "rented") else unit.sale_price) or unit.sale_price or unit.monthly_rent
    if deal is None:
        require("deals.create")
        deal = create_deal_record(name=f"{lead.name} — {unit.name}"[:200] if unit else lead.name, value=price or 0, unit_id=unit.id if unit else None,
                                  project_id=unit.project_id if unit else lead.project_id, lead_id=lead.id, owner_id=lead.owner_id, source=lead.source, lead_score=lead.score)
    else:
        if unit:
            deal.unit_id, deal.project_id = unit.id, unit.project_id
        if value is not None or not deal.value:
            deal.value = price or 0
    sold = db.session.get(Unit, deal.unit_id) if deal.unit_id else None
    if sold and sold.status in ("sold", "rented") and sold.hold_lead_id not in (None, lead.id):
        raise ApiError(409, "already_sold", f"{sold.name} is already {sold.status} to someone else. If it changed hands, change the status on the flat itself.", {"unit_id": "Already taken"})
    stage = db.session.query(PipelineStage).filter_by(pipeline_id=deal.pipeline_id, kind="won").order_by(PipelineStage.position).first()
    if stage is None:
        raise ApiError(409, "no_won_stage", "This pipeline has no stage for closed deals. Add one in Settings, Pipelines.")
    before = deal.to_dict()
    res._move(deal, stage, before)
    b, a = audit.diff(before, deal.to_dict(), ignore=("updated_at", "position"))
    audit.record("deal.stage_changed", entity_type="deal", entity_id=deal.id, summary=f"Moved deal “{deal.name}” to {stage.name}", before=b, after=a)
    return deal, motivation.celebration(g.workspace, deal, g.user)


class DealResource(CrudResource):
    name, entity_type, model = "deals", "deal", Deal
    create_schema, patch_schema = DealIn, DealPatch
    search_cols = [search_expr.DEALS]
    sort_fields = {
        "created_at": Deal.created_at, "updated_at": Deal.updated_at, "name": Deal.name, "value": Deal.value,
        "expected_close_date": Deal.expected_close_date, "probability": Deal.probability, "closed_at": Deal.closed_at,
        "last_activity_at": Deal.last_activity_at,
    }
    filters = {
        "status": ("in", Deal.status), "owner_id": ("in", Deal.owner_id), "company_id": ("in", Deal.company_id),
        "lead_id": ("in", Deal.lead_id), "pipeline_id": ("in", Deal.pipeline_id), "stage_id": ("in", Deal.stage_id),
        "priority": ("in", Deal.priority), "tags": ("array", Deal.tags), "value": ("num", Deal.value),
        "expected_close_date": ("date", Deal.expected_close_date), "created_at": ("date", Deal.created_at),
        "closed_at": ("date", Deal.closed_at), "source": ("in", Deal.source),
        "project_id": ("in", Deal.project_id), "unit_id": ("in", Deal.unit_id),
    }
    refs = {"owner_id": "member", "company_id": Company, "lead_id": Lead, "project_id": Project, "unit_id": Unit}
    custom_fields = True
    bulk_fields = {"priority"}
    export_columns = [
        ("Deal name", lambda o: o.name), ("Company", lambda o: o.company.name if o.company else ""),
        ("Lead", lambda o: o._lead[0]), ("Lead email", lambda o: o._lead[1]),
        ("Value", lambda o: o.value), ("Currency", lambda o: o.currency),
        ("Stage", lambda o: o.stage.name), ("Status", lambda o: o.status), ("Probability", lambda o: o.probability),
        ("Priority", lambda o: o.priority), ("Expected close", lambda o: o.expected_close_date), ("Closed on", (lambda o: o.closed_at.isoformat() if o.closed_at else "")),
        ("Lost reason", lambda o: o.lost_reason), ("Owner", lambda o: o._owner_name), ("Owner email", lambda o: o._owner_email),
        ("Source", lambda o: o.source), ("Project", lambda o: o._project_name), ("Flat / unit", lambda o: o._unit_label),
        ("Tags", lambda o: o.tags), ("Notes", lambda o: o.description), ("Last activity", (lambda o: o.last_activity_at.isoformat() if o.last_activity_at else "")), ("Created", lambda o: o.created_at.isoformat()),
    ]

    def export_prepare(self, rows):
        units, projects = inventory.labels_for({o.unit_id for o in rows}, {o.project_id for o in rows})
        leads = self._leads(rows)
        for o in rows:
            o._lead = (leads[o.lead_id].name, leads[o.lead_id].email) if o.lead_id in leads else ("", "")
            o._project_name, o._unit_label = projects.get(o.project_id), units.get(o.unit_id)

    @staticmethod
    def _leads(deals) -> dict:
        """The leads of these deals that this person may see."""
        ids = {o.lead_id for o in deals if o.lead_id}
        return {r.id: r for r in lead_visibility.apply(db.session.query(Lead)).filter(Lead.id.in_(ids), Lead.deleted_at.is_(None))} if ids else {}

    def extra_filters(self, q):
        if request.args.get("closing") == "this_month":
            today = utcnow().date()
            start = today.replace(day=1)
            end = (start + dt.timedelta(days=32)).replace(day=1)
            q = q.where(Deal.status == "open", Deal.expected_close_date >= start, Deal.expected_close_date < end)
        if request.args.get("stale_days", "").isdigit():
            q = q.where(Deal.status == "open", Deal.last_activity_at < utcnow() - dt.timedelta(days=int(request.args["stale_days"])))
        return q

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        units, projects = inventory.labels_for({o.unit_id for o in objs}, {o.project_id for o in objs})
        leads = self._leads(objs)
        for d, o in zip(out, objs):
            d["lead"] = {"id": str(o.lead_id), "name": leads[o.lead_id].name} if o.lead_id in leads else None
            d["unit"] = {"id": str(o.unit_id), "label": units.get(o.unit_id)} if o.unit_id else None
            d["project"] = {"id": str(o.project_id), "name": projects.get(o.project_id)} if o.project_id else None
            d["company"] = {"id": str(o.company.id), "name": o.company.name} if o.company else None
            d["stage"] = {"id": str(o.stage.id), "name": o.stage.name, "kind": o.stage.kind, "color": o.stage.color, "position": o.stage.position}
            d["weighted_value"] = round(float(o.value) * o.probability / 100, 2)
            d["days_in_stage"] = (utcnow() - o.stage_entered_at).days if o.stage_entered_at else None
        # site-visit feedback on the pipeline card: the newest visit's, for this deal or the lead it came from
        by_deal = visit_feedback.latest_stage_by("deal_id", {o.id for o in objs})
        by_lead = visit_feedback.latest_stage_by("lead_id", {o.lead_id for o in objs if o.lead_id and o.id not in by_deal})
        for d, o in zip(out, objs):
            d["visit_feedback"] = by_deal.get(o.id) or by_lead.get(o.lead_id)
        return out

    def create(self):
        data = parse(DealIn)
        d = data.model_dump()
        self.validate_refs(d)
        from app.services import custom_fields as cf

        custom = cf.validate(g.workspace.id, "deal", d.pop("custom"))
        prob = d.pop("probability", None)
        inventory.link_project(d)
        deal = create_deal_record(custom=custom, **{k: v for k, v in d.items()})
        if prob is not None:
            deal.probability = prob
        ensure_tags(deal.tags)
        audit.record("deal.created", entity_type="deal", entity_id=deal.id, summary=f"Created deal “{deal.name}”", after=deal.to_dict())
        db.session.commit()
        from app.core.responses import created

        return created(self.serialize(deal))

    def prepare_update(self, deal, changes):
        if "unit_id" in changes:
            inventory.link_project(changes)
        stage_id, pipeline_id = changes.pop("stage_id", None), changes.pop("pipeline_id", None)
        if stage_id or pipeline_id:
            pid = pipeline_id or deal.pipeline_id
            stage = _stage(stage_id, pid) if stage_id else db.session.query(PipelineStage).filter_by(pipeline_id=pid).order_by(PipelineStage.position).first()
            if stage is None:
                raise ApiError(422, "validation_error", "Pipeline not found", {"pipeline_id": "Not found"})
            changes["_stage"] = stage
        return changes

    def after_update(self, deal, before, changes):
        stage = changes.pop("_stage", None)
        if "tags" in changes:
            ensure_tags(deal.tags)
        if "lead_id" in changes and before["lead_id"] != (str(deal.lead_id) if deal.lead_id else None):
            sync_lead(deal)
            if before["lead_id"]:
                sync_lead(deal, was_won=deal.status == "won", lead_id=uuid.UUID(before["lead_id"]))
        if stage is not None and stage.id != deal.stage_id:
            self._move(deal, stage, before)

    def _move(self, deal: Deal, stage: PipelineStage, before: dict, position: float | None = None) -> None:
        old_stage = db.session.get(PipelineStage, before["stage_id"]) if isinstance(before["stage_id"], (str, uuid.UUID)) else deal.stage
        apply_stage(deal, stage)
        deal.position = position if position is not None else _next_position(stage.id)
        inventory.sync_deal_to_unit(deal, stage.kind)
        sync_lead(deal, was_won=before["status"] == "won")
        kind = {"won": "won", "lost": "lost"}.get(stage.kind, "stage_changed")
        title = {"won": "Deal won 🎉", "lost": "Deal lost"}.get(stage.kind, f"Moved from {old_stage.name if old_stage else '—'} to {stage.name}")
        activities.log_activity(kind, title, deal_id=deal.id, lead_id=deal.lead_id, company_id=deal.company_id,
                                data={"from": old_stage.name if old_stage else None, "to": stage.name, "value": float(deal.value)})
        events.emit("deal.stage_changed", {"deal_id": str(deal.id), "name": deal.name, "stage": stage.name, "stage_kind": stage.kind, "value": float(deal.value)})
        if stage.kind in ("won", "lost"):
            targets = {deal.owner_id, *notifications.workspace_admins(g.workspace.id)}
            notifications.notify(g.workspace.id, targets, "deal_update", f"Deal {stage.kind}: {deal.name}", f"{g.user.name} marked this deal as {stage.kind}.",
                                 f"/app/deals/{deal.id}", exclude_user_id=g.user.id)
            analytics.track(f"deal_{stage.kind}", {"value": float(deal.value)})
        elif deal.owner_id and deal.owner_id != g.user.id:
            notifications.notify(g.workspace.id, [deal.owner_id], "deal_update", f"{deal.name} moved to {stage.name}", None, f"/app/deals/{deal.id}", exclude_user_id=g.user.id)

    def after_delete(self, deal):
        sync_lead(deal, was_won=deal.status == "won")


res = DealResource()
res.register(bp)


class MoveIn(Schema):
    stage_id: uuid.UUID
    position: float | None = None
    lost_reason: str | None = None


@bp.post("/<uuid:ident>/move")
@protect("deals.update")
def move(ident):
    deal = res.get_or_404(ident)
    data = parse(MoveIn)
    stage = _stage(data.stage_id)
    if stage.kind in ("won", "lost"):
        require("deals.close")
    before = deal.to_dict()
    if stage.id == deal.stage_id:
        if data.position is not None:
            deal.position = data.position
    else:
        if stage.kind == "lost" and data.lost_reason:
            deal.lost_reason = data.lost_reason
        res._move(deal, stage, before, data.position)
    b, a = audit.diff(before, deal.to_dict(), ignore=("updated_at", "position"))
    if a:
        audit.record("deal.stage_changed", entity_type="deal", entity_id=deal.id, summary=f"Moved deal “{deal.name}” to {stage.name}", before=b, after=a)
    won_now = stage.kind == "won" and before.get("status") != "won"
    party = motivation.celebration(g.workspace, deal, g.user) if won_now else None
    db.session.commit()
    out = res.serialize(deal)
    if won_now:
        out["celebration"] = party  # None when the deal had been won before and was reopened
    return ok(out)


@bp.get("/<uuid:ident>/ai/probability")
@protect("deals.read")
def probability_suggestion(ident):
    deal = res.get_or_404(ident)
    p, notes = scoring.deal_probability(deal)
    return ok({"suggested": p, "current": deal.probability, "reasons": notes})

from __future__ import annotations

import datetime as dt
import decimal
import re
import uuid

from flask import Blueprint, g, request
from sqlalchemy import exists, func, or_

from app.core import search_expr
from app.core.auth import protect, require
from app.core.crud import CrudResource, ensure_ref, users_map
from app.core.errors import ApiError, conflict, bad_request
from app.core.permissions import has_permission
from app.core.responses import ok
from app.extensions import db
from app.models import Company, Contact, Deal, Lead, Pipeline, PipelineStage, Project, Unit
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.schemas.crm import LeadIn, LeadPatch
from app.services import activities, analytics, attendance, audit, events, first_call, inventory, lead_dedupe, lead_visibility, next_action, notifications, places, privacy, reminders, reporting, sales_stages, scoring
from app.services.tags import ensure_tags
from app.services.usage import check_limit

bp = Blueprint("leads", __name__, url_prefix="/api/v1/leads")


OPEN = ("new", "contacted", "qualified")  # statuses a follow-up can be overdue in
PER_STAGE = 25  # cards in a column of the Pipeline board


def lead_statuses() -> list[str]:
    return [s["key"] for s in (g.workspace.settings or {}).get("lead_statuses", [])] or ["new"]


def rescore(lead: Lead) -> None:
    since = utcnow() - dt.timedelta(days=14)
    from app.models import Activity

    n = db.session.query(func.count(Activity.id)).filter(Activity.lead_id == lead.id, Activity.occurred_at >= since, Activity.type != "created").scalar() or 0
    lead.score, lead.score_reasons = scoring.score_lead(lead, n)


def _one_area_field(data: dict) -> None:
    """Preferred areas come as a `locations` list (the app) or one `location` string (older callers); use whichever was sent."""
    if data.get("locations") is not None:
        data.pop("location", None)
    else:
        data.pop("locations", None)


class LeadResource(CrudResource):
    name, entity_type, model = "leads", "lead", Lead
    create_schema, patch_schema = LeadIn, LeadPatch
    search_cols = [search_expr.LEADS]
    sort_fields = {
        "created_at": Lead.created_at, "updated_at": Lead.updated_at, "name": Lead.first_name, "status": Lead.status,
        "score": Lead.score, "company": Lead.company_name, "last_contacted_at": Lead.last_contacted_at,
        "next_follow_up_at": Lead.next_follow_up_at, "source": Lead.source, "budget_max": Lead.budget_max,
    }
    filters = {
        "status": ("in", Lead.status), "source": ("in", Lead.source), "owner_id": ("in", Lead.owner_id), "tags": ("array", Lead.tags),
        "score": ("num", Lead.score), "created_at": ("date", Lead.created_at), "next_follow_up_at": ("date", Lead.next_follow_up_at),
        "last_contacted_at": ("date", Lead.last_contacted_at), "intent": ("in", Lead.intent), "bhk": ("in", Lead.bhk),
        "property_type": ("in", Lead.property_type), "project_id": ("in", Lead.project_id), "budget_max": ("num", Lead.budget_max),
        "location": ("like", Lead.location),
    }
    refs = {"owner_id": "member", "project_id": Project, "unit_id": Unit}
    limit_key = None
    custom_fields = True
    bulk_fields = {"status", "source"}
    export_columns = [
        ("First name", lambda o: o.first_name), ("Last name", lambda o: o.last_name), ("Email", lambda o: o.email),
        ("Phone", lambda o: o.phone), ("Alternate phone", lambda o: o.alternate_phone), ("Company", lambda o: o.company_name), ("Job title", lambda o: o.job_title),
        ("Source", lambda o: o.source), ("Status", lambda o: o.status), ("Owner", lambda o: o._owner_name), ("Owner email", lambda o: o._owner_email),
        ("Preferred areas", lambda o: o.location), ("Tags", lambda o: o.tags), ("Notes", lambda o: o.description),
        ("Looking to", lambda o: o.intent), ("Property type", lambda o: o.property_type), ("Size (BHK)", lambda o: o.bhk),
        ("Budget from", lambda o: o.budget_min), ("Budget up to", lambda o: o.budget_max), ("Project", lambda o: o._project_name),
        ("Next follow-up", (lambda o: o.next_follow_up_at.isoformat() if o.next_follow_up_at else "")), ("Last contacted", (lambda o: o.last_contacted_at.isoformat() if o.last_contacted_at else "")), ("Lost reason", lambda o: o.lost_reason),
        ("Score", lambda o: o.score), ("Last activity", (lambda o: o.last_activity_at.isoformat() if o.last_activity_at else "")), ("Converted on", (lambda o: o.converted_at.isoformat() if o.converted_at else "")),
        ("WhatsApp marketing", lambda o: o.wa_marketing), ("Created", lambda o: o.created_at.isoformat()),
    ]

    phone_columns = ("Alternate phone",)

    def export_prepare(self, rows):
        _, projects = inventory.labels_for(set(), {o.project_id for o in rows})
        for o in rows:
            o._project_name = projects.get(o.project_id)

    def label(self, o):
        return o.name

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        units, projects = inventory.labels_for({o.unit_id for o in objs}, {o.project_id for o in objs})
        for d, o in zip(out, objs):
            d["name"] = o.name
            d["project_name"] = projects.get(o.project_id)
            d["unit_label"] = units.get(o.unit_id)
        clocks, ages = first_call.for_leads([o.id for o in objs]), sales_stages.ages(objs)
        for d, o in zip(out, objs):
            d["first_call"] = clocks.get(o.id)
            d.update(ages[o.id])
        if request.args.get("with") == "next_action" or request.endpoint == "leads.leads_list":
            acts = next_action.for_leads(objs)
            for d, o in zip(out, objs):
                d["next_action"] = acts.get(o.id)
        return out

    def apply_search(self, q):
        term = request.args.get("q", "").strip()
        digits = re.sub(r"\D", "", term)
        if len(digits) < 4 or re.search(r"[^\d\s+()-]", term):
            return super().apply_search(q)
        # a phone number; someone who can't see numbers must know all of it, so they can't be guessed digit by digit
        if privacy.can_view():
            return q.where(or_(Lead.phone_key.contains(digits[-10:]), search_expr.LEADS.ilike(f"%{term}%")))
        return q.where(or_(Lead.phone_key == digits[-10:], search_expr.LEADS.ilike(f"%{term}%")))

    def apply_filters(self, q):
        q = super().apply_filters(q)
        if segment := request.args.get("pipeline"):  # the Pipeline page: one of its filters, and maybe one stage
            q = q.where(sales_stages.standing(segment, request.args.get("stage")))
        return q

    def apply_sort(self, q, sort=None):
        if (sort or request.args.get("sort")) == "overdue":  # the follow-up that has waited longest first, finished leads after the open ones
            return q.order_by(Lead.status.notin_(OPEN), Lead.next_follow_up_at.asc().nulls_last(), Lead.id)
        return super().apply_sort(q, sort)

    def list(self):
        """The leads list. With ?pipeline= the same list also says where each lead stands, with the counts for the top of the page.
        &board=1 sends the first leads of every stage at once instead of one page."""
        segment = request.args.get("pipeline")
        if not segment:
            return super().list()
        found = self.apply_search(self.base_query())
        shown = self.apply_sort(self.apply_filters(found))
        if request.args.get("board"):
            ids, total = sales_stages.first_of_each_stage(shown, PER_STAGE)
            by_id = {o.id: o for o in db.session.scalars(self.base_query().where(Lead.id.in_(ids))).unique()}
            rows, meta = [by_id[i] for i in ids], {"page": 1, "per_page": max(len(ids), 1), "total": total, "pages": 1}
        else:
            rows, meta = self.paginate(shown)
        out, standing = self.serialize_many(rows), sales_stages.places(rows, has_permission(g.permissions, "deals.read"))
        for d, o in zip(out, rows):
            d["place"] = standing[o.id]
        return ok(out, {**meta, **sales_stages.journey(super().apply_filters(found), segment)})

    def extra_filters(self, q):
        now = utcnow()
        in_place = places.lead_condition(places.chosen())
        if in_place is not None:
            q = q.where(in_place)
        f = request.args.get("follow_up")
        start, end = now.replace(hour=0, minute=0, second=0, microsecond=0), now.replace(hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)
        open_ = Lead.status.in_(OPEN)
        if f == "overdue":
            q = q.where(Lead.next_follow_up_at < start, open_)
        elif f == "today":
            q = q.where(Lead.next_follow_up_at >= start, Lead.next_follow_up_at < end)
        elif f == "upcoming":
            q = q.where(Lead.next_follow_up_at >= end)
        elif f == "none":
            q = q.where(Lead.next_follow_up_at.is_(None), open_)
        fc = request.args.get("first_call")
        if fc in ("pending", "missed", "met"):
            from app.models import FirstCall

            hit = FirstCall.lead_id == Lead.id
            if fc == "missed":  # missed, and still nobody has called
                hit = hit & (FirstCall.status == "missed") & FirstCall.called_at.is_(None)
            else:
                hit = hit & (FirstCall.status == fc)
            q = q.where(exists().where(hit))
        if funnel := request.args.get("funnel"):  # the leads behind one number of Home's sales funnel
            q = q.where(sales_stages.condition(funnel, request.args.get("funnel_from"), request.args.get("funnel_to")))
        stale = request.args.get("stale_days")
        if stale and stale.isdigit():
            cutoff = now - dt.timedelta(days=int(stale))
            q = q.where(open_, or_(Lead.last_contacted_at.is_(None), Lead.last_contacted_at < cutoff))
        return q

    def _validate_status(self, status):
        if status not in lead_statuses():
            raise ApiError(422, "validation_error", "Unknown lead status", {"status": "Choose a valid status"})
        if status == "converted":
            raise ApiError(422, "validation_error", "Use “Convert lead” to convert a lead", {"status": "Use Convert lead"})

    def prepare_create(self, data):
        self._validate_status(data["status"])
        data["owner_id"] = data.get("owner_id") or g.user.id
        lead_dedupe.ensure_free(data.get("phone"))
        self._check_budget(data)
        _one_area_field(data)
        return inventory.link_project(data)

    def after_create(self, lead, data):
        rescore(lead)
        ensure_tags(lead.tags)
        activities.log_activity("created", "Lead created", lead_id=lead.id, data={"source": lead.source})
        if lead.owner_id != g.user.id:
            notifications.notify(g.workspace.id, [lead.owner_id], "new_lead", f"New lead: {lead.name}",
                                 f"{g.user.name} assigned you a new lead.", f"/app/leads/{lead.id}", exclude_user_id=g.user.id)
        events.emit("lead.created", {"lead_id": str(lead.id), "owner_id": str(lead.owner_id), "email": lead.email, "name": lead.name})

    def _check_budget(self, d):
        lo, hi = d.get("budget_min"), d.get("budget_max")
        if lo is not None and hi is not None and lo > hi:
            raise ApiError(422, "validation_error", "Minimum budget can't be above the maximum", {"budget_min": "Higher than maximum"})

    def prepare_update(self, lead, changes):
        _one_area_field(changes)
        if "phone" in changes and lead_dedupe.key_of(changes["phone"]) != lead.phone_key:  # an unchanged number never blocks other edits
            lead_dedupe.ensure_free(changes["phone"], exclude_id=lead.id)
        if {"budget_min", "budget_max"} & set(changes):
            self._check_budget({"budget_min": changes.get("budget_min", lead.budget_min), "budget_max": changes.get("budget_max", lead.budget_max)})
        if "unit_id" in changes:
            inventory.link_project(changes)
        if "status" in changes and changes["status"] != lead.status:
            if lead.status == "converted":
                raise ApiError(422, "validation_error", "Converted leads can't change status", {"status": "Already converted"})
            self._validate_status(changes["status"])
            if changes["status"] not in sales_stages.LOST:
                changes["lost_reason"] = None  # reopened; the timeline keeps the old reason
        return changes

    def after_update(self, lead, before, changes):
        if "tags" in changes:
            ensure_tags(lead.tags)
        if "status" in changes and before["status"] != lead.status:
            activities.log_activity("status_changed", f"Status changed from {before['status']} to {lead.status}", lead_id=lead.id,
                                    data={"from": before["status"], "to": lead.status}, body=lead.lost_reason)
        if "owner_id" in changes and before["owner_id"] != (str(lead.owner_id) if lead.owner_id else None):
            owner = users_map({lead.owner_id}).get(lead.owner_id)
            activities.log_activity("assigned", f"Assigned to {owner['name'] if owner else 'nobody'}", lead_id=lead.id)
            if lead.owner_id:
                notifications.notify(g.workspace.id, [lead.owner_id], "task_assigned", f"Lead assigned: {lead.name}",
                                     f"{g.user.name} assigned you this lead.", f"/app/leads/{lead.id}", exclude_user_id=g.user.id)
            from app.services import team_chat

            team_chat.on_lead_reassigned(g.workspace.id, lead, before["owner_id"], g.user)  # a hand-over chat between old and new owner
        rescore(lead)


res = LeadResource()
res.register(bp)


@bp.get("/<uuid:ident>/matches")
@protect("leads.read")
def matches(ident):
    """Available units that fit what this client is looking for."""
    require("units.read")
    from app.api.v1.units import unit_res

    lead = res.get_or_404(ident)
    return ok(unit_res.serialize_many(inventory.matching_units(lead)))


@bp.get("/<uuid:ident>/project-matches")
@protect("leads.read")
def project_matches(ident):
    """Societies worth suggesting to this client, with why."""
    require("projects.read")
    return ok(inventory.matching_projects(res.get_or_404(ident)))


@bp.get("/<uuid:ident>/next-action")
@protect("leads.read")
def lead_next_action(ident):
    lead = res.get_or_404(ident)
    return ok(next_action.for_leads([lead])[lead.id])


@bp.get("/next-actions")
@protect("leads.read")
def next_actions():
    """The home "Do this next" list. Only the owner may pass scope=team (everyone) or scope=member&member_id=… (one person); anyone else always gets their own."""
    owner, view = reporting.dashboard_view(request.args.get("scope") or "mine", request.args.get("member_id"))
    team = owner is None
    owners = [owner] if owner else None
    rows = next_action.queue(g.workspace.id, owners, limit=min(int(request.args.get("limit", 20) or 20), 50))
    names = users_map({uuid.UUID(r["lead"]["owner_id"]) for r in rows if r["lead"]["owner_id"]}) if team else {}
    for r in rows:
        o = names.get(uuid.UUID(r["lead"]["owner_id"])) if r["lead"]["owner_id"] and names else None
        r["lead"]["owner_name"] = o["name"] if o else None
    return ok({"items": rows, "can_team": view["is_owner"]})


@bp.post("/<uuid:ident>/follow-up/done")
@protect("leads.update")
def follow_up_done(ident):
    """Marks the lead's next follow-up as done: the date is cleared and the timeline keeps when it was due."""
    lead = res.get_or_404(ident)
    due = lead.next_follow_up_at
    if due is None:
        raise conflict("This follow-up is already done", "no_follow_up")
    lead.next_follow_up_at = None
    activities.log_activity("task_completed", "Follow-up done", lead_id=lead.id, data={"due_at": due.isoformat()},
                            body=f"Was due {due.astimezone(attendance.tz(g.workspace)):%d %b %Y, %I:%M %p}")
    audit.record("lead.updated", entity_type="lead", entity_id=lead.id, summary=f"Marked the follow-up with “{lead.name}” as done",
                 before={"next_follow_up_at": due}, after={"next_follow_up_at": None})
    rescore(lead)
    db.session.commit()
    return ok(res.serialize(lead))


class ConvertIn(Schema):
    create_company: bool = True
    create_deal: bool = False
    deal_name: str | None = None
    deal_value: decimal.Decimal = decimal.Decimal(0)
    pipeline_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    expected_close_date: dt.date | None = None


@bp.post("/<uuid:ident>/convert")
@protect("leads.convert")
def convert(ident):
    lead = res.get_or_404(ident)
    if lead.converted_at:
        raise conflict("This lead has already been converted", "already_converted")
    data = parse(ConvertIn)
    require("contacts.create")
    check_limit(g.workspace, "contacts")
    company = None
    if lead.company_name and data.create_company:
        require("companies.create")
        company = db.session.query(Company).filter(Company.workspace_id == g.workspace.id, Company.deleted_at.is_(None),
                                                   func.lower(Company.name) == lead.company_name.lower()).first()
        if company is None:
            company = Company(workspace_id=g.workspace.id, name=lead.company_name, owner_id=lead.owner_id, location=(lead.location or "")[:160] or None)
            db.session.add(company)
            db.session.flush()
            activities.log_activity("created", "Company created from lead conversion", company_id=company.id)
    contact = Contact(workspace_id=g.workspace.id, first_name=lead.first_name, last_name=lead.last_name, email=lead.email, phone=lead.phone,
                      job_title=lead.job_title, company_id=company.id if company else None, owner_id=lead.owner_id, location=(lead.location or "")[:160] or None,
                      tags=list(lead.tags or []), description=lead.description, custom=dict(lead.custom or {}), source_lead_id=lead.id,
                      last_contacted_at=lead.last_contacted_at, other_phones=[lead.alternate_phone] if lead.alternate_phone else [])
    db.session.add(contact)
    db.session.flush()
    deal = None
    if data.create_deal:
        require("deals.create")
        from app.api.v1.deals import create_deal_record

        unit = db.session.get(Unit, lead.unit_id) if lead.unit_id else None
        value = data.deal_value or ((unit.monthly_rent if lead.intent == "rent" else unit.sale_price) if unit else None) or 0
        name = data.deal_name or (f"{lead.name} — {unit.name}" if unit else f"{lead.company_name or lead.name} — New deal")
        deal = create_deal_record(name=name, value=value, unit_id=lead.unit_id, project_id=lead.project_id,
                                  company_id=company.id if company else None, contact_id=contact.id, pipeline_id=data.pipeline_id,
                                  stage_id=data.stage_id, owner_id=lead.owner_id, source=lead.source, lead_id=lead.id,
                                  expected_close_date=data.expected_close_date, lead_score=lead.score)
    lead.status, lead.converted_at = "converted", utcnow()
    lead.converted_contact_id, lead.converted_deal_id = contact.id, deal.id if deal else None
    rescore(lead)
    # Carry the lead's history over to the new contact.
    from app.models import Activity, Call, Email, FileAsset, Meeting, Note, Task

    for model in (Activity, Task, Note, Call, Meeting, Email, FileAsset):
        db.session.query(model).filter(model.lead_id == lead.id, model.contact_id.is_(None)).update(
            {"contact_id": contact.id, **({"company_id": company.id} if company else {})}, synchronize_session=False)
    activities.log_activity("converted", f"Lead converted to contact{' and deal' if deal else ''}", lead_id=lead.id, contact_id=contact.id,
                            company_id=company.id if company else None, deal_id=deal.id if deal else None)
    audit.record("lead.converted", entity_type="lead", entity_id=lead.id, summary=f"Converted lead “{lead.name}”",
                 after={"contact_id": str(contact.id), "deal_id": str(deal.id) if deal else None})
    analytics.track("lead_converted")
    db.session.commit()
    return ok({"lead_id": str(lead.id), "contact_id": str(contact.id), "company_id": str(company.id) if company else None,
               "deal_id": str(deal.id) if deal else None})


@bp.get("/facets")
@protect("leads.read")
def facets():
    q = lead_visibility.apply(db.session.query(Lead.source, func.count()).filter(Lead.workspace_id == g.workspace.id, Lead.deleted_at.is_(None))).group_by(Lead.source).all()
    return ok({"sources": sorted([s for s, _ in q if s])})

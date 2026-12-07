"""Units (flats, shops, villas, plots): CRUD, one-tap status changes with holds, history, and matching buyers."""
from __future__ import annotations

import datetime as dt
import uuid

from flask import Blueprint, g, request
from sqlalchemy import func, literal_column, select

from app.core.auth import protect
from app.core.crud import CrudResource, csv_list
from app.core.errors import bad_request, conflict, forbidden, not_found
from app.core.responses import created, ok
from app.extensions import db
from app.models import Contact, Lead, Project, Tower, Unit, UnitEvent, UnitRemark
from app.models.base import utcnow
from app.schemas.common import parse
from app.schemas.realestate import StatusIn, UnitIn, UnitPatchIn, UnitRemarkIn
from app.services import audit, custom_fields, inventory, lead_visibility, places, project_access

bp = Blueprint("units", __name__, url_prefix="/api/v1/units")

SEARCH = literal_column("(coalesce(units.number,'') || ' ' || coalesce(units.bhk,''))")


class UnitResource(CrudResource):
    name, entity_type, model = "units", "unit", Unit
    create_schema, patch_schema = UnitIn, UnitPatchIn
    owner_field = None
    search_cols = [SEARCH]
    sort_fields = {"created_at": Unit.created_at, "number": Unit.number, "floor": Unit.floor, "sale_price": Unit.sale_price,
                   "monthly_rent": Unit.monthly_rent, "area_sqft": Unit.area_sqft, "status": Unit.status, "status_changed_at": Unit.status_changed_at, "follow_up_at": Unit.follow_up_at,
                   # the Inventory page lists flats from every project: project, then tower, then floor
                   "project": select(Project.name).where(Project.id == Unit.project_id).scalar_subquery(),
                   "tower": select(Tower.position).where(Tower.id == Unit.tower_id).scalar_subquery()}
    default_sort = "floor,number"
    filters = {
        "project_id": ("in", Unit.project_id), "tower_id": ("in", Unit.tower_id), "status": ("in", Unit.status), "bhk": ("in", Unit.bhk),
        "kind": ("in", Unit.kind), "floor": ("in", Unit.floor), "facing": ("in", Unit.facing), "sale_price": ("num", Unit.sale_price),
        "monthly_rent": ("num", Unit.monthly_rent), "area_sqft": ("num", Unit.area_sqft), "owner_contact_id": ("in", Unit.owner_contact_id),
        "tags": ("array", Unit.tags), "is_approved": ("bool", Unit.is_approved), "assigned_to_id": ("in", Unit.assigned_to_id),
        "follow_up_at": ("date", Unit.follow_up_at),
    }
    refs = {"owner_contact_id": Contact}
    custom_fields = True  # the owner's own flat fields (Settings > Custom fields > Flats); the export gets a column each
    bulk_fields = {"status"}
    export_columns = [("Project", lambda o: o._project), ("Tower", lambda o: o._tower), ("Unit number", lambda o: o.number), ("Floor", lambda o: o.floor),
                      ("Type", lambda o: o.kind), ("Size (BHK)", lambda o: o.bhk), ("Area (sq ft)", lambda o: o.area_sqft), ("Facing", lambda o: o.facing),
                      ("Status", lambda o: o.status), ("Sale price", lambda o: o.sale_price), ("Monthly rent", lambda o: o.monthly_rent),
                      ("Flat owner", lambda o: o._people.get(o.owner_contact_id)), ("Owner phone", lambda o: o._phones.get(o.owner_contact_id)),
                      ("Owner email", lambda o: o._emails.get(o.owner_contact_id)), ("Buyer / tenant", lambda o: o._people.get(o.occupant_contact_id)),
                      ("Assigned to", lambda o: o._team.get(o.assigned_to_id)), ("Next follow-up", lambda o: o.follow_up_at.isoformat() if o.follow_up_at else ""),
                      ("Visible in inventory", lambda o: "Yes" if o.is_approved else "No"),
                      ("Project type", lambda o: o._place.get("kind")), ("Project stage", lambda o: o._place.get("stage")), ("City", lambda o: o._place.get("city")),
                      ("Region", lambda o: o._place.get("region")), ("Sector", lambda o: o._place.get("sector")),
                      ("On hold until", (lambda o: o.hold_until.isoformat() if o.hold_until else "")), ("Tags", lambda o: o.tags), ("Notes", lambda o: o.notes),
                      ("Status changed on", (lambda o: o.status_changed_at.isoformat() if o.status_changed_at else "")), ("Created", lambda o: o.created_at.isoformat())]

    phone_columns = ("Owner phone",)

    def export_prepare(self, rows):
        towers = dict(db.session.query(Tower.id, Tower.name).filter(Tower.id.in_({o.tower_id for o in rows})).all()) if rows else {}
        projects = dict(db.session.query(Project.id, Project.name).filter(Project.id.in_({o.project_id for o in rows})).all()) if rows else {}
        people = {k: v["name"] for k, v in inventory.people({c for o in rows for c in (o.owner_contact_id, o.occupant_contact_id)}).items()}
        owners = {r.id: r for r in db.session.query(Contact.id, Contact.phone, Contact.email).filter(Contact.id.in_({o.owner_contact_id for o in rows if o.owner_contact_id})).all()} if rows else {}
        phones, emails = {k: r.phone for k, r in owners.items()}, {k: r.email for k, r in owners.items()}
        team = inventory.user_names({o.assigned_to_id for o in rows})
        place = {r.id: {"kind": r.kind, "stage": r.stage, "city": r.city, "region": r.region, "sector": r.sector} for r in db.session.query(
            Project.id, Project.kind, Project.stage, Project.city, Project.region, Project.sector).filter(Project.id.in_({o.project_id for o in rows})).all()} if rows else {}
        for o in rows:
            o._tower, o._project, o._people = towers.get(o.tower_id), projects.get(o.project_id), people
            o._phones, o._emails, o._team, o._place = phones, emails, team, place.get(o.project_id, {})

    def label(self, o):
        return o.name

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        if not objs:
            return out
        tower_ids, project_ids = {o.tower_id for o in objs}, {o.project_id for o in objs}
        towers = dict(db.session.query(Tower.id, Tower.name).filter(Tower.id.in_(tower_ids)).all())
        projects = {r.id: r for r in db.session.query(Project.id, Project.name, Project.city, Project.locality, Project.sector).filter(Project.id.in_(project_ids)).all()}
        contacts = inventory.people({c for o in objs for c in (o.owner_contact_id, o.occupant_contact_id)})
        leads = {r.id: f"{r.first_name} {r.last_name or ''}".strip() for r in lead_visibility.apply(db.session.query(Lead.id, Lead.first_name, Lead.last_name)).filter(
            Lead.id.in_({o.hold_lead_id for o in objs if o.hold_lead_id})).all()} if any(o.hold_lead_id for o in objs) else {}
        users = inventory.user_names({o.held_by for o in objs} | {o.assigned_to_id for o in objs})
        now = utcnow()
        custom = {c["key"]: c for c in inventory.flat_statuses()}
        for d, o in zip(out, objs):
            d["name"] = o.name
            d["tower_name"], p = towers.get(o.tower_id), projects.get(o.project_id)
            d["project_name"], d["project_city"] = (p.name, p.city) if p else (None, None)
            d["project_where"] = _where(p) if p else None
            d["floor_label"] = inventory.floor_label(o.floor)
            d["label"] = f"{o.number} · {d['tower_name']} · {d['project_name']}"
            d["owner_contact"], d["occupant_contact"] = contacts.get(o.owner_contact_id), contacts.get(o.occupant_contact_id)
            d["hold_lead"] = {"id": str(o.hold_lead_id), "name": leads.get(o.hold_lead_id)} if o.hold_lead_id else None
            d["held_by_name"] = users.get(o.held_by)
            d["assigned_to_name"] = users.get(o.assigned_to_id)
            c = custom.get(o.custom_status)
            d["status_label"], d["status_color"] = (c["label"], c["color"]) if c else (None, None)
            d["days_in_status"] = (now - o.status_changed_at).days if o.status_changed_at else None
            # A flat of a project not assigned to this rep: shown on the Inventory, but nothing on it can be changed.
            d["read_only"] = not project_access.can_edit_unit(o)
            m = getattr(o, "_match", None)
            if m:
                d["match"] = m
        return out

    def extra_filters(self, q):
        sel = places.chosen()
        if sel:
            q = q.where(Unit.project_id.in_(places.matching_projects(sel)))
        kind = (request.args.get("bhk_type") or "").strip()[:40]  # "3 BHK" also finds "3BHK" and "3 BHK + study"
        if kind:
            q = q.where(Unit.bhk.op("~*")(inventory.bhk_regex(kind)))
        # The Inventory page's Filters: the project's stage, type and custom fields, a floor range, and how long a flat has sat in its status.
        project = [Project.stage.in_(v) for v in [csv_list("project_stage")] if v] + [Project.kind.in_(v) for v in [csv_list("project_kind")] if v]
        project += custom_fields.filter_conditions(g.workspace.id, "project", Project.custom, request.args)
        for cond in custom_fields.filter_conditions(g.workspace.id, "unit", Unit.custom, request.args, "ucf_"):
            q = q.where(cond)
        if project:
            q = q.where(Unit.project_id.in_(select(Project.id).where(Project.workspace_id == g.workspace.id, *project)))
        for suffix, op in (("_min", lambda c, v: c >= v), ("_max", lambda c, v: c <= v)):
            v = request.args.get("floor" + suffix)
            if v not in (None, ""):
                try:
                    q = q.where(op(Unit.floor, int(v)))
                except ValueError:
                    raise bad_request(f"Invalid number for floor{suffix}")
        days = request.args.get("status_days_min")
        if days not in (None, ""):
            try:
                q = q.where(Unit.status_changed_at <= utcnow() - dt.timedelta(days=max(0, min(int(days), 3650))))
            except ValueError:
                raise bad_request("Invalid number for status_days_min")
        return q

    def list(self):
        if inventory.release_expired_holds(g.workspace.id):
            db.session.commit()
        return super().list()

    def _tower_of(self, tower_id) -> Tower:
        t = db.session.query(Tower).filter(Tower.id == tower_id, Tower.workspace_id == g.workspace.id).one_or_none()
        if t is None:
            raise not_found("Tower")
        return t

    def _unique(self, tower_id, number, exclude=None):
        q = db.session.query(Unit.id).filter(Unit.tower_id == tower_id, Unit.number == number, Unit.deleted_at.is_(None))
        if exclude:
            q = q.filter(Unit.id != exclude)
        if q.first():
            raise conflict(f"Unit {number} already exists in this tower")

    def _guard_approval(self, data: dict) -> None:
        if "is_approved" in data and not inventory.can_approve() and data["is_approved"] is not True:
            raise forbidden("Only the owner can hide or approve flats.")

    def prepare_create(self, data):
        self._guard_approval(data)
        t = self._tower_of(data["tower_id"])
        project_access.ensure_project_editable(t.project_id)
        self._unique(t.id, data["number"])
        inventory.free_number(t.id, data["number"])
        data["project_id"] = t.project_id
        data["position"] = (db.session.query(func.coalesce(func.max(Unit.position), 0)).filter(Unit.tower_id == t.id, Unit.floor == data["floor"]).scalar() or 0) + 1
        data["status_changed_at"] = utcnow()
        g.unit_status = data.pop("status", "vacant")  # applied after insert so holds/history stay consistent
        return data

    def after_create(self, u, data):
        inventory.log_event(u, "created", to_status="vacant")
        st = g.pop("unit_status", "vacant")
        if st != "vacant":
            inventory.apply_status(u, st, note="Created")
        u.custom = custom_fields.prune_unit(g.workspace.id, u.custom, u.kind, u.bhk)
        custom_fields.fill_size_defaults(db.session.get(Project, u.project_id), [u])

    def before_delete(self, unit):
        project_access.ensure_unit_editable(unit)
        if unit.status not in inventory.REMOVABLE:
            label = inventory.STATUSES[unit.status]["label"].lower()
            raise conflict(f"{unit.name} is {label}. Make it vacant or for sale before removing it from the floor.")

    def prepare_update(self, unit, changes):
        project_access.ensure_unit_editable(unit)
        if "is_approved" in changes and changes["is_approved"] != unit.is_approved and not inventory.can_approve():
            raise forbidden("Only the owner can approve or hide flats.")
        if "number" in changes and changes["number"] != unit.number:
            self._unique(unit.tower_id, changes["number"], unit.id)
            inventory.free_number(unit.tower_id, changes["number"])
        g.unit_status = changes.pop("status", None)
        g.unit_custom_in = dict(changes.get("custom") or {})  # what Edit details sent, before it's merged
        if changes.get("follow_up_at") is not None:  # a date: the reminder is 9 AM that day in the workspace time zone
            v = changes["follow_up_at"]
            if isinstance(v, dt.datetime):
                from zoneinfo import ZoneInfo
                v = v.astimezone(ZoneInfo(g.workspace.timezone or "Asia/Kolkata")).date() if v.tzinfo else v.date()
            changes["follow_up_at"] = inventory.follow_up_due(v)
        return changes

    def after_update(self, unit, before, changes):
        if "custom" in changes or "bhk" in changes or "kind" in changes:  # a changed size or type drops answers that no longer apply
            unit.custom = custom_fields.prune_unit(g.workspace.id, unit.custom, unit.kind, unit.bhk)
            project = db.session.get(Project, unit.project_id)
            if "bhk" in changes or "kind" in changes:  # hand-set answers for fields the flat no longer has are forgotten
                unit.custom_manual = [k for k in (unit.custom_manual or []) if k in (unit.custom or {})]
            custom_fields.mark_manual(unit, project, g.pop("unit_custom_in", {}))
            custom_fields.fill_size_defaults(project, [unit])  # a flat that became 3 BHK gets 3 BHK's defaults where it has no answer
        st = g.pop("unit_status", None)
        if st and st != unit.status:
            inventory.apply_status(unit, st)
        if "follow_up_at" in changes or "assigned_to_id" in changes:
            inventory.sync_follow_up_task(unit)
        db.session.flush()
        inventory.log_edit(unit, before)  # every changed field, old -> new, in the flat's History (follow-up date included)


    def bulk(self):
        # Tags are changed in bulk without prepare_update: check every picked flat first.
        if project_access.limited_user():
            raw = (request.get_json(silent=True) or {}).get("ids") or []
            try:
                ids = [uuid.UUID(str(i)) for i in raw] if isinstance(raw, list) else []
            except ValueError:
                ids = []
            for u in db.session.query(Unit).filter(Unit.workspace_id == g.workspace.id, Unit.id.in_(ids[:500])):
                project_access.ensure_unit_editable(u)
        return super().bulk()


def _where(p) -> str:
    """'Sector 67, Golf Course Ext. Road, Gurgaon', with a name typed twice shown once."""
    parts: list[str] = []
    for x in (p.sector, p.locality, p.city):
        if x and x.lower() not in {y.lower() for y in parts}:
            parts.append(x)
    return ", ".join(parts)


unit_res = UnitResource()
unit_res.register(bp)


@bp.post("/<uuid:ident>/status")
@protect("units.update")
def set_status(ident):
    u = unit_res.get_or_404(ident)
    project_access.ensure_unit_editable(u)
    d = parse(StatusIn)
    before = u.status
    if d.contact_id and not db.session.query(Contact.id).filter(Contact.id == d.contact_id, Contact.workspace_id == g.workspace.id).first():
        raise not_found("Contact")
    if d.lead_id and not db.session.query(Lead.id).filter(Lead.id == d.lead_id, Lead.workspace_id == g.workspace.id).first():
        raise not_found("Lead")
    lead_visibility.ensure_visible(d.lead_id)
    inventory.apply_status(u, d.status, note=d.note, lead_id=d.lead_id, contact_id=d.contact_id, hold_hours=d.hold_hours)
    audit.record("unit.status_changed", entity_type="unit", entity_id=u.id, summary=f"{u.name}: {before} → {u.status}", before={"status": before}, after={"status": u.status})
    db.session.commit()
    return ok(unit_res.serialize(u))


@bp.get("/<uuid:ident>/history")
@protect("units.read")
def history(ident):
    """The flat's History, newest first, 30 at a time (`?page=2` for older entries). Same paging as remarks."""
    u = unit_res.get_or_404(ident)
    page = max(1, request.args.get("page", 1, type=int) or 1)
    per = 30
    q = db.session.query(UnitEvent).filter(UnitEvent.unit_id == u.id)
    rows = q.order_by(UnitEvent.created_at.desc(), UnitEvent.id.desc()).offset((page - 1) * per).limit(per + 1).all()
    names = inventory.user_names({r.user_id for r in rows})
    mine = {c["key"]: c for c in inventory.flat_statuses()}
    return ok([_event_dict(r, names, mine) for r in rows[:per]], {"page": page, "has_more": len(rows) > per, "total": q.count()})


def _custom_look(key: str | None, mine: dict) -> tuple[str | None, str | None]:
    """The owner's name and colour for one of their statuses; a status they later removed still reads sensibly."""
    if not key:
        return None, None
    c = mine.get(key)
    return (c["label"], c.get("color")) if c else (key.removeprefix("c_").replace("_", " ").capitalize(), None)


def _event_dict(r: UnitEvent, names: dict, mine: dict) -> dict:
    fl, fc = _custom_look(r.from_custom, mine)
    tl, tc = _custom_look(r.to_custom, mine)
    return {**r.to_dict(), "user_name": names.get(r.user_id), "from_label": fl, "from_color": fc, "to_label": tl, "to_color": tc}


def _remark_dict(r: UnitRemark, names: dict) -> dict:
    return {"id": str(r.id), "body": r.body, "created_at": r.created_at.isoformat(), "author_id": str(r.author_id) if r.author_id else None, "author_name": names.get(r.author_id)}


@bp.get("/<uuid:ident>/remarks")
@protect("units.read")
def remarks(ident):
    """Conversation remarks on a flat, newest first. Seeing the flat is enough to read them."""
    u = unit_res.get_or_404(ident)
    page = max(1, request.args.get("page", 1, type=int) or 1)
    per = 20
    rows = (db.session.query(UnitRemark).filter(UnitRemark.unit_id == u.id).order_by(UnitRemark.created_at.desc(), UnitRemark.id.desc())
            .offset((page - 1) * per).limit(per + 1).all())
    total = db.session.query(UnitRemark).filter(UnitRemark.unit_id == u.id).count()  # lets the screen say how many are hidden
    names = inventory.user_names({r.author_id for r in rows})
    return ok([_remark_dict(r, names) for r in rows[:per]], {"page": page, "has_more": len(rows) > per, "total": total})


@bp.post("/<uuid:ident>/remarks")
@protect("units.update")
def add_remark(ident):
    """Add a remark. The time is the server's, so it can't be backdated. Remarks are add-only."""
    u = unit_res.get_or_404(ident)
    project_access.ensure_unit_editable(u)
    d = parse(UnitRemarkIn)
    body = d.body.strip()
    if not body:
        raise bad_request("Write something first")
    r = UnitRemark(workspace_id=g.workspace.id, unit_id=u.id, author_id=g.user.id, body=body)
    db.session.add(r)
    inventory.log_event(u, "remark", note=body)  # History shows that a remark was added, and its first 500 characters
    db.session.commit()
    db.session.refresh(r)
    return created(_remark_dict(r, inventory.user_names({g.user.id})))


@bp.get("/<uuid:ident>/matches")
@protect("units.read")
def matches(ident):
    """Open leads whose requirement fits this unit (intent, BHK, budget)."""
    u = unit_res.get_or_404(ident)
    return ok(inventory.matching_leads(u))


@bp.get("/<uuid:ident>/documents")
@protect("units.read")
def documents(ident):
    """Brochures, floor plans and price lists for this unit, plus the ones shared by its whole project."""
    from app.services import whatsapp

    u = unit_res.get_or_404(ident)
    return ok([{**f.to_dict(), "scope": "unit" if f.unit_id else "project"} for f in whatsapp.unit_documents(u)])


@bp.get("/meta")
@protect("units.read")
def meta():
    return ok({"statuses": inventory.STATUSES, "available": list(inventory.AVAILABLE)})

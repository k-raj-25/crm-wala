"""Spreadsheet import for flats (units) and rental agreements. Same steps as the other imports: check every row, show the problems,
then write the good rows in one go. A flat is found by project + tower + unit number; a bad row never blocks the good ones."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from flask import g
from pydantic import ValidationError

from app.core.errors import ApiError
from app.extensions import db
from app.models import Activity, Project, RentalAgreement, Tower, Unit
from app.models.base import utcnow
from app.schemas.realestate import UnitIn
from app.services import import_utils as iu
from app.services import inventory, rentals

MAX_UNITS = 5000

FIELDS = {
    "units": [
        {"key": "project", "label": "Project", "required": True, "hint": "A project already in your CRM"},
        {"key": "tower", "label": "Tower", "hint": "Needed when the project has more than one tower"},
        {"key": "number", "label": "Unit number", "required": True, "hint": "e.g. 1204. Must be new in that tower"},
        {"key": "floor", "label": "Floor", "hint": "0 or G for ground. Blank: worked out from the number (1204 is floor 12)"},
        {"key": "kind", "label": "Type", "hint": "apartment, villa, shop, office, plot"}, {"key": "bhk", "label": "Size (BHK)", "hint": "e.g. 3 BHK"},
        {"key": "area_sqft", "label": "Area (sq ft)"}, {"key": "facing", "label": "Facing", "hint": "e.g. East, Park facing"},
        {"key": "status", "label": "Status", "hint": "vacant, for sale, for rent, booked, sold, rented, self occupied"},
        {"key": "sale_price", "label": "Sale price", "hint": "e.g. 1.2 Cr or 12000000"}, {"key": "monthly_rent", "label": "Monthly rent"},
        {"key": "notes", "label": "Notes"}, {"key": "tags", "label": "Tags", "hint": "Comma separated"},
    ],
    "rentals": [
        {"key": "property_label", "label": "Property", "hint": "e.g. 1204 · Tower B · Green Valley. Blank: taken from the flat"},
        {"key": "project", "label": "Project", "hint": "With Unit number, links the flat"}, {"key": "tower", "label": "Tower"},
        {"key": "number", "label": "Unit number", "hint": "A flat already in your CRM"},
        {"key": "tenant_name", "label": "Tenant name", "required": True}, {"key": "landlord_name", "label": "Landlord name"},
        {"key": "monthly_rent", "label": "Monthly rent"}, {"key": "deposit", "label": "Deposit"},
        {"key": "start_date", "label": "Start date", "hint": "2026-04-01 or 01/04/2026"},
        {"key": "end_date", "label": "End date", "required": True, "hint": "Reminders are counted from this day"},
        {"key": "owner", "label": "Owner", "hint": "Who looks after the renewal: a team member's email or name. Blank: you"},
        {"key": "renewal_status", "label": "Renewal status", "hint": "Not decided, or Not renewing (use this for agreements that already ended)"},
        {"key": "renewal_note", "label": "Renewal note"}, {"key": "notes", "label": "Notes"},
    ],
}
REQUIRED = {"units": [("project",), ("number",)], "rentals": [("tenant_name",), ("end_date",)]}
ALIASES = {
    "project": ["project name", "society", "society name", "building", "building name"], "tower": ["tower name", "block", "wing", "building tower"],
    "number": ["unit", "unit no", "unit number", "flat", "flat no", "flat number", "apartment", "apartment no", "house no", "shop no", "unit id"],
    "floor": ["floor no", "floor number", "level"], "kind": ["type", "unit type", "property type", "category"],
    "bhk": ["bhk", "configuration", "config", "flat type", "size"], "area_sqft": ["area", "area sqft", "area sq ft", "sqft", "sq ft", "carpet area", "super area", "size sqft", "built up area"],
    "facing": ["direction", "view"], "status": ["availability", "unit status", "inventory status"], "sale_price": ["price", "sale price", "selling price", "ask price", "asking price", "cost", "total price"],
    "monthly_rent": ["rent", "rent per month", "monthly rental", "expected rent"], "notes": ["note", "remarks", "comments", "description"], "tags": ["labels", "tag"],
    "property_label": ["property name", "flat", "address", "premises", "unit label"], "tenant_name": ["tenant", "renter", "lessee", "tenant name", "occupant"],
    "landlord_name": ["landlord", "lessor", "owner name", "flat owner"], "deposit": ["security deposit", "security", "advance"],
    "start_date": ["start", "from", "agreement start", "lease start", "commencement date"], "end_date": ["end", "to", "expiry", "expiry date", "agreement end", "lease end", "valid till"],
    "owner": ["owner email", "assigned to", "assignee", "agent", "handled by", "responsible", "relationship manager"],
    "renewal_status": ["status", "renewal", "renewal state"], "renewal_note": ["renewal notes"],
}
KINDS = {"apartment": "apartment", "apartments": "apartment", "flat": "apartment", "flats": "apartment", "residential": "apartment", "house": "villa", "villa": "villa",
         "villas": "villa", "bungalow": "villa", "row house": "villa", "shop": "shop", "shops": "shop", "retail": "shop", "showroom": "shop", "office": "office", "offices": "office",
         "commercial": "office", "plot": "plot", "plots": "plot", "land": "plot"}
STATUS_WORDS = {"vacant": "vacant", "available": "vacant", "empty": "vacant", "unsold": "vacant", "for sale": "for_sale", "sale": "for_sale", "resale": "for_sale",
                "for rent": "for_rent", "rent": "for_rent", "to let": "for_rent", "booked": "booked", "blocked": "booked", "sold": "sold",
                "rented": "rented", "let": "rented", "on rent": "rented", "self occupied": "self_occupied", "self occupied owner": "self_occupied", "owner occupied": "self_occupied"}
RENEWAL = {"": "pending", "pending": "pending", "not decided": "pending", "undecided": "pending", "open": "pending",
           "not renewing": "not_renewing", "not_renewing": "not_renewing", "no": "not_renewing", "closed": "not_renewing", "ended": "not_renewing", "vacated": "not_renewing"}


def _key(v: str) -> str:
    return re.sub(r"[\s_\-]+", " ", v.lower()).strip()


def _rows(mapping: dict[str, str], rows: list[dict]):
    for i, raw in enumerate(rows):
        d: dict[str, Any] = {}
        for field, header in mapping.items():
            v = iu.clean_cell(raw.get(header))
            if v is None or (isinstance(v, str) and not v.strip()):
                continue
            d[field] = v.strip() if isinstance(v, str) else v
        yield i, d


class _Towers:
    """Projects, their towers and the flats already there, read once."""

    def __init__(self) -> None:
        ws = g.workspace.id
        self.lk = iu.Lookups()
        self.towers: dict[Any, dict[str, Tower]] = {}
        for t in db.session.query(Tower).filter(Tower.workspace_id == ws).order_by(Tower.position):
            self.towers.setdefault(t.project_id, {})[t.name.strip().lower()] = t
        self.units: dict[tuple, Any] = {}
        for tid, number, uid in db.session.query(Unit.tower_id, Unit.number, Unit.id).filter(Unit.workspace_id == ws, Unit.deleted_at.is_(None)):
            self.units[(tid, number.lower())] = uid

    def tower(self, project_id, name: str | None) -> Tower:
        ts = self.towers.get(project_id, {})
        if not ts:
            raise ValueError("This project has no towers yet. Add one on the project page first")
        if name:
            t = ts.get(name.strip().lower())
            if t is None:
                raise ValueError(f"No tower called “{name}” in this project. Its towers: {', '.join(x.name for x in ts.values())}")
            return t
        if len(ts) > 1:
            raise ValueError(f"Which tower? This project has {', '.join(x.name for x in ts.values())}")
        return next(iter(ts.values()))


def _money(v: str, what: str) -> float:
    n = iu.money(str(v))
    if n is None or n < 0:
        raise ValueError(f"{what} must be an amount, e.g. 1.2 Cr or 12000000")
    return n


def _unit(ctx: _Towers, d: dict[str, Any], errors: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        project_id = ctx.lk.project(d["project"]) if d.get("project") else None
    except ValueError as e:
        errors["project"], project_id = str(e), None
    if project_id is None:
        errors.setdefault("project", "Project is required")
    tower = None
    if project_id is not None:
        try:
            tower = ctx.tower(project_id, d.get("tower"))
        except ValueError as e:
            errors["tower"] = str(e)
    number = str(d.get("number", "")).strip()
    if not number:
        errors["number"] = "Unit number is required"
    elif len(number) > 20:
        errors["number"] = "Up to 20 characters"
    if "floor" in d:
        f = str(d["floor"]).strip().lower()
        if f in ("g", "gf", "ground", "ground floor"):
            out["floor"] = 0
        elif re.fullmatch(r"-?\d{1,3}(\.0)?", f):
            out["floor"] = int(float(f))
        else:
            errors["floor"] = "Use a number, or G for the ground floor"
    elif number and re.fullmatch(r"\d{3,6}", number):
        out["floor"] = int(number[:-2])
    else:
        out["floor"] = 0
    if tower is not None and "floor" not in errors and not 0 <= out["floor"] <= tower.floors:
        errors["floor"] = f"{tower.name} has floors 0 to {tower.floors}"
    if d.get("kind"):
        out["kind"] = KINDS.get(_key(d["kind"]))
        if out["kind"] is None:
            errors["kind"] = f"Unknown type “{d['kind']}”. Use apartment, villa, shop, office or plot"
    if d.get("status"):
        out["status"] = STATUS_WORDS.get(_key(d["status"]))
        if out["status"] is None:
            errors["status"] = f"Unknown status “{d['status']}”" + (". Hold a flat from the building view" if _key(d["status"]) in ("on hold", "hold") else "")
    for k, what in (("sale_price", "Sale price"), ("monthly_rent", "Monthly rent")):
        if d.get(k):
            try:
                out[k] = _money(d[k], what)
            except ValueError as e:
                errors[k] = str(e)
    if d.get("area_sqft"):
        a = iu.money(str(d["area_sqft"]).replace(",", ""))
        if a is None or not 0 <= a <= 9999999:
            errors["area_sqft"] = "Area must be a number of square feet"
        else:
            out["area_sqft"] = a
    for k, n in (("bhk", 20), ("facing", 20)):
        if d.get(k):
            out[k] = str(d[k])[:n]
    if d.get("notes"):
        out["notes"] = str(d["notes"])[:5000]
    if d.get("tags"):
        out["tags"] = [t.strip()[:40] for t in re.split(r"[,;|]", str(d["tags"])) if t.strip()][:25]
    if tower is not None and not errors:
        try:
            UnitIn.model_validate({**{k: v for k, v in out.items() if k != "status"}, "number": number, "tower_id": tower.id})  # same limits as adding one flat by hand
        except ValidationError as e:
            for err in e.errors():
                errors.setdefault(str(err["loc"][0]) if err["loc"] else "_", err["msg"].removeprefix("Value error, "))
    out.update(number=number, _project_id=project_id, _tower=tower)
    return out


def _rental(ctx: _Towers, d: dict[str, Any], errors: dict[str, str], scope) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, n in (("property_label", 200), ("tenant_name", 160), ("landlord_name", 160), ("renewal_note", 300), ("notes", 4000)):
        if d.get(k):
            out[k] = str(d[k])[:n]
    for k, what in (("monthly_rent", "Monthly rent"), ("deposit", "Deposit")):
        if d.get(k):
            try:
                out[k] = _money(d[k], what)
            except ValueError as e:
                errors[k] = str(e)
    for k in ("start_date", "end_date"):
        if d.get(k):
            try:
                out[k] = iu.when(str(d[k]), date_only=True)
            except ValueError as e:
                errors[k] = str(e)
    if "end_date" not in out and "end_date" not in errors:
        errors["end_date"] = "End date is required"
    if "tenant_name" not in out:
        errors["tenant_name"] = "Tenant name is required"
    if out.get("start_date") and out.get("end_date") and out["end_date"] <= out["start_date"]:
        errors["end_date"] = "The end date has to be after the start date"
    if d.get("owner"):
        try:
            out["owner_id"] = ctx.lk.owner(d["owner"])
        except ValueError as e:
            errors["owner"] = str(e)
    status = RENEWAL.get(_key(d.get("renewal_status", "")))
    if status is None:
        errors["renewal_status"] = "Use Not decided or Not renewing (a renewal is made from the agreement itself)"
    out["_status"] = status or "pending"
    if d.get("number"):
        try:
            pid = ctx.lk.project(d["project"]) if d.get("project") else None
            if pid is None:
                raise ValueError("Add the Project too, so the flat can be found")
            tower = ctx.tower(pid, d.get("tower"))
            uid = ctx.units.get((tower.id, str(d["number"]).strip().lower()))
            if uid is None:
                raise ValueError(f"No flat {d['number']} in {tower.name}. Add it first or leave Unit number blank")
            out["unit_id"] = uid
        except ValueError as e:
            errors["number"] = str(e)
    if out.get("owner_id") is not None and scope is not None and out["owner_id"] not in scope:
        errors["owner"] = "You can only give agreements to yourself or the people who report to you"
    return out


def _check(entity: str, mapping: dict[str, str], rows: list[dict]):
    ctx = _Towers()
    scope = rentals.scope(g.member, g.permissions) if entity == "rentals" else None
    existing: set = set()
    if entity == "rentals":
        existing = {(r.tenant_name.lower(), r.end_date.isoformat(), (r.property_label or "").lower()) for r in db.session.query(RentalAgreement).filter(
            RentalAgreement.workspace_id == g.workspace.id, RentalAgreement.deleted_at.is_(None))}
    errors: list[dict] = []
    good: list[tuple[int, dict]] = []
    dups: set[int] = set()
    seen: set = set()
    for i, d in _rows(mapping, rows):
        row_errors: dict[str, str] = {}
        out = _unit(ctx, d, row_errors) if entity == "units" else _rental(ctx, d, row_errors, scope)
        for field, msg in row_errors.items():
            errors.append({"row": i, "field": field, "message": msg, "value": d.get(field)})
        if row_errors:
            continue
        if entity == "units":
            key = (out["_tower"].id, out["number"].lower())
            dup = key in ctx.units or key in seen
            msg, field = f"Flat {out['number']} is already in {out['_tower'].name} (or earlier in this file)", "number"
        else:
            key = (out["tenant_name"].lower(), out["end_date"], (out.get("property_label") or "").lower())
            dup = key in existing or key in seen
            msg, field = "An agreement for this tenant, property and end date is already in your CRM (or earlier in this file)", "tenant_name"
        seen.add(key)
        if dup:
            dups.add(i)
            errors.append({"row": i, "field": field, "message": msg, "severity": "warning", "value": d.get(field)})
        good.append((i, out))
    errors.sort(key=lambda e: e["row"])
    return errors, good, dups


def validate(entity: str, mapping: dict[str, str], rows: list[dict]) -> dict:
    errors, good, _ = _check(entity, mapping, rows)
    return {"total": len(rows), "valid": len(good), "errors": errors}


def commit(entity: str, mapping: dict[str, str], rows: list[dict], *, skip_duplicates: bool = True) -> dict:
    errors, good, dups = _check(entity, mapping, rows)
    result = {"total": len(rows), "valid": len(good), "errors": errors}
    todo = [(i, o) for i, o in good if not (skip_duplicates and i in dups)]
    ws, now = g.workspace.id, utcnow()
    if entity == "units":
        if len(todo) > MAX_UNITS:
            raise ApiError(422, "too_many_units", f"Import up to {MAX_UNITS:,} flats at a time.")
        next_pos: dict[tuple, int] = {}
        for _, o in todo:
            t, floor = o["_tower"], o["floor"]
            if (t.id, floor) not in next_pos:
                next_pos[(t.id, floor)] = (db.session.query(db.func.coalesce(db.func.max(Unit.position), 0)).filter(Unit.tower_id == t.id, Unit.floor == floor).scalar() or 0)
            next_pos[(t.id, floor)] += 1
            data = {k: v for k, v in o.items() if not k.startswith("_") and k != "status"}
            status = o.get("status", "vacant")
            inventory.free_number(t.id, o["number"])
            u = Unit(workspace_id=ws, project_id=t.project_id, tower_id=t.id, position=next_pos[(t.id, floor)], status=status, status_changed_at=now, **data)
            db.session.add(u)
            db.session.flush()
            inventory.log_event(u, "created", to_status=status, note="Imported from a spreadsheet")
        if todo:
            db.session.add(Activity(workspace_id=ws, type="created", title=f"{len(todo)} flats imported from a spreadsheet", user_id=g.user.id, occurred_at=now))
    else:
        for _, o in todo:
            data = {k: v for k, v in o.items() if not k.startswith("_")}
            for k in ("start_date", "end_date"):
                if k in data:
                    data[k] = dt.date.fromisoformat(data[k])
            data["owner_id"] = data.get("owner_id") or g.user.id
            ag = RentalAgreement(workspace_id=ws, created_by=g.user.id)
            rentals.apply(ag, g.workspace, data)
            db.session.add(ag)
            db.session.flush()
            if o["_status"] == "not_renewing":
                rentals.decide(ag, "not_renewing", g.user.id, data.get("renewal_note"))
    result.update(created=len(todo), skipped=len(rows) - len(todo))
    return result


def examples(entity: str, project_name: str) -> list[dict]:
    """Three example rows for the sample file. Uses a real project and tower of this workspace when there is one."""
    p = db.session.query(Project).filter(Project.workspace_id == g.workspace.id, Project.name == project_name, Project.deleted_at.is_(None)).first()
    t = db.session.query(Tower).filter(Tower.project_id == p.id).order_by(Tower.position).first() if p else None
    tower, top = (t.name, t.floors) if t else ("Tower A", 12)
    top = max(1, min(top, 12))  # a floor the tower really has
    me = g.user.email
    if entity == "units":
        return [
            {"project": project_name, "tower": tower, "number": f"{top}09", "floor": str(top), "kind": "apartment", "bhk": "3 BHK", "area_sqft": "1650", "facing": "East",
             "status": "for sale", "sale_price": "1.2 Cr", "monthly_rent": "", "notes": "Corner flat, park view", "tags": "premium"},
            {"project": project_name, "tower": tower, "number": f"{top}10", "floor": "", "kind": "apartment", "bhk": "2 BHK", "area_sqft": "1200", "facing": "North",
             "status": "for rent", "sale_price": "", "monthly_rent": "35000", "notes": "", "tags": ""},
            {"project": project_name, "tower": tower, "number": "009", "floor": "G", "kind": "shop", "bhk": "", "area_sqft": "400", "facing": "Main road",
             "status": "vacant", "sale_price": "9500000", "monthly_rent": "", "notes": "Ground-floor retail", "tags": "commercial"},
        ]
    real = db.session.query(Unit.number, Tower.name, Project.name).join(Tower, Tower.id == Unit.tower_id).join(Project, Project.id == Unit.project_id).filter(
        Unit.workspace_id == g.workspace.id, Unit.deleted_at.is_(None)).order_by(Unit.created_at).first()
    link = {"property_label": "", "project": real[2], "tower": real[1], "number": real[0]} if real else {"property_label": "1204 · Tower B · Green Valley", "project": "", "tower": "", "number": ""}
    return [
        {**link, "tenant_name": "Neha Kapoor", "landlord_name": "Rohan Mehta", "monthly_rent": "35000", "deposit": "105000",
         "start_date": "2026-04-01", "end_date": "2027-02-28", "owner": me, "renewal_status": "Not decided", "renewal_note": "", "notes": "11-month agreement, police verification done"},
        {"property_label": "Shop 4, Baner Road", "project": "", "tower": "", "number": "", "tenant_name": "Fresh Bakes Pvt Ltd", "landlord_name": "Sneha Kulkarni", "monthly_rent": "60000",
         "deposit": "360000", "start_date": "01/01/2026", "end_date": "31/12/2026", "owner": "", "renewal_status": "", "renewal_note": "", "notes": "Annual escalation 5%"},
        {"property_label": "Flat 302, Sunrise Apartments", "project": "", "tower": "", "number": "", "tenant_name": "Arjun Nair", "landlord_name": "Imran Shaikh", "monthly_rent": "22000",
         "deposit": "66000", "start_date": "2025-01-01", "end_date": "2025-11-30", "owner": "", "renewal_status": "Not renewing", "renewal_note": "Tenant moved out", "notes": ""},
    ]

"""Spreadsheet import for flats (units) and rental agreements. Same steps as the other imports: check every row, show the problems,
then write the good rows in one go. A flat is found by project + tower + unit number; a bad row never blocks the good ones."""
from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Any
from zoneinfo import ZoneInfo

from flask import g
from pydantic import ValidationError

from app.core.errors import ApiError
from app.extensions import db
from app.models import Activity, Contact, Project, RentalAgreement, Tower, Unit, UnitEvent
from app.models.base import utcnow
from app.schemas.realestate import UnitIn
from app.services import import_utils as iu
from app.services.usage import check_limit
from app.services import inventory, lead_dedupe, owner_parse, places, privacy, project_import, rentals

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
        {"key": "owner_name", "label": "Flat owner", "hint": "Added as a contact, or found by phone or email. One owner with many flats stays one contact"},
        {"key": "owner_phone", "label": "Owner phone", "hint": "Several numbers in one cell are fine: the first is used for calls, the rest are kept on the contact"},
        {"key": "owner_email", "label": "Owner email", "hint": "Several emails in one cell are fine"},
        {"key": "assigned_to", "label": "Assigned to", "hint": "The team member looking after this flat: their email or name"},
        {"key": "follow_up_at", "label": "Next follow-up", "hint": "2026-12-31 or 31/12/2026 10:30"},
        {"key": "approved", "label": "Visible in inventory", "hint": "Yes/True shows the flat. No/False hides it from everyone but the owner until the owner approves it. Blank: shown"},
        {"key": "project_kind", "label": "Project type", "hint": "Only when the project is new: residential, commercial, villa, plotted, mixed"},
        {"key": "project_stage", "label": "Project stage", "hint": "Only when the project is new: ready, under construction, upcoming"},
        {"key": "city", "label": "City", "hint": "Only when the project is new"}, {"key": "region", "label": "Region", "hint": "Only when the project is new, e.g. Golf Course Ext. Road"},
        {"key": "sector", "label": "Sector", "hint": "Only when the project is new"},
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
    "number": ["unit", "unit no", "unit number", "unitnumber", "flat", "flat no", "flat number", "apartment", "apartment no", "house no", "shop no", "unit id"],
    "floor": ["floor no", "floor number", "level"], "kind": ["type", "unit type", "property type"],
    "bhk": ["bhk", "typology", "configuration", "config", "flat type", "size"],
    "area_sqft": ["area", "area sqft", "area sq ft", "sqft", "sq ft", "carpet area", "super area", "size sqft", "built up area", "size"],
    "facing": ["direction", "view"], "status": ["availability", "unit status", "inventory status"], "sale_price": ["price", "sale price", "selling price", "ask price", "asking price", "cost", "total price"],
    "monthly_rent": ["rent", "rent per month", "monthly rental", "expected rent"], "notes": ["note", "remarks", "comments", "description"], "tags": ["labels", "tag"],
    "owner_name": ["owner", "owner name", "ownername", "landlord name", "flat owner", "unit owner", "seller", "seller name"],
    "owner_phone": ["owner phone", "owner mobile", "owner number", "mobile numbers", "mobilenumbers", "mobile number", "mobile", "phone", "phone number", "phones", "contact number"],
    "owner_email": ["owner email", "email", "email address", "email id"], "assigned_to": ["assigned to", "assignedto", "assignee", "agent", "handled by", "responsible", "relationship manager"],
    "follow_up_at": ["follow up", "follow up date", "followupdate", "next follow up", "next follow up date", "callback", "next call"],
    "approved": ["approved", "isapproved", "is approved", "visible", "visible in inventory", "show in inventory", "published"],
    "project_kind": ["project type", "project category type", "category", "projectkind", "project kind"], "project_stage": ["project stage", "project category", "projectcategory", "project status", "construction status"],
    "city": ["town", "project city"], "region": ["division", "zone", "micro market", "micromarket", "area zone"], "sector": ["sector", "project sector"],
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
                "rented": "rented", "rental": "for_rent", "let": "rented", "on rent": "rented", "self occupied": "self_occupied", "self occupied owner": "self_occupied", "owner occupied": "self_occupied"}
# A status an owner list uses that the CRM doesn't have: it is added to Settings > Flat statuses by the import (behaving like Vacant), so the words are kept.
AUTO_STATUSES = {"interested in calling": {"key": "c_interested_in_calling", "label": "Interested in calling", "color": "#f59e0b", "base": "vacant"}}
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


class _NewTower:
    """A tower the file asks for that isn't in the CRM yet. It is created with the import, with as many floors as the file's flats need."""

    is_new = True
    floors = 10**6  # no floor limit until it is built

    def __init__(self, project_key, name: str) -> None:
        self.name = name.strip()[:80]
        self.project_id = project_key  # ("new", project name) for a new project, the real project id for an existing one
        self.id = ("new", project_key, self.name.lower())


class _Towers:
    """Projects, their towers and the flats already there, read once. With `create_missing`, projects and towers that aren't there yet are planned
    (and created on commit) instead of being an error."""

    def __init__(self, create_missing: bool = False) -> None:
        ws = g.workspace.id
        self.create_missing = create_missing
        self.lk = iu.Lookups()
        self.towers: dict[Any, dict[str, Tower]] = {}
        for t in db.session.query(Tower).filter(Tower.workspace_id == ws).order_by(Tower.position):
            self.towers.setdefault(t.project_id, {})[t.name.strip().lower()] = t
        self.units: dict[tuple, Any] = {}
        # Flats nobody may see yet (not approved) still hold their number, so they are read too
        for tid, number, uid in db.session.query(Unit.tower_id, Unit.number, Unit.id).filter(Unit.workspace_id == ws, Unit.deleted_at.is_(None)).execution_options(include_hidden=True):
            self.units[(tid, number.lower())] = uid
        self.custom = {_key(c["label"]): c for c in inventory.flat_statuses()}  # statuses the owner made, by name
        self.new_statuses: dict[str, dict] = {}
        self.new_projects: dict[str, dict] = {}  # lower-case name -> what the new project is made from (first row of the file wins)
        self.new_towers: dict[Any, _NewTower] = {}

    def tower(self, project_id, name: str | None):
        ts = self.towers.get(project_id, {})
        if not ts and not self.create_missing:
            raise ValueError("This project has no towers yet. Add one on the project page first")
        if name:
            t = ts.get(name.strip().lower())
            if t is None:
                if not self.create_missing:
                    raise ValueError(f"No tower called “{name}” in this project. Its towers: {', '.join(x.name for x in ts.values())}")
                return self.new_towers.setdefault(("new", project_id, name.strip()[:80].lower()), _NewTower(project_id, name))
            return t
        if len(ts) > 1:
            raise ValueError(f"Which tower? This project has {', '.join(x.name for x in ts.values())}")
        if ts:
            return next(iter(ts.values()))
        return self.new_towers.setdefault(("new", project_id, "tower a"), _NewTower(project_id, "Tower A"))

    def new_project(self, d: dict[str, Any], errors: dict[str, str]):
        """Plan a project the file names but the CRM doesn't have. Returns its key (the lower-case name)."""
        key = " ".join(str(d["project"]).split()).lower()
        plan = {"name": " ".join(str(d["project"]).split())[:160]}
        if d.get("project_kind"):
            plan["kind"] = project_import.KINDS.get(_key(d["project_kind"]))
            if not plan["kind"]:
                errors["project_kind"] = f"Unknown project type “{d['project_kind']}”. Use residential, commercial, villa, plotted or mixed"
        if d.get("project_stage"):
            plan["stage"] = project_import.STAGES.get(_key(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(d["project_stage"]))))
            if not plan["stage"]:
                errors["project_stage"] = f"Unknown project stage “{d['project_stage']}”. Use ready, under construction or upcoming"
        for k in ("city", "region", "sector"):
            if d.get(k):
                plan[k] = places.tidy(str(d[k]))[:120]
        if len(str(d["project"])) > 160:
            errors["project"] = "Up to 160 characters"
        mine = self.new_projects.setdefault(key, plan)
        for k, v in plan.items():  # the first row's details win; later rows only fill blanks
            mine.setdefault(k, v)
        return key


def _money(v: str, what: str) -> float:
    n = iu.money(str(v))
    if n is None or n < 0:
        raise ValueError(f"{what} must be an amount, e.g. 1.2 Cr or 12000000")
    return n


def _unit(ctx: _Towers, d: dict[str, Any], errors: dict[str, str], notices: list[dict]) -> dict[str, Any]:
    from app.services.ai import extract

    out: dict[str, Any] = {}
    project_id, new_key = None, None
    if d.get("project"):
        try:
            project_id = ctx.lk.project(d["project"])
        except ValueError as e:
            if ctx.create_missing:
                new_key = ctx.new_project(d, errors)
            else:
                errors["project"] = str(e)
    else:
        errors["project"] = "Project is required"
    tower = None
    if project_id is not None or new_key is not None:
        try:
            tower = ctx.tower(project_id if project_id is not None else ("new", new_key), d.get("tower"))
        except ValueError as e:
            errors["tower"] = str(e)
    number, label_floor = owner_parse.unit_label(str(d.get("number", "")))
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
    elif label_floor is not None:  # "Floor03,Unit No 301" says it
        out["floor"] = label_floor
    elif number and (m := re.fullmatch(r"[A-Za-z][A-Za-z\-\s]*?\s*-?\s*(\d{3,6})|(\d{3,6})", number)):
        out["floor"] = int((m[1] or m[2])[:-2])
    else:
        out["floor"] = 0
    if tower is not None and "floor" not in errors and not 0 <= out["floor"] <= tower.floors:
        errors["floor"] = f"{tower.name} has floors 0 to {tower.floors}"
    if d.get("kind"):
        out["kind"] = KINDS.get(_key(d["kind"]))
        if out["kind"] is None:
            errors["kind"] = f"Unknown type “{d['kind']}”. Use apartment, villa, shop, office or plot"
    tags: list[str] = []
    notes: list[str] = [str(d["notes"])[:5000]] if d.get("notes") else []
    if d.get("status"):
        word = _key(d["status"])
        made = ctx.custom.get(word) or ctx.new_statuses.get(word) or (AUTO_STATUSES.get(word) if ctx.create_missing else None)
        if made:
            out["status"], out["custom_status"] = made["base"], made["key"]
            if made["key"] not in {c["key"] for c in inventory.flat_statuses()}:
                ctx.new_statuses[word] = made
        else:
            out["status"] = STATUS_WORDS.get(word)
        if out["status"] is None:
            errors["status"] = f"Unknown status “{d['status']}”" + (". Hold a flat from the building view" if word in ("on hold", "hold") else ". The owner can add it under Settings, Flat statuses")
    for k, what in (("sale_price", "Sale price"), ("monthly_rent", "Monthly rent")):
        if d.get(k):
            try:
                out[k] = _money(d[k], what)
            except ValueError as e:
                errors[k] = str(e)
    if d.get("area_sqft"):
        try:
            a = owner_parse.sqft(str(d["area_sqft"]))
            if not 0 <= a <= 9999999:
                raise ValueError("Area must be a number of square feet")
            out["area_sqft"] = a
        except ValueError as e:
            errors["area_sqft"] = str(e)
    if d.get("bhk"):
        raw = str(d["bhk"]).strip()
        clean = extract.bhk(raw)
        out["bhk"] = clean or raw[:20]
        if clean and re.sub(r"\s+", "", raw.lower()) != re.sub(r"\s+", "", clean.lower()):
            notes.append(f"Typology: {raw}")  # "3 BHK+Sq+Terrace": the flat is a 3 BHK, the rest stays readable
    if d.get("facing"):
        out["facing"] = str(d["facing"])[:20]
    if d.get("tags"):
        tags += [t.strip()[:40] for t in re.split(r"[,;|]", str(d["tags"])) if t.strip()]
    out["tags"] = list(dict.fromkeys(tags))[:25]
    if notes:
        out["notes"] = "\n".join(notes)[:5000]
    if tower is not None and not errors:
        try:
            UnitIn.model_validate({**{k: v for k, v in out.items() if k != "status"}, "number": number, "tower_id": tower.id if isinstance(tower.id, uuid.UUID) else uuid.UUID(int=0)})  # same limits as adding one flat by hand
        except ValidationError as e:
            for err in e.errors():
                errors.setdefault(str(err["loc"][0]) if err["loc"] else "_", err["msg"].removeprefix("Value error, "))
    # Who looks after it, when to call, and whether it shows in the inventory
    if d.get("assigned_to"):
        try:
            out["assigned_to_id"] = ctx.lk.owner(str(d["assigned_to"]))
        except ValueError as e:  # not a team member: the flat still imports, just without an assignee
            notices.append({"field": "assigned_to", "message": f"{e}. The flat is imported without an assignee", "value": str(d["assigned_to"])[:80]})
    if d.get("follow_up_at"):
        try:
            raw_when = str(d["follow_up_at"])
            when = dt.datetime.fromisoformat(iu.when(raw_when).replace("Z", "+00:00"))
            if when.tzinfo is None:  # the sheet's time is the team's local time; a date alone means 9 in the morning
                when = when.replace(hour=when.hour if re.search(r"\d\s*:\s*\d", raw_when) else 9, tzinfo=ZoneInfo(g.workspace.timezone or "Asia/Kolkata"))
            out["follow_up_at"] = when
        except ValueError:
            errors["follow_up_at"] = "Use a date like 2026-12-31 or 31/12/2026 10:30"
    if d.get("approved") is not None:
        try:
            out["is_approved"] = iu.yes_no(str(d["approved"]))
        except ValueError:
            errors["approved"] = "Use Yes or No (or True or False)"
    # The owner becomes a contact on commit; what can't be read from their cells is told, not fatal
    owner = {"name": " ".join(str(d.get("owner_name", "")).split()) if not owner_parse.blank(d.get("owner_name")) else ""}
    owner["phones"], bad_phones = owner_parse.phones(d.get("owner_phone"))
    owner["emails"], bad_emails = owner_parse.emails(d.get("owner_email"))
    for field, bad, what in (("owner_phone", bad_phones, "phone number"), ("owner_email", bad_emails, "email")):
        if bad:
            notices.append({"field": field, "message": f"“{', '.join(bad)[:80]}” isn't a valid {what}, so it is left out" if field == "owner_email" else
                            f"Not a valid phone number, so it is left out ({len(bad)} piece{'s' if len(bad) > 1 else ''})", "value": ", ".join(bad)[:80] if field == "owner_email" else None})
    if len(owner["name"]) > 200:
        owner["name"] = owner["name"][:200]
        notices.append({"field": "owner_name", "message": "The owner's name was shortened to 200 characters", "value": None})
    out["_owner"] = owner if (owner["name"] or owner["phones"] or owner["emails"]) else None
    out.update(number=number, _project_id=project_id, _new_project=new_key, _tower=tower)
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


def _check(entity: str, mapping: dict[str, str], rows: list[dict], create_missing: bool = False):
    ctx = _Towers(create_missing and entity == "units")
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
        notices: list[dict] = []
        out = _unit(ctx, d, row_errors, notices) if entity == "units" else _rental(ctx, d, row_errors, scope)
        for field, msg in row_errors.items():
            errors.append({"row": i, "field": field, "message": msg, "value": privacy.mask_value(d.get(field)) if field == "owner_phone" else d.get(field)})
        if row_errors:
            continue
        for n in notices:  # not a problem: the row still imports, this is what was left out
            errors.append({"row": i, "severity": "info", **n})
        if entity == "units":
            key = (out["_tower"].id, out["number"].lower())
            dup = key in ctx.units or key in seen
            msg, field = f"Flat {out['number']} is already in {out['_tower'].name} (or earlier in this file), so this row is skipped", "number"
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
    return errors, good, dups, ctx


def _plan(entity: str, ctx: _Towers, todo: list[tuple[int, dict]]) -> dict:
    """What a flats file would add to the CRM beyond the flats themselves: new projects and towers, new owner contacts, hidden flats."""
    if entity != "units":
        return {}
    projects = {o["_new_project"] for _, o in todo if o.get("_new_project")}
    towers = {o["_tower"].id for _, o in todo if getattr(o["_tower"], "is_new", False)}
    owners = _Owners()
    new = sum(1 for _, o in todo if o["_owner"] and owners.find(o["_owner"], remember=True) is None)
    with_owner = sum(1 for _, o in todo if o["_owner"])
    return {"new_projects": len(projects), "new_towers": len(towers), "new_owners": new, "found_owners": with_owner - new,
            "hidden": sum(1 for _, o in todo if o.get("is_approved") is False),
            "new_statuses": len({o["custom_status"] for _, o in todo if o.get("custom_status") in {c["key"] for c in ctx.new_statuses.values()}}), "assigned": sum(1 for _, o in todo if o.get("assigned_to_id"))}


class _Owners:
    """Finds the contact that already is a flat's owner (same phone number, else same email) so an owner with ten flats is one contact."""

    def __init__(self) -> None:
        self.by_phone: dict[str, Any] = {}
        self.by_email: dict[str, Any] = {}
        rows = db.session.query(Contact.id, Contact.phone, Contact.other_phones, Contact.email, Contact.other_emails).filter(
            Contact.workspace_id == g.workspace.id, Contact.deleted_at.is_(None))
        for cid, phone, others, email, other_emails in rows:
            for p in [phone, *(others or [])]:
                if (k := lead_dedupe.key_of(p)):
                    self.by_phone.setdefault(k, cid)
            for e in [email, *(other_emails or [])]:
                if e:
                    self.by_email.setdefault(e.lower(), cid)

    def find(self, owner: dict, *, remember: bool = False, new_id=True):
        for p in owner["phones"]:
            if (cid := self.by_phone.get(lead_dedupe.key_of(p))) is not None:
                return cid
        for e in owner["emails"]:
            if (cid := self.by_email.get(e)) is not None:
                return cid
        if remember:  # a dry run: pretend this owner now exists, so the next flat of the same owner finds them
            self.add(owner, new_id)
        return None

    def add(self, owner: dict, cid) -> None:
        for p in owner["phones"]:
            self.by_phone.setdefault(lead_dedupe.key_of(p), cid)
        for e in owner["emails"]:
            self.by_email.setdefault(e, cid)


def validate(entity: str, mapping: dict[str, str], rows: list[dict], create_missing: bool = False) -> dict:
    errors, good, dups, ctx = _check(entity, mapping, rows, create_missing)
    result = {"total": len(rows), "valid": len(good), "errors": errors}
    if entity == "units":
        result["plan"] = _plan(entity, ctx, [(i, o) for i, o in good if i not in dups])
    return result


def _create_projects_and_towers(ctx: _Towers, todo: list[tuple[int, dict]], now) -> dict[Any, Any]:
    """Make the projects and towers the flats need. Returns {placeholder tower id: real Tower}."""
    ws = g.workspace.id
    made: dict[Any, Project] = {}
    for _, o in todo:
        key = o.get("_new_project")
        if key and key not in made:
            plan = ctx.new_projects[key]
            made[key] = Project(workspace_id=ws, owner_id=g.user.id, country="India", **{k: v for k, v in plan.items() if v})
            db.session.add(made[key])
            db.session.add(Activity(workspace_id=ws, type="created", title=f"Project added by a flats import: {plan['name']}"[:300], user_id=g.user.id, occurred_at=now))
    db.session.flush()
    need: dict[Any, dict] = {}
    for _, o in todo:
        t = o["_tower"]
        if getattr(t, "is_new", False):
            n = need.setdefault(t.id, {"tower": t, "max_floor": 0, "ground": False})
            n["max_floor"] = max(n["max_floor"], o["floor"])
            n["ground"] = n["ground"] or o["floor"] == 0
    real: dict[Any, Tower] = {}
    position: dict[Any, int] = {}
    for tid, n in need.items():
        t = n["tower"]
        pid = made[t.project_id[1]].id if isinstance(t.project_id, tuple) else t.project_id
        if pid not in position:
            position[pid] = (db.session.query(db.func.coalesce(db.func.max(Tower.position), -1)).filter(Tower.project_id == pid).scalar() or -1) + 1
        real[tid] = Tower(workspace_id=ws, project_id=pid, name=t.name, floors=n["max_floor"], has_ground=n["ground"], position=position[pid])
        position[pid] += 1
        db.session.add(real[tid])
    db.session.flush()
    return real


def _contact_for(owners: _Owners, owner: dict, assignee, stats: dict):
    """The contact that owns a flat: the one already in the CRM, else a new one."""
    cid = owners.find(owner)
    if cid is not None:
        stats["found"] += 1
        return cid
    first, last = owner_parse.split_name(owner["name"]) if owner["name"] else ("Unknown owner", None)
    c = Contact(workspace_id=g.workspace.id, first_name=first or "Unknown owner", last_name=last, email=owner["emails"][0] if owner["emails"] else None,
                phone=owner["phones"][0] if owner["phones"] else None, other_phones=owner["phones"][1:], other_emails=owner["emails"][1:],
                owner_id=assignee or g.user.id, tags=["flat owner"])
    db.session.add(c)
    db.session.flush()
    owners.add(owner, c.id)
    stats["new"] += 1
    return c.id


def commit(entity: str, mapping: dict[str, str], rows: list[dict], *, skip_duplicates: bool = True, create_missing: bool = False) -> dict:
    errors, good, dups, ctx = _check(entity, mapping, rows, create_missing)
    result = {"total": len(rows), "valid": len(good), "errors": errors}
    # A flat that is already in its tower is never added twice, whatever the skip setting says
    todo = [(i, o) for i, o in good if not (i in dups and (skip_duplicates or entity == "units"))]
    ws, now = g.workspace.id, utcnow()
    if entity == "units":
        if len(todo) > MAX_UNITS:
            raise ApiError(422, "too_many_units", f"Import up to {MAX_UNITS:,} flats at a time.")
        result["plan"] = _plan(entity, ctx, todo)
        if result["plan"]["new_owners"]:
            check_limit(g.workspace, "contacts", result["plan"]["new_owners"])
        added = {o.get("custom_status") for _, o in todo} & {c["key"] for c in ctx.new_statuses.values()}
        if added:  # statuses the file brought: they become the owner's Flat statuses too
            g.workspace.settings = {**(g.workspace.settings or {}), "flat_statuses": [*inventory.flat_statuses(), *(c for c in ctx.new_statuses.values() if c["key"] in added)]}
        real = _create_projects_and_towers(ctx, todo, now)
        owners, stats = _Owners(), {"new": 0, "found": 0}
        next_pos: dict[tuple, int] = {}
        made = []
        for _, o in todo:
            t = real.get(o["_tower"].id, o["_tower"])
            floor = o["floor"]
            if (t.id, floor) not in next_pos:
                next_pos[(t.id, floor)] = (db.session.query(db.func.coalesce(db.func.max(Unit.position), 0)).filter(Unit.tower_id == t.id, Unit.floor == floor).scalar() or 0)
            next_pos[(t.id, floor)] += 1
            data = {k: v for k, v in o.items() if not k.startswith("_") and k != "status"}
            if o["_owner"]:
                data["owner_contact_id"] = _contact_for(owners, o["_owner"], o.get("assigned_to_id"), stats)
            status = o.get("status", "vacant")
            if not getattr(o["_tower"], "is_new", False):
                inventory.free_number(t.id, o["number"])
            u = Unit(workspace_id=ws, project_id=t.project_id, tower_id=t.id, position=next_pos[(t.id, floor)], status=status, status_changed_at=now, **data)
            db.session.add(u)
            made.append((u, status))
        db.session.flush()
        for u, status in made:
            db.session.add(UnitEvent(workspace_id=ws, unit_id=u.id, type="created", to_status=status, note="Imported from a spreadsheet", user_id=g.user.id))
        if todo:
            extra = f", {stats['new']} owner contacts added" if stats["new"] else ""
            db.session.add(Activity(workspace_id=ws, type="created", title=f"{len(todo)} flats imported from a spreadsheet{extra}", user_id=g.user.id, occurred_at=now))
        result["plan"].update(new_owners=stats["new"], found_owners=stats["found"])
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
        blank = {"project_kind": "", "project_stage": "", "city": "", "region": "", "sector": ""}  # only for a project the file creates
        return [
            {"project": project_name, "tower": tower, "number": f"{top}09", "floor": str(top), "kind": "apartment", "bhk": "3 BHK", "area_sqft": "1650", "facing": "East",
             "status": "for sale", "sale_price": "1.2 Cr", "monthly_rent": "", "notes": "Corner flat, park view", "tags": "premium",
             "owner_name": "Rohan Mehta", "owner_phone": "+91 98200 11223, 98200 11224", "owner_email": "rohan.mehta@example.com", "assigned_to": me,
             "follow_up_at": "2026-12-05 11:00", "approved": "Yes", **blank},
            {"project": project_name, "tower": tower, "number": f"{top}10", "floor": "", "kind": "apartment", "bhk": "2 BHK", "area_sqft": "1200", "facing": "North",
             "status": "for rent", "sale_price": "", "monthly_rent": "35000", "notes": "", "tags": "",
             "owner_name": "Sneha Kulkarni", "owner_phone": "9850033445", "owner_email": "", "assigned_to": "", "follow_up_at": "", "approved": "No", **blank},
            {"project": project_name, "tower": tower, "number": "009", "floor": "G", "kind": "shop", "bhk": "", "area_sqft": "400", "facing": "Main road",
             "status": "vacant", "sale_price": "9500000", "monthly_rent": "", "notes": "Ground-floor retail", "tags": "commercial",
             "owner_name": "", "owner_phone": "", "owner_email": "", "assigned_to": "", "follow_up_at": "", "approved": "", **blank},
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

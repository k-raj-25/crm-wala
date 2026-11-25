"""Bulk project upload: one spreadsheet row per project, optionally with its towers and flats.
Towers that differ (floors, flats per floor, price…) go on extra rows with the same project name: each row adds its towers.
Photos, brochures and floor plans can't come from a spreadsheet, so they're added on the project page afterwards."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from flask import g
from pydantic import ValidationError

from app.core.errors import ApiError, bad_request
from app.extensions import db
from app.models import Activity, Project, Tower
from app.models.base import utcnow
from app.schemas.realestate import ProjectIn, TowerIn
from app.services import custom_fields, places

FIELDS = [
    {"key": "name", "label": "Project name", "required": True}, {"key": "developer", "label": "Developer / builder"},
    {"key": "kind", "label": "Type", "hint": "residential, commercial, villa, plotted, mixed"},
    {"key": "stage", "label": "Stage", "hint": "ready, under construction, upcoming"},
    {"key": "country", "label": "Country", "hint": "Left blank: India"}, {"key": "state", "label": "State"},
    {"key": "city", "label": "City"}, {"key": "region", "label": "Region", "hint": "e.g. New Gurgaon, Noida Extension"},
    {"key": "locality", "label": "Locality / area"}, {"key": "sector", "label": "Sector"}, {"key": "address", "label": "Address"},
    {"key": "rera_id", "label": "RERA No."}, {"key": "possession_date", "label": "Possession date", "hint": "2027-12-31, 31/12/2027 or Dec 2027"},
    {"key": "amenities", "label": "Amenities", "hint": "Separate with , or ;"}, {"key": "sizes", "label": "Sizes", "hint": "e.g. 2 BHK - 1200; 3 BHK - 1650"},
    {"key": "video_url", "label": "Video link"}, {"key": "tags", "label": "Tags", "hint": "Comma separated"}, {"key": "description", "label": "Description"},
    {"key": "towers", "label": "Towers", "hint": "Names (A; B) or how many (3)"}, {"key": "floors", "label": "Floors per tower", "hint": "12 or G+12"},
    {"key": "units_per_floor", "label": "Flats per floor"}, {"key": "unit_bhk", "label": "Flat type", "hint": "e.g. 3 BHK"},
    {"key": "unit_area", "label": "Flat area (sq ft)"}, {"key": "unit_price", "label": "Flat price", "hint": "e.g. 1.2 Cr"},
]
ALIASES = {
    "name": ["project", "project name", "society", "society name", "building", "building name"],
    "developer": ["builder", "builder name", "developer name", "promoter"], "kind": ["type", "project type", "property type", "category"],
    "stage": ["project stage", "status", "project status", "construction status"], "city": ["town"], "country": ["nation"],
    "state": ["state", "province", "ut", "state ut"], "region": ["zone", "micro market", "micromarket", "region"],
    "locality": ["area", "location", "locality", "neighbourhood", "neighborhood"], "sector": ["sector", "block", "phase"], "address": ["full address", "site address"],
    "rera_id": ["rera", "rera no", "rera number", "rera id", "rera registration", "rera reg no"],
    "possession_date": ["possession", "possession date", "completion date", "handover", "handover date", "ready by"],
    "amenities": ["amenity", "facilities", "features"], "sizes": ["size", "configuration", "configurations", "config", "unit sizes", "flat sizes", "bhk"],
    "video_url": ["video", "video link", "walkthrough", "youtube", "youtube link"], "tags": ["labels", "tag"], "description": ["notes", "about", "remarks", "details"],
    "towers": ["tower", "tower names", "blocks", "wings", "buildings", "no of towers", "number of towers"],
    "floors": ["floors per tower", "no of floors", "number of floors", "storeys", "stories", "floor count"],
    "units_per_floor": ["flats per floor", "units per floor", "per floor", "flats floor"], "unit_bhk": ["flat type", "unit type", "flat bhk"],
    "unit_area": ["flat area", "flat area sq ft", "flat area sqft", "unit area", "area sqft", "area sq ft", "carpet area", "super area", "flat size"], "unit_price": ["flat price", "unit price", "price", "starting price", "base price"],
}
TOWER_KEYS = ("towers", "floors", "units_per_floor", "unit_bhk", "unit_area", "unit_price")
MAX_TOWERS = 100
MAX_UNITS_PER_PROJECT = 5000
MAX_UNITS_PER_FILE = 50000

KINDS = {"residential": "residential", "apartment": "residential", "apartments": "residential", "flat": "residential", "flats": "residential", "housing": "residential",
         "commercial": "commercial", "office": "commercial", "offices": "commercial", "retail": "commercial", "shop": "commercial", "shops": "commercial",
         "villa": "villa", "villas": "villa", "bungalow": "villa", "bungalows": "villa", "row house": "villa", "plot": "plotted", "plots": "plotted",
         "plotted": "plotted", "land": "plotted", "mixed": "mixed", "mixed use": "mixed"}
STAGES = {"ready": "ready", "ready to move": "ready", "rtm": "ready", "completed": "ready", "complete": "ready", "possession": "ready",
          "under construction": "under_construction", "uc": "under_construction", "ongoing": "under_construction", "construction": "under_construction",
          "upcoming": "upcoming", "new launch": "upcoming", "pre launch": "upcoming", "prelaunch": "upcoming", "launching": "upcoming", "planned": "upcoming"}
UNIT_KIND = {"residential": "apartment", "commercial": "office", "villa": "villa", "plotted": "plot", "mixed": "apartment"}
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _key(v: str) -> str:
    return re.sub(r"[\s_\-]+", " ", v.lower()).strip()


def _split(v: str) -> list[str]:
    return [p.strip() for p in re.split(r"[,;|\n]", v) if p.strip()]


def _date(v: str) -> dt.date:
    """2027-12-31, 31/12/2027, 31-12-2027, Dec 2027, December 2027, Q4 2027 or 2027. A month alone means its last day."""
    s = v.strip()
    try:
        return dt.date.fromisoformat(s[:10])
    except ValueError:
        pass
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
    if m:
        return dt.date(int(m[3]), int(m[2]), int(m[1]))  # Indian day-first order
    m = re.fullmatch(r"([A-Za-z]{3,9})\.?[\s\-',]*(\d{4})", s)
    if m and m[1][:3].lower() in MONTHS:
        mon, yr = MONTHS[m[1][:3].lower()], int(m[2])
        return (dt.date(yr + mon // 12, mon % 12 + 1, 1) - dt.timedelta(days=1))
    m = re.fullmatch(r"q([1-4])\s*[\-']?\s*(\d{4})", s, re.I)
    if m:
        mon, yr = int(m[1]) * 3, int(m[2])
        return (dt.date(yr + mon // 12, mon % 12 + 1, 1) - dt.timedelta(days=1))
    if re.fullmatch(r"\d{4}", s):
        return dt.date(int(s), 12, 31)
    raise ValueError("Use a date like 2027-12-31, 31/12/2027 or Dec 2027")


def _sizes(v: str) -> list[dict]:
    """'2 BHK - 1200; 3 BHK (1,650 sq ft); Penthouse' -> [{label, area_sqft}]. A comma before 3 digits is a thousands separator, not a new size."""
    out = []
    for part in [p.strip() for p in re.split(r"[;|\n]|,(?!\d{3}\b)", v) if p.strip()]:
        m = re.fullmatch(r"(.+?)\s*[\-:–(@]?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:sq\.?\s*ft\.?|sqft|sft|ft)?\s*\)?", part, re.I)
        label, area = part, None
        if m and re.search(r"[A-Za-z]", m[1]):
            label, area = m[1].strip(" -:–(@"), float(m[2].replace(",", ""))
        out.append({"label": label[:40], "area_sqft": area})
    return out


def _floors(v: str) -> tuple[int, bool]:
    """'12' or 'G+12' -> 12 floors above a ground floor; 'S+12' / 'Stilt+12' -> no flats on the ground (parking)."""
    m = re.fullmatch(r"\s*(?:(g|s|stilt|p)\s*\+\s*)?(\d+)\s*(?:floors?)?\s*", v, re.I)
    if not m:
        raise ValueError("Enter the number of floors, like 12 or G+12")
    return int(m[2]), not (m[1] and m[1].lower() != "g")


def _tower_names(v: str) -> list[str | None]:
    """'A; B' -> those names. A count like '3' -> 3 unnamed towers, named Tower A, B, C… once the whole project is known."""
    if re.fullmatch(r"\d+", v.strip()):
        n = int(v)
        if not 1 <= n <= MAX_TOWERS:
            raise ValueError(f"Between 1 and {MAX_TOWERS} towers per project")
        return [None] * n
    names = _split(v)
    if len(names) > MAX_TOWERS:
        raise ValueError(f"Up to {MAX_TOWERS} towers per project")
    if len({n.lower() for n in names}) != len(names):
        raise ValueError("Two towers have the same name")
    return names


def _letter(k: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA, 27 -> AB…"""
    out = ""
    k += 1
    while k:
        k, r = divmod(k - 1, 26)
        out = chr(65 + r) + out
    return out


def _number(v: str) -> float:
    cleaned = re.sub(r"[^\d.]", "", v)
    if not cleaned or cleaned.count(".") > 1:
        raise ValueError("Enter a number")
    return float(cleaned)


def build(mapping: dict[str, str], raw: dict[str, Any]) -> tuple[dict, dict | None, dict[str, str]]:
    """One row -> (project fields, tower plan or None, {field: problem})."""
    from app.api.v1.projects import _video
    from app.services.ai import extract

    d: dict[str, Any] = {}
    for field, header in mapping.items():
        v = raw.get(header)
        if v is not None and str(v).strip():
            d[field] = str(v).strip()
    errors: dict[str, str] = {}
    p: dict[str, Any] = {k: d[k] for k in ("name", "developer", "country", "state", "city", "region", "locality", "sector", "address", "rera_id", "description") if k in d}
    for k in ("country", "state", "city", "region", "locality", "sector"):
        if k in p:
            p[k] = places.tidy(p[k])
    p.setdefault("country", "India")

    def attempt(field, fn):
        if field in d:
            try:
                return fn(d[field])
            except (ValueError, ApiError) as e:
                errors[field] = getattr(e, "message", None) or str(e)
        return None

    if "kind" in d:
        p["kind"] = KINDS.get(_key(d["kind"]))
        if not p["kind"]:
            errors["kind"] = f"Unknown type “{d['kind']}”. Use residential, commercial, villa, plotted or mixed"
    if "stage" in d:
        p["stage"] = STAGES.get(_key(d["stage"]))
        if not p["stage"]:
            errors["stage"] = f"Unknown stage “{d['stage']}”. Use ready, under construction or upcoming"
    for field, fn in (("possession_date", _date), ("sizes", _sizes), ("video_url", _video), ("amenities", _split), ("tags", _split)):
        val = attempt(field, fn)
        if val is not None:
            p[field] = val
    try:
        p = ProjectIn.model_validate({k: v for k, v in p.items() if v is not None}).model_dump(exclude_unset=True)
    except ValidationError as e:
        for err in e.errors():
            errors.setdefault(str(err["loc"][0]) if err["loc"] else "name", err["msg"].removeprefix("Value error, "))
    p["custom"] = _custom(d, errors)

    tower = None
    if any(k in d for k in TOWER_KEYS):
        names = attempt("towers", _tower_names) or ([None] if "towers" not in d else None)
        floors = attempt("floors", _floors)
        per_floor = attempt("units_per_floor", lambda v: int(_number(v)))
        area = attempt("unit_area", _number)
        price = None
        if "unit_price" in d:
            vals = extract.money_values(d["unit_price"]) or ([float(re.sub(r"[^\d.]", "", d["unit_price"]))] if re.fullmatch(r"[\d,.\s]+", d["unit_price"]) else [])
            price = vals[0] if vals else None
            if price is None:
                errors["unit_price"] = "Enter a price, like 1.2 Cr or 85 lakh"
        if "floors" not in d:
            errors["floors"] = "Add floors per tower to create the towers"
        if "units_per_floor" not in d:
            errors["units_per_floor"] = "Add flats per floor to create the towers"
        if names and floors and per_floor is not None:
            bhk = None
            if "unit_bhk" in d:
                bhk = extract.bhk(d["unit_bhk"]) or (f"{d['unit_bhk']} BHK" if d["unit_bhk"].isdigit() else d["unit_bhk"][:20])
            tower = {"names": names, "floors": floors[0], "has_ground": floors[1], "units_per_floor": per_floor, "kind": UNIT_KIND.get(p.get("kind") or "residential", "apartment"),
                     "bhk": bhk, "area_sqft": area, "sale_price": price}
            try:
                TowerIn.model_validate({"name": names[0] or "Tower A", **{k: v for k, v in tower.items() if k != "names" and v is not None}})
            except ValidationError as e:
                for err in e.errors():
                    loc = str(err["loc"][0]) if err["loc"] else "floors"
                    errors.setdefault({"area_sqft": "unit_area", "sale_price": "unit_price", "bhk": "unit_bhk"}.get(loc, loc), err["msg"].removeprefix("Value error, "))
    return p, tower, errors


def fields() -> list[dict]:
    """The columns a projects file can have: the built-in ones, then the owner's custom project fields."""
    extra = [{"key": f"custom.{c.key}", "label": c.label, "required": c.required,
              "hint": ", ".join(c.options) if c.options else ("Yes or No" if c.field_type == "checkbox" else None)}
             for c in custom_fields.definitions(g.workspace.id, "project")]
    return FIELDS + extra


def _custom(d: dict[str, str], errors: dict[str, str]) -> dict:
    """Custom project fields from their columns, checked the same way as on the project form."""
    defs = {c.key: c for c in custom_fields.definitions(g.workspace.id, "project")}
    vals: dict[str, Any] = {}
    for k, c in defs.items():
        if f"custom.{k}" in d:
            try:
                vals[k] = custom_fields.from_text(c, d[f"custom.{k}"])
            except ValueError as e:
                errors[f"custom.{k}"] = f"{c.label}: {e}"
    try:
        return custom_fields.validate(g.workspace.id, "project", {k: v for k, v in vals.items() if f"custom.{k}" not in errors})
    except ApiError as e:
        for k, msg in (e.details or {}).items():
            errors.setdefault(k, msg)
        return {}


def units_in(tower: dict) -> int:
    return len(tower["names"]) * (tower["floors"] + (1 if tower["has_ground"] else 0)) * tower["units_per_floor"]


def _plan(mapping: dict[str, str], rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Check every row, then group rows by project name. Returns (problems, projects); a project with any bad row is left out whole,
    so it's never created with a tower missing."""
    existing = {n.lower() for (n,) in db.session.query(Project.name).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None))}
    errors: list[dict] = []
    groups: dict[str, dict] = {}
    bad_msg: dict[int, str] = {}
    for i, raw in enumerate(rows):
        p, tower, row_errors = build(mapping, raw)
        for field, msg in row_errors.items():
            errors.append({"row": i, "field": field, "message": msg, "value": raw.get(mapping.get(field, ""))})
        key = (p.get("name") or raw.get(mapping.get("name", ""), "") or "").strip().lower()
        if not key:
            continue
        grp = groups.setdefault(key, {"rows": [], "bad": set(), "project": {}, "towers": [], "duplicate": key in existing})
        grp["rows"].append(i)
        if row_errors:
            bad_msg[i] = next(iter(row_errors.values()))
            grp["bad"].add(i)
            continue
        for k, v in p.items():  # the first row's details win; later rows only fill blanks
            grp["project"].setdefault(k, v)
        if tower:
            grp["towers"].append((i, tower))

    projects = []
    for grp in groups.values():
        first = grp["rows"][0] + 2  # spreadsheet row number (header is row 1)
        if grp["bad"] and len(grp["rows"]) > 1:
            for i in grp["rows"]:
                if i not in grp["bad"]:
                    errors.append({"row": i, "field": "name", "message": f"Not imported: another row of this project (row {min(grp['bad']) + 2}) has a problem: {bad_msg[min(grp['bad'])]}", "value": rows[i].get(mapping["name"])})
        if grp["duplicate"]:
            for i in grp["rows"]:
                errors.append({"row": i, "field": "name", "message": "A project with this name is already in your CRM", "severity": "warning", "value": rows[i].get(mapping["name"])})
        if grp["bad"]:
            continue
        # Name the towers: explicit names stay, unnamed ones take the next free "Tower A/B/C…".
        taken: dict[str, int] = {}
        problem = None
        for i, t in grp["towers"]:
            for n in t["names"]:
                if n and n.lower() in taken and not problem:
                    problem = (i, f"Tower “{n}” is already on row {taken[n.lower()] + 2}")
                if n:
                    taken.setdefault(n.lower(), i)
        letters = (f"Tower {_letter(k)}" for k in range(MAX_TOWERS * 2))
        for i, t in grp["towers"]:
            t["names"] = [n or next(x for x in letters if x.lower() not in taken) for n in t["names"]]
        count = sum(len(t["names"]) for _, t in grp["towers"])
        units = sum(units_in(t) for _, t in grp["towers"])
        if not problem and count > MAX_TOWERS:
            problem = (grp["towers"][-1][0], f"Up to {MAX_TOWERS} towers per project (this one has {count})")
        if not problem and units > MAX_UNITS_PER_PROJECT:
            problem = (grp["towers"][-1][0], f"That's {units:,} flats for this project. Import up to {MAX_UNITS_PER_PROJECT:,}, then add floors on the project page")
        if problem:
            i, msg = problem
            errors.append({"row": i, "field": "towers", "message": msg, "value": rows[i].get(mapping.get("towers", ""))})
            for j in grp["rows"]:
                if j != i:
                    errors.append({"row": j, "field": "name", "message": f"Not imported: row {i + 2} of this project has a problem: {msg}", "value": rows[j].get(mapping["name"])})
            continue
        projects.append({"first_row": first, "rows": grp["rows"], "project": grp["project"], "towers": [t for _, t in grp["towers"]], "duplicate": grp["duplicate"], "units": units})
    errors.sort(key=lambda e: (e["message"].startswith("Not imported:"), e["row"]))  # the real problem first, then the rows left out because of it
    return errors, projects


def validate(mapping: dict[str, str], rows: list[dict]) -> dict:
    return _summary(rows, *_plan(mapping, rows))


def _summary(rows: list[dict], errors: list[dict], projects: list[dict]) -> dict:
    bad = {e["row"] for e in errors if e.get("severity") != "warning"}
    return {"total": len(rows), "valid": len(rows) - len(bad), "errors": errors,
            "projects": {"valid": len(projects), "duplicates": sum(1 for p in projects if p["duplicate"])}}


def commit(mapping: dict[str, str], rows: list[dict], *, skip_duplicates: bool = True) -> dict:
    from app.api.v1.projects import _sizes as clean_sizes
    from app.services import inventory

    errors, projects = _plan(mapping, rows)
    result = _summary(rows, errors, projects)
    todo = [p for p in projects if not (skip_duplicates and p["duplicate"])]
    total_units = sum(p["units"] for p in todo)
    if total_units > MAX_UNITS_PER_FILE:
        raise bad_request(f"This file would create {total_units:,} flats. Import up to {MAX_UNITS_PER_FILE:,} at a time — split the file into smaller ones.", "too_many_units")
    ws, now = g.workspace.id, utcnow()
    towers_n = units_n = 0
    for plan in todo:
        p = plan["project"]
        p["sizes"] = clean_sizes(p.get("sizes"))
        unit_kind = UNIT_KIND.get(p.get("kind") or "residential", "apartment")
        project = Project(workspace_id=ws, owner_id=g.user.id, **p)
        db.session.add(project)
        db.session.flush()
        position = 0
        for tower in plan["towers"]:
            for name in tower["names"]:
                t = Tower(workspace_id=ws, project_id=project.id, name=name[:80], floors=tower["floors"], has_ground=tower["has_ground"], position=position)
                position += 1
                db.session.add(t)
                db.session.flush()
                units_n += inventory.generate_tower(t, tower["units_per_floor"], kind=unit_kind, bhk=tower["bhk"], area=tower["area_sqft"], sale_price=tower["sale_price"])
                towers_n += 1
        db.session.add(Activity(workspace_id=ws, type="created", title=f"Project imported: {project.name}"[:300], user_id=g.user.id, occurred_at=now))
    imported_rows = sum(len(p["rows"]) for p in todo)
    result.update(created=len(todo), skipped=len(rows) - imported_rows, towers_created=towers_n, units_created=units_n)
    return result

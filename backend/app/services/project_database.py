"""The Database page: real projects every workspace can look up and copy into its own Projects.

The data is valuable, so nobody may take it out in bulk. There is no export; the list shows only the basics, a short way down,
and only so many different projects a day (`search`); opening a project's details is counted per person and per company (`open_project`). The data comes only from a Super
Admin's Excel upload (`load`) and must never be committed to the repository.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from string import capwords

from flask import current_app, g
from limits import parse as rate
from markupsafe import escape
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.core import cache
from app.core.errors import ApiError, bad_request, not_found
from app.extensions import db, limiter
from app.models import AuditLog, DatabaseOpen, DatabaseProject, Workspace
from app.models.base import utcnow
from app.services import audit
from app.services import email as email_service
from app.services.settings import get_setting

PER_PAGE, MAX_PAGES = 20, 5  # the list stops at 100 results: past that, search or filter
SUGGESTIONS = 6  # under the name box of New project
SEARCHES = (rate("40 per minute"), rate("300 per day"))
LISTED = 300  # different projects the lists may show one person in a day: 15 full pages, a third of Gurgaon
BHKS = ["1 BHK", "2 BHK", "3 BHK", "4 BHK", "5 BHK"]
STAGE = {"Ready to Move In": "ready", "New Launch": "upcoming"}  # anything else is still being built
LIST_FIELDS = ("name", "developer", "sector", "market", "property_type", "status", "possession", "bhks", "price_min", "price_max")


# ---- reading --------------------------------------------------------------------------------------------------------

def search(q: str = "", market: str = "", status: str = "", bhk: str = "", budget: float | None = None, sort: str = "name", page: int = 1, per_page: int = PER_PAGE) -> tuple[list[dict], dict]:
    # `enabled` is off in tests and wherever rate limits are switched off
    if limiter.enabled and not all(limiter.limiter.hit(r, "database-search", str(g.user.id)) for r in SEARCHES):
        _stop("You've searched the Database many times in a short while. Please try again later.", f"{g.user.name} searched the Database too many times")
    P = DatabaseProject
    rows = select(P)
    for word in q.split()[:6]:
        like = f"%{word.translate(str.maketrans({'%': '', '_': '', chr(92): ''}))}%"
        rows = rows.where(or_(*(c.ilike(like) for c in (P.name, P.developer, P.sector, P.market, P.property_type))))
    if market:
        rows = rows.where(P.market == market)
    if status:
        rows = rows.where(P.status == status)
    if bhk:
        rows = rows.where(P.bhks.any(bhk))
    if budget:
        rows = rows.where(P.price_min <= budget)
    total = db.session.scalar(select(func.count()).select_from(rows.subquery()))
    order = {"price": P.price_min.asc().nulls_last(), "-price": P.price_max.desc().nulls_last()}.get(sort)
    pages = min(max(-(-total // per_page), 1), MAX_PAGES)
    page = min(max(page, 1), pages)
    if per_page == SUGGESTIONS:  # typing a name: projects called that come before ones that only have it as builder or sector
        order = P.name.icontains(q.strip(), autoescape=True).desc()
    found = db.session.scalars(rows.order_by(*([order] if order is not None else []), func.lower(P.name), P.id).limit(per_page).offset((page - 1) * per_page)).all()
    if limiter.enabled and found and _listed([str(p.id) for p in found]) > LISTED:
        _stop(f"You've looked through {LISTED} different projects today, which is the limit for one person. You can look at more tomorrow.",
              f"{g.user.name} looked through {LISTED} different projects in the Database in one day")
    return [{"id": str(p.id), **{k: getattr(p, k) for k in LIST_FIELDS}} for p in found], {
        "page": page, "per_page": per_page, "pages": pages, "total": total,
        "markets": db.session.scalars(select(P.market).where(P.market.isnot(None)).distinct().order_by(P.market)).all(),
    }


def _listed(ids: list[str]) -> int:
    """How many different projects the lists have shown this person today. 0 while Redis is down; the other limits still hold."""
    c, key = cache.client(), f"database-listed:{g.user.id}:{utcnow():%Y%m%d}"
    try:
        if c is None:
            return 0
        c.sadd(key, *ids)
        c.expire(key, 86400)
        return c.scard(key)
    except Exception:
        return 0


def open_project(pid) -> dict:
    """Everything about one project, counted against the person's 24-hour limit and the company's 30-day limit."""
    p = db.session.get(DatabaseProject, pid)
    if p is None:
        raise not_found("Project")
    ws = g.workspace.sandbox_of or g.workspace.id  # a training workspace counts as the company it belongs to
    now, O = utcnow(), DatabaseOpen
    day, month = O.opened_at > now - dt.timedelta(days=1), O.opened_at > now - dt.timedelta(days=30)
    mine = set(db.session.scalars(select(O.project_id).where(O.user_id == g.user.id, day)))
    if p.id not in mine:
        most = int(get_setting("database_person_day"))
        if len(mine) >= most:
            _stop(f"You've opened {most} projects in the last 24 hours, which is the limit for one person. You can open more tomorrow.",
                  f"{g.user.name} reached the Database limit of {most} projects a day")
        ours = set(db.session.scalars(select(O.project_id).where(O.workspace_id == ws, month)))
        most = company_limit(g.workspace)
        if p.id not in ours and len(ours) >= most:
            _stop(f"Your company has opened {most} projects in the last 30 days, which is its limit. Contact us if you need more.",
                  f"The company reached its Database limit of {most} projects in 30 days")
        db.session.execute(insert(O).values(workspace_id=ws, user_id=g.user.id, project_id=p.id, opened_at=now)
                           .on_conflict_do_update(constraint="uq_database_open", set_={"opened_at": now}))
    return {**p.to_dict(), "prefill": prefill(p)}


def company_limit(ws: Workspace) -> int:
    """Trials and the demo get less: anyone can sign up for one."""
    return int(get_setting("database_trial_month" if ws.is_demo or ws.subscription_status == "trialing" else "database_company_month"))


def _stop(message: str, reason: str) -> None:
    """Refuse, and tell the owner (audit log) and every Super Admin (email), at most once a day per company."""
    told = db.session.query(AuditLog.id).filter(AuditLog.workspace_id == g.workspace.id, AuditLog.action == "database.limit_reached",
                                                AuditLog.created_at > utcnow() - dt.timedelta(days=1)).first()
    if not told:
        audit.record("database.limit_reached", entity_type="workspace", entity_id=g.workspace.id, summary=reason)
        link = current_app.config["ADMIN_ORIGIN"].rstrip("/") + "/database"
        email_service.email_admins(f"Project database limit reached: {g.workspace.name}", (
            f"<p><b>{escape(g.workspace.name)}</b>: {escape(reason)} ({escape(g.user.email)}).</p>"
            f"<p>It may be someone copying the data, or a busy team. <a href='{escape(link)}'>See who opens the most</a></p>"), template_key="database_limit")
        db.session.commit()
    raise ApiError(429, "database_limit", message)


def prefill(p: DatabaseProject) -> dict:
    """The project as the New project form takes it (schemas.realestate.ProjectIn)."""
    sector = bool(re.match(r"sector\b", p.sector or "", re.I))
    ceiling = re.match(r"[\d.]+", p.ceiling_height or "")
    lifts = re.fullmatch(r"1:(.+)", p.lift_ratio or "")
    use = p.property_type or ""
    kind = "mixed" if use.startswith("Mixed") else "plotted" if use.startswith("Plots") else "villa" if use.startswith("Villa") else "residential"
    facts = {"land_acres": p.acres, "total_units": p.units or (p.plots if kind == "plotted" else None), "ceiling_ft": float(ceiling[0]) if ceiling else None,
             "lifts": f"1 lift for every {lifts[1]} homes" if lifts else None, "club_sqft": p.club_sqft, "nearby": p.nearby}
    return {
        "name": p.name, "developer": p.developer, "kind": kind, "stage": STAGE.get(p.status or "", "under_construction"),
        "country": "India", "state": "Haryana" if p.city == "Gurgaon" else None, "city": p.city, "region": p.market,
        "locality": None if sector else p.sector, "sector": p.sector if sector else None, "possession_date": _month(p.possession), "amenities": p.amenities,
        "sizes": [{"label": z["label"], "area_sqft": z["area_sqft"], "floor_plan_file_id": None} for z in p.sizes],
        "facts": {k: v for k, v in facts.items() if v},
    }


def _month(v: str | None) -> str | None:
    """"Dec 2030" as the first of that month; a year alone isn't a date."""
    try:
        return dt.datetime.strptime(v or "", "%b %Y").date().isoformat()
    except ValueError:
        return None


# ---- loading the Excel file -------------------------------------------------------------------------------------------

NEARBY = {"Healthcare": "healthcare", "Connectivity": "connectivity", "Education": "education", "Central Business District": "business", "Lifestyle & Leisure": "lifestyle"}
NOT_SIZES = {"TOTAL SALEABLE AREA", "TRUE USABLE LIVING SPACE"}  # rows of another table that ended up among the sizes
UNIT = {"cr": 10_000_000, "lakh": 100_000}


def _text(v, most: int = 160) -> str | None:
    s = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()
    return s[:most] if s not in ("", "—", "-") else None


def _num(v) -> float | None:
    """The first number in a cell: 13.28, "55%", "1,00,000 sq.ft"."""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(v if v is not None else ""))
    return float(m[0].replace(",", "")) if m else None


def _int(v) -> int | None:
    n = _num(v)
    return None if n is None else round(n)


def _range(v) -> list[int] | None:
    """"₹95 Lakh – ₹1.20 Cr" or "₹26,000/sqft" as [from, to] in rupees."""
    found = [round(float(n.replace(",", "")) * UNIT.get(u.lower(), 1)) for n, u in re.findall(r"₹\s*(\d[\d,]*(?:\.\d+)?)\s*(Cr|Lakh)?", str(v or ""), re.I)]
    return [found[0], found[-1]] if found else None


def _price(v) -> list[int] | None:
    """A price under a lakh is really a rate per sq ft that ended up in a price column."""
    r = _range(v)
    return r if r and r[0] >= UNIT["lakh"] else None


def _size_label(v) -> str:
    """"3BHK + SERVANT" and "3 BHK+ Servant" are both "3 BHK + Servant"."""
    s = re.sub(r"(\d)\s*(bhk|rk)\b", lambda m: f"{m[1]} {m[2].upper()}", str(v or ""), flags=re.I)
    return " ".join(w if w in ("BHK", "RK") else w.capitalize() for w in re.sub(r"\s*\+\s*", " + ", s).split())[:40]


def _property_type(overview, name: str) -> str | None:
    """The labels next to the project's name: "RESIDENTIAL • BUILDER FLOOR • DDJAY • LOW RISE • <name>" gives "Builder floor, DDJAY"."""
    parts = [t.strip() for t in str(overview or "").split("•")]
    end = next((i for i, t in enumerate(parts) if t.casefold() == name.casefold()), 12)
    parts = [t for t in parts[:end] if t.isupper()]
    use = next((i for i, t in enumerate(parts) if t in ("RESIDENTIAL", "MIXED LAND", "COMMERCIAL")), None)
    if use is None:
        return None
    kinds = [w.strip() for t in parts[use + 1:] if not t.endswith(" RISE") for w in t.split(",")]
    kinds = [w if w == "DDJAY" else w.capitalize().replace("Cghs", "CGHS").replace("/independent", " / independent") for w in kinds if w]
    return ", ".join((["Mixed use"] if parts[use] == "MIXED LAND" else []) + kinds)[:120] or None


def load(data: bytes) -> dict:
    """Add or update every project in the workbook, matched by city and the file's ID. Projects missing from the file are kept.
    Scores, descriptions, photos and links in the file are left out on purpose."""
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise bad_request("That Excel file couldn't be opened. Save it again as .xlsx and retry.", "bad_xlsx") from None

    def sheet(name: str) -> list[dict]:
        if name not in wb.sheetnames:
            return []
        rows = wb[name].iter_rows(values_only=True)
        head = [str(h or "").strip() for h in next(rows, ())]
        return [dict(zip(head, r)) for r in rows]

    projects = [r for r in sheet("Projects") if _int(r.get("ID")) and _text(r.get("Project"))]
    if not projects:
        raise bad_request('This file needs a sheet named "Projects" with the columns ID and Project.', "no_projects")
    overview = {_int(r.get("ID")): r.get("Overview and prices") for r in sheet("Project details")}
    sizes: dict[int, dict] = {}
    for r in sheet("Unit sizes"):
        if r.get("Layout") and r["Layout"] not in NOT_SIZES and _num(r.get("Area (sq ft)")):
            z = {"label": _size_label(r["Layout"]), "area_sqft": _num(r["Area (sq ft)"]), "units": _int(r.get("Units shown"))}
            sizes.setdefault(_int(r.get("ID")), {}).setdefault((z["label"], z["area_sqft"]), z)
    amenities: dict[int, list] = {}
    for r in sheet("Amenities"):
        a = _text(r.get("Amenity"), 60)
        if a and a.isupper() and len(a) > 5:
            a = capwords(a)
        if a and a not in amenities.setdefault(_int(r.get("ID")), []):
            amenities[_int(r.get("ID"))].append(a)
    nearby: dict[int, list] = {}
    for r in sheet("Landmarks"):
        name, km = _text(r.get("Landmark"), 80), _num(r.get("Distance (km)"))
        if name and km is not None:
            nearby.setdefault(_int(r.get("ID")), []).append({"kind": NEARBY.get(r.get("Category"), "landmark"), "name": name, "km": km})

    rows = {}
    for r in projects:
        n, name = _int(r["ID"]), _text(r["Project"])
        prices = {"resale": _price(r.get("Resale price")), "builder": _price(r.get("Developer price")), "launch": _price(r.get("Original price")),
                  "rate": _range(r.get("Rate as shown")), "launch_rate": _range(r.get("Original rate"))}
        asking = _price(r.get("Listing price")) or _price(r.get("Project price")) or [None, None]
        mine = list(sizes.get(n, {}).values())
        # The size table first; the Configuration column for projects without one
        seen = {int(b) for z in [*(z["label"] for z in mine), str(r.get("Configuration") or "")] for b in re.findall(r"(\d+)\s*BHK", z, re.I)}
        # shortcut: the file is all Gurgaon and has no City column; add one to the file when a second city comes
        city = _text(r.get("City"), 80) or "Gurgaon"
        rows[city, n] = dict(
            city=city, source_no=n, name=name, developer=_text(r.get("Developer")), sector=_text(r.get("Sector or locality"), 120), market=_text(r.get("Market"), 120),
            property_type=_property_type(overview.get(n), str(r["Project"]).strip()), building_type=_text(r.get("Type"), 40), status=_text(r.get("Status"), 40),
            possession=_text(r.get("Possession"), 20), rera_possession=_text(r.get("RERA possession"), 20), rera_approved=bool(_text(r.get("RERA label"))),
            launch_year=_int(r.get("Launch year")), price_min=asking[0], price_max=asking[1], prices={k: v for k, v in prices.items() if v},
            acres=_num(r.get("Acres")), towers=_int(r.get("Towers")), units=_int(r.get("Units")), plots=_int(r.get("Plots")), plot_size=(_text(r.get("Plot size"), 60) or "").replace("sqyd", "sq yd") or None,
            ceiling_height=_text(r.get("Ceiling height"), 40), lift_ratio=_text(r.get("Lift ratio"), 20), open_area_pct=_int(r.get("Open area")),
            carpet_pct=_int(r.get("Carpet efficiency")), builtup_pct=_int(r.get("Built-up efficiency")), club_sqft=_int(r.get("Clubhouse")),
            bhks=[b for b in BHKS if int(b[0]) in seen], sizes=mine, amenities=amenities.get(n, []), nearby=nearby.get(n, []), updated_at=utcnow(),
        )
    before = db.session.scalar(select(func.count(DatabaseProject.id)))
    values = list(rows.values())
    for i in range(0, len(values), 500):
        q = insert(DatabaseProject).values(values[i:i + 500])
        db.session.execute(q.on_conflict_do_update(constraint="uq_database_project_source", set_={k: q.excluded[k] for k in values[0] if k not in ("city", "source_no")}))
    total = db.session.scalar(select(func.count(DatabaseProject.id)))
    return {"in_file": len(values), "added": total - before, "updated": len(values) - (total - before), "total": total}

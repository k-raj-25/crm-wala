"""Real-estate inventory: unit statuses, tower generation, holds, and lead⇄unit matching."""
from __future__ import annotations

import datetime as dt
import decimal
import re

from flask import g, has_request_context
from sqlalchemy import and_, event, func, or_
from sqlalchemy.orm import Session, with_loader_criteria

from app.core.errors import ApiError
from app.extensions import db
from app.models import Contact, Lead, Project, Tower, Unit, UnitEvent, User
from app.models.crm import split_areas
from app.models.base import utcnow
from app.services import lead_visibility, privacy

# Single source of truth for what each colour on the building means (mirrored in the web app's constants).
STATUSES: dict[str, dict[str, str]] = {
    "vacant": {"label": "Vacant", "hint": "Empty, not listed yet"},
    "for_sale": {"label": "For sale", "hint": "Listed for sale"},
    "for_rent": {"label": "For rent", "hint": "Listed for rent"},
    "on_hold": {"label": "On hold", "hint": "Held for a client"},
    "booked": {"label": "Booked", "hint": "Token paid"},
    "sold": {"label": "Sold", "hint": "Sale completed"},
    "rented": {"label": "Rented", "hint": "Currently on rent"},
    "self_occupied": {"label": "Self occupied", "hint": "Lived in by the owner"},
}
AVAILABLE = ("vacant", "for_sale", "for_rent")  # a client could still take these
DEFAULT_HOLD_HOURS, MAX_HOLD_HOURS = 48, 24 * 30
MAX_PROJECT_PHOTOS = 10  # society photos per project
OPEN_LEAD_STATUSES = ("new", "contacted", "qualified")


def _in_member_request() -> bool:
    return has_request_context() and getattr(g, "user", None) is not None and getattr(g, "workspace", None) is not None


def can_approve() -> bool:
    """Only the workspace owner approves flats, and sees every flat. Always true outside a member's request (imports, background jobs)."""
    return not _in_member_request() or "*" in getattr(g, "permissions", set())


@event.listens_for(Session, "do_orm_execute")
def _hide_flats(state) -> None:
    """Who sees which flat, in every query a team member makes (Inventory page, building views, counts, search, matching, AI, exports):
    the owner sees all. Everyone else sees only flats that are approved and either not assigned to anyone or assigned to them.
    Imports and other server work pass `include_hidden` to see everything."""
    if not state.is_select or state.execution_options.get("include_hidden") or g.get("_flat_hook_busy") or can_approve():
        return
    g._flat_hook_busy = True  # reading g.user.id can itself load the user: that query must not come back here
    try:
        me = g.user.id
    finally:
        g._flat_hook_busy = False
    state.statement = state.statement.options(with_loader_criteria(
        Unit, lambda cls: and_(cls.is_approved.is_(True), or_(cls.assigned_to_id.is_(None), cls.assigned_to_id == me)), include_aliases=True))


def unit_number(floor: int, n: int) -> str:
    """Ground floor → 001, 002 …; floor 3 → 301, 302 …; floor 10 → 1001, 1002 …"""
    return f"{n:03d}" if floor == 0 else f"{floor}{n:02d}"


def floor_label(floor: int) -> str:
    return "Ground Floor" if floor == 0 else f"Floor {floor:02d}"


def add_floor_units(tower: Tower, floor: int, count: int, *, kind="apartment", bhk=None, area=None, sale_price=None, monthly_rent=None, status="vacant") -> list[Unit]:
    now = utcnow()
    out = []
    for i in range(1, count + 1):
        u = Unit(workspace_id=tower.workspace_id, project_id=tower.project_id, tower_id=tower.id, floor=floor, position=i, number=unit_number(floor, i),
                 kind=kind, bhk=bhk, area_sqft=area, sale_price=sale_price, monthly_rent=monthly_rent, status=status, status_changed_at=now)
        db.session.add(u)
        out.append(u)
    return out


def generate_tower(tower: Tower, units_per_floor: int, floor_units: dict[int, int] | None = None, **defaults) -> int:
    """Every floor gets `units_per_floor` flats, except the floors listed in `floor_units` ({3: 2, 9: 2})."""
    floors = ([0] if tower.has_ground else []) + list(range(1, tower.floors + 1))
    n = 0
    for f in floors:
        n += len(add_floor_units(tower, f, (floor_units or {}).get(f, units_per_floor), **defaults))
    db.session.flush()
    return n


def free_number(tower_id, number: str) -> None:
    """Removed flats are soft-deleted but still hold their number in the tower; let a new flat take it."""
    db.session.query(Unit).filter(Unit.tower_id == tower_id, Unit.number == number, Unit.deleted_at.isnot(None)).delete(synchronize_session=False)


def add_one_unit(tower: Tower, floor: int) -> Unit:
    """One more flat at the end of a floor, numbered after the last one there (a 2-flat floor 3 gets 303), and like its neighbours."""
    live = db.session.query(Unit).filter(Unit.tower_id == tower.id, Unit.deleted_at.is_(None))
    taken = {n for (n,) in live.with_entities(Unit.number)}
    on_floor = live.filter(Unit.floor == floor).order_by(Unit.position.desc()).all()
    # Copy size and price from this floor's last flat, else from the nearest floor that has flats
    like = on_floor[0] if on_floor else live.order_by(func.abs(Unit.floor - floor), Unit.floor.desc(), Unit.position.desc()).first()
    pos = (on_floor[0].position if on_floor else 0) + 1
    n = pos
    while unit_number(floor, n) in taken:
        n += 1
    number = unit_number(floor, n)
    free_number(tower.id, number)
    u = Unit(workspace_id=tower.workspace_id, project_id=tower.project_id, tower_id=tower.id, floor=floor, position=pos, number=number,
             kind=like.kind if like else "apartment", bhk=like and like.bhk, area_sqft=like and like.area_sqft, facing=like and like.facing,
             sale_price=like and like.sale_price, monthly_rent=like and like.monthly_rent,
             status=like.status if like and like.status in ("for_sale", "for_rent") else "vacant", status_changed_at=utcnow())
    db.session.add(u)
    db.session.flush()
    log_event(u, "created", to_status=u.status, note=f"Added to {floor_label(floor).lower()}")
    return u


REMOVABLE = AVAILABLE  # a flat that's held, booked, sold, rented or lived in can't just disappear


# ---- status changes --------------------------------------------------------------------------------------------------

def _fallback_status(u: Unit) -> str:
    return "for_sale" if u.sale_price else "for_rent" if u.monthly_rent else "vacant"


def log_event(unit: Unit, type_: str, *, from_status=None, to_status=None, from_custom=None, to_custom=None, note=None, lead_id=None, contact_id=None, user_id=None) -> UnitEvent:
    """Add a row to the flat's History. Rows are never edited or deleted."""
    uid = user_id or (g.user.id if getattr(g, "user", None) else None)
    e = UnitEvent(workspace_id=unit.workspace_id, unit_id=unit.id, type=type_, from_status=from_status, to_status=to_status,
                  from_custom=from_custom, to_custom=to_custom, note=(note or None) and note[:500], user_id=uid, lead_id=lead_id, contact_id=contact_id,
                  changes=[])
    db.session.add(e)
    return e


# What Edit details can change, in the order History lists them, and how each value is shown there.
# "money" and "area" values stay numbers so the app can write them in the workspace's currency/units.
EDIT_FIELDS: list[tuple[str, str, str]] = [
    ("number", "Unit number", "text"), ("kind", "Type", "kind"), ("bhk", "Size", "text"), ("area_sqft", "Area (sq ft)", "area"),
    ("facing", "Facing", "text"), ("sale_price", "Sale price", "money"), ("monthly_rent", "Monthly rent", "money"),
    ("owner_contact_id", "Flat owner", "contact"), ("assigned_to_id", "Assigned to", "user"), ("follow_up_at", "Next follow-up", "date"),
    ("is_approved", "Visible in inventory", "bool"), ("tags", "Tags", "list"), ("notes", "Notes", "text"),
]
_TEXT_MAX = 300  # long notes are cut in History; the full text stays on the flat


def _plain(v, kind: str, people: dict, users: dict, tz) -> object:
    """A stored value as History shows it. None means it was empty."""
    if v is None or v == "" or v == []:
        return None
    if kind in ("money", "area"):
        return float(v)
    if kind == "kind":
        return str(v).replace("_", " ").capitalize()
    if kind == "contact":
        return people.get(str(v)) or "Someone removed"
    if kind == "user":
        return users.get(str(v)) or "Someone removed"
    if kind == "bool":
        return "Yes" if v else "No"
    if kind == "list":
        return ", ".join(str(x) for x in v)
    if kind == "date":
        try:
            d = dt.datetime.fromisoformat(str(v))
            return (d.astimezone(tz) if tz and d.tzinfo else d).date().isoformat()
        except ValueError:
            return str(v)[:10]
    s = str(v)
    return s if len(s) <= _TEXT_MAX else s[: _TEXT_MAX - 1] + "…"


def _custom_plain(d, v) -> object:
    if v is None or v == "" or v == []:
        return None
    if d is not None and d.field_type == "checkbox":
        return "Yes" if v else "No"
    if d is not None and d.field_type == "currency":
        return float(v)
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    s = str(v)
    return s if len(s) <= _TEXT_MAX else s[: _TEXT_MAX - 1] + "…"


def edit_changes(unit: Unit, before: dict) -> list[dict]:
    """Every field Edit details changed on this flat: [{field, label, kind, from, to}]. Status has its own History row."""
    from zoneinfo import ZoneInfo

    from app.models import CustomFieldDef

    after = unit.to_dict()
    ws = getattr(g, "workspace", None)
    try:
        tz = ZoneInfo((ws.timezone if ws is not None else None) or "Asia/Kolkata")
    except Exception:  # noqa: BLE001 - a bad zone name must never stop a save
        tz = None
    changed = [(f, label, kind) for f, label, kind in EDIT_FIELDS if before.get(f) != after.get(f)]
    ids = {k: {str(x) for f, _, kind in changed if kind == k for x in (before.get(f), after.get(f)) if x} for k in ("contact", "user")}
    people = {str(r.id): f"{r.first_name} {r.last_name or ''}".strip()
              for r in db.session.query(Contact.id, Contact.first_name, Contact.last_name).filter(Contact.id.in_(ids["contact"])).all()} if ids["contact"] else {}
    users = {str(k): v for k, v in user_names(ids["user"]).items()}
    out = []
    for f, label, kind in changed:
        a, b = _plain(before.get(f), kind, people, users, tz), _plain(after.get(f), kind, people, users, tz)
        if a != b:
            out.append({"field": f, "label": label, "kind": "money" if kind == "money" else "area" if kind == "area" else "text", "from": a, "to": b})
    old_c, new_c = before.get("custom") or {}, after.get("custom") or {}
    keys = [k for k in dict.fromkeys([*old_c, *new_c]) if old_c.get(k) != new_c.get(k)]
    if keys:
        defs = {d.key: d for d in db.session.query(CustomFieldDef).filter(CustomFieldDef.workspace_id == unit.workspace_id,
                                                                         CustomFieldDef.entity_type == "unit", CustomFieldDef.key.in_(keys)).all()}
        for k in keys:
            d = defs.get(k)
            a, b = _custom_plain(d, old_c.get(k)), _custom_plain(d, new_c.get(k))
            if a != b:
                out.append({"field": f"custom.{k}", "label": d.label if d else k.replace("_", " ").capitalize(),
                            "kind": "money" if d is not None and d.field_type == "currency" else "text", "from": a, "to": b})
    return out


def log_edit(unit: Unit, before: dict, *, note: str | None = None) -> UnitEvent | None:
    """One History row for one save of Edit details, listing every field it changed (old -> new). Nothing changed, no row."""
    changes = edit_changes(unit, before)
    if not changes:
        return None
    e = log_event(unit, "edited", note=note)
    e.changes = changes
    return e


def flat_statuses(ws=None) -> list[dict]:
    """The statuses the owner made (Settings > Flat statuses): [{key, label, color, base}]. Each behaves like its built-in `base`."""
    ws = ws or getattr(g, "workspace", None)
    return list((ws.settings or {}).get("flat_statuses", [])) if ws is not None else []


def apply_status(unit: Unit, status: str, *, note: str | None = None, lead_id=None, contact_id=None, hold_hours: int | None = None, user_id=None) -> None:
    custom = next((c for c in flat_statuses() if c["key"] == status), None)
    if custom:
        status = custom["base"]
    if status not in STATUSES:
        raise ApiError(422, "validation_error", "Unknown unit status", {"status": "Choose a valid status"})
    before, before_custom = unit.status, unit.custom_status
    after_custom = custom["key"] if custom else None
    # Nothing changed only when both the built-in status and the owner's own status are the same
    # ("Ready to move" -> "Call back" share a base but are a real change and must be logged).
    if status == before and after_custom == before_custom and status != "on_hold":
        return
    unit.custom_status = after_custom
    now = utcnow()
    if status == "on_hold":
        hours = hold_hours or DEFAULT_HOLD_HOURS
        if hours < 1 or hours > MAX_HOLD_HOURS:
            raise ApiError(422, "validation_error", "A hold can last between 1 hour and 30 days", {"hold_hours": "Out of range"})
        unit.hold_until = now + dt.timedelta(hours=hours)
        unit.held_by = user_id or (g.user.id if getattr(g, "user", None) else None)
        unit.hold_lead_id = lead_id
    else:
        unit.hold_until = unit.held_by = None
        unit.hold_lead_id = lead_id if status == "booked" else None
    if status in ("booked", "sold", "rented"):
        if contact_id:
            unit.occupant_contact_id = contact_id
    elif status in ("vacant", "for_sale", "for_rent", "on_hold"):
        unit.occupant_contact_id = None if status != "on_hold" else unit.occupant_contact_id
    unit.status, unit.status_changed_at = status, now
    log_event(unit, "status", from_status=before, to_status=status, from_custom=before_custom, to_custom=after_custom, note=note,
              lead_id=lead_id, contact_id=contact_id, user_id=user_id)


def release_expired_holds(workspace_id=None) -> int:
    """Turn lapsed holds back into sellable stock. Runs lazily on reads and from the scheduler."""
    q = db.session.query(Unit).filter(Unit.status == "on_hold", Unit.hold_until.isnot(None), Unit.hold_until < utcnow(), Unit.deleted_at.is_(None))
    if workspace_id:
        q = q.filter(Unit.workspace_id == workspace_id)
    n = 0
    for u in q.all():
        before = u.status
        u.status, u.status_changed_at = _fallback_status(u), utcnow()
        u.hold_until = u.held_by = u.hold_lead_id = None
        log_event(u, "status", from_status=before, to_status=u.status, note="Hold expired", user_id=None)
        n += 1
    if n:
        db.session.flush()
    return n


# ---- stats ----------------------------------------------------------------------------------------------------------

def bhk_key(label: str) -> str:
    """'3BHK', '3 bhk + study' and '3 BHK' are one flat type (same rule as the projects list on the web)."""
    m = re.search(r"(\d+(?:\.\d)?)\s*bhk", label, re.I)
    return f"{m[1]} BHK" if m else "Studio" if re.search("studio", label, re.I) else "Penthouse" if re.search("penthouse", label, re.I) else label.strip()


def bhk_regex(key: str) -> str:
    m = re.fullmatch(r"(\d+(?:\.\d)?) BHK", key)
    if m:
        return r"(^|[^0-9.])" + m[1].replace(".", r"\.") + r"\s*bhk"
    if key in ("Studio", "Penthouse"):
        return key.lower()
    return "^" + re.sub(r"([\\^$.|?*+()\[\]{}])", r"\\\1", key.strip()) + "$"


def counts_by(group_col, ids: list) -> dict:
    """{group_id: {status: n}} for the given project/tower ids."""
    out: dict = {i: {} for i in ids}
    if not ids:
        return out
    rows = db.session.query(group_col, Unit.status, func.count()).filter(group_col.in_(ids), Unit.deleted_at.is_(None)).group_by(group_col, Unit.status).all()
    for gid, st, n in rows:
        out[gid][st] = n
    return out


def summarize(counts: dict[str, int]) -> dict:
    total = sum(counts.values())
    avail = sum(counts.get(s, 0) for s in AVAILABLE)
    closed = counts.get("sold", 0) + counts.get("rented", 0)
    return {"counts": counts, "total": total, "available": avail, "closed": closed, "occupancy_pct": round(100 * (total - avail) / total) if total else 0}


# ---- matching -------------------------------------------------------------------------------------------------------

def _num(v) -> float | None:
    return float(v) if v is not None else None


def _sale_ish(u: Unit) -> bool:
    return u.status == "for_sale" or (u.status in ("vacant", "on_hold") and u.sale_price is not None)


def _rent_ish(u: Unit) -> bool:
    return u.status == "for_rent" or (u.status in ("vacant", "on_hold") and u.monthly_rent is not None and u.sale_price is None)


def score_match(lead: Lead, u: Unit) -> tuple[int, list[str]] | None:
    """None = not a fit. Otherwise (score, human reasons)."""
    reasons: list[str] = []
    sale, rent = _sale_ish(u), _rent_ish(u)
    if lead.intent in ("buy", "invest"):
        if not sale:
            return None
        price, lo, hi = _num(u.sale_price), _num(lead.budget_min), _num(lead.budget_max)
    elif lead.intent == "rent":
        if not rent:
            return None
        price, lo, hi = _num(u.monthly_rent), _num(lead.budget_min), _num(lead.budget_max)
    elif lead.intent in (None, ""):
        if not (sale or rent):
            return None
        price, lo, hi = _num(u.sale_price) if sale else _num(u.monthly_rent), _num(lead.budget_min), _num(lead.budget_max)
    else:  # sell / lease: these are owners, not buyers
        return None
    score = 10 + (5 if u.status in ("for_sale", "for_rent") else 0)  # actively listed stock first
    if lead.bhk:
        if (u.bhk or "").lower() != lead.bhk.lower():
            return None
        score += 30
        reasons.append(u.bhk or "")
    if lead.property_type:
        if lead.property_type != u.kind:
            return None
        score += 10
    if hi is not None and price is not None:
        if price > hi * 1.1:
            return None
        score += 30 if price <= hi else 10
        reasons.append("within budget" if price <= hi else "slightly above budget")
    if lo is not None and price is not None and price < lo * 0.7:
        return None
    if lead.project_id and lead.project_id == u.project_id:
        score += 20
        reasons.append("their chosen project")
    return score, [r for r in reasons if r]


def matching_leads(unit: Unit, limit: int = 8) -> list[dict]:
    leads = db.session.query(Lead).filter(Lead.workspace_id == unit.workspace_id, Lead.deleted_at.is_(None), *lead_visibility.filters(), Lead.status.in_(OPEN_LEAD_STATUSES),
                                          or_(Lead.intent.is_(None), Lead.intent.in_(("buy", "invest", "rent")))).limit(500).all()
    scored = []
    for ld in leads:
        m = score_match(ld, unit)
        if m:
            scored.append((m[0], ld, m[1]))
    scored.sort(key=lambda t: (-t[0], t[1].created_at))
    return [{"id": str(ld.id), "name": ld.name, "phone": privacy.mask_value(ld.phone), "intent": ld.intent, "bhk": ld.bhk, "budget_min": _num(ld.budget_min),
             "budget_max": _num(ld.budget_max), "status": ld.status, "score": s, "reasons": r} for s, ld, r in scored[:limit]]


def _area_words(text: str | None) -> list[str]:
    import re

    return [w for w in re.split(r"[,/;&]+|\band\b|\bor\b", (text or "").lower()) if len(w.strip()) >= 3 and w.strip() not in ("any", "anywhere")]


def area_match(lead: Lead, p: Project | None) -> str | None:
    """The part of the lead's preferred areas this project is in ("Sector 67"), or None. Any one of the areas counts, and a
    sector or locality beats a city-only match ("Gurgaon"), whichever order the areas were added in."""
    areas = lead.locations or split_areas(lead.location)
    if not p or not areas:
        return None
    where = " ".join(x for x in (p.name, p.city, p.locality, p.sector, p.address) if x).lower()
    hits = []
    for area in areas:
        for w in _area_words(area):
            w = " ".join(w.split())
            if w in where or (w.replace("sector ", "sec ") in where) or (w.replace("sec ", "sector ") in where):
                hits.append(w.title())
    return next((h for h in hits if not _city_only(h, p)), hits[0] if hits else None)


def _city_only(area: str, p: Project | None) -> bool:
    """Matched just the city ("Gurgaon"), which says far less than a sector or locality."""
    return bool(p and p.city and area.lower() == p.city.lower())


def matching_units(lead: Lead, limit: int = 12) -> list[Unit]:
    q = db.session.query(Unit).filter(Unit.workspace_id == lead.workspace_id, Unit.deleted_at.is_(None), Unit.status.in_(AVAILABLE + ("on_hold",)))
    if lead.project_id:
        q = q.order_by((Unit.project_id == lead.project_id).desc(), Unit.sale_price)
    projects = {p.id: p for p in db.session.query(Project).filter(Project.workspace_id == lead.workspace_id, Project.deleted_at.is_(None))} if lead.location else {}
    scored = []
    for u in q.limit(1500).all():
        if u.status == "on_hold" and u.hold_lead_id and u.hold_lead_id != lead.id:
            continue  # held for someone else
        m = score_match(lead, u)
        if m:
            s, r = m
            area = area_match(lead, projects.get(u.project_id))
            if area:
                s, r = s + (5 if _city_only(area, projects.get(u.project_id)) else 15), r + [f"in {area}"]
            scored.append((s, u, r))
    scored.sort(key=lambda t: -t[0])
    out = []
    for s, u, r in scored[:limit]:
        u._match = {"score": s, "reasons": r}  # type: ignore[attr-defined]
        out.append(u)
    return out


def matching_projects(lead: Lead, limit: int = 4) -> list[dict]:
    """Societies worth suggesting to this lead: where their flats fit, plus projects in their preferred area when no exact flat does."""
    projects = {p.id: p for p in db.session.query(Project).filter(Project.workspace_id == lead.workspace_id, Project.deleted_at.is_(None))}
    if not projects or lead.intent in ("sell", "lease"):
        return []
    units = db.session.query(Unit).filter(Unit.workspace_id == lead.workspace_id, Unit.deleted_at.is_(None), Unit.status.in_(AVAILABLE + ("on_hold",))).limit(3000).all()
    rent = lead.intent == "rent"
    agg: dict = {}
    for u in units:
        if u.status == "on_hold" and u.hold_lead_id != lead.id:
            continue
        a = agg.setdefault(u.project_id, {"fits": 0, "best": 0, "best_unit": None, "available": 0, "prices": [], "bhks": set(), "fit_prices": []})
        a["available"] += 1
        price = _num(u.monthly_rent if rent else u.sale_price)
        if price is not None:
            a["prices"].append(price)
        if u.bhk:
            a["bhks"].add(u.bhk)
        m = score_match(lead, u)
        if m:
            a["fits"] += 1
            if price is not None:
                a["fit_prices"].append(price)
            if m[0] > a["best"]:
                a["best"], a["best_unit"] = m[0], u
    hi = _num(lead.budget_max)
    out = []
    for pid, a in agg.items():
        p = projects.get(pid)
        if not p:
            continue
        area = area_match(lead, p)
        if lead.property_type and lead.property_type != "apartment" and p.kind == "residential" and not a["fits"]:
            continue
        reasons: list[str] = []
        score = 0
        if a["fits"]:
            score += 40 + a["best"] + min(a["fits"], 10)
            reasons.append(f"{a['fits']} flat{'s' if a['fits'] != 1 else ''} fit{'s' if a['fits'] == 1 else ''} their needs")
        if area:
            score += 10 if _city_only(area, p) else 30
            reasons.append(f"in {area}")
        if lead.project_id == pid:
            score += 25
            reasons.append("the project they asked about")
        if not a["fits"]:
            if not (area or lead.project_id == pid):
                continue
            # Right area but no exact flat: say what's close, so the rep can pitch it honestly.
            lo = min(a["prices"]) if a["prices"] else None
            if hi is not None and lo is not None and lo > hi * 1.3:
                continue
            if lead.bhk and a["bhks"] and lead.bhk not in a["bhks"]:
                reasons.append(f"has {', '.join(sorted(a['bhks']))}, not {lead.bhk}")
            elif hi is not None and lo is not None and lo > hi:
                reasons.append("a little above budget")
        if p.stage == "ready":
            reasons.append("ready to move")
        elif p.possession_date:
            reasons.append(f"possession {p.possession_date:%b %Y}")
        prices = a["fit_prices"] or a["prices"]
        best = a["best_unit"]
        out.append({"id": str(p.id), "name": p.name, "developer": p.developer, "where": ", ".join(x for x in (p.sector or p.locality, p.city) if x) or None,
                    "cover_url": p.cover_url, "stage": p.stage, "score": score, "reasons": reasons, "fits": a["fits"], "available": a["available"],
                    "price_from": min(prices) if prices else None, "price_to": max(prices) if prices else None, "rent": rent,
                    "bhks": sorted(a["bhks"]), "best_unit": {"id": str(best.id), "tower_id": str(best.tower_id), "number": best.number} if best else None})
    out.sort(key=lambda r: -r["score"])
    return out[:limit]


def people(ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = db.session.query(Contact.id, Contact.first_name, Contact.last_name, Contact.phone).filter(Contact.id.in_(ids)).all()
    return {r.id: {"id": str(r.id), "name": f"{r.first_name} {r.last_name or ''}".strip(), "phone": privacy.mask_value(r.phone)} for r in rows}


def user_names(ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {r.id: r.name for r in db.session.query(User.id, User.name).filter(User.id.in_(ids)).all()}


def money(v) -> float | None:
    return float(v) if isinstance(v, (decimal.Decimal, int, float)) else None



def link_project(data: dict) -> dict:
    """If a record points at a unit but not a project, take the project from the unit."""
    if data.get("unit_id") and not data.get("project_id"):
        data["project_id"] = db.session.query(Unit.project_id).filter(Unit.id == data["unit_id"]).scalar()
    return data


def sync_deal_to_unit(deal, stage_kind: str) -> None:
    """A deal won on a unit closes the unit (sold or rented); a deal lost releases a held/booked unit."""
    if not deal.unit_id or stage_kind not in ("won", "lost"):
        return
    unit = db.session.get(Unit, deal.unit_id)
    if unit is None or unit.deleted_at is not None:
        return
    if stage_kind == "won":
        status = "rented" if (unit.status in ("for_rent", "rented") or (unit.monthly_rent and not unit.sale_price)) else "sold"
        apply_status(unit, status, note=f"Deal won: {deal.name}", contact_id=deal.contact_id)
    elif unit.status in ("on_hold", "booked"):
        apply_status(unit, _fallback_status(unit), note=f"Deal lost: {deal.name}")


def labels_for(unit_ids: set, project_ids: set) -> tuple[dict, dict]:
    """({unit_id: "801 · Tower D-13 · Ireo Victory Valley"}, {project_id: "Ireo Victory Valley"}) for list serializers."""
    unit_ids, project_ids = {i for i in unit_ids if i}, {i for i in project_ids if i}
    units: dict = {}
    if unit_ids:
        rows = db.session.query(Unit.id, Unit.number, Tower.name, Project.name, Unit.project_id).join(Tower, Tower.id == Unit.tower_id).join(
            Project, Project.id == Unit.project_id).filter(Unit.id.in_(unit_ids)).all()
        units = {r[0]: f"{r[1]} · {r[2]} · {r[3]}" for r in rows}
        project_ids |= {r[4] for r in rows}
    projects = {r.id: r.name for r in db.session.query(Project.id, Project.name).filter(Project.id.in_(project_ids)).all()} if project_ids else {}
    return units, projects


def follow_up_due(day: dt.date) -> dt.datetime:
    """A follow-up is a date; the reminder fires at 9 AM that day in the workspace's time zone."""
    from zoneinfo import ZoneInfo
    try:
        tz = ZoneInfo(getattr(g.workspace, "timezone", None) or "Asia/Kolkata")
    except Exception:  # unknown zone name saved in settings
        tz = ZoneInfo("Asia/Kolkata")
    return dt.datetime.combine(day, dt.time(9, 0), tzinfo=tz).astimezone(dt.timezone.utc)


def sync_follow_up_task(unit: Unit) -> None:
    """Keep exactly one open follow-up task (and so one pop-up reminder) for the flat's Next follow-up date.
    Set or change the date: the task moves. Clear it: the task goes. A task someone already completed is left alone."""
    from app.models import Task
    q = db.session.query(Task).filter(Task.unit_id == unit.id, Task.kind == "follow_up", Task.deleted_at.is_(None), Task.status != "completed")
    task = q.first()
    if unit.follow_up_at is None:
        if task:
            task.deleted_at = utcnow()
        return
    me = g.user.id if getattr(g, "user", None) else None
    title = f"Follow up on {unit.name}"
    if task is None:
        task = Task(workspace_id=unit.workspace_id, unit_id=unit.id, kind="follow_up", title=title, created_by=me)
        db.session.add(task)
    task.assignee_id = unit.assigned_to_id or task.assignee_id or me
    task.due_at = unit.follow_up_at
    task.title = title

"""Broker Requirements: queries from brokers outside the CRM, tracked on one page.

Two kinds:
- `has_property`: the broker has a flat (to sell or rent out) and wants a buyer or tenant. It is matched against our open
  leads (same rules as a flat's "matching leads") and against other brokers' `needs_property` entries.
- `needs_property`: the broker has a client and wants a flat. It is matched against our free flats (Inventory) and against
  other brokers' `has_property` entries.

Each one has a status (New, Working on it, Shared, Deal done, Dropped), a person looking after it, and an optional follow-up
date and time: that becomes one follow-up task (9 AM when no time is picked) in their Today's Plan (so it pops up as a reminder), moved when the date
moves and removed when it's cleared or the entry is closed. What happened is kept in an add-only `updates` log; status changes
and "shared with" are written there too. Who sees what is the same as Rentals: the owner and admins see all, others see the
ones they look after or added, and those of the people who report to them.
"""
from __future__ import annotations

import datetime as dt
import re
from types import SimpleNamespace

from flask import g

from app.core.errors import ApiError, forbidden
from app.extensions import db
from app.models import BrokerRequirement, Lead, Project, Task, Tower, Unit, User, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.models.crm import split_areas
from app.services import inventory, lead_visibility, privacy

KINDS = {"has_property": "Broker has a flat", "needs_property": "Broker has a client"}
DEALS = {"sale": "Sale", "rent": "Rent"}
STATUSES = {"new": "New", "working": "Working on it", "shared": "Shared", "closed": "Deal done", "dropped": "Dropped"}
OPEN = ("new", "working", "shared")
PAYMENT_TERMS = {"cheque": "Cheque", "cash": "Cash"}
DEFAULT_TIME = dt.time(9, 0)
PROPERTY_TYPES = ("apartment", "villa", "plot", "office", "shop", "other")
FIELDS = ("kind", "deal", "broker_name", "broker_phone", "broker_firm", "client_name", "property_type", "bhk", "area_sqft", "location",
          "project_id", "price_min", "price_max", "details", "commission", "status", "follow_up_date", "follow_up_time",
          "payment_terms", "owner_id")


# ---- who sees what ----------------------------------------------------------------------------

def scope(member: WorkspaceMember, permissions) -> set | None:
    """None = every entry (owner, admin). Otherwise the people whose entries this person sees: themselves and those reporting to them."""
    from app.services.reminders import visible_users

    s = visible_users(member, permissions)
    return None if s is None else (s | {member.user_id})


def visible(q, sc: set | None, user_id):
    if sc is None:
        return q
    return q.filter((BrokerRequirement.owner_id.in_(sc)) | (BrokerRequirement.created_by == user_id))


def check_owner(sc: set | None, owner_id) -> None:
    if owner_id is None or sc is None or owner_id in sc:
        return
    raise forbidden("You can only give broker requirements to yourself or the people who report to you.", "permission_denied")


def today(ws: Workspace) -> dt.date:
    from app.services import attendance

    return utcnow().astimezone(attendance.tz(ws)).date()


# ---- reading --------------------------------------------------------------------------------

def _money(v) -> float | None:
    return None if v is None else float(v)


def title(r: BrokerRequirement) -> str:
    """'3 BHK apartment for sale in Sector 54' — what the broker has or wants, in a few words."""
    what = " ".join(x for x in (r.bhk, r.property_type if r.property_type and r.property_type != "other" else None) if x) or "Property"
    deal = "for rent" if r.deal == "rent" else "for sale"
    if r.kind == "needs_property":
        deal = "to rent" if r.deal == "rent" else "to buy"
    where = r.location or (db.session.get(Project, r.project_id).name if r.project_id else None)
    return f"{what[0].upper()}{what[1:]} {deal}" + (f" in {where}" if where else "")


def rows(items: list[BrokerRequirement], ws: Workspace) -> list[dict]:
    on = today(ws)
    ids = {i.owner_id for i in items} | {i.created_by for i in items} | {u.get("by") for i in items for u in (i.updates or []) if u.get("by")}
    users = {str(u.id): u.name for u in db.session.query(User.id, User.name).filter(User.id.in_({x for x in ids if x}))}
    projects = {p.id: p.name for p in db.session.query(Project.id, Project.name).filter(Project.id.in_({i.project_id for i in items if i.project_id}))}
    out = []
    for i in items:
        due = i.follow_up_date
        out.append({
            "id": str(i.id), "kind": i.kind, "kind_label": KINDS.get(i.kind, i.kind), "deal": i.deal, "title": title(i),
            "broker_name": i.broker_name, "broker_phone": i.broker_phone, "broker_firm": i.broker_firm, "client_name": i.client_name,
            "property_type": i.property_type, "bhk": i.bhk, "area_sqft": _money(i.area_sqft), "location": i.location,
            "project_id": str(i.project_id) if i.project_id else None, "project_name": projects.get(i.project_id),
            "price_min": _money(i.price_min), "price_max": _money(i.price_max), "details": i.details, "commission": i.commission,
            "status": i.status, "status_label": STATUSES.get(i.status, i.status),
            "follow_up_date": due.isoformat() if due else None,
            "follow_up_time": i.follow_up_time.strftime("%H:%M") if i.follow_up_time else None,
            "payment_terms": i.payment_terms, "payment_terms_label": PAYMENT_TERMS.get(i.payment_terms) if i.payment_terms else None,
            "follow_up_due": bool(due and due <= on and i.status in OPEN),
            "owner_id": str(i.owner_id) if i.owner_id else None, "owner_name": users.get(str(i.owner_id)),
            "created_by_name": users.get(str(i.created_by)),
            "updates": [{**u, "by_name": users.get(u.get("by"))} for u in reversed(i.updates or [])],
            "shared": list(reversed(i.shared or [])),
            "closed_at": i.closed_at.isoformat() if i.closed_at else None,
            "created_at": i.created_at.isoformat() if i.created_at else None,
            "updated_at": i.updated_at.isoformat() if i.updated_at else None,
        })
    return out


# ---- writing --------------------------------------------------------------------------------

def log(r: BrokerRequirement, text: str, by=None) -> None:
    """Add a line to its updates (add-only)."""
    me = by or (g.user.id if getattr(g, "user", None) else None)
    r.updates = [*(r.updates or []), {"at": utcnow().isoformat(), "by": str(me) if me else None, "text": text[:1000]}]


def apply(r: BrokerRequirement, ws: Workspace, data: dict) -> None:
    data = {k: v for k, v in data.items() if k in FIELDS}
    for k in ("broker_name", "broker_phone", "broker_firm", "client_name", "location", "commission", "bhk", "details"):
        if k in data and isinstance(data[k], str):
            data[k] = data[k].strip() or None
    if data.get("bhk"):
        data["bhk"] = inventory.bhk_key(data["bhk"])
    if data.get("project_id"):
        p = db.session.query(Project).filter_by(id=data["project_id"], workspace_id=ws.id).one_or_none()
        if p is None or p.deleted_at is not None:
            raise ApiError(422, "validation_error", "That project wasn't found.", {"project_id": "Not found"})
    if data.get("owner_id"):
        if not db.session.query(WorkspaceMember).filter_by(workspace_id=ws.id, user_id=data["owner_id"], status="active").one_or_none():
            raise ApiError(422, "validation_error", "Pick someone in your team.", {"owner_id": "Not a team member"})
    old_status = r.status
    for k, v in data.items():
        setattr(r, k, v)
    if not r.broker_name:
        raise ApiError(422, "validation_error", "Which broker is it from?", {"broker_name": "Required"})
    if r.kind not in KINDS:
        raise ApiError(422, "validation_error", "Does the broker have a flat or a client?", {"kind": "Pick one"})
    if r.payment_terms is not None and r.payment_terms not in PAYMENT_TERMS:
        raise ApiError(422, "validation_error", "Payment terms are Cheque or Cash.", {"payment_terms": "Pick Cheque or Cash"})
    if r.price_min is not None and r.price_max is not None and r.price_min > r.price_max:
        raise ApiError(422, "validation_error", "The budget's lower end is above its upper end.", {"price_min": "Above the maximum"})
    if old_status and r.status != old_status:
        set_status(r, r.status, old_status)


def follow_up_text(r: BrokerRequirement) -> str:
    """'Follow-up: 18 Dec 2026, 4:30 PM' for the updates log."""
    if not r.follow_up_date:
        return "Follow-up date cleared"
    at = f", {r.follow_up_time.strftime('%I:%M %p').lstrip('0')}" if r.follow_up_time else ""
    return f"Follow-up: {r.follow_up_date:%d %b %Y}{at}"


def set_status(r: BrokerRequirement, status: str, old: str | None = None) -> None:
    if status not in STATUSES:
        raise ApiError(422, "validation_error", "That status isn't valid.", {"status": "Unknown"})
    old = old if old is not None else r.status
    r.status = status
    r.closed_at = utcnow() if status not in OPEN else None
    if old != status:
        log(r, f"Status: {STATUSES.get(old, old)} → {STATUSES[status]}")


def sync_task(r: BrokerRequirement, ws: Workspace) -> None:
    """Keep one open follow-up task for the follow-up date. Move it with the date; remove it when the date is cleared or the entry closes.
    A task someone already completed is left alone (a new date then makes a new one)."""
    task = db.session.get(Task, r.task_id) if r.task_id else None
    if task is not None and (task.deleted_at is not None or task.status == "completed"):
        task = None
    if r.follow_up_date is None or r.status not in OPEN or r.deleted_at is not None:
        if task is not None:
            task.deleted_at = utcnow()
        r.task_id = None
        return
    from app.services import attendance

    due = dt.datetime.combine(r.follow_up_date, r.follow_up_time or DEFAULT_TIME, tzinfo=attendance.tz(ws)).astimezone(dt.timezone.utc)
    name = f"{r.broker_name}" + (f" ({r.broker_firm})" if r.broker_firm else "")
    ttl = f"Follow up with broker {name}: {title(r)}"[:240]
    if task is None:
        task = Task(workspace_id=ws.id, kind="follow_up", created_by=g.user.id if getattr(g, "user", None) else None, title=ttl)
        db.session.add(task)
    task.title = ttl
    task.description = (r.details or "")[:2000] or None
    task.assignee_id = r.owner_id or task.assignee_id
    task.due_at = due
    task.link = f"/app/broker-requirements?open={r.id}"
    db.session.flush()
    r.task_id = task.id


# ---- matching -------------------------------------------------------------------------------

def _price(v) -> float | None:
    return float(v) if v is not None else None


def _words(text: str | None) -> set[str]:
    """Place words worth comparing: 'Sector 54, Gurgaon' -> {'sector 54', 'gurgaon'}."""
    out = set()
    for area in split_areas(text or ""):
        for w in re.split(r"[,/;&]+|\band\b|\bor\b", area.lower()):
            w = " ".join(w.replace("sec ", "sector ").split())
            if len(w) >= 3 and w not in ("any", "anywhere"):
                out.add(w)
    return out


def _place(r: BrokerRequirement) -> SimpleNamespace:
    p = db.session.get(Project, r.project_id) if r.project_id else None
    bits = [r.location, *(x for x in ((p.name, p.city, p.locality, p.sector, p.address) if p else ()) if x)]
    return SimpleNamespace(name=" ".join(b for b in bits if b), city=p.city if p else None, locality=None, sector=None, address=None)


def _as_lead(r: BrokerRequirement) -> SimpleNamespace:
    """A broker's client looking for a flat, in the shape the inventory matcher reads."""
    return SimpleNamespace(id=None, workspace_id=r.workspace_id, intent="rent" if r.deal == "rent" else "buy", bhk=r.bhk, property_type=r.property_type
                           if r.property_type in PROPERTY_TYPES[:-1] else None, budget_min=r.price_min, budget_max=r.price_max, project_id=r.project_id,
                           locations=split_areas(r.location), location=r.location)


def _as_unit(r: BrokerRequirement, kind: str | None) -> SimpleNamespace:
    """A broker's flat, in the shape the lead matcher reads."""
    rent = r.deal == "rent"
    return SimpleNamespace(status="for_rent" if rent else "for_sale", sale_price=None if rent else r.price_max, monthly_rent=r.price_max if rent else None,
                           bhk=r.bhk, kind=r.property_type if r.property_type in PROPERTY_TYPES[:-1] else kind, project_id=r.project_id)


def _broker_fit(have: BrokerRequirement, want: BrokerRequirement) -> tuple[int, list[str]] | None:
    """Does broker A's flat suit broker B's client?"""
    if have.deal != want.deal:
        return None
    score, reasons = 10, []
    if have.bhk and want.bhk:
        if have.bhk.lower() != want.bhk.lower():
            return None
        score += 30
        reasons.append(have.bhk)
    if have.property_type and want.property_type and "other" not in (have.property_type, want.property_type):
        if have.property_type != want.property_type:
            return None
        score += 10
    price, lo, hi = _price(have.price_max), _price(want.price_min), _price(want.price_max)
    if price is not None and hi is not None:
        if price > hi * 1.1:
            return None
        score += 30 if price <= hi else 10
        reasons.append("within budget" if price <= hi else "slightly above budget")
    if price is not None and lo is not None and price < lo * 0.7:
        return None
    if have.project_id and have.project_id == want.project_id:
        score += 20
        reasons.append("same society")
    else:
        common = _words(have.location) & _words(want.location)
        if common:
            score += 15
            reasons.append(f"in {sorted(common, key=len)[-1].title()}")
    return score, reasons


def _unit_labels(units: list[Unit]) -> dict:
    towers = {t.id: t.name for t in db.session.query(Tower.id, Tower.name).filter(Tower.id.in_({u.tower_id for u in units}))} if units else {}
    projects = {p.id: p.name for p in db.session.query(Project.id, Project.name).filter(Project.id.in_({u.project_id for u in units}))} if units else {}
    return {u.id: " · ".join(x for x in (f"{inventory_kind(u)} {u.number}", towers.get(u.tower_id), projects.get(u.project_id)) if x) for u in units}


def inventory_kind(u: Unit) -> str:
    return {"villa": "Villa", "shop": "Shop", "office": "Office", "plot": "Plot"}.get(u.kind, "Flat")


def matches(r: BrokerRequirement, limit: int = 8) -> dict:
    """What we could offer: leads for a broker's flat, flats for a broker's client, and other brokers' entries on the other side."""
    out: dict = {"leads": [], "units": [], "brokers": []}
    if r.kind == "has_property":
        place = _place(r)
        leads = db.session.query(Lead).filter(Lead.workspace_id == r.workspace_id, Lead.deleted_at.is_(None), *lead_visibility.filters(),
                                              Lead.status.in_(inventory.OPEN_LEAD_STATUSES),
                                              (Lead.intent.is_(None)) | Lead.intent.in_(("rent",) if r.deal == "rent" else ("buy", "invest"))).limit(800).all()
        scored = []
        for ld in leads:
            m = inventory.score_match(ld, _as_unit(r, ld.property_type))
            if not m:
                continue
            s, why = m
            area = inventory.area_match(ld, place)
            if area:
                s, why = s + 15, [*why, f"wants {area}"]
            scored.append((s, ld, why))
        scored.sort(key=lambda t: (-t[0], t[1].created_at))
        out["leads"] = [{"id": str(ld.id), "name": ld.name, "phone": privacy.mask_value(ld.phone), "intent": ld.intent, "bhk": ld.bhk,
                         "budget_min": _price(ld.budget_min), "budget_max": _price(ld.budget_max), "status": ld.status, "score": s, "reasons": why}
                        for s, ld, why in scored[:limit]]
    else:
        want = _as_lead(r)
        projects = {p.id: p for p in db.session.query(Project).filter(Project.workspace_id == r.workspace_id, Project.deleted_at.is_(None))} if r.location else {}
        q = db.session.query(Unit).filter(Unit.workspace_id == r.workspace_id, Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE))
        scored = []
        for u in q.limit(2000).all():
            m = inventory.score_match(want, u)
            if not m:
                continue
            s, why = m
            area = inventory.area_match(want, projects.get(u.project_id))
            if area:
                s, why = s + 15, [*why, f"in {area}"]
            scored.append((s, u, why))
        scored.sort(key=lambda t: -t[0])
        top = scored[:limit]
        labels = _unit_labels([u for _, u, _ in top])
        out["units"] = [{"id": str(u.id), "project_id": str(u.project_id), "label": labels.get(u.id), "bhk": u.bhk, "status": u.status,
                         "price": _price(u.monthly_rent if r.deal == "rent" else u.sale_price), "area_sqft": _price(u.area_sqft), "score": s, "reasons": why}
                        for s, u, why in top]
    other = "needs_property" if r.kind == "has_property" else "has_property"
    sc = scope(g.member, g.permissions) if getattr(g, "member", None) is not None else None
    q = visible(db.session.query(BrokerRequirement).filter(BrokerRequirement.workspace_id == r.workspace_id, BrokerRequirement.deleted_at.is_(None),
                                                           BrokerRequirement.kind == other, BrokerRequirement.status.in_(OPEN),
                                                           BrokerRequirement.id != r.id), sc, getattr(getattr(g, "user", None), "id", None))
    scored = []
    for o in q.limit(500).all():
        m = _broker_fit(r, o) if r.kind == "has_property" else _broker_fit(o, r)
        if m:
            scored.append((m[0], o, m[1]))
    scored.sort(key=lambda t: -t[0])
    out["brokers"] = [{"id": str(o.id), "broker_name": o.broker_name, "broker_firm": o.broker_firm, "title": title(o), "price_min": _price(o.price_min),
                       "price_max": _price(o.price_max), "status": o.status, "score": s, "reasons": why} for s, o, why in scored[:limit]]
    return out


def share(r: BrokerRequirement, kind: str, ident: str, label: str) -> None:
    """Remember that a match was passed on (a lead told about the broker's flat, our flat sent to the broker, two brokers put in touch)."""
    if any(x.get("type") == kind and x.get("id") == ident for x in (r.shared or [])):
        return
    me = g.user.id if getattr(g, "user", None) else None
    r.shared = [*(r.shared or []), {"type": kind, "id": ident, "label": label[:200], "at": utcnow().isoformat(), "by": str(me) if me else None}]
    what = {"lead": "lead", "unit": "our flat", "broker": "broker's entry"}[kind]
    log(r, f"Shared {what}: {label[:200]}")
    if r.status == "new" or r.status == "working":
        set_status(r, "shared")

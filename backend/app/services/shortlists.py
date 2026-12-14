"""Shortlists: a rep picks flats for one lead or client and sends them as a no-login link (/l/<token>).

The client sees a branded page with one card per pick and marks each one Like / Maybe / Not for me (with a reason), then sends
their choices and can ask for a site visit. A pick is one of:

- `unit`: a flat from Inventory (photos, tower, floor, size, facing, live price and status, the floor plan of its layout);
- `project`: a whole society, for new launches without flat-level details (its photos, layouts, price range);
- `broker`: a flat an outside broker has (Broker Requirements, "Broker has a flat"). Only what the flat is, where and the asking
  price go on the page: never the broker's name, number, firm, commission or notes.

Privacy: the page has no phone numbers and shows the rep by name only (as the society page does). Reps can pick only flats they
may work on (Settings > Project access) and broker entries they can see, for leads they can see.

Unlike the society page's signed links, the token is random and stored, so a rep can turn a link off and it expires after
`EXPIRES_DAYS`. Opens, per-flat views and answers are written on the shortlist; the lead's timeline gets "opened" (at most once
every few hours) and the client's answers, and the rep gets alerts for both.
"""
from __future__ import annotations

import datetime as dt
import secrets
import uuid

from flask import current_app, g
from sqlalchemy import func, or_

from app.core.errors import ApiError
from app.extensions import db
from app.models import (
    BrokerRequirement, Contact, FileAsset, Lead, Project, Shortlist, ShortlistItem, Task, Tower, Unit, User, Workspace, WorkspaceMember,
)
from app.models.base import utcnow
from app.services import inventory, project_access
from app.services.comparison import STAGES, _indian_digits, inr
from app.services.society_comparison import _key

MAX_ITEMS = 12
EXPIRES_DAYS = 30
OPEN_NOTICE_EVERY = dt.timedelta(hours=6)
KINDS = ("unit", "project", "broker")
REACTIONS = {"like": "Liked", "maybe": "Maybe", "no": "Not for me"}
REASONS = ("Too costly", "Location", "Floor", "Size", "Layout", "Facing", "Possession date")
PUBLIC_KINDS = ("photo", "floor_plan", "brochure")
MAX_PHOTOS = 6


# ---- links ----------------------------------------------------------------------------------

def new_token() -> str:
    return secrets.token_urlsafe(24)  # 32 characters, 192 bits


def page_url(token: str) -> str:
    return f"{current_app.config['WEB_ORIGIN']}/l/{token}"


def file_url(token: str, fid, *, download: bool = False) -> str:
    return f"{current_app.config['WEB_ORIGIN']}/api/v1/public/shortlists/{token}/files/{fid}" + ("?download=1" if download else "")


def state(s: Shortlist) -> str:
    """live | off (the rep turned it off) | expired."""
    if s.revoked_at is not None or s.deleted_at is not None:
        return "off"
    if s.expires_at is not None and s.expires_at <= utcnow():
        return "expired"
    return "live"


# ---- what a rep may pick --------------------------------------------------------------------

def _broker_scope():
    from app.services import broker_requirements as br

    return br.scope(g.member, g.permissions)


def broker_query():
    """Open 'Broker has a flat' entries this person can see."""
    from app.services import broker_requirements as br

    q = db.session.query(BrokerRequirement).filter(BrokerRequirement.workspace_id == g.workspace.id, BrokerRequirement.deleted_at.is_(None),
                                                   BrokerRequirement.kind == "has_property", BrokerRequirement.status.in_(br.OPEN))
    return br.visible(q, _broker_scope(), g.user.id)


def unit_labels(units: list[Unit]) -> dict:
    towers = {t.id: t.name for t in db.session.query(Tower.id, Tower.name).filter(Tower.id.in_({u.tower_id for u in units}))} if units else {}
    projects = {p.id: p.name for p in db.session.query(Project.id, Project.name).filter(Project.id.in_({u.project_id for u in units}))} if units else {}
    return {u.id: " · ".join(x for x in (f"{u.bhk + ' ' if u.bhk else ''}{u.number}", towers.get(u.tower_id), projects.get(u.project_id)) if x) for u in units}


def _price_of(u: Unit, intent: str | None) -> tuple[float | None, bool]:
    """(price, is_rent): the rent for a lead who wants to rent, otherwise the sale price, whichever the flat has."""
    sale, rent = inventory._num(u.sale_price), inventory._num(u.monthly_rent)
    if intent == "rent" and rent is not None:
        return rent, True
    if sale is not None:
        return sale, False
    return rent, rent is not None


def candidates(lead: Lead | None, q: str = "") -> dict:
    """What the picker offers: flats (the lead's matches first, or a search), societies and outside brokers' flats."""
    term = (q or "").strip()[:80]
    like = f"%{term}%"
    intent = lead.intent if lead else None

    units: list[Unit]
    reasons: dict = {}
    if lead is not None and not term:
        units = [u for u in inventory.matching_units(lead, limit=24) if project_access.can_edit_unit(u)][:12]
        reasons = {u.id: getattr(u, "_match", {}).get("reasons", []) for u in units}
    else:
        uq = db.session.query(Unit).join(Project, Project.id == Unit.project_id).outerjoin(Tower, Tower.id == Unit.tower_id).filter(
            Unit.workspace_id == g.workspace.id, Unit.deleted_at.is_(None), Project.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE + ("on_hold",)))
        limit = project_access.clause(Unit.project_id)
        if limit is not None:
            uq = uq.filter(or_(limit, Unit.assigned_to_id == g.user.id))
        if term:
            uq = uq.filter(or_(Unit.number.ilike(like), Unit.bhk.ilike(like), Project.name.ilike(like), Project.sector.ilike(like),
                               Project.locality.ilike(like), Tower.name.ilike(like)))
        units = uq.order_by(Project.name, Tower.name, Unit.floor, Unit.position).limit(30).all()
    labels = unit_labels(units)
    cur = g.workspace.currency or "INR"
    flats = []
    for u in units:
        price, rent = _price_of(u, intent)
        flats.append({"kind": "unit", "id": str(u.id), "label": labels[u.id], "status": u.status, "matched": u.id in reasons,
                      "reasons": reasons.get(u.id, []), "area_sqft": inventory._num(u.area_sqft), "facing": u.facing,
                      "price": f"{inr(price, currency=cur)}{'/month' if rent else ''}" if price is not None else None})

    pq = project_access.apply(db.session.query(Project).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None)), Project.id)
    if term:
        pq = pq.filter(or_(Project.name.ilike(like), Project.sector.ilike(like), Project.locality.ilike(like), Project.city.ilike(like), Project.developer.ilike(like)))
    projects = []
    for p in pq.order_by(Project.name).limit(12 if term else 8).all():
        where = ", ".join(x for x in (p.sector, p.locality, p.city) if x)
        projects.append({"kind": "project", "id": str(p.id), "label": p.name, "sub": " · ".join(x for x in (where, STAGES.get(p.stage, p.stage)) if x)})

    bq = broker_query()
    if term:
        bq = bq.filter(or_(BrokerRequirement.location.ilike(like), BrokerRequirement.bhk.ilike(like), BrokerRequirement.property_type.ilike(like)))
    if intent in ("buy", "invest"):
        bq = bq.filter(BrokerRequirement.deal == "sale")
    elif intent == "rent":
        bq = bq.filter(BrokerRequirement.deal == "rent")
    brokers = [broker_pick(r, cur) for r in bq.order_by(BrokerRequirement.updated_at.desc()).limit(20).all()]
    return {"flats": flats, "projects": projects, "brokers": brokers, "max": MAX_ITEMS}


def broker_pick(r: BrokerRequirement, cur: str) -> dict:
    from app.services import broker_requirements as br

    price = inventory._num(r.price_max)
    return {"kind": "broker", "id": str(r.id), "label": br.title(r), "sub": f"From broker {r.broker_name}",
            "price": f"{inr(price, currency=cur)}{'/month' if r.deal == 'rent' else ''}" if price is not None else None}


def _resolve_pick(kind: str, ident: uuid.UUID, intent: str | None) -> tuple[dict, str]:
    """The item's columns and its label, after checking this person may share it."""
    from app.services import broker_requirements as br

    if kind == "unit":
        u = db.session.query(Unit).join(Project, Project.id == Unit.project_id).filter(
            Unit.id == ident, Unit.workspace_id == g.workspace.id, Unit.deleted_at.is_(None), Project.deleted_at.is_(None)).one_or_none()
        if u is None or not project_access.can_edit_unit(u):
            raise ApiError(422, "validation_error", "One of the flats isn't available to you.", {"items": "Flat not found"})
        return {"unit_id": u.id, "project_id": u.project_id}, unit_labels([u])[u.id]
    if kind == "project":
        p = db.session.query(Project).filter(Project.id == ident, Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None)).one_or_none()
        if p is None or not project_access.can_open(p.id):
            raise ApiError(422, "validation_error", "One of the societies isn't available to you.", {"items": "Society not found"})
        return {"project_id": p.id}, p.name
    r = broker_query().filter(BrokerRequirement.id == ident).one_or_none()
    if r is None:
        raise ApiError(422, "validation_error", "One of the broker flats isn't available to you.", {"items": "Broker flat not found"})
    return {"broker_requirement_id": r.id, "project_id": r.project_id}, br.title(r)


def create(rel: dict, picks: list[dict], *, hide_prices: bool, message: str | None, title: str | None) -> Shortlist:
    if not picks:
        raise ApiError(422, "validation_error", "Pick at least one flat.", {"items": "Pick at least one flat"})
    if len(picks) > MAX_ITEMS:
        raise ApiError(422, "validation_error", f"A shortlist can have up to {MAX_ITEMS} flats.", {"items": f"Up to {MAX_ITEMS}"})
    lead = db.session.get(Lead, rel["lead_id"]) if rel.get("lead_id") else None
    s = Shortlist(workspace_id=g.workspace.id, token=new_token(), created_by=g.user.id, hide_prices=hide_prices,
                  message=(message or "").strip()[:2000] or None, title=(title or "").strip()[:160] or None,
                  expires_at=utcnow() + dt.timedelta(days=EXPIRES_DAYS), **rel)
    db.session.add(s)
    db.session.flush()
    seen = set()
    for i, pk in enumerate(picks):
        key = (pk["kind"], pk["id"])
        if key in seen:
            continue
        seen.add(key)
        cols, label = _resolve_pick(pk["kind"], pk["id"], lead.intent if lead else None)
        db.session.add(ShortlistItem(workspace_id=g.workspace.id, shortlist_id=s.id, kind=pk["kind"], label=label[:200],
                                     note=(pk.get("note") or "").strip()[:300] or None, position=i, **cols))
    db.session.flush()
    return s


def items_of(s: Shortlist) -> list[ShortlistItem]:
    return db.session.query(ShortlistItem).filter(ShortlistItem.shortlist_id == s.id).order_by(ShortlistItem.position).all()


def counts(items: list[ShortlistItem]) -> dict:
    out = {k: 0 for k in REACTIONS}
    for i in items:
        if i.reaction in out:
            out[i.reaction] += 1
    out["viewed"] = sum(1 for i in items if i.viewed_at)
    return out


def rep_rows(rows: list[Shortlist]) -> list[dict]:
    """The lead page's Shortlists card: each link, its state and what the client did with each pick."""
    users = {u.id: u.name for u in db.session.query(User.id, User.name).filter(User.id.in_({r.created_by for r in rows if r.created_by}))} if rows else {}
    out = []
    for s in rows:
        items = items_of(s)
        out.append({
            "id": str(s.id), "url": page_url(s.token), "state": state(s), "title": s.title, "hide_prices": s.hide_prices,
            "created_at": s.created_at.isoformat(), "created_by_name": users.get(s.created_by),
            "expires_at": s.expires_at.isoformat() if s.expires_at else None,
            "first_opened_at": s.first_opened_at.isoformat() if s.first_opened_at else None,
            "last_opened_at": s.last_opened_at.isoformat() if s.last_opened_at else None, "open_count": s.open_count,
            "answered_at": s.answered_at.isoformat() if s.answered_at else None,
            "visit_requested_at": s.visit_requested_at.isoformat() if s.visit_requested_at else None,
            "counts": counts(items),
            "items": [{"id": str(i.id), "kind": i.kind, "label": i.label, "note": i.note, "reaction": i.reaction,
                       "reaction_label": REACTIONS.get(i.reaction) if i.reaction else None, "reason": i.reason, "comment": i.comment,
                       "viewed": bool(i.viewed_at), "unit_id": str(i.unit_id) if i.unit_id else None,
                       "project_id": str(i.project_id) if i.project_id else None,
                       "broker_requirement_id": str(i.broker_requirement_id) if i.broker_requirement_id else None} for i in items],
        })
    return out


# ---- the public page ------------------------------------------------------------------------

def recipient(s: Shortlist):
    if s.lead_id:
        return db.session.query(Lead).filter(Lead.id == s.lead_id, Lead.deleted_at.is_(None)).one_or_none()
    if s.contact_id:
        return db.session.query(Contact).filter(Contact.id == s.contact_id, Contact.deleted_at.is_(None)).one_or_none()
    return None


def _advisor(s: Shortlist) -> dict | None:
    if not s.created_by:
        return None
    row = db.session.query(User.name, User.avatar_url).join(WorkspaceMember, WorkspaceMember.user_id == User.id).filter(
        WorkspaceMember.workspace_id == s.workspace_id, WorkspaceMember.user_id == s.created_by, WorkspaceMember.status == "active").first()
    return {"name": row[0], "avatar_url": row[1]} if row else None


def _files(project_ids: set, unit_ids: set) -> list[FileAsset]:
    if not project_ids and not unit_ids:
        return []
    return db.session.query(FileAsset).filter(
        FileAsset.deleted_at.is_(None), FileAsset.doc_kind.in_(PUBLIC_KINDS),
        or_(FileAsset.unit_id.in_(unit_ids or {uuid.uuid4()}), FileAsset.project_id.in_(project_ids or {uuid.uuid4()}) & FileAsset.unit_id.is_(None)),
    ).order_by(FileAsset.created_at).all()


def file_allowed(s: Shortlist, f: FileAsset) -> bool:
    """Only photos, floor plans and brochures of the flats and societies on this shortlist."""
    if f.deleted_at is not None or f.doc_kind not in PUBLIC_KINDS:
        return False
    items = items_of(s)
    if f.unit_id is not None:
        return f.unit_id in {i.unit_id for i in items if i.unit_id}
    return f.project_id is not None and f.project_id in {i.project_id for i in items if i.kind in ("unit", "project") and i.project_id}


def build(s: Shortlist) -> dict:
    ws = db.session.get(Workspace, s.workspace_id)
    cur = getattr(ws, "currency", None) or "INR"
    show = not s.hide_prices
    rec = recipient(s)
    intent = getattr(rec, "intent", None)
    items = items_of(s)
    units = {u.id: u for u in db.session.query(Unit).filter(Unit.id.in_({i.unit_id for i in items if i.unit_id}))} if items else {}
    pids = {i.project_id for i in items if i.project_id and i.kind in ("unit", "project")}
    projects = {p.id: p for p in db.session.query(Project).filter(Project.id.in_(pids))} if pids else {}
    towers = {t.id: t.name for t in db.session.query(Tower.id, Tower.name).filter(Tower.id.in_({u.tower_id for u in units.values()}))} if units else {}
    brokers = {r.id: r for r in db.session.query(BrokerRequirement).filter(BrokerRequirement.id.in_({i.broker_requirement_id for i in items if i.broker_requirement_id}))} if items else {}
    files = _files(set(projects), set(units))
    by_id = {f.id: f for f in files}

    def shown(f: FileAsset | None) -> dict | None:
        if f is None:
            return None
        return {"id": str(f.id), "filename": f.filename, "mime_type": f.mime_type, "size_bytes": f.size_bytes,
                "url": file_url(s.token, f.id), "download_url": file_url(s.token, f.id, download=True)}

    def project_photos(pid) -> list[FileAsset]:
        return [f for f in files if f.project_id == pid and f.unit_id is None and f.doc_kind == "photo"]

    def plan_for(p: Project | None, bhk: str | None) -> FileAsset | None:
        for z in (p.sizes if p else None) or []:
            if z.get("floor_plan_file_id") and _key(z.get("label")) == _key(bhk):
                try:
                    f = by_id.get(uuid.UUID(z["floor_plan_file_id"]))
                except ValueError:
                    f = None
                if f is not None and f.doc_kind == "floor_plan":
                    return f
        return None

    def where(p: Project | None) -> str | None:
        return ", ".join(x for x in (p.sector, p.locality, p.city) if x) or None if p else None

    def money(v, rent=False) -> str | None:
        return f"{inr(v, currency=cur)}{'/month' if rent else ''}" if show and v is not None else None

    cards = []
    for i in items:
        c: dict = {"id": str(i.id), "kind": i.kind, "note": i.note, "reaction": i.reaction, "reason": i.reason, "comment": i.comment, "facts": []}
        if i.kind == "unit":
            u = units.get(i.unit_id)
            if u is None or u.deleted_at is not None:
                c.update(title=i.label, available=False, photos=[], floor_plan=None, subtitle=None, price=None, project=None)
                cards.append(c)
                continue
            p = projects.get(u.project_id)
            price, rent = _price_of(u, intent)
            held_for_them = u.status == "on_hold" and rec is not None and u.hold_lead_id == getattr(rec, "id", None)
            photos = [f for f in files if f.unit_id == u.id and f.doc_kind == "photo"] + project_photos(u.project_id)
            c.update(
                title=f"{u.bhk + ' · ' if u.bhk else ''}Flat {u.number}", project=p.name if p else None,
                subtitle=" · ".join(x for x in (p.name if p else None, f"Tower {towers[u.tower_id]}" if towers.get(u.tower_id) else None, where(p)) if x),
                available=u.status in inventory.AVAILABLE or held_for_them, price=money(price, rent),
                photos=[shown(f) for f in photos[:MAX_PHOTOS]], floor_plan=shown(plan_for(p, u.bhk)),
                maps=_maps(p.name if p else None, where(p)),
            )
            c["facts"] = [x for x in (
                {"label": "Size", "value": u.bhk} if u.bhk else None,
                {"label": "Area", "value": f"{_indian_digits(round(u.area_sqft))} sq ft"} if u.area_sqft else None,
                {"label": "Floor", "value": inventory.floor_label(u.floor)},
                {"label": "Facing", "value": u.facing.title()} if u.facing else None,
                {"label": "Per sq ft", "value": inr(round(price / float(u.area_sqft)), currency=cur)} if show and price and u.area_sqft and not rent else None,
                {"label": "Possession", "value": f"{p.possession_date:%b %Y}" if p.possession_date and p.stage != "ready" else STAGES.get(p.stage, p.stage)} if p else None,
            ) if x]
        elif i.kind == "project":
            p = projects.get(i.project_id)
            if p is None or p.deleted_at is not None:
                c.update(title=i.label, available=False, photos=[], floor_plan=None, subtitle=None, price=None, project=None)
                cards.append(c)
                continue
            live = (Unit.project_id == p.id, Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE))
            lo, hi, n = db.session.query(func.min(Unit.sale_price), func.max(Unit.sale_price), func.count(Unit.id)).filter(*live).one()
            sizes = [z["label"] for z in (p.sizes or []) if z.get("label")]
            c.update(title=p.name, project=p.name, subtitle=" · ".join(x for x in (where(p), f"by {p.developer}" if p.developer else None) if x),
                     available=True, price=(money(lo) if lo == hi else f"{money(lo)} – {money(hi)}") if show and lo is not None else None,
                     photos=[shown(f) for f in project_photos(p.id)[:MAX_PHOTOS]], floor_plan=None, maps=_maps(p.name, where(p)))
            c["facts"] = [x for x in (
                {"label": "Layouts", "value": ", ".join(sizes[:4])} if sizes else None,
                {"label": "Status", "value": f"Possession {p.possession_date:%b %Y}" if p.possession_date and p.stage != "ready" else STAGES.get(p.stage, p.stage)},
                {"label": "Available now", "value": str(n)} if n else None,
                {"label": "RERA", "value": p.rera_id} if p.rera_id else None,
            ) if x]
        else:
            from app.services import broker_requirements as br

            r = brokers.get(i.broker_requirement_id)
            if r is None or r.deleted_at is not None:
                c.update(title=i.label, available=False, photos=[], floor_plan=None, subtitle=None, price=None, project=None)
                cards.append(c)
                continue
            p = db.session.get(Project, r.project_id) if r.project_id else None
            loc = r.location or (p.name if p else None)
            what = " ".join(x for x in (r.bhk, (r.property_type or "").replace("other", "").title() or None) if x) or "Property"
            c.update(title=f"{what} for {'rent' if r.deal == 'rent' else 'sale'}", project=p.name if p else None, subtitle=loc,
                     available=r.status in br.OPEN, price=money(inventory._num(r.price_max), r.deal == "rent"), photos=[], floor_plan=None,
                     maps=_maps(None, loc))
            c["facts"] = [x for x in (
                {"label": "Size", "value": r.bhk} if r.bhk else None,
                {"label": "Area", "value": f"{_indian_digits(round(r.area_sqft))} sq ft"} if r.area_sqft else None,
            ) if x]
        cards.append(c)

    return {
        "title": s.title, "message": s.message, "state": state(s), "hide_prices": s.hide_prices,
        "expires_at": s.expires_at.isoformat() if s.expires_at else None, "answered_at": s.answered_at.isoformat() if s.answered_at else None,
        "visit_requested_at": s.visit_requested_at.isoformat() if s.visit_requested_at else None,
        "shared_with": (getattr(rec, "first_name", None) or "").strip() or None,
        "advisor": _advisor(s),
        "company": {"name": ws.name, "logo_url": ws.logo_url, "website": ws.website} if ws else None,
        "items": cards, "reasons": list(REASONS),
    }


def _maps(name: str | None, where: str | None) -> str | None:
    from urllib.parse import quote

    q = ", ".join(x for x in (name, where) if x)
    return f"https://www.google.com/maps/search/?api=1&query={quote(q)}" if q else None


# ---- what the client does -------------------------------------------------------------------

def _rel(rec) -> dict:
    return {"lead_id": rec.id} if isinstance(rec, Lead) else {"contact_id": rec.id}


def _link_to(rec) -> str:
    return f"/app/leads/{rec.id}" if isinstance(rec, Lead) else f"/app/contacts/{rec.id}"


def _watchers(s: Shortlist, rec) -> set:
    return {s.created_by, getattr(rec, "owner_id", None)} - {None}


def note_open(s: Shortlist) -> bool:
    """Counts the open; the first open, and then one every few hours, goes on the timeline with an alert to the rep."""
    from app.services import activities, notifications

    now = utcnow()
    first = s.first_opened_at is None
    quiet = s.last_opened_at is not None and now - s.last_opened_at < OPEN_NOTICE_EVERY
    s.first_opened_at = s.first_opened_at or now
    s.last_opened_at = now
    s.open_count = (s.open_count or 0) + 1
    rec = recipient(s)
    if rec is None or (quiet and not first):
        return False
    n = len(items_of(s))
    title = f"{rec.name} {'opened' if first else 'is looking at'} the shortlist you sent ({n} {'flat' if n == 1 else 'flats'})"
    activities.log_activity("shortlist", title, workspace_id=s.workspace_id, user_id=None, touch=False,
                            data={"shortlist_id": str(s.id), "event": "opened"}, **_rel(rec))
    notifications.notify(s.workspace_id, _watchers(s, rec), "client_viewing", f"{rec.name} is looking at your shortlist",
                         "They just opened the flats you shortlisted. A good moment to call.", _link_to(rec), {"shortlist_id": str(s.id)})
    return True


def react(item: ShortlistItem, reaction: str | None, reason: str | None, comment: str | None) -> None:
    item.reaction = reaction if reaction in REACTIONS else None
    item.reason = (reason or "").strip()[:40] or None if item.reaction in ("no", "maybe") else None
    item.comment = (comment or "").strip()[:500] or None
    item.reacted_at = utcnow() if item.reaction else None


def summary(s: Shortlist) -> tuple[str, str]:
    """('Priya liked 2 flats, said maybe to 1 and no to 3', the detail per flat)."""
    rec = recipient(s)
    items = items_of(s)
    who = rec.name if rec else "The client"
    by = {k: [i for i in items if i.reaction == k] for k in REACTIONS}
    bits = []
    if by["like"]:
        bits.append(f"liked {_names(by['like'])}")
    if by["maybe"]:
        bits.append(f"said maybe to {_names(by['maybe'])}")
    if by["no"]:
        why = {}
        for i in by["no"]:
            if i.reason:
                why[i.reason] = why.get(i.reason, 0) + 1
        tail = f" ({', '.join(f'{n} {r.lower()}' for r, n in why.items())})" if why else ""
        bits.append(f"said no to {len(by['no'])} {'flat' if len(by['no']) == 1 else 'flats'}{tail}")
    head = f"{who} " + (", ".join(bits[:-1]) + " and " + bits[-1] if len(bits) > 1 else bits[0] if bits else "sent their choices without marking any flat")
    lines = []
    for i in items:
        mark = REACTIONS.get(i.reaction, "Not marked")
        extra = " · ".join(x for x in (i.reason, f'"{i.comment}"' if i.comment else None) if x)
        lines.append(f"{mark}: {i.label}" + (f" ({extra})" if extra else ""))
    return head[:290], "\n".join(lines)


def _names(items: list[ShortlistItem]) -> str:
    if len(items) > 2:
        return f"{len(items)} flats"
    return " and ".join(i.label.split(" · ")[0] for i in items)


def submit(s: Shortlist, *, visit: bool, note: str | None) -> None:
    """The client pressed "Send my choices" (and maybe "Book a visit"): one timeline entry, an alert, and a task for a visit."""
    from app.services import activities, notifications

    rec = recipient(s)
    now = utcnow()
    s.answered_at = now
    head, body = summary(s)
    note = (note or "").strip()[:1000]
    if note:
        body = f"{body}\n\nTheir note: {note}"
    if rec is not None:
        activities.log_activity("shortlist", head, body=body, workspace_id=s.workspace_id, user_id=None,
                                data={"shortlist_id": str(s.id), "event": "answered"}, **_rel(rec))
        notifications.notify(s.workspace_id, _watchers(s, rec), "shortlist_answered", head[:200],
                             "They asked for a site visit. A task is in your plan." if visit else "Open the lead to see which flats they liked.", _link_to(rec), {"shortlist_id": str(s.id)})
    if visit and s.visit_requested_at is None:
        s.visit_requested_at = now
        liked = [i.label for i in items_of(s) if i.reaction == "like"]
        who = rec.name if rec else "client"
        assignee = getattr(rec, "owner_id", None) or s.created_by
        db.session.add(Task(workspace_id=s.workspace_id, kind="follow_up", created_by=s.created_by, assignee_id=assignee,
                            title=f"Book a site visit: {who} asked from the shortlist"[:240],
                            description=("Liked: " + "; ".join(liked) if liked else "They didn't mark any flat as liked.") + (f"\nTheir note: {note}" if note else ""),
                            due_at=now + dt.timedelta(hours=2), lead_id=s.lead_id, contact_id=s.contact_id, link=_link_to(rec) if rec else None))

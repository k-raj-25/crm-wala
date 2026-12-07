"""Properties > Map and Client mode.

- The map: every project with a pin (latitude/longitude), plus the office, kept in workspace.settings["office"].
- Signed visits: what a client filled in on Client mode after a site visit (stars per society, favourite, signature).
  Saving one logs it on the lead's timeline, marks today's site visit with that lead done, and tells the owner and admins.
"""
from __future__ import annotations

import base64
import datetime as dt
import math
import re
import uuid

from flask import g
from sqlalchemy import func, or_
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import bad_request
from app.extensions import db
from app.models import FileAsset, Lead, Meeting, Project, Unit, User, VisitSignoff
from app.models.base import utcnow
from app.services import activities, inventory, lead_visibility, notifications, privacy, storage

ASPECTS = ("location", "space", "lifestyle", "value")  # what the client rates each society on
ASPECT_LABELS = {"location": "Location", "space": "Space & layout", "lifestyle": "Lifestyle & amenities", "value": "Value for money"}
MAX_SIGNATURE = 400_000  # characters of the PNG data URL (~300 KB)
_DATA_URL = re.compile(r"^data:image/png;base64,([A-Za-z0-9+/=]+)$")


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Straight-line distance in km between two (lat, lng) points."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


# ---- office -----------------------------------------------------------------------------------------------------------

def office(ws) -> dict | None:
    o = (ws.settings or {}).get("office") or None
    if not o or o.get("latitude") is None or o.get("longitude") is None:
        return None
    return {"name": o.get("name") or ws.name, "address": o.get("address"), "latitude": o["latitude"], "longitude": o["longitude"]}


def save_office(ws, data: dict | None) -> dict | None:
    settings = dict(ws.settings or {})
    if data is None:
        settings.pop("office", None)
    else:
        settings["office"] = {"name": data.get("name"), "address": data.get("address"),
                              "latitude": round(float(data["latitude"]), 6), "longitude": round(float(data["longitude"]), 6)}
    ws.settings = settings
    flag_modified(ws, "settings")
    return office(ws)


# ---- reading a Google Maps share link ---------------------------------------------------------------------------------

SHORT_HOSTS = ("maps.app.goo.gl", "goo.gl", "g.co", "maps.google.com", "www.google.com", "google.com")
_COORD_PATTERNS = (
    re.compile(r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)"),
    re.compile(r"[?&](?:q|query|ll|destination|center)=(-?\d+(?:\.\d+)?)(?:,|%2C)\s*(-?\d+(?:\.\d+)?)", re.I),
    re.compile(r"@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)"),
)


def coords_in(text: str) -> tuple[float, float] | None:
    for rx in _COORD_PATTERNS:
        m = rx.search(text or "")
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if -90 <= lat <= 90 and -180 <= lng <= 180 and (lat, lng) != (0, 0):
                return round(lat, 6), round(lng, 6)
    return None


def resolve_link(url: str) -> tuple[float, float] | None:
    """A "maps.app.goo.gl/…" share link hides the place behind redirects: follow them (Google hosts only) and read the pin."""
    import httpx
    from urllib.parse import urlparse

    found = coords_in(url)
    if found:
        return found
    for _ in range(5):
        u = urlparse(url)
        if u.scheme not in ("http", "https") or (u.hostname or "").lower() not in SHORT_HOSTS:
            return None
        try:
            r = httpx.get(url, follow_redirects=False, timeout=6, headers={"User-Agent": "Mozilla/5.0 (CRM map pin)"})
        except httpx.HTTPError:
            return None
        nxt = r.headers.get("location")
        if not nxt:
            return coords_in(r.text[:200_000]) if r.status_code == 200 else None
        found = coords_in(nxt)
        if found:
            return found
        url = nxt
    return None


# ---- map --------------------------------------------------------------------------------------------------------------

def _where(p: Project) -> str:
    return ", ".join(x for x in (p.sector, p.locality, p.city) if x)


_STOP = {"the", "by", "at", "of", "and", "in", "phase", "tower", "towers", "residency", "residences", "apartments", "apartment", "society", "chs"}
# Calm, readable badge colours (white text passes contrast on each); a society keeps the same one every time.
_BADGE = ("#2563eb", "#0f766e", "#7c3aed", "#c2410c", "#be185d", "#15803d", "#b45309", "#0e7490", "#4338ca", "#9f1239", "#4d7c0f", "#6d28d9")


def initials(name: str) -> str:
    """'DLF The Crest' -> 'DC', 'Ireo Victory Valley' -> 'IV', 'M3M' -> 'M3'. What a society's map badge shows when it has no logo."""
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name or "")]
    keep = [w for w in words if w.lower() not in _STOP] or words
    if not keep:
        return "?"
    if len(keep) == 1:
        return keep[0][:2].upper()
    return (keep[0][0] + keep[1][0]).upper()


def badge_color(name: str) -> str:
    h = 0
    for ch in (name or "").lower():
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return _BADGE[h % len(_BADGE)]


def map_data(ws) -> dict:
    """Every project, pinned or not, with what a popup needs: price from, free flats, sizes, first photo."""
    from app.services import project_access

    # managers and sales reps see the pins of their assigned projects only
    projects = project_access.apply(db.session.query(Project).filter(Project.workspace_id == ws.id, Project.deleted_at.is_(None))).order_by(Project.name).all()
    pids = [p.id for p in projects]
    by_project = inventory.counts_by(Unit.project_id, pids) if pids else {}
    prices = dict(db.session.query(Unit.project_id, func.min(Unit.sale_price)).filter(
        Unit.project_id.in_(pids), Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE), Unit.sale_price.isnot(None)
    ).group_by(Unit.project_id).all()) if pids else {}
    covers: dict = {}
    logos: dict = {}
    if pids:
        for f in db.session.query(FileAsset).filter(FileAsset.project_id.in_(pids), FileAsset.unit_id.is_(None), FileAsset.deleted_at.is_(None),
                                                    FileAsset.doc_kind.in_(("photo", "logo"))).order_by(FileAsset.created_at):
            if f.doc_kind == "photo":
                covers.setdefault(f.project_id, f)
            else:
                logos[f.project_id] = f  # the newest logo wins
    st = storage.get_storage() if covers or logos else None
    out = []
    for p in projects:
        s = inventory.summarize(by_project[p.id]) if pids else {"available": 0, "total": 0}
        cover, logo = covers.get(p.id), logos.get(p.id)
        out.append({
            "id": str(p.id), "name": p.name, "developer": p.developer, "stage": p.stage, "kind": p.kind, "where": _where(p),
            "city": p.city, "region": p.region, "latitude": p.latitude, "longitude": p.longitude, "pin_status": p.pin_status, "pin_label": p.pin_label,
            "starting_price": inventory.money(prices.get(p.id)), "available": s.get("available", 0), "flats": s.get("total", 0),
            "sizes": [z.get("label") for z in (p.sizes or []) if z.get("label")],
            "cover_url": st.signed_url(cover.storage_key, cover.filename, expires=3600) if cover else None,
            "logo_url": st.signed_url(logo.storage_key, logo.filename, expires=3600) if logo else None,
            "initials": initials(p.name), "color": badge_color(p.name),
        })
    return {"office": office(ws), "projects": out}


def auto_pin(ws, project_id=None, limit: int = 2) -> dict:
    """Place projects not looked up yet (or one named project, to try again) from their name and address. A few per call,
    because the free map search allows one lookup a second; the Map page calls again while some are left."""
    from app.services import geocode

    q = db.session.query(Project).filter(Project.workspace_id == ws.id, Project.deleted_at.is_(None))
    if project_id:
        rows = q.filter(Project.id == project_id).all()
    else:
        rows = q.filter(Project.pin_status.is_(None)).order_by(Project.created_at).limit(limit).all()
    found = {"auto": 0, "approx": 0, "not_found": 0}
    for p in rows:
        st = geocode.apply(p)
        if st in found:
            found[st] += 1
    db.session.flush()
    left = 0 if project_id else q.filter(Project.pin_status.is_(None)).count()
    return {"checked": len(rows), "found": found, "left": left}


# ---- signed visits ----------------------------------------------------------------------------------------------------

def _visible(q):
    """Signed visits this person may see: their own, plus those on leads they can see (owners and admins see all)."""
    ids = lead_visibility.scope()
    if ids is None:
        return q
    return q.filter(or_(VisitSignoff.user_id.in_(list(ids)), VisitSignoff.lead_id.in_(lead_visibility.visible_lead_ids())))


def list_signoffs(lead_id=None, limit: int = 50) -> list[dict]:
    q = db.session.query(VisitSignoff).filter(VisitSignoff.workspace_id == g.workspace.id)
    if lead_id:
        q = q.filter(VisitSignoff.lead_id == lead_id)
    rows = _visible(q).order_by(VisitSignoff.signed_at.desc()).limit(limit).all()
    return [serialize(r, signature=False) for r in rows]


def get_signoff(sid) -> VisitSignoff | None:
    q = db.session.query(VisitSignoff).filter(VisitSignoff.workspace_id == g.workspace.id, VisitSignoff.id == sid)
    return _visible(q).one_or_none()


def serialize(r: VisitSignoff, *, signature: bool = True) -> dict:
    names = {}
    ids = [i for i in (r.user_id,) if i]
    if ids:
        names = dict(db.session.query(User.id, User.name).filter(User.id.in_(ids)).all())
    lead = db.session.get(Lead, r.lead_id) if r.lead_id else None
    preferred = next((s for s in r.societies or [] if s.get("project_id") == (str(r.preferred_project_id) if r.preferred_project_id else None)), None)
    d = {
        "id": str(r.id), "lead_id": str(r.lead_id) if r.lead_id else None, "lead_name": lead.name if lead else None,
        "meeting_id": str(r.meeting_id) if r.meeting_id else None, "user_id": str(r.user_id) if r.user_id else None,
        "advisor": names.get(r.user_id), "client_name": r.client_name,
        "client_phone": r.client_phone if privacy.can_view() else privacy.mask(r.client_phone),
        "societies": r.societies or [], "preferred_project_id": str(r.preferred_project_id) if r.preferred_project_id else None,
        "preferred_name": preferred.get("name") if preferred else None, "satisfaction": r.satisfaction, "requests": r.requests or [],
        "notes": r.notes, "signed_at": r.signed_at.isoformat() if r.signed_at else None,
    }
    if signature:
        d["signature"] = r.signature
    return d


def _check_signature(sig: str) -> str:
    sig = (sig or "").strip()
    m = _DATA_URL.match(sig)
    if not m or len(sig) > MAX_SIGNATURE:
        raise bad_request("Ask the client to sign in the box first", "signature_required")
    try:
        raw = base64.b64decode(m.group(1), validate=True)
    except ValueError:
        raise bad_request("Ask the client to sign in the box first", "signature_required") from None
    if not raw.startswith(b"\x89PNG"):
        raise bad_request("Ask the client to sign in the box first", "signature_required")
    return sig


def create_signoff(d) -> VisitSignoff:
    """d: the SignoffIn schema. Checks the societies exist here, then saves, logs, closes today's site visit and alerts the owner."""
    ws, user = g.workspace, g.user
    pids = [s.project_id for s in d.societies]
    projects = {p.id: p for p in db.session.query(Project).filter(Project.workspace_id == ws.id, Project.id.in_(pids), Project.deleted_at.is_(None))}
    if len(projects) != len(set(pids)):
        raise bad_request("One of these societies no longer exists. Go back and pick again.", "society_missing")
    if d.preferred_project_id and d.preferred_project_id not in projects:
        raise bad_request("The favourite must be one of the societies shown", "invalid_preferred")
    lead = None
    if d.lead_id:
        lead_visibility.ensure_visible(d.lead_id)
        lead = db.session.query(Lead).filter(Lead.workspace_id == ws.id, Lead.id == d.lead_id, Lead.deleted_at.is_(None)).one_or_none()
        if lead is None:
            raise bad_request("That lead no longer exists", "lead_missing")
    if not lead and not (d.client_phone or "").strip():
        raise bad_request("Add the client's phone number so the team can follow up", "phone_required")

    societies = []
    for s in d.societies:
        ratings = {k: int(v) for k, v in (s.ratings or {}).items() if k in ASPECTS and v}
        score = round(sum(ratings.values()) / len(ratings), 2) if ratings else None
        societies.append({"project_id": str(s.project_id), "name": projects[s.project_id].name, "ratings": ratings, "score": score})

    meeting = _todays_visit(d.meeting_id, lead, pids)
    r = VisitSignoff(
        id=uuid.uuid4(), workspace_id=ws.id, lead_id=lead.id if lead else None, contact_id=lead.converted_contact_id if lead else None,
        meeting_id=meeting.id if meeting else None, user_id=user.id, client_name=d.client_name, client_phone=(d.client_phone or "").strip() or None,
        societies=societies, preferred_project_id=d.preferred_project_id, satisfaction=d.satisfaction, requests=d.requests,
        notes=d.notes, signature=_check_signature(d.signature), signed_at=utcnow(),
    )
    db.session.add(r)
    if meeting and meeting.status == "scheduled":
        meeting.status = "completed"

    fav = projects[d.preferred_project_id].name if d.preferred_project_id else None
    seen = ", ".join(s["name"] for s in societies)
    title = f"Site visit signed by {d.client_name}" + (f": liked {fav} most" if fav else "")
    body = "\n".join(x for x in (
        f"Saw {seen}.",
        *(f"{s['name']}: " + ", ".join(f"{ASPECT_LABELS[k]} {v}/5" for k, v in s["ratings"].items()) for s in societies if s["ratings"]),
        f"Visit rated {d.satisfaction}/5." if d.satisfaction else None,
        ("Asked for: " + ", ".join(d.requests) + ".") if d.requests else None,
        d.notes,
    ) if x)
    activities.log_activity("site_visit_signed", title, body=body, lead_id=r.lead_id, contact_id=r.contact_id,
                            data={"signoff_id": str(r.id), "preferred_project_id": str(d.preferred_project_id) if d.preferred_project_id else None})
    link = f"/app/leads/{r.lead_id}" if r.lead_id else "/app/map?tab=signed"
    notifications.notify(ws.id, notifications.workspace_admins(ws.id), "site_visit_signed", title,
                         f"{user.name} showed {seen}." + (f" Favourite: {fav}." if fav else ""), link, {"signoff_id": str(r.id)},
                         exclude_user_id=user.id)
    return r


def _todays_visit(meeting_id, lead: Lead | None, pids: list) -> Meeting | None:
    """The site visit this sign-off closes: the one named, else a site visit with this lead today."""
    q = db.session.query(Meeting).filter(Meeting.workspace_id == g.workspace.id, Meeting.deleted_at.is_(None))
    if meeting_id:
        m = q.filter(Meeting.id == meeting_id).one_or_none()
        if m is None:
            raise bad_request("That site visit no longer exists", "meeting_missing")
        return m
    if not lead:
        return None
    now = utcnow()
    return q.filter(Meeting.lead_id == lead.id, Meeting.kind == "site_visit", Meeting.status == "scheduled",
                    Meeting.starts_at >= now - dt.timedelta(hours=14), Meeting.starts_at <= now + dt.timedelta(hours=14)
                    ).order_by(func.abs(func.extract("epoch", Meeting.starts_at - now))).first()

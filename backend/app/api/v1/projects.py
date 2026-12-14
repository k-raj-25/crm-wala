"""Real-estate projects and their towers. The building view payload lives here too."""
from __future__ import annotations

import datetime as dt
import re

from flask import Blueprint, g, request
from sqlalchemy import exists, func, literal_column, select, text

from app.core.auth import protect, require
from app.core.crud import CrudResource
from app.core.errors import bad_request, conflict, not_found
from app.core.responses import created, no_content, ok
from app.extensions import db
from app.models import FileAsset, Project, Tower, Unit
from app.models.base import utcnow
from app.schemas.common import parse, provided
from app.schemas.realestate import AddFloorsIn, CoverIn, ProjectIn, ProjectPatch, TowerIn, TowerPatch
from app.services import activities, audit, custom_fields, inventory, places, project_access, project_pins, storage

bp = Blueprint("projects", __name__, url_prefix="/api/v1/projects")

SEARCH = literal_column("(coalesce(projects.name,'') || ' ' || coalesce(projects.developer,'') || ' ' || coalesce(projects.city,'') || ' ' || coalesce(projects.region,'') || ' ' || coalesce(projects.locality,'') || ' ' || coalesce(projects.sector,''))")
PLACE_FIELDS = ("country", "state", "city", "region", "locality", "sector")


def _available():
    """Flats of this project a client could still take (correlated to the outer `projects` row)."""
    return select(Unit.id).where(Unit.project_id == Project.id, Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE))


class ProjectResource(CrudResource):
    name, entity_type, model = "projects", "project", Project
    create_schema, patch_schema = ProjectIn, ProjectPatch
    search_cols = [SEARCH]
    sort_fields = {"created_at": Project.created_at, "updated_at": Project.updated_at, "name": Project.name, "city": Project.city,
                   # most flats free / lowest price still on offer, for the projects list
                   "free": select(func.count(Unit.id)).where(Unit.project_id == Project.id, Unit.deleted_at.is_(None),
                                                              Unit.status.in_(inventory.AVAILABLE)).scalar_subquery(),
                   "price": select(func.min(Unit.sale_price)).where(Unit.project_id == Project.id, Unit.deleted_at.is_(None),
                                                                     Unit.status.in_(inventory.AVAILABLE)).scalar_subquery()}
    default_sort = "name"
    # country, state, city, region, locality and sector are read by places.chosen() in extra_filters (case-insensitive)
    filters = {"kind": ("in", Project.kind), "stage": ("in", Project.stage), "owner_id": ("in", Project.owner_id), "tags": ("array", Project.tags)}
    refs = {"owner_id": "member"}
    custom_fields = True
    export_columns = [
        ("Project name", lambda o: o.name), ("Developer / builder", lambda o: o.developer), ("Type", lambda o: o.kind), ("Stage", lambda o: o.stage),
        ("Country", lambda o: o.country), ("State", lambda o: o.state), ("City", lambda o: o.city), ("Region", lambda o: o.region),
        ("Locality / area", lambda o: o.locality), ("Sector", lambda o: o.sector), ("Address", lambda o: o.address), ("RERA No.", lambda o: o.rera_id),
        ("Possession date", lambda o: o.possession_date), ("Amenities", lambda o: "; ".join(o.amenities or [])),
        ("Sizes", lambda o: "; ".join(f"{z.get('label')} - {z['area_sqft']:g}" if z.get("area_sqft") else str(z.get("label")) for z in (o.sizes or []))),
        ("Video link", lambda o: o.video_url), ("Tags", lambda o: o.tags), ("Description", lambda o: o.description),
        ("Towers", lambda o: "; ".join(o._towers)), ("Flats in total", lambda o: o._flats), ("Flats still available", lambda o: o._available),
        ("Owner", lambda o: o._owner_name), ("Owner email", lambda o: o._owner_email), ("Created", lambda o: o.created_at.isoformat()),
    ]

    def base_query(self):
        # Managers and sales reps open only the projects assigned to them (services/project_access.py); everything that
        # finds a project through this resource (list, page, totals, media, towers, export) follows.
        return project_access.apply(super().base_query())

    def export_prepare(self, rows):
        ids = [o.id for o in rows]
        towers: dict = {}
        for pid, name in db.session.query(Tower.project_id, Tower.name).filter(Tower.project_id.in_(ids)).order_by(Tower.position):
            towers.setdefault(pid, []).append(name)
        counts: dict = {pid: (n, a) for pid, n, a in db.session.query(
            Unit.project_id, func.count(), func.count().filter(Unit.status.in_(inventory.AVAILABLE))).filter(
            Unit.project_id.in_(ids), Unit.deleted_at.is_(None)).group_by(Unit.project_id)}
        for o in rows:
            o._towers, (o._flats, o._available) = towers.get(o.id, []), counts.get(o.id, (0, 0))

    def extra_filters(self, q):
        q = q.where(*places.project_conditions(places.chosen()))
        if request.args.get("project_id"):
            q = q.where(Project.id.in_([v for v in request.args["project_id"].split(",") if _uuid(v)]))
        q = q.where(*custom_fields.filter_conditions(g.workspace.id, "project", Project.custom, request.args))
        avail = _available()
        if request.args.get("free") == "1":
            q = q.where(exists(avail))
        budget = request.args.get("budget")
        if budget:
            try:
                q = q.where(exists(avail.where(Unit.sale_price <= float(budget))))
            except ValueError:
                raise bad_request("budget must be a number")
        bhk = (request.args.get("bhk") or "").strip()[:40]
        if bhk:
            rx = inventory.bhk_regex(bhk)
            # A project with no flats yet is matched by the sizes it was set up with.
            sized = text("NOT EXISTS (SELECT 1 FROM units u WHERE u.project_id = projects.id AND u.deleted_at IS NULL) "
                         "AND EXISTS (SELECT 1 FROM jsonb_array_elements(projects.sizes) z WHERE z->>'label' ~* :bhk_rx)").bindparams(bhk_rx=rx)
            q = q.where(exists(avail.where(Unit.bhk.op("~*")(rx))) | sized)
        return q

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        if not objs:
            return out
        inventory.release_expired_holds(g.workspace.id)
        pids = [o.id for o in objs]
        by_project = inventory.counts_by(Unit.project_id, pids)
        tower_ids = [t.id for o in objs for t in o.towers]
        by_tower = inventory.counts_by(Unit.tower_id, tower_ids)
        prices = dict(db.session.query(Unit.project_id, func.min(Unit.sale_price)).filter(
            Unit.project_id.in_(pids), Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE), Unit.sale_price.isnot(None)).group_by(Unit.project_id).all())
        # Flat types a client could still pick, so the list can be filtered by "2 BHK" etc.
        bhks: dict = {}
        for pid, bhk in db.session.query(Unit.project_id, Unit.bhk).filter(
                Unit.project_id.in_(pids), Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE), Unit.bhk.isnot(None)).distinct():
            bhks.setdefault(pid, []).append(bhk)
        # The first society photo is the card's picture.
        covers: dict = {}
        for f in db.session.query(FileAsset).filter(FileAsset.project_id.in_(pids), FileAsset.unit_id.is_(None), FileAsset.deleted_at.is_(None),
                                                    FileAsset.doc_kind == "photo").order_by(FileAsset.created_at):
            covers.setdefault(f.project_id, f)
        st = storage.get_storage() if covers else None
        pinned = project_pins.until_by_id()
        for d, o in zip(out, objs):
            # This person's own pin on the society (None = not pinned); "forever" pins have pinned_until None too, so `pinned` says which.
            d["pinned"] = str(o.id) in pinned
            d["pinned_until"] = pinned.get(str(o.id))
            d["summary"] = inventory.summarize(by_project[o.id])
            d["starting_price"] = inventory.money(prices.get(o.id))
            d["available_bhks"] = sorted(bhks.get(o.id, []))
            cover = covers.get(o.id)
            d["cover_url"] = st.signed_url(cover.storage_key, cover.filename, expires=3600) if cover else None
            d["towers"] = [{**t.to_dict(exclude=("workspace_id",)), "summary": inventory.summarize(by_tower[t.id])} for t in o.towers]
        return out

    def after_create(self, p, data):
        activities.log_activity("created", f"Project created: {p.name}", touch=False)
        if project_access.limited_user():  # a rep who adds a project can open it
            project_access.assign(p.id, g.user.id)

    def prepare_create(self, data):
        data["owner_id"] = data.get("owner_id") or g.user.id
        for k in PLACE_FIELDS:
            data[k] = places.tidy(data.get(k))
        data["sizes"] = _sizes(data.get("sizes"))
        data["facts"] = _facts(data.get("facts"))
        data["video_url"] = _video(data.get("video_url"))
        _pin(data, None)
        return data

    def prepare_update(self, obj, changes):
        for k in PLACE_FIELDS:
            if k in changes:
                changes[k] = places.tidy(changes[k])
        if "sizes" in changes:
            g.sizes_before = [dict(z) for z in (obj.sizes or [])]
            changes["sizes"] = _sizes(changes["sizes"], obj.id)
        if "video_url" in changes:
            changes["video_url"] = _video(changes["video_url"])
        if "facts" in changes:
            changes["facts"] = _facts(changes["facts"])
        _pin(changes, obj)
        # A new name or address: a pin the map search set is looked up again (a person's pin stays where they put it).
        moved = any(k in changes and changes[k] != getattr(obj, k) for k in ("name", "address", *PLACE_FIELDS))
        if moved and "latitude" not in changes and obj.pin_status != "manual":
            changes.update(latitude=None, longitude=None, pin_status=None, pin_label=None)
        return changes

    def after_update(self, p, before, changes):
        if "sizes" in changes:
            # Changed size defaults: the app asks "all flats" or "skip ones changed by hand" (the default); then blanks are filled.
            mode = "all" if (request.get_json(silent=True) or {}).get("apply_defaults") == "all" else "keep_manual"
            custom_fields.apply_changed_defaults(p, g.pop("sizes_before", []), mode)
            custom_fields.fill_size_defaults(p)

    def after_delete(self, p):
        db.session.query(Unit).filter(Unit.project_id == p.id, Unit.deleted_at.is_(None)).update({"deleted_at": utcnow()}, synchronize_session=False)


def _pin(data: dict, obj: Project | None) -> None:
    """A map pin needs both halves: latitude -90..90 and longitude -180..180. Clearing one clears the other."""
    if "latitude" not in data and "longitude" not in data:
        return
    lat = data.get("latitude", obj.latitude if obj else None)
    lng = data.get("longitude", obj.longitude if obj else None)
    if lat is None or lng is None:
        data["latitude"] = data["longitude"] = None
        data["pin_status"] = data["pin_label"] = None  # looked up again from the address next time the Map opens
        return
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        raise bad_request("That isn't a place on the map. Paste a Google Maps link or numbers like 28.4089, 77.0418", "invalid_location")
    data["latitude"], data["longitude"] = round(float(lat), 6), round(float(lng), 6)
    data["pin_status"], data["pin_label"] = "manual", None  # a person placed it: lookups never move it


def _video(v: str | None) -> str | None:
    """A walkthrough link. "youtu.be/x" becomes "https://youtu.be/x"; anything that isn't a web link is refused."""
    v = (v or "").strip()
    if not v:
        return None
    if not v.lower().startswith(("http://", "https://")):
        v = f"https://{v}"
    host = v.split("//", 1)[1].split("/", 1)[0]
    if any(ch.isspace() for ch in v) or "." not in host:
        raise bad_request("Enter a full video link, like https://youtu.be/…", "invalid_video_url")
    return v


def _facts(f) -> dict:
    """Comparison details as plain JSON, blanks left out so an untouched field never shows as an empty row."""
    if f is None:
        return {}
    d = f if isinstance(f, dict) else f.model_dump()
    d["nearby"] = [p if isinstance(p, dict) else p.model_dump() for p in d.get("nearby") or []]
    return {k: v for k, v in d.items() if v not in (None, "", [])}


def _sizes(sizes, project_id=None) -> list[dict]:
    """Store sizes as plain JSON. A floor plan must be a file in this workspace (and on this project once it exists)."""
    out = []
    for z in sizes or []:
        z = z if isinstance(z, dict) else z.model_dump()
        fid = z.get("floor_plan_file_id")
        if fid:
            q = db.session.query(FileAsset.id).filter(FileAsset.id == fid, FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None))
            if project_id:
                q = q.filter(FileAsset.project_id == project_id)
            if q.first() is None:
                raise bad_request(f"The floor plan for {z['label']} wasn't found. Upload it again.", "invalid_floor_plan")
        entry = {"label": z["label"].strip(), "area_sqft": z.get("area_sqft"), "floor_plan_file_id": str(fid) if fid else None}
        for k in ("carpet_sqft", "builtup_sqft"):
            if z.get(k):
                entry[k] = z[k]
        defaults = custom_fields.clean_size_defaults(g.workspace.id, entry["label"], z.get("defaults"))
        if defaults:
            entry["defaults"] = defaults
        out.append(entry)
    return out


def _uuid(v: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-fA-F-]{36}", v.strip()))


res = ProjectResource()
res.register(bp)


@bp.get("/pins")
@protect("projects.read")
def pins():
    """The societies this person pinned (newest pin first), with the same card data as the list. Expired pins are dropped here."""
    live = project_pins.current()
    ids = [p["id"] for p in live]
    rows = db.session.scalars(res.base_query().where(Project.id.in_(ids))).all() if ids else []
    live = project_pins.drop_missing({str(o.id) for o in rows})
    db.session.commit()
    by_id = {str(o.id): o for o in rows}
    objs = [by_id[p["id"]] for p in live if p["id"] in by_id]
    return ok({"items": res.serialize_many(objs), "max": project_pins.MAX_PINS})


@bp.put("/<uuid:pid>/pin")
@protect("projects.read")
def pin_project(pid):
    """Pin a society to the top of this person's Projects for 7 days, 1 month (30 days) or forever. Pinning again changes the time."""
    project = res.get_or_404(pid)
    duration = str((request.get_json(silent=True) or {}).get("duration") or "")
    if duration not in project_pins.DURATIONS:
        raise bad_request("duration must be 7d, 1m or forever")
    try:
        entry = project_pins.pin(project.id, duration)
    except ValueError:
        raise conflict(f"You can pin up to {project_pins.MAX_PINS} societies. Unpin one first.")
    audit.record("project.pinned", entity_type="project", entity_id=project.id, summary=f"Pinned “{project.name}” ({duration})", after={"duration": duration})
    db.session.commit()
    return ok({"id": entry["id"], "pinned": True, "pinned_until": entry["until"]})


@bp.delete("/<uuid:pid>/pin")
@protect("projects.read")
def unpin_project(pid):
    project_pins.unpin(pid)
    p = db.session.get(Project, pid)
    audit.record("project.unpinned", entity_type="project", entity_id=pid, summary=f"Unpinned “{p.name if p else pid}”")
    db.session.commit()
    return ok({"id": str(pid), "pinned": False, "pinned_until": None})


@bp.get("/<uuid:pid>/size-flats")
@protect("projects.read")
def size_flats(pid):
    """Per size: how many flats and how many with answers set by hand, so the app can ask before changing their defaults."""
    return ok(custom_fields.size_flats(res.get_or_404(pid)))


@bp.get("/places")
@protect("projects.read")
def place_choices():
    """Choices for the place filters on Projects, Leads and Inventory, and for the place boxes on the project form.

    Also the flat types on offer (for the projects list's BHK filter) when `with=bhks`."""
    out = places.facets(places.chosen())
    if request.args.get("with") == "bhks":
        ws = g.workspace.id
        labels = {b for (b,) in db.session.query(Unit.bhk).filter(Unit.workspace_id == ws, Unit.deleted_at.is_(None), Unit.status.in_(inventory.AVAILABLE),
                                                                   Unit.bhk.isnot(None)).distinct()}
        no_flats = ~exists().where(Unit.project_id == Project.id, Unit.deleted_at.is_(None))
        for (sizes,) in db.session.query(Project.sizes).filter(Project.workspace_id == ws, Project.deleted_at.is_(None), no_flats):
            labels.update(z.get("label") for z in sizes or [] if z.get("label"))
        keys = {inventory.bhk_key(b) for b in labels if b and b.strip()}
        out["bhks"] = sorted(keys, key=lambda k: (float(k.split()[0]) if k.endswith(" BHK") else 99, k))
    return ok(out)


@bp.get("/totals")
@protect("projects.read")
def totals():
    """Flats in the projects the list is showing (same search and filters), so the header can say "12 projects · 840 flats · 96 free"."""
    ids = res.apply_filters(res.apply_search(res.base_query())).with_only_columns(Project.id).order_by(None).subquery()
    n = db.session.scalar(select(func.count()).select_from(ids))
    counts = dict(db.session.query(Unit.status, func.count()).filter(Unit.project_id.in_(select(ids.c.id)), Unit.deleted_at.is_(None)).group_by(Unit.status).all())
    s = inventory.summarize(counts)
    return ok({"projects": n, "units": s["total"], "available": s["available"]})


@bp.get("/<uuid:pid>/media")
@protect("projects.read")
def media(pid):
    """The project's brochure, society photos, floor plans and logo, with short-lived links to show or download them."""
    project = res.get_or_404(pid)
    rows = db.session.query(FileAsset).filter(FileAsset.project_id == project.id, FileAsset.unit_id.is_(None), FileAsset.deleted_at.is_(None),
                                              FileAsset.doc_kind.in_(("brochure", "photo", "floor_plan", "logo"))).order_by(FileAsset.created_at).all()
    st = storage.get_storage()
    out: dict[str, list] = {"brochure": [], "photo": [], "floor_plan": [], "logo": []}
    for f in rows:
        out[f.doc_kind].append({**f.to_dict(), "url": st.signed_url(f.storage_key, f.filename, expires=3600)})
    return ok({"brochures": out["brochure"], "photos": out["photo"], "floor_plans": out["floor_plan"], "logo": out["logo"][-1] if out["logo"] else None,
               "max_photos": inventory.MAX_PROJECT_PHOTOS})


@bp.post("/<uuid:pid>/cover")
@protect("projects.update")
def set_cover(pid):
    """Make one of the society photos the cover. Photos are shown oldest first, so the cover is moved to the front of that order."""
    project = res.get_or_404(pid)
    photos = db.session.query(FileAsset).filter(FileAsset.project_id == project.id, FileAsset.unit_id.is_(None), FileAsset.deleted_at.is_(None),
                                                FileAsset.doc_kind == "photo").order_by(FileAsset.created_at).all()
    fid = parse(CoverIn).file_id
    cover = next((f for f in photos if f.id == fid), None)
    if cover is None:
        raise not_found("Photo")
    if photos[0] is not cover:
        cover.created_at = photos[0].created_at - dt.timedelta(seconds=1)
        audit.record("project.cover_changed", entity_type="project", entity_id=project.id, summary=f"Changed the cover photo of “{project.name}” to {cover.filename}",
                     before={"file_id": photos[0].id}, after={"file_id": cover.id})
        db.session.commit()
    return ok({"cover_id": str(cover.id)})


# ---- towers ----------------------------------------------------------------------------------------------------------

def _tower(project_id, tower_id) -> Tower:
    project_access.ensure_open(project_id)
    t = db.session.query(Tower).filter(Tower.id == tower_id, Tower.project_id == project_id, Tower.workspace_id == g.workspace.id).one_or_none()
    if t is None:
        raise not_found("Tower")
    return t


@bp.post("/<uuid:pid>/towers")
@protect("projects.update")
def create_tower(pid):
    project = res.get_or_404(pid)
    require("units.create")
    d = parse(TowerIn)
    if db.session.query(Tower.id).filter_by(project_id=project.id, name=d.name).first():
        raise conflict("This project already has a tower with that name")
    t = Tower(workspace_id=g.workspace.id, project_id=project.id, name=d.name, floors=d.floors, has_ground=d.has_ground,
              position=db.session.query(func.count(Tower.id)).filter_by(project_id=project.id).scalar())
    db.session.add(t)
    db.session.flush()
    n = inventory.generate_tower(t, d.units_per_floor, d.floor_units, kind=d.kind, bhk=d.bhk, area=d.area_sqft, sale_price=d.sale_price, monthly_rent=d.monthly_rent, status=d.status)
    db.session.flush()
    custom_fields.fill_size_defaults(project)
    audit.record("tower.created", entity_type="project", entity_id=project.id, summary=f"Added {t.name} ({n} units) to {project.name}")
    db.session.commit()
    return created({**t.to_dict(), "units_created": n})


@bp.patch("/<uuid:pid>/towers/<uuid:tid>")
@protect("projects.update")
def update_tower(pid, tid):
    t = _tower(pid, tid)
    ch = provided(parse(TowerPatch))
    if "name" in ch and ch["name"] != t.name and db.session.query(Tower.id).filter_by(project_id=pid, name=ch["name"]).first():
        raise conflict("This project already has a tower with that name")
    before = {k: getattr(t, k) for k in ch}
    for k, v in ch.items():
        if v is not None:
            setattr(t, k, v)
    b, a = audit.diff(before, {k: getattr(t, k) for k in ch})
    if a:
        audit.record("tower.updated", entity_type="project", entity_id=pid, summary=f"Updated tower {t.name}", before=b, after=a)
    db.session.commit()
    return ok(t.to_dict())


@bp.delete("/<uuid:pid>/towers/<uuid:tid>")
@protect("projects.delete")
def delete_tower(pid, tid):
    t = _tower(pid, tid)
    db.session.query(Unit).filter(Unit.tower_id == t.id).update({"deleted_at": utcnow()}, synchronize_session=False)
    db.session.delete(t)
    audit.record("tower.deleted", entity_type="project", entity_id=pid, summary=f"Deleted tower {t.name}")
    db.session.commit()
    return no_content()


@bp.post("/<uuid:pid>/towers/<uuid:tid>/floors")
@protect("projects.update")
def add_floors(pid, tid):
    """Build more floors on top. Each new floor copies the defaults of the current top floor."""
    t = _tower(pid, tid)
    require("units.create")
    d = parse(AddFloorsIn)
    top = db.session.query(Unit).filter(Unit.tower_id == t.id, Unit.deleted_at.is_(None), Unit.floor == t.floors).first()
    base = dict(kind=top.kind, bhk=top.bhk, area=top.area_sqft, sale_price=top.sale_price, monthly_rent=top.monthly_rent) if top else {}
    created_n = 0
    for _ in range(d.count):
        t.floors += 1
        created_n += len(inventory.add_floor_units(t, t.floors, d.units_per_floor, **base))
    db.session.flush()
    custom_fields.fill_size_defaults(db.session.get(Project, t.project_id))
    audit.record("tower.floors_added", entity_type="project", entity_id=pid, summary=f"Added {d.count} floor(s) ({created_n} flats) to {t.name}",
                 after={"floors": t.floors, "units_per_floor": d.units_per_floor})
    db.session.commit()
    return ok({"floors": t.floors, "units_created": created_n})


@bp.post("/<uuid:pid>/towers/<uuid:tid>/floors/<int:floor>/units")
@protect("projects.update")
def add_unit_to_floor(pid, tid, floor):
    """One more flat on a floor, numbered and priced like the flats already there."""
    t = _tower(pid, tid)
    require("units.create")
    if floor > t.floors or (floor == 0 and not t.has_ground):
        raise bad_request("This tower doesn't have that floor", "invalid_floor")
    u = inventory.add_one_unit(t, floor)
    custom_fields.fill_size_defaults(db.session.get(Project, t.project_id), [u])
    audit.record("unit.created", entity_type="unit", entity_id=u.id, summary=f"Added {u.name} to {inventory.floor_label(floor)} of {t.name}")
    db.session.commit()
    return created({"id": str(u.id), "number": u.number, "floor": u.floor, "status": u.status})


@bp.get("/<uuid:pid>/towers/<uuid:tid>/building")
@protect("projects.read")
def building(pid, tid):
    """Everything the building view needs in one request: floors (top first) with their units, plus summary figures."""
    project = res.get_or_404(pid)
    t = _tower(pid, tid)
    require("units.read")
    if inventory.release_expired_holds(g.workspace.id):
        db.session.commit()
    units = db.session.query(Unit).filter(Unit.tower_id == t.id, Unit.deleted_at.is_(None)).order_by(Unit.floor.desc(), Unit.position, Unit.number).all()
    counts: dict[str, int] = {}
    floors: dict[int, list[dict]] = {}
    for u in units:
        counts[u.status] = counts.get(u.status, 0) + 1
        floors.setdefault(u.floor, []).append({
            "id": str(u.id), "number": u.number, "floor": u.floor, "position": u.position, "status": u.status, "kind": u.kind, "bhk": u.bhk,
            "area_sqft": inventory.money(u.area_sqft), "facing": u.facing, "sale_price": inventory.money(u.sale_price), "monthly_rent": inventory.money(u.monthly_rent),
            "hold_until": u.hold_until.isoformat() if u.hold_until else None,
        })
    for f in range(t.floors, -1 if t.has_ground else 0, -1):  # keep empty floors visible so a tower never looks shorter than it is
        floors.setdefault(f, [])
    stock = db.session.query(func.coalesce(func.sum(Unit.sale_price), 0)).filter(Unit.tower_id == t.id, Unit.deleted_at.is_(None), Unit.status == "for_sale").scalar()
    return ok({
        "project": {"id": str(project.id), "name": project.name, "city": project.city, "locality": project.locality, "sector": project.sector,
                    "developer": project.developer, "stage": project.stage},
        "tower": t.to_dict(),
        "floors": [{"floor": f, "units": floors[f]} for f in sorted(floors, reverse=True)],
        "summary": {**inventory.summarize(counts), "for_sale_value": float(stock or 0), "units_per_floor": max((len(v) for v in floors.values()), default=0),
                    "min_units_per_floor": min((len(v) for v in floors.values()), default=0), "floors": len(floors)},
        "statuses": inventory.STATUSES,
    })


@bp.get("/<uuid:pid>/units-summary")
@protect("projects.read")
def units_summary(pid):
    """Analytics tab: stock by status, by BHK, and by tower."""
    res.get_or_404(pid)
    rows = db.session.query(Unit.bhk, Unit.status, func.count()).filter(Unit.project_id == pid, Unit.deleted_at.is_(None)).group_by(Unit.bhk, Unit.status).all()
    by_bhk: dict[str, dict[str, int]] = {}
    for bhk, st, n in rows:
        by_bhk.setdefault(bhk or "Other", {})[st] = n
    avg = db.session.query(func.avg(Unit.sale_price / func.nullif(Unit.area_sqft, 0))).filter(Unit.project_id == pid, Unit.deleted_at.is_(None), Unit.sale_price.isnot(None)).scalar()
    sold_value = db.session.query(func.coalesce(func.sum(Unit.sale_price), 0)).filter(Unit.project_id == pid, Unit.deleted_at.is_(None), Unit.status == "sold").scalar()
    return ok({"by_bhk": by_bhk, "avg_price_per_sqft": float(avg) if avg is not None else None, "sold_value": float(sold_value or 0)})


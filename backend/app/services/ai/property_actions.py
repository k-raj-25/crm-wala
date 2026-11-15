""""Do it for me" for properties: rent agreements, projects, towers, floors and flats.

Same rules as actions.py: nothing is written here. Each tool returns a proposal (the API calls the screens make, run by
the browser as the signed-in person after Approve), so roles, validation, audit and reminders apply unchanged.
"""
from __future__ import annotations

from flask import g
from sqlalchemy import func

from app.extensions import db
from app.models import Project, RentalAgreement, Tower, Unit, User
from app.services.ai.actions import (ActionError, _add, _can, _jsonable, _member_options, _need, _num, _uuid, change, find_lead, find_member, find_project,
                                     find_unit, money, proposal, unit_label)
from app.services.ai.more_actions import _contact, _day, _day_label

STAGES = [["upcoming", "Upcoming"], ["under_construction", "Under construction"], ["ready", "Ready to move"]]
KINDS = [["residential", "Residential"], ["commercial", "Commercial"], ["villa", "Villas"], ["plotted", "Plots"], ["mixed", "Mixed"]]
UNIT_KINDS = ("apartment", "villa", "shop", "office", "plot")


def _pick(v, options: list[list[str]], what: str) -> str:
    s = str(v or "").strip().lower().replace("-", " ").replace("_", " ")
    for key, label in options:
        if s in (key, key.replace("_", " "), label.lower()) or (s and label.lower().startswith(s)):
            return key
    raise ActionError(f"{what} must be one of: " + ", ".join(lbl for _, lbl in options) + ".")


# ---- rent agreements ----------------------------------------------------------------------------------------------------

def _rental(ref) -> RentalAgreement:
    from app.services import rentals as svc

    base = svc.visible(db.session.query(RentalAgreement).filter(RentalAgreement.workspace_id == g.workspace.id, RentalAgreement.deleted_at.is_(None)),
                       svc.scope(g.member, g.permissions), g.user.id)
    rid = _uuid(ref)
    if rid:
        ag = base.filter(RentalAgreement.id == rid).first()
        if ag is None:
            raise ActionError("That rent agreement doesn't exist, or it isn't one you look after.")
        return ag
    s = f"%{str(ref or '').strip()}%"
    if s == "%%":
        raise ActionError("Which rent agreement? Tell me the tenant's name or the flat.")
    rows = base.filter(RentalAgreement.renewed_to_id.is_(None), RentalAgreement.tenant_name.ilike(s) | RentalAgreement.property_label.ilike(s)) \
        .order_by(RentalAgreement.end_date).limit(6).all()
    if not rows:
        raise ActionError(f"I couldn't find a rent agreement for “{ref}”. Use list_rentals to see them.")
    if len(rows) > 1:
        raise ActionError("Several agreements match: " + "; ".join(f"{a.tenant_name}, {a.property_label or 'no flat'}, ends {_day_label(a.end_date)} (id {a.id})" for a in rows)
                          + ". Ask which one.")
    return rows[0]


def _rental_rec(ag: RentalAgreement) -> dict:
    return {"type": "rental", "id": str(ag.id), "name": f"{ag.tenant_name}" + (f", {ag.property_label}" if ag.property_label else ""), "url": "/app/rentals"}


def propose_add_rental(tenant: str, end_date: str, unit: str | None = None, project: str | None = None, property_label: str | None = None,
                       monthly_rent: float | str | None = None, deposit: float | str | None = None, start_date: str | None = None, landlord: str | None = None,
                       owner: str | None = None, notes: str | None = None) -> dict:
    """A rent agreement: who rents which flat, the rent and when it ends (renewal reminders go out before the end)."""
    _need("units.create", "add rent agreements")
    if not tenant or not str(tenant).strip():
        raise ActionError("Who is the tenant?")
    end = _day(end_date, "end date")
    start = _day(start_date, "start date") if start_date else None
    if start and end <= start:
        raise ActionError("The agreement must end after it starts.")
    body: dict = {"tenant_name": "{{tenant_name}}", "end_date": "{{end_date}}"}
    rows = [change("tenant_name", "Tenant", None, str(tenant).strip()[:160])]
    u = find_unit(unit, project) if unit else None
    if u:
        body["unit_id"] = str(u.id)
        rows.append(change("flat", "Flat", None, unit_label(u), input="readonly"))
    elif property_label:
        body["property_label"] = "{{property_label}}"
        rows.append(change("property_label", "Property", None, str(property_label).strip()[:200]))
    # link the tenant to their lead or client record when one has exactly that name
    for finder, key in ((_contact, "tenant_contact_id"), (find_lead, "tenant_lead_id")):
        try:
            rec = finder(tenant)
        except ActionError:
            continue
        if rec.name.lower() == str(tenant).strip().lower():
            body[key] = str(rec.id)
            break
    if start:
        body["start_date"] = "{{start_date}}"
        rows.append(change("start_date", "Starts", None, start.isoformat(), input="date", display_to=_day_label(start)))
    rows.append(change("end_date", "Ends", None, end.isoformat(), input="date", display_to=_day_label(end)))
    for key, label, v in (("monthly_rent", "Rent a month", monthly_rent), ("deposit", "Deposit", deposit)):
        if v not in (None, ""):
            n = _num(v)
            body[key] = "{{" + key + "}}"
            rows.append(change(key, label, None, n, input="money", display_to=money(n)))
    if landlord:
        body["landlord_name"] = "{{landlord_name}}"
        rows.append(change("landlord_name", "Landlord", None, str(landlord).strip()[:160]))
    if owner:
        who = find_member(owner)
        body["owner_id"] = "{{owner}}"
        rows.append(change("owner", "Looked after by", None, str(who.id), input="select", display_to=who.name, options=_member_options()))
    if notes:
        body["notes"] = "{{notes}}"
        rows.append(change("notes", "Notes", None, notes, input="textarea"))
    return _add(proposal("add_rental", f"New rent agreement: {str(tenant).strip()}", changes=rows, url="/app/rentals",
                         ops=[{"method": "POST", "path": "/api/v1/rentals", "body": body}], undo=[{"method": "DELETE", "path": "/api/v1/rentals/{{result.0.id}}"}]))


def propose_update_rental(rental: str, action: str = "edit", end_date: str | None = None, start_date: str | None = None, monthly_rent: float | str | None = None,
                          deposit: float | str | None = None, note: str | None = None, owner: str | None = None) -> dict:
    """Renew an agreement (new end date, maybe new rent), mark it as not renewing, put it back to undecided, or edit it."""
    _need("units.update", "change rent agreements")
    ag = _rental(rental)
    act = str(action or "edit").lower().replace(" ", "_")
    rec = _rental_rec(ag)
    if act.startswith("renew"):
        if ag.renewal_status == "renewed":
            raise ActionError("This agreement was already renewed. Change the new agreement instead.")
        if not end_date:
            raise ActionError("Until when is it renewed? Tell me the new end date.")
        end = _day(end_date, "new end date")
        if end <= ag.end_date:
            raise ActionError(f"The new end date must be after the current one ({_day_label(ag.end_date)}).")
        body: dict = {"end_date": "{{end_date}}", "note": note}
        rows = [change("end_date", "Renewed until", ag.end_date.isoformat(), end.isoformat(), input="date", display_from=_day_label(ag.end_date), display_to=_day_label(end))]
        if start_date:
            s = _day(start_date, "start date")
            body["start_date"] = "{{start_date}}"
            rows.append(change("start_date", "New term starts", None, s.isoformat(), input="date", display_to=_day_label(s)))
        if monthly_rent not in (None, ""):
            n = _num(monthly_rent)
            body["monthly_rent"] = "{{monthly_rent}}"
            rows.append(change("monthly_rent", "Rent a month", float(ag.monthly_rent) if ag.monthly_rent is not None else None, n, input="money",
                               display_from=money(ag.monthly_rent), display_to=money(n)))
        return _add(proposal("renew_rental", f"Renew {ag.tenant_name}'s agreement", record=rec, changes=rows, url="/app/rentals",
                             description="Makes a new agreement for the new term; the old one is kept as renewed. This can't be undone from the assistant.",
                             ops=[{"method": "POST", "path": f"/api/v1/rentals/{ag.id}/renew", "body": body}]))
    if act in ("not_renewing", "not_renew", "no_renewal", "ending", "end", "undecided", "pending", "reopen"):
        to = "pending" if act in ("undecided", "pending", "reopen") else "not_renewing"
        if ag.renewal_status == "renewed":
            raise ActionError("This agreement was renewed. Change the new agreement instead.")
        if ag.renewal_status == to:
            raise ActionError("The agreement is already marked that way.")
        from app.services.rentals import STATUSES

        return _add(proposal("decide_rental", f"{ag.tenant_name}: {STATUSES[to].lower()}", record=rec, url="/app/rentals",
                             changes=[change("renewal_status", "Renewal", STATUSES[ag.renewal_status], STATUSES[to], input="readonly"),
                                      change("note", "Note", None, note or "", input="text")],
                             ops=[{"method": "POST", "path": f"/api/v1/rentals/{ag.id}/decide", "body": {"renewal_status": to, "note": "{{note}}"}}],
                             undo=[{"method": "POST", "path": f"/api/v1/rentals/{ag.id}/decide", "body": {"renewal_status": ag.renewal_status, "note": ag.renewal_note}}]))
    rows, body, before = [], {}, {}
    for key, label, v in (("monthly_rent", "Rent a month", monthly_rent), ("deposit", "Deposit", deposit)):
        if v not in (None, ""):
            n = _num(v)
            cur = getattr(ag, key)
            rows.append(change(key, label, float(cur) if cur is not None else None, n, input="money", display_from=money(cur), display_to=money(n)))
            body[key], before[key] = "{{" + key + "}}", _jsonable(cur)
    for key, label, v in (("start_date", "Starts", start_date), ("end_date", "Ends", end_date)):
        if v:
            d = _day(v)
            cur = getattr(ag, key)
            rows.append(change(key, label, cur.isoformat() if cur else None, d.isoformat(), input="date", display_from=_day_label(cur) if cur else None, display_to=_day_label(d)))
            body[key], before[key] = "{{" + key + "}}", cur.isoformat() if cur else None
    if owner:
        who = find_member(owner)
        old = db.session.get(User, ag.owner_id) if ag.owner_id else None
        rows.append(change("owner", "Looked after by", str(ag.owner_id) if ag.owner_id else None, str(who.id), input="select", display_from=old.name if old else None,
                           display_to=who.name, options=_member_options()))
        body["owner_id"], before["owner_id"] = "{{owner}}", str(ag.owner_id) if ag.owner_id else None
    if note:
        rows.append(change("notes", "Notes", ag.notes, note, input="textarea"))
        body["notes"], before["notes"] = "{{notes}}", ag.notes
    if not body:
        raise ActionError("What should change: renew it, mark it as not renewing, or change the rent, deposit, dates or who looks after it?")
    return _add(proposal("update_rental", f"Update {ag.tenant_name}'s agreement", record=rec, changes=rows, url="/app/rentals",
                         ops=[{"method": "PATCH", "path": f"/api/v1/rentals/{ag.id}", "body": body}], undo=[{"method": "PATCH", "path": f"/api/v1/rentals/{ag.id}", "body": before}]))


# ---- projects, towers, floors, flats -------------------------------------------------------------------------------------

PROJECT_TEXT = {"developer": "Builder", "city": "City", "locality": "Area", "sector": "Sector", "state": "State", "address": "Address", "rera_id": "RERA number",
                "description": "About", "video_url": "Video link"}


def _project_rows(p: Project | None, f: dict) -> tuple[list[dict], dict, dict]:
    rows, body, before = [], {}, {}
    for k, label in PROJECT_TEXT.items():
        if f.get(k) in (None, ""):
            continue
        v, cur = str(f[k]).strip(), getattr(p, k) if p else None
        if v != cur:
            rows.append(change(k, label, cur, v, input="textarea" if k == "description" else "text"))
            body[k], before[k] = "{{" + k + "}}", cur
    if f.get("stage"):
        st = _pick(f["stage"], STAGES, "Stage")
        if not p or st != p.stage:
            rows.append(change("stage", "Stage", p.stage if p else None, st, input="select", options=STAGES, display_from=dict(STAGES).get(p.stage) if p else None,
                               display_to=dict(STAGES)[st]))
            body["stage"], before["stage"] = "{{stage}}", p.stage if p else None
    if f.get("kind"):
        k = _pick(f["kind"], KINDS, "Project type")
        if not p or k != p.kind:
            rows.append(change("kind", "Type", p.kind if p else None, k, input="select", options=KINDS))
            body["kind"], before["kind"] = "{{kind}}", p.kind if p else None
    if f.get("possession_date"):
        d = _day(f["possession_date"], "possession date")
        cur = p.possession_date if p else None
        rows.append(change("possession_date", "Possession", cur.isoformat() if cur else None, d.isoformat(), input="date",
                           display_from=_day_label(cur) if cur else None, display_to=_day_label(d)))
        body["possession_date"], before["possession_date"] = "{{possession_date}}", cur.isoformat() if cur else None
    cur_am = list(p.amenities or []) if p else []
    add = [str(a).strip()[:60] for a in (f.get("add_amenities") or []) if str(a).strip() and str(a).strip() not in cur_am]
    rem = [a for a in (f.get("remove_amenities") or []) if a in cur_am]
    if add or rem:
        new = [a for a in cur_am if a not in rem] + add
        rows.append(change("amenities", "Amenities", cur_am, new, input="tags", display_from=", ".join(cur_am) or None, display_to=", ".join(new) or None))
        body["amenities"], before["amenities"] = "{{amenities}}", cur_am
    return rows, body, before


def propose_create_project(name: str, fields: dict | None = None, tower: dict | None = None) -> dict:
    """A new project (society), optionally with its first tower and flats generated floor by floor."""
    _need("projects.create", "add projects")
    if not name or not str(name).strip():
        raise ActionError("What is the project called?")
    dup = db.session.query(Project).filter(Project.workspace_id == g.workspace.id, Project.deleted_at.is_(None), func.lower(Project.name) == str(name).strip().lower()).first()
    if dup:
        raise ActionError(f"A project called {dup.name} already exists. Use propose_update_project or propose_add_tower for it.")
    rows, body, _ = _project_rows(None, fields or {})
    rows.insert(0, change("name", "Project", None, str(name).strip()[:160]))
    body["name"] = "{{name}}"
    ops = [{"method": "POST", "path": "/api/v1/projects", "body": body}]
    if tower:
        t_rows, t_body = _tower_rows(tower)
        rows += t_rows
        ops.append({"method": "POST", "path": "/api/v1/projects/{{result.0.id}}/towers", "body": t_body})
    return _add(proposal("create_project", f"New project: {str(name).strip()}", changes=rows, ops=ops,
                         undo=[{"method": "DELETE", "path": "/api/v1/projects/{{result.0.id}}"}] if _can("projects.delete") else None,
                         extra={"open_result": "/app/projects/{{result.0.id}}"}))


def propose_update_project(project: str, changes: dict) -> dict:
    _need("projects.update", "edit projects")
    p = find_project(project)
    ch = dict(changes or {})
    rows, body, before = _project_rows(p, ch)
    if ch.get("name") and str(ch["name"]).strip() != p.name:
        rows.insert(0, change("name", "Project", p.name, str(ch["name"]).strip()[:160]))
        body["name"], before["name"] = "{{name}}", p.name
    if not body:
        raise ActionError("Nothing would change: the project already has those details.")
    return _add(proposal("update_project", f"Update {p.name}", record={"type": "project", "id": str(p.id), "name": p.name, "url": f"/app/projects/{p.id}"}, changes=rows,
                         ops=[{"method": "PATCH", "path": f"/api/v1/projects/{p.id}", "body": body}], undo=[{"method": "PATCH", "path": f"/api/v1/projects/{p.id}", "body": before}]))


def _tower_rows(t: dict) -> tuple[list[dict], dict]:
    name = str(t.get("name") or "").strip()
    if not name:
        raise ActionError("What is the tower called (for example Tower A)?")
    floors, per = int(t.get("floors") or 10), int(t.get("units_per_floor") or 4)
    if not 0 <= floors <= 120 or not 1 <= per <= 24:
        raise ActionError("A tower can have up to 120 floors and 1 to 24 flats a floor.")
    ground = t.get("has_ground") is not False
    body: dict = {"name": "{{tower_name}}", "floors": "{{floors}}", "units_per_floor": "{{units_per_floor}}", "has_ground": ground}
    rows = [change("tower_name", "Tower", None, name[:80]), change("floors", "Floors above ground", None, floors, input="number"),
            change("units_per_floor", "Flats a floor", None, per, input="number"),
            change("total", "Flats made", None, (floors + (1 if ground else 0)) * per, input="readonly")]
    if t.get("kind"):
        k = str(t["kind"]).lower()
        body["kind"] = k if k in UNIT_KINDS else "apartment"
    for key, label, fmt in (("bhk", "Size", None), ("area_sqft", "Sq ft", "number"), ("sale_price", "Price each", "money"), ("monthly_rent", "Rent each", "money")):
        v = t.get(key)
        if v in (None, ""):
            continue
        val = str(v).strip() if fmt is None else _num(v)
        if key == "bhk":
            from app.services.ai import extract

            val = extract.bhk(val) or val
        body[key] = "{{" + key + "}}"
        rows.append(change(key, label, None, val, input=fmt or "text", display_to=money(val) if fmt == "money" else val))
    if t.get("status"):
        body["status"] = str(t["status"]).lower().replace(" ", "_")
    return rows, body


def _find_tower(p: Project, ref) -> Tower:
    towers = db.session.query(Tower).filter(Tower.project_id == p.id, Tower.workspace_id == g.workspace.id).order_by(Tower.position).all()
    rid = _uuid(ref)
    s = str(ref or "").strip().lower()
    for t in towers:
        if (rid and t.id == rid) or t.name.lower() in (s, f"tower {s}") or (s.startswith("tower ") and t.name.lower() == s[6:]):
            return t
    if len(towers) == 1 and not ref:
        return towers[0]
    raise ActionError(f"Which tower of {p.name}? It has: " + (", ".join(t.name for t in towers) or "no towers yet") + ".")


def propose_add_tower(project: str, name: str, floors: int = 10, units_per_floor: int = 4, has_ground: bool = True, bhk: str | None = None,
                      area_sqft: float | None = None, sale_price: float | str | None = None, monthly_rent: float | str | None = None, kind: str | None = None) -> dict:
    _need("projects.update", "change projects")
    _need("units.create", "add flats")
    p = find_project(project)
    if db.session.query(Tower.id).filter(Tower.project_id == p.id, func.lower(Tower.name) == str(name or "").strip().lower()).first():
        raise ActionError(f"{p.name} already has a tower called {name}.")
    rows, body = _tower_rows({"name": name, "floors": floors, "units_per_floor": units_per_floor, "has_ground": has_ground, "bhk": bhk, "area_sqft": area_sqft,
                              "sale_price": sale_price, "monthly_rent": monthly_rent, "kind": kind})
    return _add(proposal("add_tower", f"Add {name} to {p.name}", record={"type": "project", "id": str(p.id), "name": p.name, "url": f"/app/projects/{p.id}"}, changes=rows,
                         ops=[{"method": "POST", "path": f"/api/v1/projects/{p.id}/towers", "body": body}],
                         undo=[{"method": "DELETE", "path": f"/api/v1/projects/{p.id}/towers/{{{{result.0.id}}}}"}] if _can("projects.delete") else None))


def propose_add_floors(project: str, tower: str, count: int = 1, units_per_floor: int = 4) -> dict:
    """More floors on top of a tower; each copies the size and price of the current top floor."""
    _need("projects.update", "change projects")
    _need("units.create", "add flats")
    p = find_project(project)
    t = _find_tower(p, tower)
    n, per = int(count or 1), int(units_per_floor or 4)
    if not 1 <= n <= 20 or not 1 <= per <= 24:
        raise ActionError("Add 1 to 20 floors at a time, with 1 to 24 flats each.")
    return _add(proposal("add_floors", f"Add {n} floor{'s' if n > 1 else ''} to {t.name}, {p.name}",
                         record={"type": "project", "id": str(p.id), "name": p.name, "url": f"/app/projects/{p.id}?tower={t.id}"},
                         changes=[change("floors", "Floors", t.floors, t.floors + n, input="readonly"), change("count", "New floors", None, n, input="number"),
                                  change("units_per_floor", "Flats a floor", None, per, input="number")],
                         description="New flats copy the size and price of the current top floor. Removing floors later is done flat by flat.",
                         ops=[{"method": "POST", "path": f"/api/v1/projects/{p.id}/towers/{t.id}/floors", "body": {"count": "{{count}}", "units_per_floor": "{{units_per_floor}}"}}]))


def propose_add_flat(project: str, tower: str, floor: int) -> dict:
    """One more flat on a floor, numbered and priced like the flats already there."""
    _need("projects.update", "change projects")
    _need("units.create", "add flats")
    p = find_project(project)
    t = _find_tower(p, tower)
    f = int(floor)
    if f > t.floors or f < 0 or (f == 0 and not t.has_ground):
        raise ActionError(f"{t.name} has floors {'G, ' if t.has_ground else ''}1 to {t.floors}.")
    return _add(proposal("add_flat", f"Add a flat on floor {f or 'G'} of {t.name}, {p.name}", changes=[change("floor", "Floor", None, f or "Ground", input="readonly")],
                         record={"type": "project", "id": str(p.id), "name": p.name, "url": f"/app/projects/{p.id}?tower={t.id}"},
                         ops=[{"method": "POST", "path": f"/api/v1/projects/{p.id}/towers/{t.id}/floors/{f}/units", "body": {}}],
                         undo=[{"method": "DELETE", "path": "/api/v1/units/{{result.0.id}}"}] if _can("units.delete") else None))


def propose_edit_flat(unit: str, project: str | None = None, bhk: str | None = None, area_sqft: float | None = None, facing: str | None = None,
                      number: str | None = None, kind: str | None = None, notes: str | None = None) -> dict:
    """A flat's details (size, area, facing, number, type, notes). Status, holds and price go through propose_update_unit."""
    _need("units.update", "change flats")
    u = find_unit(unit, project)
    rows, body, before = [], {}, {}
    if bhk:
        from app.services.ai import extract

        v = extract.bhk(str(bhk)) or str(bhk).strip()
        rows.append(change("bhk", "Size", u.bhk, v))
        body["bhk"], before["bhk"] = "{{bhk}}", u.bhk
    if area_sqft not in (None, ""):
        v = _num(area_sqft)
        rows.append(change("area_sqft", "Sq ft", float(u.area_sqft) if u.area_sqft is not None else None, v, input="number"))
        body["area_sqft"], before["area_sqft"] = "{{area_sqft}}", _jsonable(u.area_sqft)
    for key, label, v in (("facing", "Facing", facing), ("number", "Flat number", number), ("notes", "Notes", notes)):
        if v:
            rows.append(change(key, label, getattr(u, key), str(v).strip(), input="textarea" if key == "notes" else "text"))
            body[key], before[key] = "{{" + key + "}}", getattr(u, key)
    if kind:
        k = str(kind).lower()
        if k not in UNIT_KINDS:
            raise ActionError("A flat's type is apartment, villa, shop, office or plot.")
        rows.append(change("kind", "Type", u.kind, k, input="readonly"))
        body["kind"], before["kind"] = k, u.kind
    if not body:
        raise ActionError("What should change on the flat: size, area, facing, number, type or notes? (Status and price use propose_update_unit.)")
    return _add(proposal("edit_flat", f"Edit flat {unit_label(u)}", changes=rows,
                         record={"type": "unit", "id": str(u.id), "name": unit_label(u), "url": f"/app/projects/{u.project_id}?tower={u.tower_id}&unit={u.id}"},
                         ops=[{"method": "PATCH", "path": f"/api/v1/units/{u.id}", "body": body}], undo=[{"method": "PATCH", "path": f"/api/v1/units/{u.id}", "body": before}]))


PROPOSERS = {"propose_add_rental": propose_add_rental, "propose_update_rental": propose_update_rental, "propose_create_project": propose_create_project,
             "propose_update_project": propose_update_project, "propose_add_tower": propose_add_tower, "propose_add_floors": propose_add_floors,
             "propose_add_flat": propose_add_flat, "propose_edit_flat": propose_edit_flat}

_DATE = {"type": "string", "description": "YYYY-MM-DD"}
_PROJECT_FIELDS = {"developer": {"type": "string"}, "city": {"type": "string"}, "locality": {"type": "string"}, "sector": {"type": "string"}, "state": {"type": "string"},
                   "address": {"type": "string"}, "rera_id": {"type": "string"}, "description": {"type": "string"}, "video_url": {"type": "string"},
                   "stage": {"type": "string", "enum": [s[0] for s in STAGES]}, "kind": {"type": "string", "enum": [k[0] for k in KINDS]}, "possession_date": _DATE,
                   "add_amenities": {"type": "array", "items": {"type": "string"}}, "remove_amenities": {"type": "array", "items": {"type": "string"}}}
_TOWER = {"name": {"type": "string"}, "floors": {"type": "integer", "description": "Floors above the ground floor"}, "units_per_floor": {"type": "integer"},
          "has_ground": {"type": "boolean"}, "bhk": {"type": "string"}, "area_sqft": {"type": "number"}, "sale_price": {"type": "number", "description": "Rupees, each flat"},
          "monthly_rent": {"type": "number"}, "kind": {"type": "string", "enum": list(UNIT_KINDS)}}
SPECS: list[dict] = [
    {"name": "propose_add_rental", "description": "Add a rent agreement (tenant, flat or property, rent, deposit, start and end). Renewal reminders go out before it ends.",
     "input_schema": {"type": "object", "properties": {"tenant": {"type": "string"}, "end_date": _DATE, "start_date": _DATE, "unit": {"type": "string", "description": "Flat id or number"},
                                                       "project": {"type": "string"}, "property_label": {"type": "string", "description": "When the flat isn't in the CRM"},
                                                       "monthly_rent": {"type": "number"}, "deposit": {"type": "number"}, "landlord": {"type": "string"},
                                                       "owner": {"type": "string", "description": "Teammate who looks after the renewal"}, "notes": {"type": "string"}},
                      "required": ["tenant", "end_date"]}},
    {"name": "propose_update_rental", "description": "Change a rent agreement: action renew (new end_date, maybe new monthly_rent), not_renewing, undecided, or edit (rent, deposit, dates, owner, note).",
     "input_schema": {"type": "object", "properties": {"rental": {"type": "string", "description": "Agreement id, tenant name or flat"},
                                                       "action": {"type": "string", "enum": ["edit", "renew", "not_renewing", "undecided"]}, "end_date": _DATE, "start_date": _DATE,
                                                       "monthly_rent": {"type": "number"}, "deposit": {"type": "number"}, "note": {"type": "string"}, "owner": {"type": "string"}},
                      "required": ["rental"]}},
    {"name": "propose_create_project", "description": "Add a project (society), optionally with its first tower; flats are generated floor by floor.",
     "input_schema": {"type": "object", "properties": {"name": {"type": "string"}, "fields": {"type": "object", "properties": _PROJECT_FIELDS},
                                                       "tower": {"type": "object", "properties": _TOWER}}, "required": ["name"]}},
    {"name": "propose_update_project", "description": "Edit a project's details: name, builder, city, area, sector, address, RERA, stage, type, possession date, about, video link, amenities.",
     "input_schema": {"type": "object", "properties": {"project": {"type": "string"}, "changes": {"type": "object", "properties": {"name": {"type": "string"}, **_PROJECT_FIELDS}}},
                      "required": ["project", "changes"]}},
    {"name": "propose_add_tower", "description": "Add a tower to a project and generate its flats (floors above ground x flats a floor, plus ground unless has_ground is false).",
     "input_schema": {"type": "object", "properties": {"project": {"type": "string"}, **_TOWER}, "required": ["project", "name"]}},
    {"name": "propose_add_floors", "description": "Add floors on top of a tower (each copies the current top floor's size and price).",
     "input_schema": {"type": "object", "properties": {"project": {"type": "string"}, "tower": {"type": "string"}, "count": {"type": "integer"}, "units_per_floor": {"type": "integer"}},
                      "required": ["project", "tower"]}},
    {"name": "propose_add_flat", "description": "Add one flat on a floor of a tower (0 = ground), numbered and priced like the others there.",
     "input_schema": {"type": "object", "properties": {"project": {"type": "string"}, "tower": {"type": "string"}, "floor": {"type": "integer"}}, "required": ["project", "tower", "floor"]}},
    {"name": "propose_edit_flat", "description": "Edit a flat's size (BHK), area, facing, number, type or notes. For status, hold or price use propose_update_unit.",
     "input_schema": {"type": "object", "properties": {"unit": {"type": "string"}, "project": {"type": "string"}, "bhk": {"type": "string"}, "area_sqft": {"type": "number"},
                                                       "facing": {"type": "string"}, "number": {"type": "string"}, "kind": {"type": "string", "enum": list(UNIT_KINDS)},
                                                       "notes": {"type": "string"}}, "required": ["unit"]}},
]

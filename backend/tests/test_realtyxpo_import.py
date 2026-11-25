"""Importing a RealtyXpo-style export (projects, towers, flats, owners, assignee, follow-up, "isApproved") through the Flats import.

The always-on tests use tests/fixtures/realtyxpo-sample.csv (made-up people, same columns and quirks as the real export). Set
REALTYXPO_CSV to the path of a real export to run the same checks against it as well."""
import csv
import io
import os
import pathlib

import pytest

from app.models import Contact, Project, Tower, Unit
from app.services import owner_parse
from tests.conftest import Client, signup
from tests.test_phone_privacy import _member

SAMPLE = pathlib.Path(__file__).parent / "fixtures" / "realtyxpo-sample.csv"
REAL = pathlib.Path(os.environ.get("REALTYXPO_CSV", "/nonexistent"))


def _team(app, owner, names: list[str]) -> list[Client]:
    """Team members with these exact names, as roles are looked up by key."""
    roles = {r["key"]: r["id"] for r in owner.get("/api/v1/roles").get_json()["data"]}
    clients = []
    for i, name in enumerate(names):
        inv = owner.post("/api/v1/team/invitations", json={"email": f"agent{i}@acme.io", "role_id": roles["sales_rep"]}).get_json()["data"]
        c = Client(app)
        r = c.post("/api/v1/auth/invitations/accept", json={"token": inv["dev_token"], "name": name, "password": "Member#Pass123"})
        assert r.status_code == 200, r.get_json()
        clients.append(c)
    return clients


def _parse(cl, text: str):
    r = cl.c.post("/api/v1/import/parse", data={"entity_type": "units", "file": (io.BytesIO(text.encode()), "export.csv")}, headers=cl._h())
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _run(cl, text: str, *, create_missing: bool = True, commit: bool = True, without: tuple = ()):
    d = _parse(cl, text)
    body = {"entity_type": "units", "mapping": {k: v for k, v in d["suggested_mapping"].items() if k not in without}, "rows": d["rows"], "create_missing": create_missing}
    v = cl.post("/api/v1/import/validate", json=body)
    assert v.status_code == 200, v.get_json()
    out = {"parse": d, "validate": v.get_json()["data"]}
    if commit:
        c = cl.post("/api/v1/import/commit", json=body)
        assert c.status_code == 200, c.get_json()
        out["commit"] = c.get_json()["data"]
    return out


def _q(model):
    from app.extensions import db

    return db.session.query(model)


def _db(app, fn):
    from app.core.tenant import bypass_scope

    with app.app_context(), bypass_scope():
        return fn()


# ---- the parts that read messy cells -------------------------------------------------------------------------------

def test_phones_in_every_shape_the_export_has():
    ph = owner_parse.phones
    assert ph("9810171981") == (["+91 98101 71981"], [])
    assert ph("7506077248 ,9716014666 (anish)") == (["+91 75060 77248", "+91 97160 14666"], [])
    assert ph("9810117684, Kunal 9810079116")[0] == ["+91 98101 17684", "+91 98100 79116"]
    assert ph("9810171981 9810171982")[0] == ["+91 98101 71981", "+91 98101 71982"]
    assert ph("99999 99998")[0] == ["+91 99999 99998"]  # one number written in two halves
    assert ph("9818666513 & 9810157009")[0] == ["+91 98186 66513", "+91 98101 57009"]
    assert ph("9971116379/95-82794677")[0] == ["+91 99711 16379", "+91 95827 94677"]
    assert ph("001 310 5919677 USA") == (["+13105919677"], [])
    assert ph("12127314073, 9811026765")[0] == ["+12127314073", "+91 98110 26765"]
    assert ph("+91 98101 71981, 09810171981")[0] == ["+91 98101 71981"]  # the same number twice is one number
    assert ph("-") == ([], []) and ph("") == ([], []) and ph(None) == ([], [])
    assert ph("9.72E+11") == ([], ["9.72E+11"])  # Excel turned it into a power of ten: nothing can be recovered
    assert ph("98101")[1] == ["98101"]


def test_emails_names_and_unit_labels():
    assert owner_parse.emails("a@x.com , b@y.in") == (["a@x.com", "b@y.in"], [])
    assert owner_parse.emails("not an email")[0] == [] and owner_parse.emails("-") == ([], [])
    assert owner_parse.split_name("anju Wadhawan") == ("anju", "Wadhawan")
    assert owner_parse.split_name("M/s Raj Kumar Gujral HUF") == ("M/s Raj Kumar Gujral HUF", None)
    assert owner_parse.split_name("Madonna") == ("Madonna", None)
    ul = owner_parse.unit_label
    assert ul("Floor03,Unit No 301") == ("301", 3) and ul("Floor 1, Unit No 1A") == ("1A", 1) and ul("Floor0,Ground 001") == ("Ground 001", 0)
    assert ul("Floor08,Duplex 801") == ("Duplex 801", 8) and ul("Ground 003") == ("Ground 003", 0) and ul("1204") == ("1204", None) and ul("B-110") == ("B-110", None)
    assert owner_parse.sqft("1435 sqft") == 1435 and owner_parse.sqft("3125 Sqft") == 3125 and owner_parse.sqft("2,356") == 2356
    with pytest.raises(ValueError):
        owner_parse.sqft("200 sq yd")


# ---- the whole file ------------------------------------------------------------------------------------------------

def test_the_export_maps_by_itself_and_leaves_unit_id_out(app):
    cl, _ = signup(app)
    d = _parse(cl, SAMPLE.read_text())
    m = d["suggested_mapping"]
    assert m == {"project": "project", "tower": "tower", "number": "unitNumber", "bhk": "typology", "area_sqft": "size", "status": "status", "notes": "remarks",
                 "owner_name": "ownerName", "owner_phone": "mobileNumbers", "owner_email": "email", "assigned_to": "assignedTo", "follow_up_at": "followUpDate",
                 "approved": "isApproved", "project_kind": "category", "project_stage": "projectCategory", "city": "city", "region": "division", "sector": "sector"}
    assert "unitId" not in m.values()


def test_without_create_missing_an_unknown_project_is_a_per_row_error(app):
    cl, _ = signup(app)
    v = _run(cl, SAMPLE.read_text(), create_missing=False, commit=False)["validate"]
    msgs = {e["message"] for e in v["errors"] if e["field"] == "project"}
    assert any("No project called “Sample Heights”" in m for m in msgs) and v["valid"] == 0


def test_import_creates_projects_towers_flats_and_owners(app):
    cl, _ = signup(app)
    _team(app, cl, ["Test Agent One", "Test Agent Two"])
    out = _run(cl, SAMPLE.read_text())
    v, c = out["validate"], out["commit"]
    errors = [e for e in v["errors"] if e.get("severity") not in ("warning", "info")]
    # an assignee who isn't on the team is a note, never an error: the flat imports without one. The repeated flat is a warning
    assert errors == []
    assert [(e["row"], e["field"]) for e in v["errors"] if e.get("severity") == "info" and e["field"] == "assigned_to"] == [(9, "assigned_to")]
    assert [(e["row"], e["field"]) for e in v["errors"] if e.get("severity") == "warning"] == [(10, "number")]
    assert c["created"] == 10 and c["skipped"] == 1 and c["plan"]["new_projects"] == 3 and c["plan"]["new_towers"] == 5 and c["plan"]["hidden"] == 8

    def check():
        projects = {p.name: p for p in _q(Project).all()}
        assert set(projects) == {"Sample Heights", "Sample Arbour", "Sample CyberPark"}
        h = projects["Sample Heights"]
        assert (h.kind, h.stage, h.city, h.region, h.sector, h.country) == ("residential", "ready", "Gurgaon", "Golf Course Ext. Road", "Sector 67", "India")
        assert projects["Sample Arbour"].stage == "under_construction"
        towers = {(t.project_id == h.id, t.name): t for t in _q(Tower).all()}
        a, b = towers[(True, "Tower A")], towers[(True, "Tower B")]
        assert (a.floors, a.has_ground) == (4, False) and (b.floors, b.has_ground) == (1, True)  # as many floors as the flats need; ground only where there is a flat
        units = {(u.tower_id, u.number): u for u in _q(Unit).all()}
        u301 = units[(a.id, "301")]
        assert u301.floor == 3 and u301.status == "vacant" and u301.custom_status == "c_interested_in_calling" and u301.tags == [] and u301.is_approved is True
        assert u301.bhk == "2 BHK" and float(u301.area_sqft) == 1435 and u301.notes == "2.90 Cr. full white"
        u302 = units[(a.id, "302")]
        assert u302.is_approved is False and u302.follow_up_at.isoformat().startswith("2026-12-05T06:00") and u302.assigned_to_id and "ni 14/10/2026" in u302.notes
        u401 = units[(a.id, "401")]
        assert u401.status == "for_rent" and u401.bhk == "3 BHK" and "Typology: 3 BHK+sq+Terrace" in u401.notes and float(u401.area_sqft) == 2850
        assert units[(b.id, "Ground 001")].floor == 0 and units[(b.id, "Ground 001")].status == "sold" and units[(b.id, "Ground 001")].custom_status is None
        # the same owner on two flats is one contact; the same phone number is how they are found
        assert u302.owner_contact_id == u401.owner_contact_id
        owner = db_get(Contact, u302.owner_contact_id)
        assert (owner.first_name, owner.last_name, owner.phone, owner.email, owner.tags) == ("asha", "test", "+91 90000 00002", "asha.test@example.com", ["flat owner"])
        firm = db_get(Contact, u301.owner_contact_id)
        assert firm.first_name == "M/s Test Family HUF" and firm.last_name is None
        two = db_get(Contact, units[(b.id, "1A")].owner_contact_id)
        assert two.phone == "+91 90000 00003" and two.other_phones == ["+91 90000 00004"] and two.email == "ravi@example.com" and two.other_emails == ["ravi.work@example.com"]
        unnamed = db_get(Contact, units[(b.id, "Ground 001")].owner_contact_id)
        assert unnamed.first_name == "Unknown owner" and unnamed.phone == "+91 90000 00005"
        assert units[(b.id, "1B")].owner_contact_id is not None and db_get(Contact, units[(b.id, "1B")].owner_contact_id).phone is None  # '-' is no number
        assert units[(b.id, "1B")].assigned_to_id is None
        assert _q(Contact).count() == 9  # firm, asha, ravi, unknown, no-phone, lost-excel, US, ground owner, office owner; "repeat row" was a duplicate flat
        return True

    _db(app, check)


def db_get(model, pk):
    from app.extensions import db

    return db.session.get(model, pk)


def test_second_import_adds_nothing(app):
    cl, _ = signup(app)
    _team(app, cl, ["Test Agent One", "Test Agent Two"])
    first = _run(cl, SAMPLE.read_text())["commit"]
    counts = _db(app, lambda: (_q(Project).count(), _q(Tower).count(), _q(Unit).count(), _q(Contact).count()))
    second = _run(cl, SAMPLE.read_text())
    assert second["commit"]["created"] == 0 and second["commit"]["plan"]["new_projects"] == 0 and second["commit"]["plan"]["new_owners"] == 0
    assert _db(app, lambda: (_q(Project).count(), _q(Tower).count(), _q(Unit).count(), _q(Contact).count())) == counts
    assert first["created"] == 10
    # every flat of the first run is now a "already there" warning, not an error
    assert not [e for e in second["validate"]["errors"] if e.get("severity") not in ("warning", "info")]


def test_only_the_owner_approves_and_approved_flats_show_to_their_assignee(app):
    cl, _ = signup(app)
    one, two = _team(app, cl, ["Test Agent One", "Test Agent Two"])
    _run(cl, SAMPLE.read_text())
    manager = _member(app, cl, "manager", "mgr@acme.io")
    admin = _member(app, cl, "admin", "adm@acme.io")
    seen = lambda c: {u["number"] for u in c.get("/api/v1/units", query_string={"per_page": 100}).get_json()["data"]}  # noqa: E731
    allf = cl.get("/api/v1/units", query_string={"per_page": 100}).get_json()["data"]
    assert len(allf) == 10 and sum(1 for u in allf if not u["is_approved"]) == 8  # the owner sees everything
    # approved flats: assigned ones show to their person only; nobody else (not even a manager or admin) sees them
    assert seen(one) == {"301"} and seen(two) == {"Ground 003"} and seen(manager) == set() and seen(admin) == set()
    by_no = {u["number"]: u for u in allf}
    hidden = by_no["302"]  # assigned to Agent One, not approved
    assert one.get(f"/api/v1/units/{hidden['id']}").status_code == 404
    # only the owner can approve
    for who in (one, manager, admin):
        assert who.patch(f"/api/v1/units/{hidden['id']}", json={"is_approved": True}).status_code in (403, 404)
    assert cl.patch(f"/api/v1/units/{hidden['id']}", json={"is_approved": True}).status_code == 200
    assert seen(one) == {"301", "302"} and seen(two) == {"Ground 003"}  # approved and assigned: only to that person
    # a flat nobody is assigned to shows to everyone once approved
    free = by_no["1B"]
    assert free["assigned_to_id"] is None and "1B" not in seen(manager)
    assert cl.patch(f"/api/v1/units/{free['id']}", json={"is_approved": True}).status_code == 200
    assert all("1B" in seen(c) for c in (one, two, manager, admin))
    # a manager can't import hidden flats
    d = _parse(manager, SAMPLE.read_text())
    r = manager.post("/api/v1/import/validate", json={"entity_type": "units", "mapping": d["suggested_mapping"], "rows": d["rows"], "create_missing": True})
    assert r.status_code == 403
    # the project's counts follow the same rule
    pid = next(p["id"] for p in cl.get("/api/v1/projects").get_json()["data"] if p["name"] == "Sample Heights")
    assert cl.get(f"/api/v1/projects/{pid}").get_json()["data"]["summary"]["total"] == 6
    assert one.get(f"/api/v1/projects/{pid}").get_json()["data"]["summary"]["total"] == 3  # 301, 302 and the unassigned 1B


def test_owner_phones_are_masked_for_people_who_cannot_see_numbers(app):
    cl, _ = signup(app)
    _team(app, cl, ["Test Agent One", "Test Agent Two"])
    _run(cl, SAMPLE.read_text())
    manager = _member(app, cl, "manager", "mgr@acme.io")
    rows = {c["first_name"]: c for c in cl.get("/api/v1/contacts", query_string={"per_page": 50}).get_json()["data"]}
    assert rows["ravi"]["phone"] == "+91 90000 00003" and rows["ravi"]["other_phones"] == ["+91 90000 00004"]
    masked = {c["first_name"]: c for c in manager.get("/api/v1/contacts", query_string={"per_page": 50}).get_json()["data"]}
    assert "90000" not in str(masked["ravi"]["phone"]) and all("90000" not in p for p in masked["ravi"]["other_phones"])
    text = manager.get("/api/v1/contacts/export").get_data(as_text=True)
    assert "9000000" not in text and "90000 0" not in text
    # the flats export carries the owner's number only for people who may see it
    units = manager.get("/api/v1/units/export").get_data(as_text=True)
    assert "9000000" not in units and "90000 0" not in units and "Owner phone" in units
    full = cl.get("/api/v1/units/export").get_data(as_text=True)
    rows = list(csv.DictReader(io.StringIO(full)))
    asha = next(r for r in rows if r["Unit number"] == "302")
    assert asha["Owner phone"].lstrip("'") == "+91 90000 00002" and asha["Visible in inventory"] == "No" and asha["Assigned to"] == "Test Agent One" and asha["City"] == "Gurgaon"
    assert asha["Next follow-up"].startswith("2026-12-05")
    # error rows never repeat a phone number
    v = _run(manager, SAMPLE.read_text(), commit=False, without=("approved",))
    assert "90000" not in str(v["validate"]["errors"])


def test_export_can_be_imported_again_into_a_clean_workspace(app):
    cl, _ = signup(app)
    _team(app, cl, ["Test Agent One", "Test Agent Two"])
    _run(cl, SAMPLE.read_text())
    exported = cl.get("/api/v1/units/export").get_data(as_text=True)
    headers = next(csv.reader(io.StringIO(exported)))
    d = _parse(cl, exported)
    mapped = set(d["suggested_mapping"].values())
    assert {"Project", "Tower", "Unit number", "Flat owner", "Owner phone", "Owner email", "Assigned to", "Next follow-up", "Visible in inventory", "Project type",
            "Project stage", "City", "Region", "Sector", "Floor", "Notes", "Tags"} <= mapped
    assert set(headers) - mapped <= {"Buyer / tenant", "On hold until", "Status changed on", "Created"}


def test_sample_file_lists_the_new_columns(app):
    cl, _ = signup(app)
    text = cl.get("/api/v1/import/sample", query_string={"entity_type": "units"}).get_data(as_text=True)
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    assert {"Flat owner", "Owner phone", "Owner email", "Assigned to", "Next follow-up", "Visible in inventory", "Project type", "City"} <= set(rows[0])
    assert rows[1]["Visible in inventory"] == "No"


def test_owner_makes_flat_statuses_and_flats_can_use_them(app):
    cl, _ = signup(app)
    _team(app, cl, ["Test Agent One", "Test Agent Two"])
    mgr = _member(app, cl, "manager", "mgr@acme.io")
    body = {"statuses": [{"label": "Call back", "color": "#ff8800", "base": "vacant"}]}
    assert mgr.put("/api/v1/settings/flat-statuses", json=body).status_code == 403  # only the owner
    assert cl.put("/api/v1/settings/flat-statuses", json={"statuses": [{"label": "Sold", "base": "vacant"}]}).status_code == 422  # a built-in name
    assert cl.put("/api/v1/settings/flat-statuses", json={"statuses": [{"label": "X y", "base": "on_hold"}]}).status_code == 422
    r = cl.put("/api/v1/settings/flat-statuses", json=body)
    assert r.status_code == 200 and r.get_json()["data"][0]["key"] == "c_call_back"
    assert cl.get("/api/v1/auth/me").get_json()["data"]["workspace"]["flat_statuses"][0]["label"] == "Call back"
    _run(cl, SAMPLE.read_text())  # also adds "Interested in calling"
    me = cl.get("/api/v1/auth/me").get_json()["data"]["workspace"]["flat_statuses"]
    assert [x["key"] for x in me] == ["c_call_back", "c_interested_in_calling"]
    units = cl.get("/api/v1/units", query_string={"per_page": 100}).get_json()["data"]
    u = next(x for x in units if x["number"] == "301")
    assert u["status"] == "vacant" and u["status_label"] == "Interested in calling" and u["status_color"]
    other = next(x for x in units if x["number"] == "302")
    assert cl.post(f"/api/v1/units/{other['id']}/status", json={"status": "c_call_back"}).get_json()["data"]["status_label"] == "Call back"
    assert cl.post(f"/api/v1/units/{other['id']}/status", json={"status": "sold"}).get_json()["data"]["status_label"] is None
    assert cl.post(f"/api/v1/units/{other['id']}/status", json={"status": "c_nope"}).status_code == 422
    cl.post(f"/api/v1/units/{other['id']}/status", json={"status": "c_call_back"})
    keep = {"statuses": [{"label": "Interested in calling", "key": "c_interested_in_calling", "base": "vacant"}]}
    assert cl.put("/api/v1/settings/flat-statuses", json=keep).status_code == 409  # a flat still uses "Call back"


# ---- the real export (not in git: it holds people's phone numbers) --------------------------------------------------

@pytest.mark.skipif(not REAL.exists(), reason="set REALTYXPO_CSV to a real RealtyXpo export to run this")
def test_the_real_export_imports(app):
    text = REAL.read_text(encoding="utf-8-sig")
    expected = list(csv.DictReader(io.StringIO(text)))
    cl, _ = signup(app)
    names = sorted({r["assignedTo"] for r in expected if r["assignedTo"] and " " in r["assignedTo"] or r["assignedTo"] in ("Amit", "Chetan")})
    _team(app, cl, names)
    out = _run(cl, text)
    v, c = out["validate"], out["commit"]
    hard = [e for e in v["errors"] if e.get("severity") not in ("warning", "info")]
    # nothing fails: the two rows whose assignee id (6916b6a2...) is nobody on the team import without an assignee, and the review lists them as notes
    assert hard == [] and sum(1 for e in v["errors"] if e["field"] == "assigned_to") == 2
    assert c["total"] == 3539 and c["created"] == 3538 and c["skipped"] == 1  # the one skipped flat appears twice in the file
    assert c["plan"]["new_projects"] == 6 and c["plan"]["new_towers"] == 72
    approved = sum(1 for r in expected if r["isApproved"] == "True")

    def check():
        assert _q(Project).count() == 6 and _q(Tower).count() == 72
        assert _q(Unit).count() == c["created"]
        assert _q(Unit).filter(Unit.is_approved.is_(True)).count() == approved
        assert _q(Unit).filter(Unit.owner_contact_id.isnot(None)).count() > 3300
        assert _q(Unit).filter(Unit.assigned_to_id.isnot(None)).count() == c["created"] - sum(1 for r in expected if not r["assignedTo"]) - 2
        return True

    _db(app, check)
    again = _run(cl, text)["commit"]
    assert again["created"] == 0 and again["plan"]["new_owners"] == 0

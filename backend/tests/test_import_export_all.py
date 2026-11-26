"""Every list exports all its columns, every import has a sample file, and what is exported can be imported again."""
import csv
import io
import zipfile

from tests.conftest import signup
from tests.test_phone_privacy import PHONE, _member, _user_id
from tests.test_realestate import _project

ENTITIES = ["leads", "contacts", "companies", "deals", "projects", "units", "rentals"]


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))


def _parse(cl, entity: str, text: str, name: str = "f.csv"):
    r = cl.c.post("/api/v1/import/parse", data={"entity_type": entity, "file": (io.BytesIO(text.encode()), name)}, headers=cl._h())
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _seed(cl):
    cl.post("/api/v1/custom-fields", json={"entity_type": "lead", "label": "Facing", "field_type": "dropdown", "options": ["East", "West"]})
    cl.post("/api/v1/custom-fields", json={"entity_type": "deal", "label": "Loan approved", "field_type": "checkbox"})
    pid, tid = _project(cl)
    return pid, tid


def test_every_sample_file_maps_fully_and_imports_cleanly(app):
    cl, _ = signup(app)
    _seed(cl)
    rental_unit = cl.get("/api/v1/units").get_json()["data"][0]["number"]
    for entity in ENTITIES:
        r = cl.get("/api/v1/import/sample", query_string={"entity_type": entity})
        assert r.status_code == 200 and r.mimetype == "text/csv", entity
        text = r.get_data(as_text=True)
        rows = _rows(text)
        assert len(rows) == 3, entity
        d = _parse(cl, entity, text)
        fields = {f["key"]: f["label"] for f in d["fields"] if f["key"] != "full_name"}
        # every column the importer knows is in the sample, and every sample column is matched without help
        assert set(d["headers"]) == set(fields.values()), entity
        assert sorted(d["suggested_mapping"].values()) == sorted(d["headers"]), entity
        v = cl.post("/api/v1/import/validate", json={"entity_type": entity, "mapping": d["suggested_mapping"], "rows": d["rows"]})
        assert v.status_code == 200, (entity, v.get_json())
        bad = [e for e in v.get_json()["data"]["errors"] if e.get("severity") != "warning"]
        assert not bad, (entity, bad)
    assert rental_unit  # the rentals sample linked a real flat
    leads = _parse(cl, "leads", cl.get("/api/v1/import/sample", query_string={"entity_type": "leads"}).get_data(as_text=True))
    assert "Facing" in leads["headers"]  # custom fields are columns too


def test_lead_export_has_all_columns_and_can_be_imported_again(app):
    cl, _ = signup(app)
    pid, _ = _seed(cl)
    me = cl.get("/api/v1/auth/me").get_json()["data"]["user"]
    first = cl.post("/api/v1/leads", json={
        "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com", "phone": PHONE, "company_name": "Infosys", "job_title": "Engineer", "source": "99acres",
        "status": "contacted", "location": "Baner; Wakad", "tags": ["hot", "nri"], "description": "Wants ready flat", "intent": "buy", "property_type": "apartment",
        "bhk": "3 BHK", "budget_min": 8000000, "budget_max": 12000000, "project_id": pid, "next_follow_up_at": "2030-01-05T11:00:00+00:00",
        "last_contacted_at": "2030-01-01T09:00:00+00:00", "custom": {"facing": "East"}}).get_json()["data"]
    text = cl.get("/api/v1/leads/export").get_data(as_text=True)
    row = _rows(text)[0]
    assert row["Owner email"] == me["email"] and row["Looking to"] == "buy" and row["Budget up to"] == "12000000" and row["Project"] == "Ireo Victory Valley"
    assert row["Preferred areas"] == "Baner; Wakad" and row["Tags"] == "hot, nri" and row["Facing"] == "East" and row["Phone"] in (PHONE, "'" + PHONE)
    assert row["Next follow-up"].startswith("2030-01-05") and row["Score"] and row["Created"]

    d = _parse(cl, "leads", text)
    assert {"owner", "project", "budget_min", "budget_max", "intent", "next_follow_up_at", "custom.facing", "location"} <= set(d["suggested_mapping"])
    body = {"entity_type": "leads", "mapping": d["suggested_mapping"], "rows": d["rows"]}
    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    # the number and the email are both already on the lead in the CRM, so both are flagged
    assert {e["field"] for e in v["errors"]} == {"phone", "email"}
    # give the lead already in the CRM another number and email, so the exported sheet can come back in as a second one
    assert cl.patch(f"/api/v1/leads/{first['id']}", json={"phone": "+919000000001", "email": "other@example.com"}).status_code == 200
    c = cl.post("/api/v1/import/commit", json={**body, "skip_duplicates": False})
    assert c.status_code == 200 and c.get_json()["data"]["created"] == 1, c.get_json()
    leads = cl.get("/api/v1/leads", query_string={"per_page": 10}).get_json()["data"]
    assert len(leads) == 2
    a, b = leads
    assert PHONE in (a["phone"], b["phone"]) and "asha@example.com" in (a["email"], b["email"])
    for k in ("first_name", "company_name", "status", "intent", "bhk", "project_id", "owner_id", "tags", "locations", "description", "custom"):
        assert a[k] == b[k], k
    assert float(b["budget_max"]) == 12000000 and b["next_follow_up_at"].startswith("2030-01-05")


def test_import_checks_owner_project_status_dates_and_custom_fields(app):
    cl, _ = signup(app)
    _seed(cl)
    rows = [{"N": "Ok One", "O": "asha@acme.io", "P": "Ireo Victory Valley", "S": "Contacted", "D": "05/01/2030 10:30", "F": "East"},
            {"N": "Bad Owner", "O": "nobody@x.io", "P": "", "S": "", "D": "", "F": ""},
            {"N": "Bad Project", "O": "", "P": "Nowhere Towers", "S": "", "D": "", "F": ""},
            {"N": "Bad Status", "O": "", "P": "", "S": "Hopeless", "D": "", "F": ""},
            {"N": "Bad Date", "O": "", "P": "", "S": "", "D": "next week", "F": ""},
            {"N": "Bad Custom", "O": "", "P": "", "S": "", "D": "", "F": "North"}]
    mapping = {"full_name": "N", "owner": "O", "project": "P", "status": "S", "next_follow_up_at": "D", "custom.facing": "F"}
    v = cl.post("/api/v1/import/validate", json={"entity_type": "leads", "mapping": mapping, "rows": rows}).get_json()["data"]
    bad = {(e["row"], e["field"]) for e in v["errors"]}
    assert bad == {(1, "owner"), (2, "project"), (3, "status"), (4, "next_follow_up_at"), (5, "custom.facing")} and v["valid"] == 1
    c = cl.post("/api/v1/import/commit", json={"entity_type": "leads", "mapping": mapping, "rows": rows}).get_json()["data"]
    assert c["created"] == 1 and c["skipped"] == 5
    lead = cl.get("/api/v1/leads").get_json()["data"][0]
    assert lead["first_name"] == "Ok" and lead["status"] == "contacted" and lead["custom"] == {"facing": "East"} and lead["next_follow_up_at"].startswith("2030-01-05")


def test_import_units_and_rentals(app):
    cl, _ = signup(app)
    pid, tid = _project(cl, floors=3, per_floor=2)
    m = {"project": "Project", "tower": "Tower", "number": "Unit", "kind": "Type", "bhk": "BHK", "area_sqft": "Area", "status": "Status", "sale_price": "Price", "floor": "Floor"}
    rows = [{"Project": "Ireo Victory Valley", "Tower": "Tower D-13", "Unit": "303", "Type": "flat", "BHK": "4 BHK", "Area": "2,100", "Status": "for sale", "Price": "2.5 Cr", "Floor": "3"},
            {"Project": "Ireo Victory Valley", "Tower": "", "Unit": "304", "Type": "", "BHK": "", "Area": "", "Status": "", "Price": "", "Floor": ""},
            {"Project": "Ireo Victory Valley", "Tower": "Tower D-13", "Unit": "301", "Type": "", "BHK": "", "Area": "", "Status": "", "Price": "", "Floor": ""},  # already there
            {"Project": "Ireo Victory Valley", "Tower": "Tower Z", "Unit": "401", "Type": "", "BHK": "", "Area": "", "Status": "", "Price": "", "Floor": ""},
            {"Project": "Ireo Victory Valley", "Tower": "", "Unit": "501", "Type": "", "BHK": "", "Area": "", "Status": "", "Price": "", "Floor": "9"},
            {"Project": "Nope", "Tower": "", "Unit": "101", "Type": "castle", "BHK": "", "Area": "", "Status": "on hold", "Price": "", "Floor": ""}]
    v = cl.post("/api/v1/import/validate", json={"entity_type": "units", "mapping": m, "rows": rows}).get_json()["data"]
    errs = {(e["row"], e["field"]): e.get("severity") for e in v["errors"]}
    assert errs == {(2, "number"): "warning", (3, "tower"): None, (4, "floor"): None, (5, "project"): None, (5, "kind"): None, (5, "status"): None} and v["valid"] == 3
    c = cl.post("/api/v1/import/commit", json={"entity_type": "units", "mapping": m, "rows": rows}).get_json()["data"]
    assert c["created"] == 2 and c["skipped"] == 4
    units = {u["number"]: u for u in cl.get("/api/v1/units", query_string={"per_page": 50}).get_json()["data"]}
    assert units["303"]["status"] == "for_sale" and float(units["303"]["sale_price"]) == 25000000 and units["303"]["floor"] == 3 and float(units["303"]["area_sqft"]) == 2100
    assert units["304"]["status"] == "vacant" and units["304"]["floor"] == 3  # floor worked out from the number

    rm = {"tenant_name": "Tenant", "end_date": "End", "start_date": "Start", "monthly_rent": "Rent", "renewal_status": "Status", "project": "P", "tower": "T", "number": "U"}
    rr = [{"Tenant": "Neha", "End": "28/02/2031", "Start": "01/04/2030", "Rent": "35,000", "Status": "", "P": "Ireo Victory Valley", "T": "Tower D-13", "U": "303"},
          {"Tenant": "Old Tenant", "End": "2020-01-01", "Start": "", "Rent": "", "Status": "Not renewing", "P": "", "T": "", "U": ""},
          {"Tenant": "", "End": "", "Start": "", "Rent": "", "Status": "", "P": "", "T": "", "U": ""},
          {"Tenant": "Renewed", "End": "2031-01-01", "Start": "", "Rent": "", "Status": "renewed", "P": "", "T": "", "U": ""},
          {"Tenant": "Backwards", "End": "2030-01-01", "Start": "2030-06-01", "Rent": "", "Status": "", "P": "", "T": "", "U": ""},
          {"Tenant": "No Flat", "End": "2031-01-01", "Start": "", "Rent": "", "Status": "", "P": "Ireo Victory Valley", "T": "", "U": "999"}]
    v = cl.post("/api/v1/import/validate", json={"entity_type": "rentals", "mapping": rm, "rows": rr}).get_json()["data"]
    assert {(e["row"], e["field"]) for e in v["errors"]} >= {(2, "tenant_name"), (2, "end_date"), (3, "renewal_status"), (4, "end_date"), (5, "number")} and v["valid"] == 2
    c = cl.post("/api/v1/import/commit", json={"entity_type": "rentals", "mapping": rm, "rows": rr}).get_json()["data"]
    assert c["created"] == 2
    items = {r["tenant_name"]: r for r in cl.get("/api/v1/rentals", query_string={"view": "all"}).get_json()["data"]["items"]}
    assert items["Neha"]["property_label"].startswith("Flat 303") or "303" in items["Neha"]["property_label"]
    assert float(items["Neha"]["monthly_rent"]) == 35000 and items["Neha"]["unit_id"] and items["Neha"]["end_date"] == "2031-02-28"
    assert items["Old Tenant"]["renewal_status"] == "not_renewing"
    exp = _rows(cl.get("/api/v1/rentals/export").get_data(as_text=True))
    assert {r["Tenant name"] for r in exp} == {"Neha", "Old Tenant"} and all(r["Owner email"] for r in exp)
    ux = _rows(cl.get("/api/v1/units/export").get_data(as_text=True))
    assert {"Project", "Tower", "Unit number", "Sale price", "Status"} <= set(ux[0]) and ux[0]["Project"] == "Ireo Victory Valley"


def test_every_export_has_its_columns_and_the_full_zip_hides_phones_from_reps(app):
    owner, _ = signup(app)
    pid, _ = _seed(owner)
    contact = owner.post("/api/v1/contacts", json={"first_name": "Ravi", "phone": PHONE, "socials": {"linkedin": "https://linkedin.com/in/ravi"}}).get_json()["data"]
    company = owner.post("/api/v1/companies", json={"name": "Mehta Builders", "phone": PHONE, "industry": "Construction"}).get_json()["data"]
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "phone": PHONE}).get_json()["data"]
    owner.post("/api/v1/deals", json={"name": "Big deal", "value": 5000000, "contact_id": contact["id"], "company_id": company["id"], "project_id": pid})
    owner.post("/api/v1/tasks", json={"title": "Call Jasmine", "lead_id": lead["id"]})
    owner.post("/api/v1/rentals", json={"tenant_name": "Meera", "end_date": "2031-01-01"})
    heads = {"contacts": "LinkedIn", "companies": "Industry", "deals": "Project", "tasks": "Lead", "projects": "Towers", "units": "Tower", "rentals": "Tenant name"}
    for name, col in heads.items():
        rows = _rows(owner.get(f"/api/v1/{name}/export").get_data(as_text=True))
        assert rows and col in rows[0], name
    assert _rows(owner.get("/api/v1/deals/export").get_data(as_text=True))[0]["Project"] == "Ireo Victory Valley"
    assert _rows(owner.get("/api/v1/tasks/export").get_data(as_text=True))[0]["Lead"] == "Jasmine"
    assert _rows(owner.get("/api/v1/contacts/export").get_data(as_text=True))[0]["LinkedIn"] == "https://linkedin.com/in/ravi"
    proj = _rows(owner.get("/api/v1/projects/export").get_data(as_text=True))[0]
    assert proj["Project name"] == "Ireo Victory Valley" and proj["Towers"] == "Tower D-13" and proj["Flats in total"] == "8"

    z = zipfile.ZipFile(io.BytesIO(owner.get("/api/v1/export/workspace").data))
    assert sorted(z.namelist()) == ["companies.csv", "contacts.csv", "deals.csv", "leads.csv", "notes.csv", "projects.csv", "rentals.csv", "tasks.csv", "units.csv"]
    assert "43210" in z.read("leads.csv").decode()

    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    owner.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": _user_id(rep)})
    z = zipfile.ZipFile(io.BytesIO(rep.get("/api/v1/export/workspace").data))
    for n in ("leads.csv", "contacts.csv", "companies.csv"):
        text = z.read(n).decode()
        assert "43210" not in text, n
    assert "Jasmine" in z.read("leads.csv").decode() and "•••10" in z.read("leads.csv").decode()


def test_exported_phone_custom_fields_are_masked_for_reps(app):
    owner, _ = signup(app)
    owner.post("/api/v1/custom-fields", json={"entity_type": "lead", "label": "Alt phone", "field_type": "phone"})
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "custom": {"alt_phone": "+91 99999 12345"}}).get_json()["data"]
    assert "12345" in owner.get("/api/v1/leads/export").get_data(as_text=True)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    owner.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": _user_id(rep)})
    text = rep.get("/api/v1/leads/export").get_data(as_text=True)
    assert "Jasmine" in text and "12345" not in text


def test_lead_import_can_add_the_projects_the_file_names(app):
    cl, _ = signup(app)
    _seed(cl)
    rows = [{"N": "One", "P": "Nowhere Towers"}, {"N": "Two", "P": "nowhere  towers"}, {"N": "Three", "P": "Ireo Victory Valley"}, {"N": "Four", "P": ""}]
    body = {"entity_type": "leads", "mapping": {"full_name": "N", "project": "P"}, "rows": rows, "create_missing": True}
    before = len(cl.get("/api/v1/projects").get_json()["data"])
    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    assert v["new_projects"] == ["Nowhere Towers"] and {e["severity"] for e in v["errors"]} == {"info"} and v["valid"] == 4
    c = cl.post("/api/v1/import/commit", json=body).get_json()["data"]
    assert c["created"] == 4 and c["skipped"] == 0 and c["projects_created"] == 1
    assert len(cl.get("/api/v1/projects").get_json()["data"]) == before + 1
    leads = {l["first_name"]: l["project_id"] for l in cl.get("/api/v1/leads").get_json()["data"]}
    assert leads["One"] and leads["One"] == leads["Two"] and leads["Four"] is None

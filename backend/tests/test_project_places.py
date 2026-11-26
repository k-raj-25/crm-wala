import itertools
import io

from tests.conftest import signup


def _project(cl, name, **kw):
    r = cl.post("/api/v1/projects", json={"name": name, **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _tower(cl, pid, **kw):
    r = cl.post(f"/api/v1/projects/{pid}/towers", json={"name": "A", "floors": 1, "units_per_floor": 2, **kw})
    assert r.status_code == 201, r.get_json()


def _ids(rows):
    return {r["id"] for r in rows}


def _seed(cl):
    a = _project(cl, "Ireo Victory Valley", country="India", state="Haryana", city="Gurgaon", region="Golf Course Extension", locality="GCER", sector="Sector 67")
    b = _project(cl, "Godrej Aria", country="India", state=" haryana ", city="gurgaon", region="New Gurgaon", sector="Sector  79")
    c = _project(cl, "ATS Pristine", country="India", state="Uttar Pradesh", city="Noida", sector="Sector 150")
    d = _project(cl, "Emaar Dubai Hills", country="UAE", state="Dubai", city="Dubai")
    return a, b, c, d


def test_place_is_saved_tidy_and_filters_projects(client):
    a, b, c, d = _seed(client)
    assert b["state"] == "haryana" and b["sector"] == "Sector 79"  # extra spaces go, spelling stays
    assert a["country"] == "India" and a["region"] == "Golf Course Extension"
    rows = client.get("/api/v1/projects?state=Haryana").get_json()["data"]
    assert _ids(rows) == {a["id"], b["id"]}  # case-insensitive
    assert _ids(client.get("/api/v1/projects?city=Gurgaon,Noida&country=india").get_json()["data"]) == {a["id"], b["id"], c["id"]}
    assert _ids(client.get("/api/v1/projects?region=new gurgaon").get_json()["data"]) == {b["id"]}
    assert _ids(client.get("/api/v1/projects?sector=Sector 150").get_json()["data"]) == {c["id"]}
    assert _ids(client.get(f"/api/v1/projects?project_id={d['id']},not-an-id").get_json()["data"]) == {d["id"]}
    # region is searchable too
    assert _ids(client.get("/api/v1/projects?q=Golf Course Extension").get_json()["data"]) == {a["id"]}
    # editing the place
    r = client.patch(f"/api/v1/projects/{d['id']}", json={"country": "United Arab Emirates", "region": "  "}).get_json()["data"]
    assert r["country"] == "United Arab Emirates" and r["region"] is None


def test_place_choices_narrow_from_country_down(client):
    a, b, c, d = _seed(client)
    f = client.get("/api/v1/projects/places").get_json()["data"]
    assert [o["value"] for o in f["country"]] == ["India", "UAE"]
    assert len(f["state"]) == 3
    assert {o["value"].lower(): o["count"] for o in f["state"]}["haryana"] == 2  # "Haryana" and "haryana" are one choice
    f = client.get("/api/v1/projects/places?country=India&state=Haryana").get_json()["data"]
    assert [o["value"].lower() for o in f["city"]] == ["gurgaon"]
    assert [o["value"] for o in f["sector"]] == ["Sector 67", "Sector 79"]
    assert {p["name"] for p in f["projects"]} == {"Ireo Victory Valley", "Godrej Aria"} and f["projects_total"] == 2
    # A picked value stays on the list even when nothing above leaves it
    f = client.get("/api/v1/projects/places?state=Haryana&city=Noida").get_json()["data"]
    assert any(o["value"] == "noida" and o["count"] == 0 for o in f["city"]) and f["projects"] == []


def test_projects_list_server_filters_and_sorts(client):
    a = _project(client, "Alpha", city="Pune")
    b = _project(client, "Beta", city="Pune")
    e = _project(client, "Empty", city="Pune", sizes=[{"label": "2BHK", "area_sqft": 1100}])
    _tower(client, a["id"], bhk="3 BHK", sale_price=20000000, status="for_sale")
    _tower(client, b["id"], bhk="2 BHK", sale_price=9000000, units_per_floor=4, status="for_sale")
    get = lambda qs: [r["name"] for r in client.get(f"/api/v1/projects?{qs}").get_json()["data"]]
    assert get("bhk=3 BHK") == ["Alpha"]
    assert get("bhk=2 BHK") == ["Beta", "Empty"]  # a project with no flats yet matches by its sizes
    assert get("budget=10000000") == ["Beta"]
    assert get("free=1") == ["Alpha", "Beta"]
    assert get("sort=-free") == ["Beta", "Alpha", "Empty"]
    assert get("sort=price") == ["Beta", "Alpha", "Empty"]
    t = client.get("/api/v1/projects/totals?city=Pune&bhk=2 BHK").get_json()["data"]
    assert t == {"projects": 2, "units": 8, "available": 8}
    f = client.get("/api/v1/projects/places?with=bhks").get_json()["data"]
    assert f["bhks"] == ["2 BHK", "3 BHK"]


def test_leads_filtered_by_project_place_or_their_areas(client):
    a, b, c, d = _seed(client)
    phones = itertools.count(9812345678)  # one lead per phone number
    lead = lambda **kw: client.post("/api/v1/leads", json={"first_name": "L", "phone": f"+91{next(phones)}", **kw}).get_json()["data"]["id"]
    by_project = lead(project_id=a["id"])
    by_city = lead(locations=["Gurgaon"])
    by_sector = lead(locations=["Sector 79, Golf Course Road"])  # Sector 79 is a Haryana project's sector
    near_miss = lead(locations=["Sector 7"])
    lead(locations=["Sector79 near Golf Course Road"])  # written together: still Sector 79
    joined = lead(location="Noida sector-150")
    noida = lead(locations=["Sector 150, Noida"])
    dubai = lead(project_id=d["id"])
    get = lambda qs: _ids(client.get(f"/api/v1/leads?{qs}&per_page=100").get_json()["data"])
    assert len(get("state=Haryana")) == 4 and {by_project, by_city, by_sector} <= get("state=Haryana")
    assert get("city=Gurgaon") == get("state=Haryana")
    assert len(get("sector=Sector 79")) == 2 and by_sector in get("sector=Sector 79")
    assert get("sector=sector 7") == {near_miss}  # whole words: "Sector 7" never matches "Sector 79"
    assert get("country=UAE") == {dubai}
    assert get("city=Noida") == {noida, joined}
    assert get(f"project_id={a['id']}") == {by_project}
    # export follows the same filters
    csv = client.get("/api/v1/leads/export?city=Noida").get_data(as_text=True)
    assert csv.count("\n") == 3
    # the matching keys never leave the server
    assert "area_keys" not in client.get(f"/api/v1/leads/{noida}").get_json()["data"]


def test_flats_filtered_by_place_and_project(client):
    a, b, c, d = _seed(client)
    _tower(client, a["id"], bhk="3 BHK")
    _tower(client, c["id"], bhk="2 BHK", units_per_floor=3)
    rows = client.get("/api/v1/units?state=Uttar Pradesh&per_page=100").get_json()["data"]
    assert len(rows) == 6 and {r["project_name"] for r in rows} == {"ATS Pristine"} and rows[0]["project_where"] == "Sector 150, Noida"
    assert len(client.get("/api/v1/units?country=india&per_page=100").get_json()["data"]) == 10
    assert len(client.get(f"/api/v1/units?project_id={a['id']}&status=vacant&per_page=100").get_json()["data"]) == 4
    rows = client.get("/api/v1/units?country=india&sort=project,tower,-floor,number&per_page=100").get_json()["data"]
    assert [r["project_name"] for r in rows][:1] == ["ATS Pristine"] and rows[0]["floor"] == 1


def test_inventory_panel_filters(app, client):
    """The Inventory page's Filters panel: project stage, type and custom fields, unit fields, floor range and time in status."""
    client.post("/api/v1/custom-fields", json={"entity_type": "project", "label": "Facing park", "field_type": "checkbox"})
    a = _project(client, "Alpha", stage="ready", kind="residential", custom={"facing_park": True})
    b = _project(client, "Beta", stage="under_construction", kind="commercial")
    _tower(client, a["id"], floors=3, units_per_floor=1, bhk="3 BHK")  # ground + 3 floors = 4 flats
    _tower(client, b["id"], units_per_floor=2)
    n = lambda qs: len(client.get(f"/api/v1/units?{qs}&per_page=100").get_json()["data"])
    assert n("project_stage=ready") == 4 and n("project_stage=under_construction,ready") == 8
    assert n("project_kind=commercial") == 4
    assert n("cf_facing_park=true") == 4 and n("cf_facing_park=false") == 4
    assert n("project_stage=ready&project_kind=commercial") == 0
    assert n("floor_min=2") == 2 and n("floor_min=1&floor_max=1") == 3 and n("floor_max=0") == 3
    assert client.get("/api/v1/units?floor_min=high").status_code == 400
    flat = client.get(f"/api/v1/units?project_id={a['id']}&floor_min=3").get_json()["data"][0]
    assert client.patch(f"/api/v1/units/{flat['id']}", json={"facing": "East", "sale_price": 9000000, "area_sqft": 1800}).status_code == 200
    assert n("facing=East,West") == 1 and n("sale_price_min=8000000&sale_price_max=10000000") == 1 and n("area_sqft_min=1500") == 1
    # flats that have sat in their status for a while
    import datetime as dt
    from app.extensions import db
    from app.core.tenant import bypass_scope
    from app.models import Unit
    with app.app_context(), bypass_scope():
        db.session.query(Unit).filter(Unit.project_id == b["id"]).update({Unit.status_changed_at: dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=40)})
        db.session.commit()
    assert n("status_days_min=30") == 4 and n("status_days_min=90") == 0
    assert client.get("/api/v1/units?status_days_min=soon").status_code == 400


def test_custom_project_fields(client):
    r = client.post("/api/v1/custom-fields", json={"entity_type": "project", "label": "Facing park", "field_type": "checkbox"})
    assert r.status_code == 201, r.get_json()
    client.post("/api/v1/custom-fields", json={"entity_type": "project", "label": "Land parcel", "field_type": "dropdown", "options": ["Freehold", "Leasehold"]})
    client.post("/api/v1/custom-fields", json={"entity_type": "project", "label": "Approvals", "field_type": "multi_select", "options": ["RERA", "DTCP", "Fire NOC"]})
    a = _project(client, "Alpha", custom={"facing_park": True, "land_parcel": "Freehold", "approvals": ["RERA", "DTCP"]})
    b = _project(client, "Beta", custom={"land_parcel": "Leasehold", "approvals": ["Fire NOC"]})
    assert a["custom"] == {"facing_park": True, "land_parcel": "Freehold", "approvals": ["RERA", "DTCP"]}
    bad = client.post("/api/v1/projects", json={"name": "Gamma", "custom": {"land_parcel": "Rented"}})
    assert bad.status_code == 422 and "custom.land_parcel" in bad.get_json()["error"]["details"]
    names = lambda qs: [r["name"] for r in client.get(f"/api/v1/projects?{qs}").get_json()["data"]]
    assert names("cf_facing_park=true") == ["Alpha"]
    assert names("cf_facing_park=false") == ["Beta"]
    assert names("cf_land_parcel=Leasehold") == ["Beta"]
    assert names("cf_approvals=DTCP,Fire NOC") == ["Alpha", "Beta"]
    r = client.patch(f"/api/v1/projects/{b['id']}", json={"custom": {"facing_park": True}}).get_json()["data"]
    assert r["custom"] == {"land_parcel": "Leasehold", "approvals": ["Fire NOC"], "facing_park": True}  # a partial edit keeps the rest
    # a required project field must be filled on new projects
    client.post("/api/v1/custom-fields", json={"entity_type": "project", "label": "Plot size", "field_type": "text", "required": True})
    assert client.post("/api/v1/projects", json={"name": "Delta"}).status_code == 422


def test_bulk_upload_reads_place_and_custom_columns(app):
    cl, _ = signup(app)
    cl.post("/api/v1/custom-fields", json={"entity_type": "project", "label": "Land parcel", "field_type": "dropdown", "options": ["Freehold", "Leasehold"]})
    cl.post("/api/v1/custom-fields", json={"entity_type": "project", "label": "Facing park", "field_type": "checkbox"})
    csv = ("Project Name,State,City,Zone,Sector,Land parcel,Facing park\n"
           "Green Meadows,Maharashtra,Pune,West Pune,Baner,freehold,Yes\n"
           "Bad One,Maharashtra,Pune,,,Rented,maybe\n")
    r = cl.c.post("/api/v1/import/parse", data={"entity_type": "projects", "file": (io.BytesIO(csv.encode()), "p.csv")}, headers=cl._h())
    d = r.get_json()["data"]
    m = d["suggested_mapping"]
    assert m["state"] == "State" and m["region"] == "Zone" and m["custom.land_parcel"] == "Land parcel" and m["custom.facing_park"] == "Facing park"
    assert any(f["key"] == "custom.land_parcel" and "Freehold" in f["hint"] for f in d["fields"])
    body = {"entity_type": "projects", "mapping": m, "rows": d["rows"], "filename": "p.csv"}
    v = cl.post("/api/v1/import/validate", json=body).get_json()["data"]
    assert {e["field"] for e in v["errors"]} == {"custom.land_parcel", "custom.facing_park"} and v["valid"] == 1
    assert cl.post("/api/v1/import/commit", json=body).get_json()["data"]["created"] == 1
    p = cl.get("/api/v1/projects?region=West Pune").get_json()["data"][0]
    assert p["country"] == "India" and p["state"] == "Maharashtra" and p["custom"] == {"land_parcel": "Freehold", "facing_park": True}

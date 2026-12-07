import datetime as dt
import io

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Unit
from app.models.base import utcnow
from tests.conftest import signup


def _project(cl, floors=3, per_floor=2, **tower):
    pid = cl.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurgaon", "sector": "Sector 67"}).get_json()["data"]["id"]
    r = cl.post(f"/api/v1/projects/{pid}/towers", json={"name": "Tower D-13", "floors": floors, "units_per_floor": per_floor, "bhk": "3 BHK",
                                                         "area_sqft": 1800, "sale_price": 20000000, **tower})
    assert r.status_code == 201, r.get_json()
    return pid, r.get_json()["data"]["id"]


def test_tower_generates_units_and_building_view(client):
    pid, tid = _project(client)
    b = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]
    assert [f["floor"] for f in b["floors"]] == [3, 2, 1, 0]  # top first, ground included
    assert [u["number"] for u in b["floors"][0]["units"]] == ["301", "302"]
    assert [u["number"] for u in b["floors"][-1]["units"]] == ["001", "002"]
    assert b["summary"]["total"] == 8 and b["summary"]["counts"] == {"vacant": 8} and b["summary"]["available"] == 8
    p = client.get(f"/api/v1/projects/{pid}").get_json()["data"]
    assert p["summary"]["total"] == 8 and p["towers"][0]["summary"]["total"] == 8
    assert p["available_bhks"] == ["3 BHK"] and p["starting_price"] is not None  # what the projects list filters on


def test_status_change_hold_and_history(client):
    pid, tid = _project(client)
    uid = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"][0]["units"][0]["id"]
    r = client.post(f"/api/v1/units/{uid}/status", json={"status": "on_hold", "hold_hours": 24, "note": "Mr Mehta wants to think"})
    assert r.status_code == 200 and r.get_json()["data"]["status"] == "on_hold" and r.get_json()["data"]["hold_until"]
    assert client.post(f"/api/v1/units/{uid}/status", json={"status": "nonsense"}).status_code == 422
    hist = client.get(f"/api/v1/units/{uid}/history").get_json()["data"]
    assert hist[0]["to_status"] == "on_hold" and hist[0]["note"].startswith("Mr Mehta")
    # a lapsed hold goes back to stock the next time anyone looks
    with client.app.app_context(), bypass_scope():
        db.session.query(Unit).filter_by(id=uid).update({"hold_until": utcnow() - dt.timedelta(hours=1)})
        db.session.commit()
    b = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]
    assert b["summary"]["counts"].get("on_hold") is None
    assert client.get(f"/api/v1/units/{uid}").get_json()["data"]["status"] == "for_sale"  # it has a price, so it returns as listed


def test_winning_a_deal_marks_the_flat_sold(client):
    pid, tid = _project(client)
    uid = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"][0]["units"][0]["id"]
    contact = client.post("/api/v1/contacts", json={"first_name": "Meera", "last_name": "Nair"}).get_json()["data"]["id"]
    stages = client.get("/api/v1/pipelines").get_json()["data"][0]["stages"]
    won = next(s for s in stages if s["kind"] == "won")
    deal = client.post("/api/v1/deals", json={"name": "Meera - 301", "unit_id": uid, "contact_id": contact, "value": 20000000}).get_json()["data"]
    assert deal["project_id"] == pid  # taken from the unit
    assert client.post(f"/api/v1/deals/{deal['id']}/move", json={"stage_id": won["id"]}).status_code == 200
    u = client.get(f"/api/v1/units/{uid}").get_json()["data"]
    assert u["status"] == "sold" and u["occupant_contact"]["name"] == "Meera Nair"


def test_matching_clients_and_homes(client):
    pid, tid = _project(client)
    uid = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"][0]["units"][0]["id"]
    client.patch(f"/api/v1/units/{uid}", json={"status": "for_sale"})
    fits = client.post("/api/v1/leads", json={"first_name": "Rohit", "intent": "buy", "bhk": "3 BHK", "budget_max": 22000000}).get_json()["data"]
    client.post("/api/v1/leads", json={"first_name": "Too", "last_name": "Poor", "intent": "buy", "bhk": "3 BHK", "budget_max": 5000000})
    client.post("/api/v1/leads", json={"first_name": "Wrong", "last_name": "Size", "intent": "buy", "bhk": "1 BHK", "budget_max": 30000000})
    client.post("/api/v1/leads", json={"first_name": "Renter", "intent": "rent", "budget_max": 50000})
    m = client.get(f"/api/v1/units/{uid}/matches").get_json()["data"]
    assert [x["name"] for x in m] == ["Rohit"] and "within budget" in m[0]["reasons"]
    homes = client.get(f"/api/v1/leads/{fits['id']}/matches").get_json()["data"]
    assert homes and homes[0]["status"] == "for_sale" and homes[0]["match"]["score"] > 0
    assert client.post("/api/v1/leads", json={"first_name": "Bad", "budget_min": 9, "budget_max": 1}).status_code == 422


def test_units_are_private_to_their_workspace(app):
    a, _ = signup(app)
    pid, tid = _project(a)
    uid = a.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"][0]["units"][0]["id"]
    b, _ = signup(app, email="other@acme.io", company_name="Other Realty")
    assert b.get(f"/api/v1/units/{uid}").status_code == 404
    assert b.get(f"/api/v1/projects/{pid}/towers/{tid}/building").status_code == 404
    assert b.post(f"/api/v1/units/{uid}/status", json={"status": "sold"}).status_code == 404
    assert b.get("/api/v1/units").get_json()["data"] == []


def test_duplicate_unit_numbers_and_add_floors(client):
    pid, tid = _project(client, floors=1, per_floor=2)
    assert client.post(f"/api/v1/projects/{pid}/towers", json={"name": "Tower D-13"}).status_code == 409
    r = client.post(f"/api/v1/projects/{pid}/towers/{tid}/floors", json={"count": 2, "units_per_floor": 3})
    assert r.get_json()["data"] == {"floors": 3, "units_created": 6}
    r = client.post("/api/v1/units", json={"tower_id": tid, "floor": 1, "number": "101"})
    assert r.status_code == 409
    r = client.post("/api/v1/units", json={"tower_id": tid, "floor": 1, "number": "199", "status": "self_occupied"})
    assert r.status_code == 201 and r.get_json()["data"]["status"] == "self_occupied"


def test_onboarding_accepts_every_choice_the_screen_offers(app):
    # Mirrors apps/web/src/app/onboarding/page.tsx: models, goals and first steps.
    models = ["agent", "brokerage", "channel_partner", "developer", "property_manager", "real_estate"]
    goals = ["manage_leads", "track_inventory", "track_deals", "automate_followups", "analyze_revenue"]
    for i, first in enumerate(["project", "csv", "scratch", "integrations"]):
        cl, _ = signup(app, email=f"ob{i}@acme.io", company_name=f"Realty {i}")
        r = cl.post("/api/v1/workspace/onboarding", json={"company_name": f"Realty {i}", "industry": "Real estate brokerage", "sales_model": models[i], "company_size": "2-5",
                                                          "goals": goals, "import_choice": first, "complete": True})
        assert r.status_code == 200, (first, r.get_json())
        assert r.get_json()["data"]["onboarding_completed_at"]


def _file(cl, name, mime, **form):
    return cl.c.post("/api/v1/files", data={"file": (io.BytesIO(b"x" * 64), name, mime), **form}, headers=cl._h(), content_type="multipart/form-data")


def test_project_details_brochure_photos_sizes_and_floor_plans(client):
    r = client.post("/api/v1/projects", json={"name": "Ireo Skyon", "rera_id": "RC/REP/HARERA/GGM/2024/12", "amenities": ["Clubhouse", " Pool ", ""],
                                              "sizes": [{"label": "3 BHK", "area_sqft": 1800}, {"label": "4 BHK + study", "area_sqft": 2650.5}]})
    assert r.status_code == 201, r.get_json()
    p = r.get_json()["data"]
    assert p["rera_id"].startswith("RC/") and p["amenities"] == ["Clubhouse", "Pool"]
    assert p["sizes"] == [{"label": "3 BHK", "area_sqft": 1800, "floor_plan_file_id": None}, {"label": "4 BHK + study", "area_sqft": 2650.5, "floor_plan_file_id": None}]
    pid = p["id"]

    assert _file(client, "brochure.pdf", "application/pdf", project_id=pid, doc_kind="brochure").status_code == 201
    plan = _file(client, "3bhk.pdf", "application/pdf", project_id=pid, doc_kind="floor_plan").get_json()["data"]
    assert _file(client, "notes.pdf", "application/pdf", project_id=pid, doc_kind="photo").status_code == 415  # photos must be images
    for i in range(10):
        assert _file(client, f"tower-{i}.jpg", "image/jpeg", project_id=pid, doc_kind="photo").status_code == 201
    r = _file(client, "one-too-many.jpg", "image/jpeg", project_id=pid, doc_kind="photo")
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "photo_limit"

    sizes = [{"label": "3 BHK", "area_sqft": 1800, "floor_plan_file_id": plan["id"]}, {"label": "4 BHK + study", "area_sqft": 2650.5}]
    r = client.patch(f"/api/v1/projects/{pid}", json={"sizes": sizes})
    assert r.status_code == 200 and r.get_json()["data"]["sizes"][0]["floor_plan_file_id"] == plan["id"]
    other = client.post("/api/v1/projects", json={"name": "Elsewhere"}).get_json()["data"]["id"]
    assert client.patch(f"/api/v1/projects/{other}", json={"sizes": sizes}).status_code == 400  # a floor plan from another project

    m = client.get(f"/api/v1/projects/{pid}/media").get_json()["data"]
    assert len(m["brochures"]) == 1 and len(m["photos"]) == 10 and m["max_photos"] == 10 and m["floor_plans"][0]["id"] == plan["id"]
    assert all(x["url"] for x in m["photos"])
    assert client.get(f"/api/v1/projects/{pid}").get_json()["data"]["cover_url"]  # the first photo is the list card's picture
    third = m["photos"][2]["id"]  # the owner picks another photo as the cover
    assert client.post(f"/api/v1/projects/{pid}/cover", json={"file_id": third}).status_code == 200
    m = client.get(f"/api/v1/projects/{pid}/media").get_json()["data"]
    assert m["photos"][0]["id"] == third and len(m["photos"]) == 10
    assert client.post(f"/api/v1/projects/{pid}/cover", json={"file_id": m["brochures"][0]["id"]}).status_code == 404  # only a photo can be the cover

    assert client.delete(f"/api/v1/files/{plan['id']}").status_code == 204  # removing the plan unlinks it from its size
    assert client.get(f"/api/v1/projects/{pid}").get_json()["data"]["sizes"][0]["floor_plan_file_id"] is None
    assert client.delete(f"/api/v1/files/{m['photos'][0]['id']}").status_code == 204
    assert _file(client, "replacement.jpg", "image/jpeg", project_id=pid, doc_kind="photo").status_code == 201


def test_sample_project_details_fill_only_whats_missing(client):
    pid, _ = _project(client)  # a tower of 3 BHKs, no details yet
    client.patch(f"/api/v1/projects/{pid}", json={"rera_id": "MY-RERA-1"})
    r = client.app.test_cli_runner().invoke(args=["seed-project-details"])
    assert r.exit_code == 0 and "Ireo Victory Valley" in r.output, r.output
    p = client.get(f"/api/v1/projects/{pid}").get_json()["data"]
    assert p["rera_id"] == "MY-RERA-1" and p["amenities"]  # kept what was there, filled the rest
    assert [z["label"] for z in p["sizes"]] == ["3 BHK"] and p["sizes"][0]["area_sqft"] == 1800 and p["sizes"][0]["floor_plan_file_id"]
    m = client.get(f"/api/v1/projects/{pid}/media").get_json()["data"]
    assert len(m["photos"]) == 6 and len(m["brochures"]) == 1 and m["floor_plans"][0]["id"] == p["sizes"][0]["floor_plan_file_id"]
    assert m["photos"][0]["mime_type"] == "image/png"
    r = client.app.test_cli_runner().invoke(args=["seed-project-details"])  # running again adds nothing
    assert "Added sample details to 0 projects" in r.output


def test_project_video_link(client):
    r = client.post("/api/v1/projects", json={"name": "Ireo Skyon", "video_url": "youtu.be/abc123"})
    assert r.status_code == 201 and r.get_json()["data"]["video_url"] == "https://youtu.be/abc123"  # scheme added
    pid = r.get_json()["data"]["id"]
    assert client.patch(f"/api/v1/projects/{pid}", json={"video_url": "not a link"}).status_code == 400
    assert client.patch(f"/api/v1/projects/{pid}", json={"video_url": "  "}).get_json()["data"]["video_url"] is None


def test_uneven_floors_and_adding_or_removing_single_flats(client):
    # Six flats a floor, but floors 3 and 9 have only two
    pid, tid = _project(client, floors=10, per_floor=6, floor_units={"3": 2, "9": 2})
    b = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]
    per = {f["floor"]: [u["number"] for u in f["units"]] for f in b["floors"]}
    assert per[3] == ["301", "302"] and per[9] == ["901", "902"] and len(per[4]) == 6 and len(per[0]) == 6
    assert b["summary"]["total"] == 9 * 6 + 2 * 2 and b["summary"]["units_per_floor"] == 6 and b["summary"]["min_units_per_floor"] == 2

    # Add one more flat to floor 3: numbered after the last, priced like its neighbours
    r = client.post(f"/api/v1/projects/{pid}/towers/{tid}/floors/3/units")
    assert r.status_code == 201 and r.get_json()["data"]["number"] == "303"
    u = client.get(f"/api/v1/units/{r.get_json()['data']['id']}").get_json()["data"]
    assert u["bhk"] == "3 BHK" and float(u["sale_price"]) == 20000000 and u["floor"] == 3
    assert client.post(f"/api/v1/projects/{pid}/towers/{tid}/floors/11/units").status_code == 400

    # Remove a flat from floor 4; a held flat can't be removed
    by = {x["number"]: x["id"] for f in b["floors"] for x in f["units"]}
    assert client.delete(f"/api/v1/units/{by['406']}").status_code == 204
    client.post(f"/api/v1/units/{by['405']}/status", json={"status": "on_hold"})
    r = client.delete(f"/api/v1/units/{by['405']}")
    assert r.status_code == 409 and "on hold" in r.get_json()["error"]["message"]
    b = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]
    per = {f["floor"]: [u["number"] for u in f["units"]] for f in b["floors"]}
    assert per[4] == ["401", "402", "403", "404", "405"] and per[3] == ["301", "302", "303"]

    # Adding back to floor 4 reuses the removed number, even though the old row is only soft-deleted
    r = client.post(f"/api/v1/projects/{pid}/towers/{tid}/floors/4/units")
    assert r.status_code == 201 and r.get_json()["data"]["number"] == "406"
    # ...and so does typing the number by hand after removing it again
    assert client.delete(f"/api/v1/units/{r.get_json()['data']['id']}").status_code == 204
    assert client.post("/api/v1/units", json={"tower_id": tid, "floor": 4, "number": "406"}).status_code == 201


def test_floor_counts_are_validated(client):
    pid = client.post("/api/v1/projects", json={"name": "P"}).get_json()["data"]["id"]
    r = client.post(f"/api/v1/projects/{pid}/towers", json={"name": "T", "floors": 2, "units_per_floor": 4, "floor_units": {"1": 30}})
    assert r.status_code == 422
    r = client.post(f"/api/v1/projects/{pid}/towers", json={"name": "T", "floors": 2, "units_per_floor": 4, "floor_units": {"1": 0}})
    assert r.status_code == 201 and r.get_json()["data"]["units_created"] == 8


def test_history_keeps_owner_statuses_and_pages(client):
    """A change between two owner statuses that behave the same is still logged, with the owner's names; History pages 30 at a time."""
    pid, tid = _project(client)
    uid = client.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"][0]["units"][0]["id"]
    body = {"statuses": [{"label": "Ready to move", "color": "#16a34a", "base": "for_sale"}, {"label": "Call back", "color": "#ff8800", "base": "for_sale"}]}
    assert client.put("/api/v1/settings/flat-statuses", json=body).status_code == 200
    client.post(f"/api/v1/units/{uid}/status", json={"status": "for_sale"})
    client.post(f"/api/v1/units/{uid}/status", json={"status": "c_ready_to_move"})
    client.post(f"/api/v1/units/{uid}/status", json={"status": "c_ready_to_move"})  # no change, not logged
    client.post(f"/api/v1/units/{uid}/status", json={"status": "c_call_back"})
    hist = client.get(f"/api/v1/units/{uid}/history").get_json()
    rows = [e for e in hist["data"] if e["type"] == "status"]
    assert len(rows) == 3
    assert (rows[0]["from_label"], rows[0]["to_label"], rows[0]["to_color"]) == ("Ready to move", "Call back", "#ff8800")
    assert rows[0]["from_status"] == rows[0]["to_status"] == "for_sale"
    assert rows[1]["from_label"] is None and rows[1]["to_label"] == "Ready to move"
    assert hist["meta"]["has_more"] is False
    for i in range(32):
        client.post(f"/api/v1/units/{uid}/status", json={"status": "sold" if i % 2 else "for_sale"})
    first = client.get(f"/api/v1/units/{uid}/history").get_json()
    second = client.get(f"/api/v1/units/{uid}/history", query_string={"page": 2}).get_json()
    assert len(first["data"]) == 30 and first["meta"]["has_more"] is True and first["meta"]["total"] == len(first["data"]) + len(second["data"])
    assert not {e["id"] for e in first["data"]} & {e["id"] for e in second["data"]}

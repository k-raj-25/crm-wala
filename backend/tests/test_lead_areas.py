import itertools
from app.models.crm import split_areas
from app.services.ai import extract


_phones = itertools.count(9812345678)


def _lead(cl, **kw):
    # each lead gets its own number: a phone number can belong to only one lead
    r = cl.post("/api/v1/leads", json={"first_name": "Meera", "phone": f"+91{next(_phones)}", **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def test_split_keeps_commas_inside_one_area():
    assert split_areas("Sector 67, Gurgaon; Golf Course Road | sector 67, gurgaon") == ["Sector 67, Gurgaon", "Golf Course Road"]
    assert split_areas(["  Sector 65 ", "", "Sector 65"]) == ["Sector 65"]
    assert split_areas(None) == []


def test_list_and_old_single_string_stay_in_step(client):
    lead = _lead(client, locations=["Sector 67, Gurgaon", "Sector 65, Gurgaon"])
    assert lead["locations"] == ["Sector 67, Gurgaon", "Sector 65, Gurgaon"] and lead["location"] == "Sector 67, Gurgaon; Sector 65, Gurgaon"
    one = _lead(client, location="Sector 67, Gurgaon")  # older callers (99acres, imports, AI) still send one string
    assert one["locations"] == ["Sector 67, Gurgaon"]
    r = client.patch(f"/api/v1/leads/{one['id']}", json={"locations": ["Sector 67, Gurgaon", "Golf Course Road"]}).get_json()["data"]
    assert r["location"] == "Sector 67, Gurgaon; Golf Course Road"
    r = client.patch(f"/api/v1/leads/{one['id']}", json={"location": "Sector 79"}).get_json()["data"]
    assert r["locations"] == ["Sector 79"]
    r = client.patch(f"/api/v1/leads/{one['id']}", json={"locations": []}).get_json()["data"]
    assert r["locations"] == [] and r["location"] is None
    # the leads list filter matches any one of the areas
    rows = client.get("/api/v1/leads?location=Sector 65").get_json()["data"]
    assert [x["id"] for x in rows] == [lead["id"]]


def test_flats_match_any_preferred_area(client):
    a = client.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurgaon", "sector": "Sector 67"}).get_json()["data"]["id"]
    client.post(f"/api/v1/projects/{a}/towers", json={"name": "A", "floors": 1, "units_per_floor": 2, "bhk": "3 BHK", "area_sqft": 1800, "sale_price": 20000000})
    b = client.post("/api/v1/projects", json={"name": "M3M Golf Estate", "city": "Gurgaon", "sector": "Sector 65"}).get_json()["data"]["id"]
    client.post(f"/api/v1/projects/{b}/towers", json={"name": "B", "floors": 1, "units_per_floor": 2, "bhk": "3 BHK", "area_sqft": 1900, "sale_price": 21000000})
    lid = _lead(client, intent="buy", bhk="3 BHK", budget_max=22000000, locations=["Gurgaon", "Sector 65"])["id"]
    got = client.get(f"/api/v1/leads/{lid}/project-matches").get_json()["data"]
    # Sector 65 beats the city-only "Gurgaon" match even though Gurgaon was added first
    assert got[0]["name"] == "M3M Golf Estate" and "in Sector 65" in got[0]["reasons"]
    assert "in Gurgaon" in got[1]["reasons"]


def test_text_with_several_sectors_gives_each_area():
    assert extract.locations("Need 3 BHK in sector 65 or sector 67 Gurgaon under 2 cr") == ["Sector 65, Gurgaon", "Sector 67, Gurgaon"]
    assert extract.lead_from_text("Looking for 2bhk in Sector 57 and Sector 56")["location"] == "Sector 57; Sector 56"

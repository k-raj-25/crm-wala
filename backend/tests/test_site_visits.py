"""Properties > Map (pins, office) and Client mode's signed site visits."""
import base64
import datetime as dt
import struct
import zlib

from tests.conftest import signup
from tests.test_phone_privacy import _member


def _png() -> str:
    """A real 1x1 PNG as a data URL, like the signature pad sends."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff")) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(raw).decode()


def _projects(cl):
    a = cl.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurugram", "sector": "Sector 67", "latitude": 28.3897, "longitude": 77.0617}).get_json()["data"]
    b = cl.post("/api/v1/projects", json={"name": "M3M Golf Estate", "city": "Gurugram", "sector": "Sector 65"}).get_json()["data"]
    cl.post(f"/api/v1/projects/{a['id']}/towers", json={"name": "D", "floors": 2, "units_per_floor": 2, "bhk": "3 BHK", "sale_price": 24000000})
    return a, b


def test_map_shows_pins_and_projects_still_to_place(client):
    a, b = _projects(client)
    assert a["latitude"] == 28.3897 and a["longitude"] == 77.0617
    d = client.get("/api/v1/site-visits/map").get_json()["data"]
    assert d["office"] is None
    by = {p["name"]: p for p in d["projects"]}
    assert by["Ireo Victory Valley"]["latitude"] == 28.3897 and by["Ireo Victory Valley"]["available"] == 6
    assert by["Ireo Victory Valley"]["starting_price"] == 24000000 and by["Ireo Victory Valley"]["where"] == "Sector 67, Gurugram"
    assert by["M3M Golf Estate"]["latitude"] is None

    # dropping a pin, and refusing nonsense
    r = client.patch(f"/api/v1/projects/{b['id']}", json={"latitude": 28.4011, "longitude": 77.0732})
    assert r.status_code == 200 and r.get_json()["data"]["longitude"] == 77.0732
    assert client.patch(f"/api/v1/projects/{b['id']}", json={"latitude": 128.0}).status_code == 400
    assert client.patch(f"/api/v1/projects/{b['id']}", json={"latitude": 0, "longitude": 0}).status_code == 400
    # clearing one half clears the pin
    r = client.patch(f"/api/v1/projects/{b['id']}", json={"latitude": None})
    assert r.get_json()["data"]["latitude"] is None and r.get_json()["data"]["longitude"] is None


def test_office_location_is_owner_only(app):
    owner, _ = signup(app)
    r = owner.put("/api/v1/site-visits/office", json={"name": "Head office", "address": "Sector 66, Gurugram", "latitude": 28.4089, "longitude": 77.0573})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["office"] == {"name": "Head office", "address": "Sector 66, Gurugram", "latitude": 28.4089, "longitude": 77.0573}
    assert owner.get("/api/v1/site-visits/map").get_json()["data"]["office"]["latitude"] == 28.4089

    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    assert rep.get("/api/v1/site-visits/map").get_json()["data"]["office"]["name"] == "Head office"
    assert rep.put("/api/v1/site-visits/office", json={"latitude": 1, "longitude": 1}).status_code == 403
    assert owner.put("/api/v1/site-visits/office", json={"clear": True}).get_json()["data"]["office"] is None


def test_client_signs_the_visit(app):
    owner, _ = signup(app)
    a, b = _projects(owner)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    lead = rep.post("/api/v1/leads", json={"first_name": "Priya", "last_name": "Sharma", "phone": "+91 98765 43210"}).get_json()["data"]
    starts = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)).replace(microsecond=0)
    visit = rep.post("/api/v1/meetings", json={"title": "Site visit: Priya", "kind": "site_visit", "lead_id": lead["id"], "starts_at": starts.isoformat(),
                                               "ends_at": (starts + dt.timedelta(hours=2)).isoformat(), "status": "scheduled"}).get_json()["data"]
    body = {"lead_id": lead["id"], "client_name": "Priya Sharma",
            "societies": [{"project_id": a["id"], "ratings": {"location": 5, "space": 4, "lifestyle": 4, "value": 3, "junk": 2}},
                          {"project_id": b["id"], "ratings": {"location": 3, "value": 9}}],
            "preferred_project_id": a["id"], "satisfaction": 5, "requests": ["Floor plans", "Price and loan"], "notes": "Wants to bring parents on Sunday",
            "signature": _png()}

    assert rep.post("/api/v1/site-visits/signoffs", json={**body, "signature": "data:image/png;base64,AAAA" + "A" * 40}).status_code == 400
    r = rep.post("/api/v1/site-visits/signoffs", json=body)
    assert r.status_code == 201, r.get_json()
    s = r.get_json()["data"]
    assert s["preferred_name"] == "Ireo Victory Valley" and s["meeting_id"] == visit["id"] and s["lead_name"] == "Priya Sharma"
    assert s["societies"][0]["ratings"] == {"location": 5, "space": 4, "lifestyle": 4, "value": 3} and s["societies"][0]["score"] == 4.0
    assert s["societies"][1]["ratings"] == {"location": 3, "value": 5}  # stars stop at 5

    # today's site visit is done, it's on the lead's timeline, and the owner is told
    assert rep.get(f"/api/v1/meetings/{visit['id']}").get_json()["data"]["status"] == "completed"
    acts = owner.get("/api/v1/timeline", query_string={"entity": "lead", "id": lead["id"]}).get_json()["data"]
    signed = next(x for x in acts if x["type"] == "site_visit_signed")
    assert signed["title"] == "Site visit signed by Priya Sharma: liked Ireo Victory Valley most" and "Value for money 3/5" in signed["body"]
    notes = owner.get("/api/v1/notifications").get_json()["data"]
    assert any(n["type"] == "site_visit_signed" and n["link"] == f"/app/leads/{lead['id']}" for n in notes)

    # the list leaves the signature out; one sign-off has it
    rows = owner.get("/api/v1/site-visits/signoffs").get_json()["data"]
    assert len(rows) == 1 and "signature" not in rows[0] and rows[0]["advisor"] == "Rep"
    assert owner.get(f"/api/v1/site-visits/signoffs/{s['id']}").get_json()["data"]["signature"].startswith("data:image/png")
    assert len(rep.get("/api/v1/site-visits/signoffs", query_string={"lead_id": lead["id"]}).get_json()["data"]) == 1


def test_walk_in_needs_a_phone_and_real_societies(client):
    a, _ = _projects(client)
    body = {"client_name": "Walk-in", "societies": [{"project_id": a["id"], "ratings": {"location": 4}}], "signature": _png()}
    r = client.post("/api/v1/site-visits/signoffs", json=body)
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "phone_required"
    r = client.post("/api/v1/site-visits/signoffs", json={**body, "client_phone": "9876543210", "preferred_project_id": "00000000-0000-0000-0000-000000000001"})
    assert r.status_code == 400
    r = client.post("/api/v1/site-visits/signoffs", json={**body, "client_phone": "9876543210"})
    assert r.status_code == 201 and r.get_json()["data"]["lead_id"] is None and r.get_json()["data"]["meeting_id"] is None

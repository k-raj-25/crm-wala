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


def _fake_maps(monkeypatch, places: dict[str, list[dict]]):
    """The map search, answered from a dict: the first key found in the query gives the results."""
    from app.services import geocode
    asked = []

    def search(q):
        asked.append(q)
        return next((v for k, v in places.items() if k.lower() in q.lower()), [])
    monkeypatch.setattr(geocode, "_search", search)
    return asked


def test_projects_place_themselves_from_their_address(client, monkeypatch):
    asked = _fake_maps(monkeypatch, {
        "Ireo Victory Valley": [{"lat": 28.39, "lng": 77.06, "label": "Ireo Victory Valley, Sector 67, Gurugram, Haryana, India"}],
        # same name in another city: not this project
        "Godrej Air": [{"lat": 19.1, "lng": 72.9, "label": "Godrej Air, Mumbai, Maharashtra, India"}],
        "Sector 106": [{"lat": 28.49, "lng": 77.0, "label": "Sector 106, Gurugram, Haryana, India"}],
    })
    ids = {}
    for name, sector in (("Ireo Victory Valley", "Sector 67"), ("Godrej Air", "Sector 106"), ("Nowhere Heights", None)):
        ids[name] = client.post("/api/v1/projects", json={"name": name, "city": "Gurgaon", "sector": sector}).get_json()["data"]["id"]
    pinned = client.post("/api/v1/projects", json={"name": "Hand Pinned", "city": "Gurgaon", "latitude": 28.5, "longitude": 77.1}).get_json()["data"]
    assert pinned["pin_status"] == "manual"

    r = client.post("/api/v1/site-visits/auto-pin", json={})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["checked"] == 2 and r.get_json()["data"]["left"] == 1  # a few per call
    assert client.post("/api/v1/site-visits/auto-pin", json={}).get_json()["data"]["left"] == 0
    by = {p["name"]: p for p in client.get("/api/v1/site-visits/map").get_json()["data"]["projects"]}
    assert by["Ireo Victory Valley"]["pin_status"] == "auto" and by["Ireo Victory Valley"]["latitude"] == 28.39  # Gurgaon = Gurugram
    assert by["Godrej Air"]["pin_status"] == "approx" and by["Godrej Air"]["latitude"] == 28.49  # the Mumbai one is skipped, the sector is used
    assert by["Nowhere Heights"]["pin_status"] == "not_found" and by["Nowhere Heights"]["latitude"] is None
    assert by["Hand Pinned"]["latitude"] == 28.5 and not any("Hand Pinned" in q for q in asked)

    # dragging a pin makes it the person's; a new address re-looks-up only pins the search set
    client.patch(f"/api/v1/projects/{ids['Godrej Air']}", json={"latitude": 28.5, "longitude": 77.01})
    client.patch(f"/api/v1/projects/{ids['Godrej Air']}", json={"sector": "Sector 107"})
    client.patch(f"/api/v1/projects/{ids['Ireo Victory Valley']}", json={"sector": "Sector 66"})
    by = {p["name"]: p for p in client.get("/api/v1/site-visits/map").get_json()["data"]["projects"]}
    assert by["Godrej Air"]["pin_status"] == "manual" and by["Godrej Air"]["latitude"] == 28.5
    assert by["Ireo Victory Valley"]["pin_status"] is None and by["Ireo Victory Valley"]["latitude"] is None

    # "Find again": the map knows it in Sector 67, the project now says Sector 66, so it is "not found" and someone pins it by hand
    r = client.post("/api/v1/site-visits/auto-pin", json={"project_id": ids["Ireo Victory Valley"]})
    assert r.get_json()["data"]["found"]["not_found"] == 1
    client.patch(f"/api/v1/projects/{ids['Ireo Victory Valley']}", json={"sector": "Sector 67"})
    r = client.post("/api/v1/site-visits/auto-pin", json={"project_id": ids["Ireo Victory Valley"]})
    assert r.get_json()["data"]["found"]["auto"] == 1


def test_short_searches_find_what_a_long_address_misses(client, monkeypatch):
    """The free map search returns nothing when any word of the search is unknown, so shorter searches are tried after the full one."""
    from app.services import geocode
    known = {
        "sector 67, gurugram": [{"lat": 28.385, "lng": 77.06, "label": "Sector 67, Gurugram, Haryana, India"}],
        "godrej aria, gurugram": [{"lat": 28.37, "lng": 76.99, "label": "Godrej Aria, Sector 79, Gurugram, Haryana, India"}],
    }
    asked = []

    def search(q):
        asked.append(q)
        return known.get(q.lower(), [])
    monkeypatch.setattr(geocode, "_search", search)
    m3m = client.post("/api/v1/projects", json={"name": "M3M Urbana Business Park", "city": "Gurgaon", "sector": "Sector 67",
                                                "locality": "Golf Course Ext. Road"}).get_json()["data"]
    godrej = client.post("/api/v1/projects", json={"name": "Godrej Aria", "city": "Gurgaon", "sector": "Sector 79", "locality": "New Gurgaon"}).get_json()["data"]
    client.post("/api/v1/site-visits/auto-pin", json={})
    by = {p["id"]: p for p in client.get("/api/v1/site-visits/map").get_json()["data"]["projects"]}
    assert by[m3m["id"]]["pin_status"] == "approx" and by[m3m["id"]]["latitude"] == 28.385
    assert by[godrej["id"]]["pin_status"] == "auto" and by[godrej["id"]]["latitude"] == 28.37
    assert asked[0] == "M3M Urbana Business Park, Sector 67, Gurgaon"  # the society in its sector is searched first


def test_sector_comes_first(client, monkeypatch):
    """A society found by name and city only is used only when it's in or next to the project's sector."""
    from app.services import geocode
    known = {
        "sector 79, gurugram": [{"lat": 28.371, "lng": 76.985, "label": "Sector 79, Gurugram, Haryana, India"}],
        "sector 37d, gurugram": [{"lat": 28.44, "lng": 76.97, "label": "Sector 37D, Gurugram, Haryana, India"}],
        # the map has these by name but doesn't say which sector they're in
        "godrej aria, gurugram": [{"lat": 28.37, "lng": 76.99, "label": "Godrej Aria, Gurugram, Haryana, India"}],
        "sobha city, gurugram": [{"lat": 28.52, "lng": 77.03, "label": "Sobha City, Gurugram, Haryana, India"}],
    }
    asked = []

    def search(q):
        asked.append(q)
        return known.get(q.lower(), [])
    monkeypatch.setattr(geocode, "_search", search)
    near = client.post("/api/v1/projects", json={"name": "Godrej Aria", "city": "Gurgaon", "sector": "Sector 79"}).get_json()["data"]
    far = client.post("/api/v1/projects", json={"name": "Sobha City", "city": "Gurgaon", "sector": "Sector 37D"}).get_json()["data"]
    client.post("/api/v1/site-visits/auto-pin", json={})
    by = {p["id"]: p for p in client.get("/api/v1/site-visits/map").get_json()["data"]["projects"]}
    assert asked[:2] == ["Godrej Aria, Sector 79, Gurgaon", "Godrej Aria, Sector 79, Gurugram"]
    assert by[near["id"]]["pin_status"] == "auto" and by[near["id"]]["latitude"] == 28.37  # under 1 km from Sector 79
    # the one the map knows is ~9 km from Sector 37D: the pin goes to the sector instead, for someone to check
    assert by[far["id"]]["pin_status"] == "approx" and by[far["id"]]["latitude"] == 28.44


def test_map_badges_show_the_society_logo_or_its_initials(client):
    from tests.test_realestate import _file as _upload

    a, b = _projects(client)
    by = {p["name"]: p for p in client.get("/api/v1/site-visits/map").get_json()["data"]["projects"]}
    assert by["Ireo Victory Valley"]["initials"] == "IV" and by["M3M Golf Estate"]["initials"] == "MG"
    assert by["Ireo Victory Valley"]["color"].startswith("#") and by["Ireo Victory Valley"]["logo_url"] is None
    # the same society keeps the same colour
    assert client.get("/api/v1/site-visits/map").get_json()["data"]["projects"][0]["color"] == sorted(by.values(), key=lambda p: p["name"])[0]["color"]
    # a logo must be an image on a project
    assert _upload(client, "logo.pdf", "application/pdf", project_id=a["id"], doc_kind="logo").status_code == 415
    r = _upload(client, "logo.png", "image/png", project_id=a["id"], doc_kind="logo")
    assert r.status_code == 201, r.get_json()
    by = {p["name"]: p for p in client.get("/api/v1/site-visits/map").get_json()["data"]["projects"]}
    assert by["Ireo Victory Valley"]["logo_url"] and by["M3M Golf Estate"]["logo_url"] is None
    media = client.get(f"/api/v1/projects/{a['id']}/media").get_json()["data"]
    assert media["logo"]["id"] == r.get_json()["data"]["id"] and media["photos"] == []


def test_initials_skip_filler_words():
    from app.services.site_visits import initials

    assert initials("DLF The Crest") == "DC" and initials("M3M") == "M3" and initials("Tower") == "TO" and initials("") == "?"


def _photo(cl, project_id, color):
    import io

    from PIL import Image as PILImage

    buf = io.BytesIO()
    PILImage.new("RGB", (64, 48), color).save(buf, "JPEG")
    r = cl.c.post("/api/v1/files", data={"file": (io.BytesIO(buf.getvalue()), "gate.jpg", "image/jpeg"), "project_id": project_id, "doc_kind": "photo"},
                  headers=cl._h(), content_type="multipart/form-data")
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]["id"]


def _pdf_text_and_images(raw: bytes) -> tuple[str, int]:
    import io

    from pypdf import PdfReader

    pages = PdfReader(io.BytesIO(raw)).pages
    return "\n".join(p.extract_text() for p in pages), sum(len(p.images) for p in pages)


def test_branded_visit_report_pdf_and_share(app):
    owner, _ = signup(app)
    a, b = _projects(owner)
    pa, pb = _photo(owner, a["id"], "red"), _photo(owner, b["id"], "blue")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    lead = rep.post("/api/v1/leads", json={"first_name": "Priya", "last_name": "Sharma", "phone": "+91 98765 43210"}).get_json()["data"]
    rep.post("/api/v1/notes", json={"lead_id": lead["id"], "body": "INTERNAL: budget is flexible"})
    s = rep.post("/api/v1/site-visits/signoffs", json={
        "lead_id": lead["id"], "client_name": "Priya Sharma", "preferred_project_id": a["id"], "satisfaction": 4, "requests": ["Floor plans"],
        "societies": [{"project_id": a["id"], "ratings": {"location": 5, "space": 4}}, {"project_id": b["id"], "ratings": {"value": 3}}],
        "notes": "Loved the clubhouse", "signature": _png()}).get_json()["data"]

    # the photos to pick from, per society on the sheet
    opts = rep.get(f"/api/v1/site-visits/signoffs/{s['id']}/report-photos").get_json()["data"]
    assert [(o["name"], [p["id"] for p in o["photos"]]) for o in opts] == [("Ireo Victory Valley", [pa]), ("M3M Golf Estate", [pb])]

    # preview: client-facing content only; signature and photos only when chosen
    r = rep.post(f"/api/v1/site-visits/signoffs/{s['id']}/report.pdf", json={})
    assert r.status_code == 200 and r.mimetype == "application/pdf" and r.headers["Content-Disposition"].startswith("inline")
    text, images = _pdf_text_and_images(r.data)
    for want in ("Site visit report", "Priya Sharma", "Ireo Victory Valley", "M3M Golf Estate", "Liked most", "Floor plans", "Loved the clubhouse", "Your advisor: Rep", "Acme"):
        assert want in text, want
    assert "INTERNAL" not in text and "98765" not in text and "CLIENT SIGNATURE" not in text and images == 0
    stray = "00000000-0000-0000-0000-000000000000"
    r = rep.post(f"/api/v1/site-visits/signoffs/{s['id']}/report.pdf?download=1", json={"photo_ids": [pa, pb, stray], "include_signature": True})
    text, images = _pdf_text_and_images(r.data)
    assert r.headers["Content-Disposition"].startswith("attachment") and "CLIENT SIGNATURE" in text and images == 3

    # share on WhatsApp: saved on the lead, logged, and the CRM chat opens with the link
    r = rep.post(f"/api/v1/site-visits/signoffs/{s['id']}/share", json={"channel": "whatsapp", "photo_ids": [pa]})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["chat_url"].startswith(f"/app/leads/{lead['id']}?tab=whatsapp") and "Hi Priya, here is the report of your site visit" in d["text"] and d["pdf_url"] in d["text"]
    acts = owner.get("/api/v1/timeline", query_string={"entity": "lead", "id": lead["id"]}).get_json()["data"]
    sent = next(x for x in acts if x["title"] == "Site visit report sent on WhatsApp")
    assert sent["data"]["signoff_id"] == s["id"]
    files = owner.get("/api/v1/files", query_string={"lead_id": lead["id"]}).get_json()["data"]
    assert any(f["filename"].startswith("Site visit report Priya Sharma") for f in files)

    # someone who can't see the sheet can't make or send its report
    other = _member(app, owner, "sales_rep", "other@acme.io")
    assert other.post(f"/api/v1/site-visits/signoffs/{s['id']}/report.pdf", json={}).status_code == 404
    assert other.post(f"/api/v1/site-visits/signoffs/{s['id']}/share", json={"channel": "whatsapp"}).status_code == 404

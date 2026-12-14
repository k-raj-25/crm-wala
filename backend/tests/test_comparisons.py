import io

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Activity, Email, FileAsset, User
from app.models.base import utcnow
from tests.conftest import signup
from tests.test_realestate import _project


def _flats(cl, n=3):
    pid, tid = _project(cl)
    units = [u for f in cl.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"] for u in f["units"]][:n]
    cl.patch(f"/api/v1/units/{units[0]['id']}", json={"sale_price": 15000000, "area_sqft": 1500, "facing": "East"})
    cl.patch(f"/api/v1/units/{units[1]['id']}", json={"sale_price": 18000000, "area_sqft": 2000})
    return [u["id"] for u in units]


def test_preview_lines_flats_up_side_by_side_and_marks_the_best(client):
    ids = _flats(client)
    r = client.get(f"/api/v1/comparisons/preview?ids={','.join(ids)}")
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert [f["id"] for f in d["flats"]] == ids  # the order the user picked
    rows = {row["key"]: row for row in d["rows"]}
    assert rows["price"]["values"][0] == "₹1.5 Cr" and rows["price"]["best"] == [0]
    assert rows["area"]["best"] == [1]
    assert rows["rate"]["values"][1] == "₹9,000" and rows["rate"]["best"] == [1]
    assert rows["facing"]["values"] == ["East", "—", "—"]
    assert "rent" not in rows  # every flat blank, so the row is dropped
    assert rows["project"]["same"] is True


def test_preview_rejects_unknown_and_too_many_flats(client):
    ids = _flats(client)
    assert client.get("/api/v1/comparisons/preview?ids=00000000-0000-0000-0000-000000000000").status_code == 404
    other, _ = signup(client.app, email="b@other.io", company_name="Other")
    assert other.get(f"/api/v1/comparisons/preview?ids={ids[0]}").status_code == 404  # another workspace's flat
    assert client.get("/api/v1/comparisons/preview?ids=" + ",".join(ids * 3)).status_code == 200  # duplicates collapse
    assert client.get("/api/v1/comparisons/preview").status_code == 422


def test_pdf_download(client):
    ids = _flats(client)
    r = client.post("/api/v1/comparisons/pdf", json={"unit_ids": ids, "client_name": "Rohit Sharma"})
    assert r.status_code == 200 and r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")


def test_share_by_email_attaches_the_pdf(app, monkeypatch):
    cl, me = signup(app)
    ids = _flats(cl, 2)
    lead = cl.post("/api/v1/leads", json={"first_name": "Rohit", "email": "rohit@example.com", "phone": "98765 43210"}).get_json()["data"]
    body = {"unit_ids": ids, "channel": "email", "to": ["rohit@example.com"], "lead_id": lead["id"]}
    assert cl.post("/api/v1/comparisons/share", json=body).get_json()["error"]["code"] == "email_not_verified"
    with app.app_context(), bypass_scope():
        db.session.query(User).filter_by(email=me["user"]["email"]).update({"email_verified_at": utcnow()})
        db.session.commit()
    sent = {}
    from app.services.email import ConsoleProvider

    monkeypatch.setattr(ConsoleProvider, "send", lambda self, to, subject, html, **kw: sent.update(to=to, subject=subject, html=html, files=kw.get("attachments")))
    r = cl.post("/api/v1/comparisons/share", json=body)
    assert r.status_code == 200, r.get_json()
    assert sent["to"] == "rohit@example.com" and "Rohit" in sent["subject"]
    (name, mime, content), = sent["files"]
    assert name.endswith(".pdf") and mime == "application/pdf" and content.startswith(b"%PDF")
    with app.app_context(), bypass_scope():
        fa = db.session.get(FileAsset, r.get_json()["data"]["file_id"])
        assert str(fa.lead_id) == lead["id"]  # the PDF stays on the client's record
        assert db.session.query(Email).filter_by(lead_id=fa.lead_id).count() == 1


def test_share_on_whatsapp_gives_a_chat_link_and_a_public_pdf(client):
    ids = _flats(client, 2)
    contact = client.post("/api/v1/contacts", json={"first_name": "Meera", "phone": "+91 98765-43210"}).get_json()["data"]
    r = client.post("/api/v1/comparisons/share", json={"unit_ids": ids, "channel": "whatsapp", "contact_id": contact["id"], "phone": contact["phone"], "client_name": "Meera"})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["whatsapp_url"].startswith("https://wa.me/919876543210?text=Hi%20Meera")
    path = d["pdf_url"].split("/api/v1/", 1)[1]
    anon = client.app.test_client()  # no login: the client opens this from WhatsApp
    pdf = anon.get("/api/v1/" + path)
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    assert anon.get("/api/v1/" + path.replace(".pdf", "x.pdf")).status_code == 404  # wrong signature
    with client.app.app_context(), bypass_scope():
        assert db.session.query(Activity).filter_by(title="Flat comparison sent on WhatsApp").count() == 1


# ---- societies -------------------------------------------------------------------------------------------------------

def _societies(cl):
    """Two societies with sample photos, a brochure and floor plans (the brochure never goes in the comparison); the second has cheaper 2 BHKs and fewer amenities."""
    from tests.test_realestate import _project

    a, _ = _project(cl)
    b = cl.post("/api/v1/projects", json={"name": "M3M Golf Estate", "city": "Gurgaon", "developer": "M3M"}).get_json()["data"]["id"]
    cl.post(f"/api/v1/projects/{b}/towers", json={"name": "A", "floors": 2, "units_per_floor": 2, "bhk": "2 BHK", "area_sqft": 1200, "sale_price": 9000000})
    assert cl.app.test_cli_runner().invoke(args=["seed-project-details"]).exit_code == 0
    cl.patch(f"/api/v1/projects/{a}", json={"amenities": ["Clubhouse", "Swimming pool", "Gym"]})
    cl.patch(f"/api/v1/projects/{b}", json={"amenities": ["Clubhouse", "Gym"]})
    media = {p: cl.get(f"/api/v1/projects/{p}/media").get_json()["data"] for p in (a, b)}
    return a, b, media


def test_society_preview_lines_up_sections_on_the_chosen_layout(client):
    a, b, _ = _societies(client)
    client.patch(f"/api/v1/projects/{a}", json={"sizes": [{"label": "3 BHK", "area_sqft": 1800, "carpet_sqft": 1200, "builtup_sqft": 1400}],
                                                 "facts": {"target_market": "luxury", "land_acres": 4, "ceiling_ft": 10.5, "club_sqft": 30000,
                                                           "nearby": [{"kind": "landmark", "name": "IGI Airport", "km": 20}, {"kind": "healthcare", "name": "Medanta", "km": 6},
                                                                      {"kind": "healthcare", "name": "Fortis", "km": 3}],
                                                           "score_builder": 20, "score_investment": 18, "score_location": 22, "score_product": 15,
                                                           "best_for": "Families wanting space", "strengths": "Big club\n- Low density", "lifts": ""}})
    client.patch(f"/api/v1/projects/{b}", json={"sizes": [{"label": "2 BHK", "area_sqft": 1200, "carpet_sqft": 600}],
                                                 "facts": {"target_market": "premium", "ceiling_ft": 10, "nearby": [{"kind": "landmark", "name": "igi airport", "km": 25}],
                                                           "score_builder": 10, "score_investment": 10, "score_location": 10, "score_product": 10}})
    r = client.post("/api/v1/comparisons/societies/preview", json={"societies": [{"project_id": a}, {"project_id": b}]})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    soc = d["societies"]
    assert [s["id"] for s in soc] == [a, b] and soc[0]["size"] == "3 BHK" and soc[0]["size_text"] == "3 BHK (1,800 sq ft)"
    assert soc[0]["score"]["total"] == 75 and soc[1]["score"]["total"] == 40 and d["best_pick"] == {"index": 0, "score": 75}
    assert soc[0]["strengths"] == ["Big club", "Low density"] and soc[0]["best_for"] == "Families wanting space"
    assert d["tier"] == "Luxury & Premium" and [x["key"] for x in d["sections"]] == ["overview", "product", "nearby", "price"]
    rows = {row["key"]: row for row in d["rows"]}
    assert "lifts" not in rows  # blank everywhere
    assert rows["target"]["values"] == ["Luxury", "Premium"]
    assert rows["price_total"]["values"] == ["₹2 Cr", "₹90 L"] and rows["price_total"]["best"] == [1]
    assert rows["price_carpet"]["values"][0] == "₹16,667/sq ft"
    assert rows["carpet_eff"]["values"] == ["67%", "50%"] and rows["carpet_eff"]["notes"] == ["Excellent", "Average"] and rows["carpet_eff"]["best"] == [0]
    assert rows["ceiling"]["best"] == [0] and rows["club"]["values"] == ["30,000 sq ft", "—"]
    assert rows["mark:igi airport"]["values"] == ["20 km", "25 km"] and rows["mark:igi airport"]["best"] == [0] and rows["mark:igi airport"]["sub"] == "landmarks"
    assert rows["near:healthcare"]["values"] == ["Fortis", "—"] and rows["near:healthcare"]["notes"] == ["3 km", None]
    assert rows["density"]["values"][0].endswith("/ acre")
    assert rows["amenities"]["values"][0] == "Clubhouse, Swimming pool, Gym"

    # a different layout for the first society; an empty list (older clients) means none
    r = client.post("/api/v1/comparisons/societies/preview", json={"societies": [{"project_id": a, "sizes": []}, {"project_id": b, "size": "2 bhk"}]})
    d = r.get_json()["data"]
    assert d["societies"][0]["size"] is None and d["societies"][1]["size"] == "2 BHK"


def test_society_preview_rejects_unknown_and_too_many(client):
    a, _ = _project(client)
    assert client.post("/api/v1/comparisons/societies/preview", json={"societies": [{"project_id": "00000000-0000-0000-0000-000000000000"}]}).status_code == 404
    other, _ = signup(client.app, email="c@other.io", company_name="Other")
    assert other.post("/api/v1/comparisons/societies/preview", json={"societies": [{"project_id": a}]}).status_code == 404
    assert client.post("/api/v1/comparisons/societies/preview", json={"societies": [{"project_id": a}] * 5}).status_code == 422
    assert client.post("/api/v1/comparisons/societies/preview", json={"societies": []}).status_code == 422


def test_society_pdf_carries_the_chosen_photos_and_floor_plans(client):
    from pypdf import PdfReader

    a, b, media = _societies(client)
    bare = {"societies": [{"project_id": a, "sizes": []}, {"project_id": b, "sizes": []}]}
    r = client.post("/api/v1/comparisons/societies/pdf", json=bare)
    assert r.status_code == 200 and r.data.startswith(b"%PDF")
    base = len(PdfReader(io.BytesIO(r.data)).pages)
    assert "Society comparison" in r.headers["Content-Disposition"]

    full = {"societies": [{"project_id": a, "photo_ids": [p["id"] for p in media[a]["photos"][:3]], "brochure": True}, {"project_id": b, "sizes": []}]}
    r = client.post("/api/v1/comparisons/societies/pdf", json=full)
    assert r.status_code == 200, r.get_json()
    pages = PdfReader(io.BytesIO(r.data)).pages
    # after the table: one page of photos for society A, then its 3 BHK floor plan (a one-page PDF); never the brochure
    section = pages[-2].extract_text()
    assert "Ireo Victory Valley\nSector 67" in section and "RERA" in section  # the page footer comes first in the text
    assert "M3M Golf Estate" in pages[-3].extract_text()  # the last page of the table
    assert len(pages) - 2 >= base
    assert not any("brochure" in p.extract_text().lower() for p in pages)

    # a photo from the other society, or one deleted since, is skipped rather than failing the send
    stray = {"societies": [{"project_id": a, "sizes": [], "photo_ids": [media[b]["photos"][0]["id"]]}, {"project_id": b, "sizes": []}]}
    assert len(PdfReader(io.BytesIO(client.post("/api/v1/comparisons/societies/pdf", json=stray).data)).pages) == base


def test_society_pdf_survives_broken_files(client):
    from tests.test_realestate import _file

    a, _ = _project(client)
    photo = _file(client, "broken.jpg", "image/jpeg", project_id=a, doc_kind="photo").get_json()["data"]
    r = client.post("/api/v1/comparisons/societies/pdf", json={"societies": [{"project_id": a, "photo_ids": [photo["id"]]}]})
    assert r.status_code == 200 and r.data.startswith(b"%PDF")


def test_society_share_on_whatsapp(client):
    a, b, media = _societies(client)
    r = client.post("/api/v1/comparisons/societies/share", json={"societies": [{"project_id": a}, {"project_id": b}], "channel": "whatsapp",
                                                                "phone": "98765 43210", "client_name": "Meera"})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["whatsapp_url"].startswith("https://wa.me/919876543210?text=Hi%20Meera") and "Ireo%20Victory%20Valley" in d["whatsapp_url"]
    pdf = client.app.test_client().get("/api/v1/" + d["pdf_url"].split("/api/v1/", 1)[1])
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    with client.app.app_context(), bypass_scope():
        assert db.session.query(Activity).filter_by(title="Society comparison sent on WhatsApp").count() == 1


def test_society_pdf_photos_are_shrunk_to_their_box():
    """A 12 MP phone photo placed as-is cost ~90 MB of memory per photo and made the PDF too big to email."""
    from PIL import Image as PILImage

    from app.services.society_comparison import _fit_image

    def img(fmt, size, mode="RGB"):
        b = io.BytesIO()
        PILImage.new(mode, size, "white").save(b, fmt)
        return b.getvalue()

    photo = _fit_image(img("JPEG", (4000, 3000)), 380, 250)
    with PILImage.open(io.BytesIO(photo)) as im:
        assert im.format == "JPEG" and im.width <= 380 / 72 * 200 and im.height <= 250 / 72 * 200 + 1
    with PILImage.open(io.BytesIO(_fit_image(img("PNG", (5000, 4000), "RGBA"), 780, 470))) as im:
        assert im.format == "PNG" and im.mode == "RGBA" and im.width <= 780 / 72 * 200
    small = img("JPEG", (800, 600))
    assert _fit_image(small, 380, 250) is small  # already small enough: left untouched


def test_inr_never_rounds_a_price():
    from app.services.comparison import inr

    assert inr(12000000) == "₹1.2 Cr" and inr(125000) == "₹1.25 L" and inr(45000) == "₹45,000"
    assert inr(12345678) == "₹1,23,45,678"
    assert inr(1234567.5) == "₹12,34,567.50"
    assert inr(99999999.99) == "₹9,99,99,999.99"


def test_project_facts_are_saved_tidy_and_checked(client):
    a, _ = _project(client)
    r = client.patch(f"/api/v1/projects/{a}", json={"facts": {"target_market": "premium", "lifts": "", "nearby": [{"kind": "education", "name": "DPS", "km": 1.5}], "best_for": None},
                                                    "sizes": [{"label": "3 BHK", "area_sqft": 1800, "carpet_sqft": 1250, "builtup_sqft": None}]})
    assert r.status_code == 200, r.get_json()
    p = r.get_json()["data"]
    assert p["facts"] == {"target_market": "premium", "nearby": [{"kind": "education", "name": "DPS", "km": 1.5}]}  # blanks left out
    assert p["sizes"][0]["carpet_sqft"] == 1250 and "builtup_sqft" not in p["sizes"][0]
    assert client.patch(f"/api/v1/projects/{a}", json={"facts": {"score_builder": 26}}).status_code == 422
    assert client.patch(f"/api/v1/projects/{a}", json={"facts": {"target_market": "cheap"}}).status_code == 422
    assert client.patch(f"/api/v1/projects/{a}", json={"facts": {"nearby": [{"kind": "airport", "name": "IGI", "km": 3}]}}).status_code == 422

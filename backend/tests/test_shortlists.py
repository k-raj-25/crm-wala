"""Shortlists: a rep picks flats, societies and outside brokers' flats for a lead and sends a no-login link; the client
likes / rejects each one; opens and answers reach the lead's timeline and the rep."""
from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Activity, Notification, Task
from tests.conftest import signup
from tests.test_comparisons import _societies
from tests.test_first_call import _lead, _setup, _user_id

URL = "/api/v1/shortlists"


def _token(url: str) -> str:
    return url.rsplit("/l/", 1)[1]


def _units(cl, pid) -> list[dict]:
    return cl.get("/api/v1/units", query_string={"project_id": pid, "per_page": 50}).get_json()["data"]


def _broker_flat(cl) -> dict:
    r = cl.post("/api/v1/broker-requirements", json={"kind": "has_property", "deal": "sale", "broker_name": "Vikas Mehta", "broker_phone": "+91 98100 11111",
                                                    "broker_firm": "Mehta Realty", "client_name": "Mr Owner", "bhk": "3 BHK", "area_sqft": 1900,
                                                    "location": "Sector 54, Gurgaon", "price_max": 21000000, "commission": "50-50", "details": "Call 98100 22222"})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _send(cl, lead_id, items, **kw) -> dict:
    r = cl.post(URL, json={"lead_id": lead_id, "items": items, **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def test_candidates_send_and_public_page(client):
    a, b, media = _societies(client)
    lead = _lead(client, intent="buy", bhk="3 BHK", budget_max=25000000)
    c = client.get(f"{URL}/candidates", query_string={"lead_id": lead["id"]}).get_json()["data"]
    assert c["flats"] and all(f["matched"] for f in c["flats"]) and c["flats"][0]["price"] == "₹2 Cr"
    assert {p["id"] for p in c["projects"]} == {a, b}
    br = _broker_flat(client)
    c = client.get(f"{URL}/candidates", query_string={"lead_id": lead["id"]}).get_json()["data"]
    assert [x["id"] for x in c["brokers"]] == [br["id"]]

    flat = c["flats"][0]
    out = _send(client, lead["id"], [{"kind": "unit", "id": flat["id"], "note": "Best view"}, {"kind": "project", "id": b},
                                     {"kind": "broker", "id": br["id"]}], channel="whatsapp", intro="Three options for you")
    assert "/l/" in out["url"] and out["chat_url"].startswith(f"/app/leads/{lead['id']}?tab=whatsapp") and out["url"] in out["text"]

    anon = client.app.test_client()
    d = anon.get(f"/api/v1/public/shortlists/{_token(out['url'])}").get_json()["data"]
    assert d["state"] == "live" and d["message"] == "Three options for you" and d["shared_with"] == "Jasmine"
    assert set(d["advisor"]) == {"name", "avatar_url"} and d["company"]["name"]
    unit, soc, brk = d["items"]
    assert unit["kind"] == "unit" and unit["note"] == "Best view" and unit["price"] == "₹2 Cr" and unit["available"]
    assert unit["photos"] and unit["floor_plan"]  # the society's photos and the 3 BHK floor plan
    assert soc["title"] == "M3M Golf Estate" and soc["price"] == "₹90 L"
    assert brk["title"] == "3 BHK for sale" and brk["price"] == "₹2.1 Cr" and brk["subtitle"] == "Sector 54, Gurgaon"
    text = str(d)
    for secret in ("Vikas", "Mehta", "98100", "Mr Owner", "50-50", "+91"):
        assert secret not in text  # nothing about the outside broker, and no phone numbers

    # its files open without login, but only the ones on this shortlist
    photo = anon.get("/api/v1/" + unit["photos"][0]["url"].split("/api/v1/", 1)[1])
    assert photo.status_code == 200
    with client.app.app_context(), bypass_scope():
        from app.models import FileAsset

        brochure = db.session.query(FileAsset).filter(FileAsset.project_id == a, FileAsset.doc_kind == "brochure").first()
        other = db.session.query(FileAsset).filter(FileAsset.doc_kind == "price_list").first()
    assert anon.get(f"/api/v1/public/shortlists/{_token(out['url'])}/files/{brochure.id}").status_code == 200
    if other is not None:
        assert anon.get(f"/api/v1/public/shortlists/{_token(out['url'])}/files/{other.id}").status_code == 404
    assert anon.get("/api/v1/public/shortlists/not-a-real-token-at-all-xxxxx").status_code == 404


def test_client_reacts_and_rep_hears(client):
    a, _, _ = _societies(client)
    lead = _lead(client, intent="buy", bhk="3 BHK")
    flats = _units(client, a)[:3]
    out = _send(client, lead["id"], [{"kind": "unit", "id": f["id"]} for f in flats])
    tok = _token(out["url"])
    anon = client.app.test_client()
    pub = f"/api/v1/public/shortlists/{tok}"

    assert anon.post(f"{pub}/opened").get_json()["data"]["noted"] is True
    assert anon.post(f"{pub}/opened").get_json()["data"]["noted"] is False  # once every few hours
    items = anon.get(pub).get_json()["data"]["items"]
    assert anon.post(f"{pub}/items/{items[0]['id']}/react", json={"reaction": "like"}).status_code == 200
    assert anon.post(f"{pub}/items/{items[1]['id']}/react", json={"reaction": "no", "reason": "Too costly", "comment": "Over budget"}).status_code == 200
    assert anon.post(f"{pub}/items/{items[2]['id']}/viewed").status_code == 200
    assert anon.post(f"{pub}/items/{items[0]['id']}/react", json={"reaction": "bad"}).status_code == 422
    r = anon.post(f"{pub}/submit", json={"visit": True, "note": "Saturday works"})
    assert r.status_code == 200 and r.get_json()["data"]["visit_requested_at"]

    rows = client.get(URL, query_string={"lead_id": lead["id"]}).get_json()["data"]
    assert len(rows) == 1 and rows[0]["open_count"] == 2 and rows[0]["answered_at"]
    assert rows[0]["counts"] == {"like": 1, "maybe": 0, "no": 1, "viewed": 3}
    assert rows[0]["items"][1]["reason"] == "Too costly" and rows[0]["items"][1]["comment"] == "Over budget"

    with client.app.app_context(), bypass_scope():
        titles = [x.title for x in db.session.query(Activity).filter(Activity.type == "shortlist").order_by(Activity.created_at)]
        kinds = {n.type for n in db.session.query(Notification)}
        task = db.session.query(Task).filter(Task.title.like("Book a site visit%")).one()
        assert "Saturday works" in task.description and "Liked:" in task.description
    assert titles[0].startswith("Shortlist of 3 flats made") and "opened the shortlist" in titles[1]
    assert titles[2].startswith("Jasmine Kaur liked") and "said no to 1 flat (1 too costly)" in titles[2]
    assert {"client_viewing", "shortlist_answered"} <= kinds


def test_turned_off_and_sold_flats(client):
    a, _, _ = _societies(client)
    lead = _lead(client, intent="buy")
    f = _units(client, a)[0]
    out = _send(client, lead["id"], [{"kind": "unit", "id": f["id"]}])
    anon = client.app.test_client()
    pub = f"/api/v1/public/shortlists/{_token(out['url'])}"
    assert client.post(f"/api/v1/units/{f['id']}/status", json={"status": "sold"}).status_code == 200
    assert anon.get(pub).get_json()["data"]["items"][0]["available"] is False

    assert client.post(f"{URL}/{out['id']}/off").get_json()["data"]["state"] == "off"
    d = anon.get(pub).get_json()["data"]
    assert d["state"] == "off" and d["items"] == []
    assert anon.post(f"{pub}/opened").status_code == 410
    assert client.post(f"{URL}/{out['id']}/off", json={"on": True}).get_json()["data"]["state"] == "live"


def test_rules_on_what_can_be_sent(app):
    owner, mgr, rep = _setup(app)
    a, b, _ = _societies(owner)
    owner.put(f"/api/v1/project-access/people/{_user_id(rep)}", json={"project_ids": [a]})
    lead = _lead(rep, intent="buy")
    mine, other = _units(owner, a)[0], _units(owner, b)[0]
    assert rep.post(URL, json={"lead_id": lead["id"], "items": [{"kind": "unit", "id": other["id"]}]}).status_code == 422  # not their project
    assert rep.post(URL, json={"lead_id": lead["id"], "items": [{"kind": "project", "id": b}]}).status_code == 422
    assert rep.post(URL, json={"lead_id": lead["id"], "items": [{"kind": "unit", "id": mine["id"]}]}).status_code == 201
    cands = rep.get(f"{URL}/candidates", query_string={"q": "Golf"}).get_json()["data"]
    assert cands["projects"] == [] and cands["flats"] == []

    br = _broker_flat(owner)  # the owner's broker entry isn't the rep's to share
    assert rep.post(URL, json={"lead_id": lead["id"], "items": [{"kind": "broker", "id": br["id"]}]}).status_code == 422
    owners_lead = _lead(owner, owner_id=_user_id(owner))
    assert rep.post(URL, json={"lead_id": owners_lead["id"], "items": [{"kind": "unit", "id": mine["id"]}]}).status_code == 422
    assert owner.post(URL, json={"lead_id": lead["id"], "items": [{"kind": "unit", "id": mine["id"]}] * 13}).status_code == 422

    other_ws, _ = signup(app, email="z@other.io", company_name="Other")
    assert other_ws.post(URL, json={"lead_id": lead["id"], "items": [{"kind": "unit", "id": mine["id"]}]}).status_code == 422

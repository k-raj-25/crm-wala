"""A client is a lead with a won sale: there is no separate client record (services: api/v1/deals.py sync_lead and close_sale)."""
import pytest

from tests.conftest import signup
from tests.test_realestate import _project


@pytest.fixture()
def owner(app):
    return signup(app)[0]


def _lead(cl, name="Asha", **kw):
    r = cl.post("/api/v1/leads", json={"first_name": name, **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]["id"]


def _get(cl, lead):
    return cl.get(f"/api/v1/leads/{lead}").get_json()["data"]


def _stages(cl):
    return {s["kind"]: s["id"] for s in reversed(cl.get("/api/v1/pipelines").get_json()["data"][0]["stages"])}


def _units(cl):
    pid, tid = _project(cl)
    floors = cl.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"]
    return [u["id"] for f in floors for u in f["units"]]


def test_mark_as_client_records_the_sale(owner):
    unit = _units(owner)[0]
    lead = _lead(owner)
    assert owner.patch(f"/api/v1/leads/{lead}", json={"status": "converted"}).status_code == 422  # the sale has to be recorded
    r = owner.post(f"/api/v1/leads/{lead}/convert", json={"unit_id": unit, "value": 9000000})
    assert r.status_code == 200, r.get_json()
    deal = owner.get(f"/api/v1/deals/{r.get_json()['data']['deal_id']}").get_json()["data"]
    assert (deal["status"], float(deal["value"]), deal["lead"]["id"], deal["unit_id"]) == ("won", 9000000, lead, unit)
    flat = owner.get(f"/api/v1/units/{unit}").get_json()["data"]
    assert (flat["status"], flat["hold_lead"]["id"]) == ("sold", lead)
    assert _get(owner, lead)["status"] == "converted" and _get(owner, lead)["converted_at"]
    assert owner.get("/api/v1/contacts").get_json()["meta"]["total"] == 0  # nobody is copied anywhere
    place = owner.get("/api/v1/leads?pipeline=all").get_json()["data"][0]["place"]
    assert place["stage"] == "closed"
    assert owner.post(f"/api/v1/leads/{lead}/convert", json={}).status_code == 409
    assert owner.patch(f"/api/v1/leads/{lead}", json={"status": "new"}).status_code == 422
    # the same flat can't be sold to someone else from their lead
    assert owner.post(f"/api/v1/leads/{_lead(owner, 'Ravi')}/convert", json={"unit_id": unit}).status_code == 409


def test_the_open_deal_is_the_one_that_is_won(owner):
    lead = _lead(owner)
    deal = owner.post("/api/v1/deals", json={"name": "Asha 301", "lead_id": lead, "value": 500}).get_json()["data"]["id"]
    assert owner.post(f"/api/v1/leads/{lead}/convert", json={}).get_json()["data"]["deal_id"] == deal
    assert float(owner.get(f"/api/v1/deals/{deal}").get_json()["data"]["value"]) == 500


def test_the_lead_follows_its_deals(owner):
    stage, lead = _stages(owner), _lead(owner, status="contacted")
    deal = owner.post("/api/v1/deals", json={"name": "D", "lead_id": lead, "value": 1}).get_json()["data"]["id"]
    move = lambda d, kind, **kw: owner.post(f"/api/v1/deals/{d}/move", json={"stage_id": stage[kind], **kw})  # noqa: E731
    assert _get(owner, lead)["status"] == "contacted"
    move(deal, "won")
    assert _get(owner, lead)["status"] == "converted"
    move(deal, "open")
    assert (_get(owner, lead)["status"], _get(owner, lead)["converted_at"]) == ("qualified", None)
    move(deal, "lost", lost_reason="Budget")
    assert (_get(owner, lead)["status"], _get(owner, lead)["lost_reason"]) == ("lost", "Budget")
    move(deal, "open")
    assert _get(owner, lead)["status"] == "qualified"
    # a client looking at a second flat stays a client, also when that one falls through
    move(deal, "won")
    second = owner.post("/api/v1/deals", json={"name": "D2", "lead_id": lead, "value": 1}).get_json()["data"]["id"]
    move(second, "lost")
    assert _get(owner, lead)["status"] == "converted"
    # deleting the sale, one by one or in bulk, or giving it to someone else, takes it back
    other = _lead(owner, "Ravi")
    assert owner.patch(f"/api/v1/deals/{deal}", json={"lead_id": other}).status_code == 200
    assert (_get(owner, lead)["status"], _get(owner, other)["status"]) == ("lost", "converted")
    assert owner.post("/api/v1/deals/bulk", json={"ids": [deal], "action": "delete"}).status_code == 200
    assert _get(owner, other)["status"] == "qualified"


def test_marking_a_flat_sold_makes_its_buyer_a_client(owner):
    units, lead = _units(owner), _lead(owner)
    assert owner.post(f"/api/v1/units/{units[0]}/status", json={"status": "sold", "lead_id": lead}).status_code == 200
    assert _get(owner, lead)["status"] == "converted"
    deals = owner.get(f"/api/v1/deals?lead_id={lead}").get_json()["data"]
    assert [(d["status"], d["unit_id"]) for d in deals] == [("won", units[0])]
    owner.post(f"/api/v1/units/{units[0]}/status", json={"status": "sold", "lead_id": lead})  # saying it twice sells it once
    assert len(owner.get(f"/api/v1/deals?lead_id={lead}").get_json()["data"]) == 1


def test_a_flat_marked_sold_earlier_gets_its_buyer(owner):
    sold, let = _units(owner)[:2]
    owner.post(f"/api/v1/units/{sold}/status", json={"status": "sold"})
    lead = _lead(owner)
    assert owner.post(f"/api/v1/leads/{lead}/convert", json={"unit_id": sold}).status_code == 200
    assert owner.get(f"/api/v1/units/{sold}").get_json()["data"]["hold_lead"]["id"] == lead
    # a flat that only has a rent, marked sold by hand, stays sold
    owner.patch(f"/api/v1/units/{let}", json={"sale_price": None, "monthly_rent": 50000})
    buyer = _lead(owner, "Ravi")
    assert owner.post(f"/api/v1/units/{let}/status", json={"status": "sold", "lead_id": buyer}).get_json()["data"]["status"] == "sold"
    assert _get(owner, buyer)["status"] == "converted"


def test_without_a_price_the_sale_takes_the_flats_price(owner):
    unit = _units(owner)[0]
    owner.patch(f"/api/v1/units/{unit}", json={"sale_price": 7000000, "monthly_rent": None})
    deal = owner.post(f"/api/v1/leads/{_lead(owner, intent='rent')}/convert", json={"unit_id": unit}).get_json()["data"]["deal_id"]
    assert float(owner.get(f"/api/v1/deals/{deal}").get_json()["data"]["value"]) == 7000000


def test_a_whatsapp_number_finds_the_client_lead(app, owner):
    from app.core.tenant import bypass_scope
    from app.models import Lead
    from app.extensions import db
    from app.services.whatsapp import find_record

    lead = _lead(owner, phone="+91 98111 00000")
    owner.post(f"/api/v1/leads/{lead}/convert", json={})
    with app.app_context(), bypass_scope():
        etype, rec = find_record(db.session.query(Lead).one().workspace_id, "919811100000")
        assert (etype, str(rec.id)) == ("lead", lead)

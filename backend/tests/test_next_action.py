import datetime as dt
import itertools
import uuid

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Lead, Meeting, WhatsAppMessage
from app.models.base import utcnow


_phones = itertools.count(9812345678)


def _lead(cl, **kw):
    # each lead gets its own number: a phone number can belong to only one lead
    r = cl.post("/api/v1/leads", json={"first_name": "Meera", "phone": f"+91{next(_phones)}", **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]["id"]


def _set(cl, lead_id, **cols):
    with cl.app.app_context(), bypass_scope():
        db.session.query(Lead).filter_by(id=lead_id).update(cols)
        db.session.commit()


def _next(cl, lead_id):
    return cl.get(f"/api/v1/leads/{lead_id}/next-action").get_json()["data"]


def test_new_enquiry_says_call_now_and_turns_overdue(client):
    lid = _lead(client)
    a = _next(client, lid)
    assert a["kind"] == "first_call" and a["urgency"] == "now" and a["cta"] == "call"
    _set(client, lid, created_at=utcnow() - dt.timedelta(hours=2))
    a = _next(client, lid)
    assert a["urgency"] == "overdue" and "2 hours" in a["reason"]


def test_unanswered_whatsapp_comes_first(client):
    lid = _lead(client, status="contacted", bhk="3 BHK", budget_max=20000000, next_follow_up_at=(utcnow() - dt.timedelta(days=1)).isoformat())
    with client.app.app_context(), bypass_scope():
        lead = db.session.get(Lead, uuid.UUID(lid))
        db.session.add(WhatsAppMessage(workspace_id=lead.workspace_id, lead_id=lead.id, direction="inbound", status="received", kind="text", phone="919812345678", body="Is 301 still free?"))
        db.session.commit()
    assert _next(client, lid)["kind"] == "reply_whatsapp"


def test_overdue_follow_up_then_qualify_then_book_visit(client):
    lid = _lead(client, status="contacted")
    _set(client, lid, last_contacted_at=utcnow() - dt.timedelta(days=1), next_follow_up_at=utcnow() - dt.timedelta(days=2))
    a = _next(client, lid)
    assert a["kind"] == "follow_up" and a["urgency"] == "overdue"
    _set(client, lid, next_follow_up_at=utcnow() + dt.timedelta(days=3))
    a = _next(client, lid)
    assert a["kind"] == "qualify" and "budget" in a["title"]
    client.patch(f"/api/v1/leads/{lid}", json={"bhk": "3 BHK", "budget_max": 20000000})
    assert _next(client, lid)["kind"] == "book_visit"


def test_after_a_site_visit_follow_up(client):
    lid = _lead(client, status="qualified", bhk="3 BHK", budget_max=20000000)
    _set(client, lid, last_contacted_at=utcnow() - dt.timedelta(days=3), next_follow_up_at=utcnow() + dt.timedelta(days=5))
    with client.app.app_context(), bypass_scope():
        lead = db.session.get(Lead, uuid.UUID(lid))
        start = utcnow() - dt.timedelta(days=2)
        db.session.add(Meeting(workspace_id=lead.workspace_id, lead_id=lead.id, title="Visit", kind="site_visit", status="completed", starts_at=start, ends_at=start + dt.timedelta(hours=1)))
        db.session.commit()
    a = _next(client, lid)
    assert a["kind"] == "visit_follow_up" and a["urgency"] == "overdue"


def test_closed_leads_have_nothing_and_list_and_home_queue(client):
    hot = _lead(client, first_name="Hot")
    lost = _lead(client, first_name="Gone", status="lost")
    rows = {r["id"]: r for r in client.get("/api/v1/leads").get_json()["data"]}
    assert rows[hot]["next_action"]["kind"] == "first_call" and rows[lost]["next_action"] is None
    q = client.get("/api/v1/leads/next-actions").get_json()["data"]
    assert [r["lead"]["id"] for r in q["items"]] == [hot] and q["can_team"] is True  # the owner sees everyone
    t = client.get("/api/v1/leads/next-actions?scope=team").get_json()["data"]
    assert [r["lead"]["owner_name"] for r in t["items"]] == ["Asha Rao"]


def test_project_suggestions_use_area_and_flats(client):
    a = client.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurgaon", "sector": "Sector 67"}).get_json()["data"]["id"]
    client.post(f"/api/v1/projects/{a}/towers", json={"name": "A", "floors": 1, "units_per_floor": 2, "bhk": "3 BHK", "area_sqft": 1800, "sale_price": 20000000})
    b = client.post("/api/v1/projects", json={"name": "M3M Golf Estate", "city": "Gurgaon", "sector": "Sector 65"}).get_json()["data"]["id"]
    client.post(f"/api/v1/projects/{b}/towers", json={"name": "B", "floors": 1, "units_per_floor": 2, "bhk": "4 BHK", "area_sqft": 2600, "sale_price": 21000000})
    c = client.post("/api/v1/projects", json={"name": "Far Away Heights", "city": "Noida"}).get_json()["data"]["id"]
    client.post(f"/api/v1/projects/{c}/towers", json={"name": "C", "floors": 1, "units_per_floor": 1, "bhk": "2 BHK", "sale_price": 9000000})
    lid = _lead(client, intent="buy", bhk="3 BHK", budget_max=22000000, location="Sector 65, Sector 67")
    got = client.get(f"/api/v1/leads/{lid}/project-matches").get_json()["data"]
    assert [p["name"] for p in got] == ["Ireo Victory Valley", "M3M Golf Estate"]
    assert got[0]["fits"] == 4 and "in Sector 67" in got[0]["reasons"] and got[0]["best_unit"]
    assert got[1]["fits"] == 0 and any("not 3 BHK" in r for r in got[1]["reasons"])
    flats = client.get(f"/api/v1/leads/{lid}/matches").get_json()["data"]
    assert flats and "in Sector 67" in flats[0]["match"]["reasons"]

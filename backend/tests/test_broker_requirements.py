import datetime as dt

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Task
from tests.conftest import signup
from tests.test_first_call import _lead, _setup, _user_id
from tests.test_realestate import _project

URL = "/api/v1/broker-requirements"


def _add(cl, **kw) -> dict:
    r = cl.post(URL, json={"kind": "needs_property", "broker_name": "Vikas Mehta", "broker_phone": "+91 98100 11111", "broker_firm": "Mehta Realty", **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _open_tasks(app) -> list[Task]:
    with app.app_context(), bypass_scope():
        rows = db.session.query(Task).filter(Task.deleted_at.is_(None)).all()
        for t in rows:
            db.session.expunge(t)
        return rows


def test_both_kinds_on_one_list_with_counts_status_log_and_filters(app):
    owner, _ = signup(app)
    a = _add(owner, deal="sale", bhk="3bhk", location="Sector 67, Gurgaon", price_min=15000000, price_max=22000000)
    assert a["bhk"] == "3 BHK" and a["status"] == "new" and a["title"] == "3 BHK to buy in Sector 67, Gurgaon" and a["owner_name"] == "Asha Rao"
    b = _add(owner, kind="has_property", deal="rent", broker_name="Neha Gupta", property_type="apartment", bhk="2 BHK", price_max=45000, location="DLF Phase 4")
    assert b["title"] == "2 BHK apartment for rent in DLF Phase 4"

    d = owner.get(URL).get_json()["data"]
    assert {i["id"] for i in d["items"]} == {a["id"], b["id"]}
    assert d["counts"]["has_property"] == 1 and d["counts"]["needs_property"] == 1 and d["counts"]["open"] == 2
    assert [i["id"] for i in owner.get(URL, query_string={"kind": "has_property"}).get_json()["data"]["items"]] == [b["id"]]
    assert [i["id"] for i in owner.get(URL, query_string={"q": "vikas"}).get_json()["data"]["items"]] == [a["id"]]

    r = owner.patch(f"{URL}/{a['id']}", json={"status": "closed"}).get_json()["data"]
    assert r["status"] == "closed" and r["closed_at"] and r["updates"][0]["text"] == "Status: New → Deal done"
    assert [i["id"] for i in owner.get(URL).get_json()["data"]["items"]] == [b["id"]]
    assert [i["id"] for i in owner.get(URL, query_string={"view": "closed"}).get_json()["data"]["items"]] == [a["id"]]

    u = owner.post(f"{URL}/{b['id']}/updates", json={"text": "Broker says owner wants family only"}).get_json()["data"]
    assert u["status"] == "working" and u["updates"][1]["text"] == "Broker says owner wants family only" and u["updates"][1]["by_name"] == "Asha Rao"

    assert owner.delete(f"{URL}/{b['id']}").status_code == 200
    assert owner.get(f"{URL}/{b['id']}").status_code == 404
    assert owner.post(URL, json={"kind": "needs_property", "broker_name": " "}).status_code == 422


def test_follow_up_date_keeps_one_task_and_closing_removes_it(app):
    owner, _ = signup(app)
    day = dt.date.today() + dt.timedelta(days=3)
    r = _add(owner, follow_up_date=day.isoformat())
    [t] = _open_tasks(app)
    assert t.kind == "follow_up" and t.title.startswith("Follow up with broker Vikas Mehta (Mehta Realty)") and t.link == f"/app/broker-requirements?open={r['id']}"
    owner.patch(f"{URL}/{r['id']}", json={"follow_up_date": (day + dt.timedelta(days=2)).isoformat()})
    [t2] = _open_tasks(app)
    assert t2.id == t.id and t2.due_at.date() == day + dt.timedelta(days=2)
    owner.patch(f"{URL}/{r['id']}", json={"status": "dropped"})
    assert _open_tasks(app) == []

    past = _add(owner, broker_name="Old", follow_up_date=(dt.date.today() - dt.timedelta(days=1)).isoformat())
    d = owner.get(URL, query_string={"view": "due"}).get_json()["data"]
    assert [i["id"] for i in d["items"]] == [past["id"]] and d["items"][0]["follow_up_due"] is True


def test_matches_our_flats_leads_and_other_brokers_and_sharing_is_remembered(app):
    owner, _ = signup(app)
    _project(owner)  # 8 vacant 3 BHK flats (ground + 3 floors, 2 each) in Sector 67 at 2 Cr
    want = _add(owner, deal="sale", bhk="3 BHK", location="Sector 67", price_max=21000000)
    m = owner.get(f"{URL}/{want['id']}/matches").get_json()["data"]
    assert len(m["units"]) == 8 and "within budget" in m["units"][0]["reasons"] and "in Sector 67" in m["units"][0]["reasons"]
    assert "Tower D-13" in m["units"][0]["label"]
    assert _add(owner, broker_name="Cheap", deal="sale", bhk="3 BHK", price_max=9000000)["id"]
    assert owner.get(f"{URL}/{_add(owner, broker_name='Cheap2', bhk='3 BHK', price_max=9000000)['id']}/matches").get_json()["data"]["units"] == []

    lead = _lead(owner, intent="buy", bhk="3 BHK", budget_max=30000000, location="Sector 67")
    _lead(owner, intent="rent", bhk="3 BHK", budget_max=60000)  # wants to rent: not for a flat on sale
    have = _add(owner, kind="has_property", broker_name="Neha Gupta", deal="sale", bhk="3 BHK", price_max=19000000, location="Sector 67, Gurgaon")
    m = owner.get(f"{URL}/{have['id']}/matches").get_json()["data"]
    assert [x["id"] for x in m["leads"]] == [lead["id"]] and "wants Sector 67" in m["leads"][0]["reasons"]
    assert want["id"] in [x["id"] for x in m["brokers"]]  # Vikas's client fits Neha's flat
    assert m["units"] == []

    s = owner.post(f"{URL}/{have['id']}/shared", json={"type": "lead", "id": lead["id"]}).get_json()["data"]
    assert s["status"] == "shared" and s["shared"][0]["label"] == "Jasmine Kaur" and s["updates"][0]["text"] == "Status: New → Shared"
    s = owner.post(f"{URL}/{have['id']}/shared", json={"type": "lead", "id": lead["id"]}).get_json()["data"]
    assert len(s["shared"]) == 1  # once only


def test_reps_see_their_own_and_managers_see_their_team(app):
    owner, mgr, rep = _setup(app)
    mine = _add(rep)
    assert mine["owner_id"] == _user_id(rep)
    other = _add(owner, broker_name="Owner's broker")
    assert [i["id"] for i in rep.get(URL).get_json()["data"]["items"]] == [mine["id"]]
    assert rep.get(f"{URL}/{other['id']}").status_code == 404
    assert [i["id"] for i in mgr.get(URL).get_json()["data"]["items"]] == [mine["id"]]
    assert {i["id"] for i in owner.get(URL).get_json()["data"]["items"]} == {mine["id"], other["id"]}
    assert rep.post(URL, json={"kind": "needs_property", "broker_name": "X", "owner_id": _user_id(owner)}).status_code == 403


def _local_due(app, req_id: str) -> dt.datetime:
    from app.models import BrokerRequirement, Workspace
    from app.services import attendance

    with app.app_context(), bypass_scope():
        r = db.session.get(BrokerRequirement, req_id)
        return db.session.get(Task, r.task_id).due_at.astimezone(attendance.tz(db.session.get(Workspace, r.workspace_id)))


def test_follow_up_time_and_payment_terms_are_saved_shown_and_set_the_task_time(app):
    owner, _ = signup(app)
    day = dt.date.today() + dt.timedelta(days=2)
    r = _add(owner, follow_up_date=day.isoformat(), follow_up_time="16:30", payment_terms="cheque")
    assert r["follow_up_time"] == "16:30" and r["payment_terms"] == "cheque" and r["payment_terms_label"] == "Cheque"
    due = _local_due(app, r["id"])
    assert due.date() == day and (due.hour, due.minute) == (16, 30)

    e = owner.patch(f"{URL}/{r['id']}", json={"payment_terms": "cash", "follow_up_time": "11:00"}).get_json()["data"]
    assert e["payment_terms"] == "cash" and e["follow_up_time"] == "11:00"
    assert [u["text"] for u in e["updates"][:2]] == ["Payment terms: Cash", f"Follow-up: {day:%d %b %Y}, 11:00 AM"]
    assert (_local_due(app, r["id"]).hour, len(_open_tasks(app))) == (11, 1)
    assert owner.get(f"{URL}/{r['id']}").get_json()["data"]["payment_terms_label"] == "Cash"
    assert owner.patch(f"{URL}/{r['id']}", json={"payment_terms": "upi"}).status_code == 422

    plain = _add(owner, broker_name="No time", follow_up_date=day.isoformat())
    assert plain["follow_up_time"] is None and plain["payment_terms"] is None
    assert _local_due(app, plain["id"]).hour == 9

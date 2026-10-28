import datetime as dt

from app.core.tenant import bypass_scope, tenant_scope
from app.extensions import db
from app.models import RentalAgreement, Task, Workspace
from app.services import rentals
from tests.conftest import signup
from tests.test_first_call import _setup, _titles, _user_id
from tests.test_realestate import _project

# A Wednesday, 12:30 in India: a working day after the office opened (10:00 by default).
NOW = dt.datetime(2030, 1, 2, 7, 0, tzinfo=dt.timezone.utc)
DAY = NOW.date()


def _add(cl, days: int, **kw) -> dict:
    r = cl.post("/api/v1/rentals", json={"tenant_name": "Meera Iyer", "property_label": "Flat 1204, Tower B", "monthly_rent": 45000,
                                         "start_date": "2029-02-01", "end_date": (DAY + dt.timedelta(days=days)).isoformat(), **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _run(app, now=NOW) -> dict:
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one()
        with tenant_scope(ws.id):
            return rentals.process(ws, now)


def _ag(app, aid) -> RentalAgreement:
    with app.app_context(), bypass_scope():
        ag = db.session.get(RentalAgreement, aid)
        db.session.expunge(ag)
        return ag


def _tasks(app) -> list[Task]:
    with app.app_context(), bypass_scope():
        rows = db.session.query(Task).order_by(Task.created_at).all()
        for t in rows:
            db.session.expunge(t)
        return rows


def test_reminders_go_once_each_with_one_follow_up_task_and_the_manager_hears_when_still_undecided(app):
    owner, mgr, rep = _setup(app)
    ag = _add(rep, 25)
    assert ag["owner_id"] == _user_id(rep) and ag["renewal_status"] == "pending"

    assert _run(app) == {"reminded": 1, "escalated": 0}  # 25 days left: the 30-day reminder (the 60-day one is skipped, not sent later)
    assert "Rent agreement ends in 25 days: Meera Iyer" in _titles(rep)
    assert sorted(_ag(app, ag["id"]).alerts) == ["30", "60"]
    [t] = _tasks(app)
    assert t.assignee_id is not None and str(t.assignee_id) == _user_id(rep) and t.kind == "follow_up" and t.status == "todo"
    assert _run(app) == {"reminded": 0, "escalated": 0}  # the job runs every hour: nothing twice

    ten_left = NOW + dt.timedelta(days=15)  # a Thursday
    assert _run(app, ten_left) == {"reminded": 1, "escalated": 1}
    assert "Renewal not decided: Meera Iyer" in _titles(mgr)
    assert not any(x.startswith("Renewal not decided") for x in _titles(rep))
    [t] = _tasks(app)  # the same task, brought back up with the new count
    assert "ends in 10 days" in t.title and t.due_at >= ten_left
    assert _run(app, ten_left + dt.timedelta(hours=3)) == {"reminded": 0, "escalated": 0}


def test_not_renewing_stops_reminders_and_closes_the_task(app):
    owner, mgr, rep = _setup(app)
    ag = _add(rep, 5)
    _run(app)
    r = rep.post(f"/api/v1/rentals/{ag['id']}/decide", json={"renewal_status": "not_renewing", "note": "Tenant moving to Pune"})
    assert r.status_code == 200 and r.get_json()["data"]["renewal_status"] == "not_renewing"
    assert [t.status for t in _tasks(app)] == ["completed"]
    assert _run(app, NOW + dt.timedelta(days=5)) == {"reminded": 0, "escalated": 0}
    v = rep.get("/api/v1/rentals?view=not_renewing").get_json()["data"]
    assert [i["id"] for i in v["items"]] == [ag["id"]] and v["counts"]["not_renewing"] == 1


def test_renewing_starts_the_next_agreement_with_its_own_reminders(app):
    owner, mgr, rep = _setup(app)
    ag = _add(rep, 3)
    _run(app)
    new_end = (DAY + dt.timedelta(days=3 + 334)).isoformat()
    r = rep.post(f"/api/v1/rentals/{ag['id']}/renew", json={"end_date": new_end, "monthly_rent": 48000})
    assert r.status_code == 201, r.get_json()
    d = r.get_json()["data"]
    assert d["previous"]["renewal_status"] == "renewed" and d["previous"]["renewed_to_id"] == d["agreement"]["id"]
    nxt = d["agreement"]
    assert nxt["start_date"] == (DAY + dt.timedelta(days=4)).isoformat() and nxt["end_date"] == new_end and nxt["monthly_rent"] == 48000
    assert nxt["renewal_status"] == "pending" and nxt["reminders_sent"] == [] and nxt["owner_id"] == _user_id(rep)
    assert rep.post(f"/api/v1/rentals/{ag['id']}/renew", json={"end_date": new_end}).status_code == 409
    assert [t.status for t in _tasks(app)] == ["completed"]


def test_ended_undecided_reminds_once_more_and_tells_the_manager(app):
    owner, mgr, rep = _setup(app)
    owner.put("/api/v1/rentals/settings", json={"tell_manager": True, "escalate_days": 0})
    ag = _add(rep, -1)  # ended yesterday
    assert _run(app) == {"reminded": 1, "escalated": 0}
    assert "Rent agreement ended yesterday: Meera Iyer" in _titles(rep)
    assert "Rent agreement ended undecided: Meera Iyer" in _titles(mgr)
    assert _ag(app, ag["id"]).escalated_at is not None
    assert _run(app, NOW + dt.timedelta(days=1)) == {"reminded": 0, "escalated": 0}


def test_moving_the_end_date_starts_reminders_over(app):
    owner, mgr, rep = _setup(app)
    ag = _add(rep, 6)
    _run(app)
    assert sorted(_ag(app, ag["id"]).alerts) == ["15", "30", "60", "7"]
    r = rep.patch(f"/api/v1/rentals/{ag['id']}", json={"end_date": (DAY + dt.timedelta(days=40)).isoformat()})
    assert r.status_code == 200 and r.get_json()["data"]["reminders_sent"] == []
    assert _run(app) == {"reminded": 1, "escalated": 0}
    assert sorted(_ag(app, ag["id"]).alerts) == ["60"]


def test_nothing_before_the_office_opens_on_a_weekly_off_or_when_switched_off(app):
    owner, mgr, rep = _setup(app)
    _add(rep, 5)
    assert _run(app, NOW.replace(hour=3)) == {"reminded": 0, "escalated": 0}  # 08:30 in India
    assert _run(app, NOW + dt.timedelta(days=4)) == {"reminded": 0, "escalated": 0}  # Sunday
    assert rep.put("/api/v1/rentals/settings", json={"enabled": False}).status_code == 403
    r = owner.put("/api/v1/rentals/settings", json={"enabled": False, "days": [45, 10, 10, 400]})
    assert r.status_code == 200 and r.get_json()["data"]["settings"]["days"] == [45, 10]
    assert _run(app) == {"reminded": 0, "escalated": 0}


def test_who_sees_and_looks_after_which_agreement(app):
    owner, mgr, rep = _setup(app)
    mine = _add(rep, 20)
    theirs = _add(owner, 20, tenant_name="Arjun Rao")
    assert [i["id"] for i in rep.get("/api/v1/rentals?view=all").get_json()["data"]["items"]] == [mine["id"]]
    assert rep.get(f"/api/v1/rentals/{theirs['id']}").status_code == 404
    assert {i["id"] for i in mgr.get("/api/v1/rentals?view=all").get_json()["data"]["items"]} == {mine["id"]}  # the rep reports to them
    assert {i["id"] for i in owner.get("/api/v1/rentals?view=all").get_json()["data"]["items"]} == {mine["id"], theirs["id"]}
    r = rep.post("/api/v1/rentals", json={"tenant_name": "X", "end_date": "2031-01-01", "owner_id": _user_id(mgr)})
    assert r.status_code == 403
    assert mgr.patch(f"/api/v1/rentals/{mine['id']}", json={"owner_id": _user_id(mgr)}).status_code == 200
    assert rep.delete(f"/api/v1/rentals/{mine['id']}").status_code == 403  # reps can't delete inventory records


def test_a_flat_fills_in_the_property_tenant_and_rent(client):
    pid, tid = _project(client, monthly_rent=38000)
    unit = client.get("/api/v1/units", query_string={"project_id": pid}).get_json()["data"][0]
    tenant = client.post("/api/v1/contacts", json={"first_name": "Kabir", "last_name": "Shah"}).get_json()["data"]
    client.post(f"/api/v1/units/{unit['id']}/status", json={"status": "rented", "contact_id": tenant["id"]})
    r = client.post("/api/v1/rentals", json={"unit_id": unit["id"], "end_date": "2031-03-31", "start_date": "2030-05-01"})
    assert r.status_code == 201, r.get_json()
    d = r.get_json()["data"]
    assert d["property_label"] == f"Flat {unit['number']} · Tower D-13 · Ireo Victory Valley" and d["project_id"] == pid
    assert d["monthly_rent"] == 38000 and d["tenant_name"] == "Kabir Shah" and d["tenant_contact"]["id"] == tenant["id"]
    assert client.get("/api/v1/rentals", query_string={"unit_id": unit["id"], "view": "all"}).get_json()["data"]["counts"]["all"] == 1
    bad = client.post("/api/v1/rentals", json={"tenant_name": "Y", "start_date": "2031-01-01", "end_date": "2030-01-01"})
    assert bad.status_code == 422
    assert client.post("/api/v1/rentals", json={"end_date": "2031-01-01"}).status_code == 422  # no tenant


def test_rentals_are_private_to_their_workspace(app):
    a, _ = signup(app)
    b, _ = signup(app, email="other@beta.io", company_name="Beta")
    ag = _add(a, 10)
    assert b.get(f"/api/v1/rentals/{ag['id']}").status_code == 404
    assert b.get("/api/v1/rentals?view=all").get_json()["data"]["items"] == []

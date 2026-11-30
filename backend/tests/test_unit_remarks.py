import datetime as dt

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Task
from tests.conftest import signup
from tests.test_realestate import _project


def _unit(cl):
    pid, tid = _project(cl)
    return cl.get(f"/api/v1/projects/{pid}/towers/{tid}/building").get_json()["data"]["floors"][0]["units"][0]["id"]


def test_remarks_are_added_newest_first_with_server_time(client):
    uid = _unit(client)
    assert client.get(f"/api/v1/units/{uid}/remarks").get_json()["data"] == []
    a = client.post(f"/api/v1/units/{uid}/remarks", json={"body": "  Owner wants 2.1 cr  ", "created_at": "2001-01-01T00:00:00Z"})
    assert a.status_code == 201
    first = a.get_json()["data"]
    assert first["body"] == "Owner wants 2.1 cr" and first["author_name"] and first["created_at"].startswith(str(dt.date.today().year))  # time is the server's
    client.post(f"/api/v1/units/{uid}/remarks", json={"body": "Will call back Sunday"})
    res = client.get(f"/api/v1/units/{uid}/remarks").get_json()
    rows = res["data"]
    assert res["meta"]["total"] == 2  # the screen shows how many are hidden behind Show more
    assert [r["body"] for r in rows] == ["Will call back Sunday", "Owner wants 2.1 cr"]
    assert client.post(f"/api/v1/units/{uid}/remarks", json={"body": "   "}).status_code in (400, 422)
    # add-only: no edit or delete
    assert client.patch(f"/api/v1/units/{uid}/remarks/{first['id']}", json={"body": "x"}).status_code in (404, 405)
    assert client.delete(f"/api/v1/units/{uid}/remarks/{first['id']}").status_code in (404, 405)


def test_follow_up_date_makes_one_task_at_9am(client):
    uid = _unit(client)
    r = client.patch(f"/api/v1/units/{uid}", json={"follow_up_at": "2030-03-05"})
    assert r.status_code == 200
    # 9 AM Asia/Kolkata = 03:30 UTC
    assert r.get_json()["data"]["follow_up_at"].startswith("2030-03-05T03:30")
    def tasks():
        with client.app.app_context(), bypass_scope():
            return [(t.title, t.kind, t.due_at) for t in db.session.query(Task).filter(Task.unit_id == uid, Task.deleted_at.is_(None)).all()]
    assert len(tasks()) == 1 and tasks()[0][1] == "follow_up"
    client.patch(f"/api/v1/units/{uid}", json={"follow_up_at": "2030-03-09"})
    assert len(tasks()) == 1 and tasks()[0][2].day == 9  # moved, not duplicated
    client.patch(f"/api/v1/units/{uid}", json={"follow_up_at": None})
    assert tasks() == []
    hist = client.get(f"/api/v1/units/{uid}/history").get_json()["data"]
    assert [h["note"] for h in hist if h["type"] == "follow_up"][:1] == ["Next follow-up cleared"]


def test_remarks_are_private_to_their_workspace(app, client):
    uid = _unit(client)
    client.post(f"/api/v1/units/{uid}/remarks", json={"body": "secret"})
    other, _ = signup(app, email="x@other.io", company_name="Other Co")
    assert other.get(f"/api/v1/units/{uid}/remarks").status_code == 404

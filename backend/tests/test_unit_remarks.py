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
    fu = [c for h in hist if h["type"] == "edited" for c in h["changes"] if c["field"] == "follow_up_at"]
    assert [(c["from"], c["to"]) for c in fu] == [("2030-03-09", None), ("2030-03-05", "2030-03-09"), (None, "2030-03-05")]


def test_remarks_are_private_to_their_workspace(app, client):
    uid = _unit(client)
    client.post(f"/api/v1/units/{uid}/remarks", json={"body": "secret"})
    other, _ = signup(app, email="x@other.io", company_name="Other Co")
    assert other.get(f"/api/v1/units/{uid}/remarks").status_code == 404


def test_every_edit_details_change_is_in_history_with_old_and_new(client):
    """One save of Edit details = one History row listing each changed field, old -> new, with who and when."""
    uid = _unit(client)
    f = client.post("/api/v1/custom-fields", json={"entity_type": "unit", "label": "Servant room", "field_type": "checkbox"}).get_json()["data"]
    before = client.get(f"/api/v1/units/{uid}").get_json()["data"]
    r = client.patch(f"/api/v1/units/{uid}", json={"sale_price": 9000000, "facing": "East", "notes": "Corner flat", "custom": {f["key"]: True}})
    assert r.status_code == 200
    client.patch(f"/api/v1/units/{uid}", json={"sale_price": 9000000})  # nothing changed: no row
    client.post(f"/api/v1/units/{uid}/remarks", json={"body": "Owner will drop to 85 L"})
    hist = client.get(f"/api/v1/units/{uid}/history").get_json()["data"]
    assert hist[0]["type"] == "remark" and hist[0]["note"] == "Owner will drop to 85 L"
    edits = [h for h in hist if h["type"] == "edited"]
    assert len(edits) == 1 and edits[0]["user_name"] and edits[0]["created_at"]
    ch = {c["field"]: c for c in edits[0]["changes"]}
    assert ch["sale_price"]["kind"] == "money" and ch["sale_price"]["from"] == before["sale_price"] and ch["sale_price"]["to"] == 9000000
    assert (ch["facing"]["from"], ch["facing"]["to"]) == (before["facing"], "East")
    assert (ch["notes"]["label"], ch["notes"]["to"]) == ("Notes", "Corner flat")
    assert (ch[f"custom.{f['key']}"]["label"], ch[f"custom.{f['key']}"]["to"]) == ("Servant room", "Yes")
    assert "status" not in ch  # status changes keep their own row

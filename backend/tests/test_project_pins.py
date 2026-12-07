import datetime as dt

from app.extensions import db
from app.models import User
from tests.conftest import signup
from tests.test_phone_privacy import _member


def _project(cl, name):
    r = cl.post("/api/v1/projects", json={"name": name})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]["id"]


def _pinned(cl):
    return [p["name"] for p in cl.get("/api/v1/projects/pins").get_json()["data"]["items"]]


def test_pin_unpin_durations_and_list_flag(app):
    owner, _ = signup(app)
    a, b = _project(owner, "Aria"), _project(owner, "Bloom")
    assert _pinned(owner) == []

    r = owner.put(f"/api/v1/projects/{a}/pin", json={"duration": "7d"})
    assert r.status_code == 200, r.get_json()
    until = dt.datetime.fromisoformat(r.get_json()["data"]["pinned_until"])
    assert dt.timedelta(days=6, hours=23) < until - dt.datetime.now(dt.timezone.utc) <= dt.timedelta(days=7)
    assert owner.put(f"/api/v1/projects/{b}/pin", json={"duration": "forever"}).get_json()["data"]["pinned_until"] is None
    assert _pinned(owner) == ["Bloom", "Aria"]  # newest pin first

    rows = {p["name"]: p for p in owner.get("/api/v1/projects").get_json()["data"]}
    assert rows["Aria"]["pinned"] and rows["Aria"]["pinned_until"]
    assert rows["Bloom"]["pinned"] and rows["Bloom"]["pinned_until"] is None
    assert owner.get(f"/api/v1/projects/{a}").get_json()["data"]["pinned"] is True

    # changing the duration keeps one pin
    r = owner.put(f"/api/v1/projects/{a}/pin", json={"duration": "1m"})
    until = dt.datetime.fromisoformat(r.get_json()["data"]["pinned_until"])
    assert until - dt.datetime.now(dt.timezone.utc) > dt.timedelta(days=29)
    assert _pinned(owner) == ["Bloom", "Aria"]

    assert owner.put(f"/api/v1/projects/{a}/pin", json={"duration": "2y"}).status_code == 400
    assert owner.delete(f"/api/v1/projects/{a}/pin").status_code == 200
    assert _pinned(owner) == ["Bloom"]


def test_pins_are_personal_limited_and_expire(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    ids = [_project(owner, f"Society {i}") for i in range(9)]
    for pid in ids[:8]:
        assert owner.put(f"/api/v1/projects/{pid}/pin", json={"duration": "forever"}).status_code == 200
    r = owner.put(f"/api/v1/projects/{ids[8]}/pin", json={"duration": "7d"})
    assert r.status_code == 409 and "Unpin one first" in r.get_json()["error"]["message"]

    # another person's pins are their own (a sales rep pins a project assigned to them: Settings > Project access)
    rep_id = rep.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]
    assert owner.put(f"/api/v1/project-access/people/{rep_id}", json={"project_ids": [ids[8]]}).status_code == 200
    assert _pinned(rep) == []
    assert rep.put(f"/api/v1/projects/{ids[8]}/pin", json={"duration": "7d"}).status_code == 200
    assert _pinned(rep) == ["Society 8"]
    assert len(_pinned(owner)) == 8

    # an expired pin is dropped (and forgotten) when the pins are read
    with app.app_context():
        u = db.session.scalar(db.select(User).where(User.email == "ravi@acme.io"))
        prefs = dict(u.preferences)
        every = dict(prefs["pinned_projects"])
        ws = next(iter(every))
        every[ws] = [{**every[ws][0], "until": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat()}]
        prefs["pinned_projects"] = every
        u.preferences = prefs
        db.session.commit()
    assert _pinned(rep) == []
    assert rep.get("/api/v1/projects").get_json()["data"][0]["pinned"] is False

    # a deleted society drops out of the pins
    assert owner.delete(f"/api/v1/projects/{ids[0]}").status_code == 204
    assert len(_pinned(owner)) == 7

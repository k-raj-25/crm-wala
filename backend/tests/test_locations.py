import datetime as dt

from app.extensions import db
from app.models import LocationPing
from tests.conftest import signup
from tests.test_attendance import _no_offs, _user_id
from tests.test_phone_privacy import _member

HERE = {"lat": 28.4595, "lng": 77.0266, "accuracy": 20}


def _age_pings(app, user_id, minutes):
    """Pretend the person's pings were taken `minutes` ago, so the next one is due."""
    with app.app_context():
        db.session.execute(db.text("SET LOCAL app.bypass_rls = 'on'"))
        for p in db.session.query(LocationPing).filter(LocationPing.user_id == user_id):
            p.at = p.at - dt.timedelta(minutes=minutes)
        db.session.commit()


def test_rep_pings_every_30_minutes_and_owner_sees_the_trail(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep.loc@example.com")
    rid = _user_id(rep)
    st = rep.get("/api/v1/locations/status").get_json()["data"]
    assert st["on"] is True and st["due"] is True and st["every_minutes"] == 30 and st["can_view_team"] is False
    # the owner isn't tracked
    assert owner.get("/api/v1/locations/status").get_json()["data"]["reason"] == "owner"

    r = rep.post("/api/v1/locations/ping", json=HERE).get_json()["data"]
    assert r["saved"] is True and r["due"] is False
    # a second tab a minute later doesn't make another row
    assert rep.post("/api/v1/locations/ping", json=HERE).get_json()["data"]["saved"] is False

    _age_pings(app, rid, 31)
    assert rep.post("/api/v1/locations/ping", json={"lat": 28.4700, "lng": 77.0400, "accuracy": 15}).get_json()["data"]["saved"] is True
    _age_pings(app, rid, 31)
    assert rep.post("/api/v1/locations/ping", json={"status": "denied"}).get_json()["data"]["saved"] is True

    assert rep.get("/api/v1/locations/team").status_code == 403
    assert rep.get(f"/api/v1/locations/history/{rid}").status_code == 403
    t = owner.get("/api/v1/locations/team").get_json()["data"]
    p = next(x for x in t["people"] if x["user_id"] == rid)
    assert p["state"] == "blocked" and p["last"]["lat"] == 28.47 and p["last_try"]["status"] == "denied"
    assert all(x["role"] != "Owner" for x in t["people"])

    h = owner.get(f"/api/v1/locations/history/{rid}").get_json()["data"]
    if len(h["pings"]) == 3:  # (all three fall on today unless the test runs just after midnight)
        assert [x["status"] for x in h["pings"]] == ["ok", "ok", "denied"]
        assert h["found"] == 2 and h["missed"] == 1 and h["km"] > 1.5 and h["places"] == 2
        assert [x["kind"] for x in h["timeline"]] == ["stop", "stop", "missed"] and h["timeline"][1]["km_from_last"] > 1.5


def test_tracking_off_or_only_while_checked_in(app):
    owner, _ = signup(app)
    _no_offs(owner)
    rep = _member(app, owner, "sales_rep", "rep.loc2@example.com")
    owner.put("/api/v1/attendance/settings", json={"track_every": 0})
    assert rep.get("/api/v1/locations/status").get_json()["data"]["reason"] == "off"
    assert rep.post("/api/v1/locations/ping", json=HERE).status_code == 409
    assert owner.put("/api/v1/attendance/settings", json={"track_every": 45}).status_code == 422

    owner.put("/api/v1/attendance/settings", json={"track_every": 15, "track_when": "checked_in"})
    st = rep.get("/api/v1/locations/status").get_json()["data"]
    assert st["on"] is False and st["reason"] == "not_checked_in"
    # checking in with a location starts the trail, and pings are then taken
    assert rep.post("/api/v1/attendance/check-in", json={"mode": "field", "location": HERE}).status_code == 200
    st = rep.get("/api/v1/locations/status").get_json()["data"]
    assert st["on"] is True and st["due"] is False and st["every_minutes"] == 15
    h = owner.get(f"/api/v1/locations/history/{_user_id(rep)}").get_json()["data"]
    assert [x["source"] for x in h["pings"]] == ["check_in"]
    rep.post("/api/v1/attendance/check-out", json={})
    assert rep.get("/api/v1/locations/status").get_json()["data"]["reason"] == "not_checked_in"


def test_pings_at_one_place_are_one_stop():
    import uuid
    from app.services.locations import stops
    t0 = dt.datetime(2026, 10, 25, 4, 0, tzinfo=dt.timezone.utc)
    mk = lambda i, lat, lng, status="ok", source="auto": LocationPing(id=uuid.uuid4(), at=t0 + dt.timedelta(minutes=30 * i), lat=lat, lng=lng, accuracy=20 if lat else None, status=status, source=source)  # noqa: E731
    office = [mk(0, 28.4595, 77.0266, source="check_in"), mk(1, 28.4599, 77.0262), mk(2, 28.4592, 77.0270)]
    out = stops(office + [mk(3, None, None, "unavailable"), mk(4, 28.4089, 77.0418), mk(5, 28.4090, 77.0419)])
    assert [(x["kind"], x["count"]) for x in out] == [("stop", 3), ("missed", 1), ("stop", 2)]
    assert out[0]["sources"] == ["check_in"] and out[2]["n"] == 2 and 5 < out[2]["km_from_last"] < 7

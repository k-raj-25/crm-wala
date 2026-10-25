import datetime as dt

from tests.conftest import signup
from tests.test_phone_privacy import _member


def _at(minutes: float) -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minutes)).isoformat()


def _user_id(cl) -> str:
    return cl.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]


def _due(cl) -> list[dict]:
    r = cl.get("/api/v1/reminders/due")
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]["items"]


def test_site_visit_and_follow_up_pop_up_shortly_before_their_time(app):
    owner, _ = signup(app)
    lead = owner.post("/api/v1/leads", json={"first_name": "Jasmine", "last_name": "Kaur"}).get_json()["data"]
    owner.post("/api/v1/meetings", json={"title": "Site visit at Skyline", "kind": "site_visit", "starts_at": _at(5), "ends_at": _at(65),
                                         "location": "Tower B gate", "lead_id": lead["id"]})
    owner.post("/api/v1/tasks", json={"title": "Call back about 3BHK", "kind": "follow_up", "due_at": _at(8)})
    owner.post("/api/v1/tasks", json={"title": "Too far away", "due_at": _at(90)})
    owner.post("/api/v1/meetings", json={"title": "Cancelled", "status": "canceled", "starts_at": _at(3), "ends_at": _at(30)})
    items = _due(owner)
    assert [(i["type"], i["title"]) for i in items] == [("site_visit", "Site visit at Skyline"), ("follow_up", "Call back about 3BHK")]
    sv = items[0]
    assert sv["where"] == "Tower B gate" and sv["record"]["label"] == "Jasmine Kaur" and sv["link"] == f"/app/leads/{lead['id']}"
    # a longer lead time picks up the later task too
    assert owner.put("/api/v1/reminders/settings", json={"lead_minutes": 120}).status_code == 200
    assert len(_due(owner)) == 3


def test_dismissing_or_snoozing_hides_it_and_every_click_is_logged(app):
    owner, _ = signup(app)
    t = owner.post("/api/v1/tasks", json={"title": "Send price sheet", "due_at": _at(2)}).get_json()["data"]
    m = owner.post("/api/v1/meetings", json={"title": "Meet the Mehtas", "starts_at": _at(4), "ends_at": _at(40)}).get_json()["data"]
    assert owner.post("/api/v1/reminders/log", json={"type": "task", "id": t["id"], "action": "shown"}).status_code == 201
    owner.post("/api/v1/reminders/log", json={"type": "task", "id": t["id"], "action": "shown"})  # another tab: not logged twice
    owner.post("/api/v1/reminders/log", json={"type": "task", "id": t["id"], "action": "dismissed", "seconds_open": 7})
    r = owner.post("/api/v1/reminders/log", json={"type": "meeting", "id": m["id"], "action": "snoozed", "seconds_open": 6})
    assert r.get_json()["data"]["snooze_until"]
    assert _due(owner) == []
    log = owner.get("/api/v1/reminders/log").get_json()
    assert [(x["action"], x["title"], x["seconds_open"]) for x in log["data"]] == [
        ("snoozed", "Meet the Mehtas", 6), ("dismissed", "Send price sheet", 7), ("shown", "Send price sheet", None)]
    # moving the task to a new time reminds again
    owner.patch(f"/api/v1/tasks/{t['id']}", json={"due_at": _at(6)})
    assert [i["title"] for i in _due(owner)] == ["Send price sheet"]


def test_owner_settings_turn_kinds_and_the_whole_thing_off(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    rep.post("/api/v1/calls", json={"status": "scheduled", "scheduled_at": _at(3)})
    rep.post("/api/v1/meetings", json={"title": "Demo", "starts_at": _at(3), "ends_at": _at(30)})
    assert {i["type"] for i in _due(rep)} == {"call", "meeting"}
    assert rep.put("/api/v1/reminders/settings", json={"enabled": False}).status_code == 403
    s = owner.put("/api/v1/reminders/settings", json={"kinds": {"call": False}, "dismiss_after_seconds": 12, "sound_name": "bell"}).get_json()["data"]
    assert s["settings"]["kinds"]["call"] is False and s["settings"]["kinds"]["meeting"] is True and s["settings"]["dismiss_after_seconds"] == 12
    d = rep.get("/api/v1/reminders/due").get_json()["data"]
    assert d["settings"]["dismiss_after_seconds"] == 12 and [i["type"] for i in d["items"]] == ["meeting"]
    owner.put("/api/v1/reminders/settings", json={"enabled": False})
    assert _due(rep) == []
    assert owner.put("/api/v1/reminders/settings", json={"dismiss_after_seconds": 500}).status_code == 422


def test_only_your_own_reminders_can_be_logged(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    t = owner.post("/api/v1/tasks", json={"title": "Owner's task", "due_at": _at(2)}).get_json()["data"]
    assert rep.post("/api/v1/reminders/log", json={"type": "task", "id": t["id"], "action": "dismissed"}).status_code == 404
    assert _due(rep) == []


def test_managers_see_their_team_and_reps_see_nothing(app):
    owner, _ = signup(app)
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    other = _member(app, owner, "sales_rep", "other@acme.io")
    for cl, title in ((rep, "Rep visit"), (other, "Other visit"), (owner, "Owner visit")):
        t = cl.post("/api/v1/tasks", json={"title": title, "due_at": _at(2)}).get_json()["data"]
        cl.post("/api/v1/reminders/log", json={"type": "task", "id": t["id"], "action": "dismissed", "seconds_open": 5})
    assert rep.get("/api/v1/reminders/log").status_code == 403
    assert rep.get("/api/v1/reminders/settings").get_json()["data"]["can_view_log"] is False
    # a manager nobody reports to sees everyone ranked below them
    assert {x["title"] for x in mgr.get("/api/v1/reminders/log").get_json()["data"]} == {"Rep visit", "Other visit"}
    # once people report to them, only those people
    rep_m = next(m for m in owner.get("/api/v1/team/members").get_json()["data"] if m["email"] == "rep@acme.io")
    owner.patch(f"/api/v1/calling/members/{rep_m['id']}/manager", json={"reports_to": _user_id(mgr)})
    r = mgr.get("/api/v1/reminders/log").get_json()
    assert [x["title"] for x in r["data"]] == ["Rep visit"] and {p["name"] for p in r["meta"]["people"]} == {"Rep", "Mgr"}
    # the owner sees all, and can filter by person
    assert len(owner.get("/api/v1/reminders/log").get_json()["data"]) == 3
    assert [x["title"] for x in owner.get("/api/v1/reminders/log", query_string={"user_id": _user_id(other)}).get_json()["data"]] == ["Other visit"]

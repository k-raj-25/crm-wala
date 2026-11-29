import datetime as dt
from zoneinfo import ZoneInfo

from tests.conftest import signup
from tests.test_phone_privacy import _member

IST = ZoneInfo("Asia/Kolkata")


def _user_id(cl) -> str:
    return cl.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]


def _today() -> dt.date:
    return dt.datetime.now(IST).date()


def _no_offs(owner):
    """Tests run on any weekday, so make every day a working day unless the test says otherwise."""
    assert owner.put("/api/v1/attendance/settings", json={"weekly_off": []}).status_code == 200


def test_check_in_and_out_with_location(app):
    owner, _ = signup(app)
    _no_offs(owner)
    t = owner.get("/api/v1/attendance/today").get_json()["data"]
    assert t["today"]["status"] == "not_in" and t["can_view_team"] is True
    r = owner.post("/api/v1/attendance/check-in", json={"mode": "field", "location": {"lat": 28.4595, "lng": 77.0266, "accuracy": 18}, "note": "Skyline site"})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["status"] in ("present", "late") and d["mode"] == "field" and d["check_in_loc"]["lat"] == 28.4595 and d["hours"] is not None
    assert owner.post("/api/v1/attendance/check-in", json={}).status_code == 409
    out = owner.post("/api/v1/attendance/check-out", json={}).get_json()["data"]
    assert out["check_out_at"] and out["status"] == "half_day"  # a few seconds of work is under the half-day hours
    assert owner.post("/api/v1/attendance/check-out", json={}).status_code == 409
    # back at work: the day carries on from the first check-in
    again = owner.post("/api/v1/attendance/check-in", json={"mode": "office"}).get_json()["data"]
    assert again["check_out_at"] is None and again["check_in_at"] == d["check_in_at"]


def test_required_location_and_turning_attendance_off(app):
    owner, _ = signup(app)
    owner.put("/api/v1/attendance/settings", json={"location": "require"})
    r = owner.post("/api/v1/attendance/check-in", json={"mode": "office"})
    assert r.status_code == 422 and r.get_json()["error"]["code"] == "location_required"
    owner.put("/api/v1/attendance/settings", json={"enabled": False, "location": "ask"})
    assert owner.post("/api/v1/attendance/check-in", json={}).status_code == 409
    assert owner.put("/api/v1/attendance/settings", json={"start_time": "25:00"}).status_code == 422


def test_month_marks_offs_holidays_absent_and_leave(app):
    owner, _ = signup(app)
    t = _today()
    owner.put("/api/v1/attendance/settings", json={"weekly_off": [], "holidays": [{"date": t.isoformat(), "name": "Test holiday"}]})
    m = owner.get("/api/v1/attendance/month").get_json()["data"]
    day = next(x for x in m["days"] if x["date"] == t.isoformat())
    assert day["status"] == "holiday" and day["holiday"] == "Test holiday"
    # days before the person joined don't count as absent
    assert all(x["status"] in ("before_join", "holiday", "upcoming") for x in m["days"])
    assert m["summary"]["absent"] == 0
    assert {b["kind"] for b in m["balances"]} >= {"casual", "sick", "earned", "unpaid"}


def test_weekly_off_is_flagged_even_after_a_check_in(app):
    owner, _ = signup(app)
    t = _today()
    wd = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[t.weekday()]
    owner.put("/api/v1/attendance/settings", json={"weekly_off": [wd]})
    owner.post("/api/v1/attendance/check-in", json={"mode": "office"})
    day = next(x for x in owner.get("/api/v1/attendance/month").get_json()["data"]["days"] if x["date"] == t.isoformat())
    # the check-in still counts, but the screens are told it's a weekly off so the card looks the same
    assert day["status"] in ("present", "late") and day["weekly_off"] is True
    reg = owner.get("/api/v1/attendance/register").get_json()["data"]
    flags = {d["date"]: d["weekly_off"] for d in reg["dates"]}
    assert flags[t.isoformat()] is True and sum(flags.values()) <= 6
    # a holiday on that weekday keeps its own name instead
    owner.put("/api/v1/attendance/settings", json={"holidays": [{"date": t.isoformat(), "name": "Test holiday"}]})
    reg = owner.get("/api/v1/attendance/register").get_json()["data"]
    assert next(d for d in reg["dates"] if d["date"] == t.isoformat())["weekly_off"] is False


def test_leave_request_approval_and_balance(app):
    owner, _ = signup(app)
    _no_offs(owner)
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    rep_m = next(m for m in owner.get("/api/v1/team/members").get_json()["data"] if m["email"] == "rep@acme.io")
    owner.patch(f"/api/v1/calling/members/{rep_m['id']}/manager", json={"reports_to": _user_id(mgr)})
    start = _today() + dt.timedelta(days=3)
    r = rep.post("/api/v1/attendance/leave", json={"kind": "casual", "start_date": start.isoformat(), "end_date": (start + dt.timedelta(days=1)).isoformat(), "reason": "Sister's wedding"})
    assert r.status_code == 201, r.get_json()
    lv = r.get_json()["data"]
    assert lv["days"] == 2 and lv["status"] == "pending" and lv["can_decide"] is False
    # overlapping requests are refused, and the manager was told
    assert rep.post("/api/v1/attendance/leave", json={"kind": "sick", "start_date": start.isoformat()}).status_code == 409
    notes = mgr.get("/api/v1/notifications").get_json()["data"]
    assert any("asked for casual leave" in n["title"] for n in notes)
    # the rep can't approve their own; the manager can
    assert rep.post(f"/api/v1/attendance/leave/{lv['id']}/decide", json={"approve": True}).status_code == 403
    team = mgr.get("/api/v1/attendance/leave", query_string={"scope": "team"}).get_json()
    assert team["meta"]["pending_for_me"] == 1 and team["data"][0]["can_decide"] is True
    d = mgr.post(f"/api/v1/attendance/leave/{lv['id']}/decide", json={"approve": True, "note": "Enjoy"}).get_json()["data"]
    assert d["status"] == "approved" and d["decided_by"] == "Mgr"
    assert mgr.post(f"/api/v1/attendance/leave/{lv['id']}/decide", json={"approve": False}).status_code == 409
    bal = next(b for b in rep.get("/api/v1/attendance/leave").get_json()["meta"]["balances"] if b["kind"] == "casual")
    assert bal["used"] == 2 and bal["left"] == 10
    # those days show as leave in the month, and asking for more than is left is refused
    month = rep.get("/api/v1/attendance/month", query_string={"month": start.strftime("%Y-%m")}).get_json()["data"]
    assert next(x for x in month["days"] if x["date"] == start.isoformat())["status"] == "leave"
    # well clear of the approved days above (they can touch 1 December when the test runs in late November)
    far = dt.date(start.year, 12, 1) if start.month < 11 else start + dt.timedelta(days=10)
    big = rep.post("/api/v1/attendance/leave", json={"kind": "sick", "start_date": far.isoformat(), "end_date": (far + dt.timedelta(days=9)).isoformat()})
    assert big.status_code == 422 and big.get_json()["error"]["code"] == "not_enough_leave"
    # approved leave that hasn't started can still be cancelled by the person
    assert rep.post(f"/api/v1/attendance/leave/{lv['id']}/cancel").get_json()["data"]["status"] == "cancelled"


def test_team_board_and_register_follow_who_reports_to_whom(app):
    owner, _ = signup(app)
    _no_offs(owner)
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    _member(app, owner, "sales_rep", "other@acme.io")
    rep.post("/api/v1/attendance/check-in", json={"mode": "field"})
    assert rep.get("/api/v1/attendance/team").status_code == 403
    assert rep.get("/api/v1/attendance/today").get_json()["data"]["can_view_team"] is False
    # a manager nobody reports to sees themselves and everyone ranked below them
    board = mgr.get("/api/v1/attendance/team").get_json()["data"]
    assert {p["name"] for p in board["people"]} == {"Rep", "Other", "Mgr"}
    assert board["counts"]["in"] == 1 and board["counts"]["not_in"] == 2
    rep_m = next(m for m in owner.get("/api/v1/team/members").get_json()["data"] if m["email"] == "rep@acme.io")
    owner.patch(f"/api/v1/calling/members/{rep_m['id']}/manager", json={"reports_to": _user_id(mgr)})
    assert {p["name"] for p in mgr.get("/api/v1/attendance/team").get_json()["data"]["people"]} == {"Rep", "Mgr"}
    # the owner sees everyone, and can download the month for payroll
    reg = owner.get("/api/v1/attendance/register").get_json()["data"]
    assert len(reg["people"]) == 4 and len(reg["dates"]) >= 28
    csv = owner.get("/api/v1/attendance/register", query_string={"format": "csv"})
    assert csv.status_code == 200 and csv.mimetype == "text/csv" and "Rep" in csv.get_data(as_text=True)
    # someone else's month: the manager for their own people only
    assert mgr.get("/api/v1/attendance/month", query_string={"user_id": _user_id(rep)}).status_code == 200
    other_id = next(p["user_id"] for p in reg["people"] if p["name"] == "Other")
    assert mgr.get("/api/v1/attendance/month", query_string={"user_id": other_id}).status_code == 403


def test_manager_corrects_a_day_and_it_is_logged(app):
    owner, _ = signup(app)
    _no_offs(owner)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    rid, t = _user_id(rep), _today()
    rep.post("/api/v1/attendance/check-in", json={})
    assert rep.put(f"/api/v1/attendance/days/{rid}/{t.isoformat()}", json={"status": "present", "reason": "me"}).status_code == 403
    start = dt.datetime.combine(t, dt.time(9, 30), IST)
    r = owner.put(f"/api/v1/attendance/days/{rid}/{t.isoformat()}", json={"check_in_at": start.isoformat(), "check_out_at": (start + dt.timedelta(hours=9)).isoformat(),
                                                                          "reason": "Forgot to check out"})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["status"] == "present" and d["hours"] == 9.0 and d["late"] is False and d["corrected"] and d["edits"][0]["reason"] == "Forgot to check out"
    bad = owner.put(f"/api/v1/attendance/days/{rid}/{t.isoformat()}", json={"check_out_at": (start - dt.timedelta(hours=1)).isoformat(), "reason": "oops"})
    assert bad.status_code == 422
    future = (t + dt.timedelta(days=2)).isoformat()
    assert owner.put(f"/api/v1/attendance/days/{rid}/{future}", json={"status": "absent", "reason": "x y"}).status_code == 422
    # a time without a zone is read in the workspace's time zone (what the manager typed)
    naive = owner.put(f"/api/v1/attendance/days/{rid}/{t.isoformat()}", json={"check_in_at": f"{t.isoformat()}T10:45:00", "reason": "Came at 10:45"}).get_json()["data"]
    assert dt.datetime.fromisoformat(naive["check_in_at"]).astimezone(IST).strftime("%H:%M") == "10:45" and naive["late"] is True
    assert owner.put(f"/api/v1/attendance/days/{rid}/{t.isoformat()}", json={"status": "absent", "reason": "Left without telling"}).get_json()["data"]["status"] == "absent"


def test_99acres_time_after_check_in(app):
    owner, _ = signup(app)
    _no_offs(owner)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    # off by default: checking in opens the CRM straight away
    rep.post("/api/v1/attendance/check-in", json={})
    assert rep.get("/api/v1/attendance/today").get_json()["data"]["portal"] is None
    assert owner.put("/api/v1/attendance/settings", json={"portal_minutes": 7}).status_code == 422
    assert owner.put("/api/v1/attendance/settings", json={"portal_url": "javascript:alert(1)"}).status_code == 422
    assert rep.put("/api/v1/attendance/settings", json={"portal_minutes": 5}).status_code == 403
    s = owner.put("/api/v1/attendance/settings", json={"portal_minutes": 10}).get_json()["data"]["settings"]
    assert s["portal_minutes"] == 10 and s["portal_url"] == "https://www.99acres.com/"
    p = rep.get("/api/v1/attendance/today").get_json()["data"]["portal"]
    assert p["locked"] is True and p["minutes"] == 10 and p["url"] == "https://www.99acres.com/" and p["opened_at"] is None
    # the rep presses Open 99acres: noted once, and their manager sees it on the team board
    first = rep.post("/api/v1/attendance/portal-opened").get_json()["data"]["portal_opened_at"]
    assert first and rep.post("/api/v1/attendance/portal-opened").get_json()["data"]["portal_opened_at"] == first
    board = owner.get("/api/v1/attendance/team").get_json()["data"]["people"]
    assert next(x for x in board if x["name"] == "Rep")["portal_opened_at"] == first
    # checking out and back in doesn't start it again; it runs from the day's first check-in
    rep.post("/api/v1/attendance/check-out", json={})
    rep.post("/api/v1/attendance/check-in", json={})
    early = dt.datetime.now(IST) - dt.timedelta(minutes=11)
    owner.put(f"/api/v1/attendance/days/{_user_id(rep)}/{_today().isoformat()}", json={"check_in_at": early.isoformat(), "reason": "Came in early"})
    assert rep.get("/api/v1/attendance/today").get_json()["data"]["portal"]["locked"] is False
    # managers and the owner never wait; nobody waits before checking in
    mgr.post("/api/v1/attendance/check-in", json={})
    owner.post("/api/v1/attendance/check-in", json={})
    assert mgr.get("/api/v1/attendance/today").get_json()["data"]["portal"] is None
    assert owner.get("/api/v1/attendance/today").get_json()["data"]["portal"] is None
    other = _member(app, owner, "sales_rep", "other@acme.io")
    assert other.get("/api/v1/attendance/today").get_json()["data"]["portal"] is None
    assert other.post("/api/v1/attendance/portal-opened").status_code == 409

import datetime as dt
import itertools
from zoneinfo import ZoneInfo

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import FirstCall, Workspace
from app.services import first_call
from tests.conftest import signup
from tests.test_phone_privacy import _member

PHONE = "+91 98765 43210"


def _user_id(cl) -> str:
    return cl.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]


def _setup(app, **settings):
    """Owner + a manager + a rep who reports to the manager; clocks run around the clock so the tests don't depend on the time of day."""
    owner, _ = signup(app)
    owner.put("/api/v1/first-call/settings", json={"office_hours_only": False, **settings})
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    rep_m = next(m for m in owner.get("/api/v1/team/members").get_json()["data"] if m["email"] == "rep@acme.io")
    owner.patch(f"/api/v1/calling/members/{rep_m['id']}/manager", json={"reports_to": _user_id(mgr)})
    return owner, mgr, rep


_phones = itertools.count(9876500100)


def _lead(cl, **kw) -> dict:
    # each lead gets its own number: a phone number can belong to only one lead
    r = cl.post("/api/v1/leads", json={"first_name": "Jasmine", "last_name": "Kaur", "phone": f"+91{next(_phones)}", **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _clock(cl, lead_id) -> dict | None:
    return cl.get(f"/api/v1/leads/{lead_id}").get_json()["data"]["first_call"]


def _run_job(app, minutes: float = 2) -> dict:
    with app.app_context(), bypass_scope():
        return first_call.check_due(now=dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minutes))


def _titles(cl) -> list[str]:
    return [n["title"] for n in cl.get("/api/v1/notifications").get_json()["data"]]


def test_clock_starts_when_a_lead_is_given_to_a_rep_and_a_quick_call_meets_it(app):
    owner, _, rep = _setup(app)
    lead = _lead(owner, owner_id=_user_id(rep))
    c = _clock(owner, lead["id"])
    assert c["status"] == "pending" and c["limit"] == 60 and c["user_id"] == _user_id(rep)
    assert [w["lead"]["id"] for w in rep.get("/api/v1/first-call/waiting").get_json()["data"]["items"]] == [lead["id"]]
    assert rep.post("/api/v1/calls", json={"lead_id": lead["id"], "outcome": "no_answer"}).status_code == 201  # an attempt counts, answered or not
    c = _clock(owner, lead["id"])
    assert c["status"] == "met" and c["seconds"] is not None and c["seconds"] < 60
    assert rep.get("/api/v1/first-call/waiting").get_json()["data"]["items"] == []
    assert _run_job(app) == {"missed": 0, "excused": 0, "closed": 0}


def test_no_clock_for_own_leads_leads_without_a_phone_or_when_switched_off(app):
    owner, _, rep = _setup(app)
    assert _clock(rep, _lead(rep)["id"]) is None  # the rep added it: they're already talking to them
    assert _clock(owner, _lead(owner, owner_id=_user_id(rep), phone=None)["id"]) is None
    rep.post("/api/v1/calls", json={"status": "scheduled", "scheduled_at": "2030-01-01T10:00:00Z"})
    owner.put("/api/v1/first-call/settings", json={"enabled": False})
    assert _clock(owner, _lead(owner, owner_id=_user_id(rep))["id"]) is None


def test_assigning_an_unassigned_lead_starts_the_clock_and_reassigning_moves_it(app):
    owner, mgr, rep = _setup(app)
    lead = _lead(owner)  # the owner's own: no clock
    assert _clock(owner, lead["id"]) is None
    owner.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": _user_id(rep)})
    assert _clock(owner, lead["id"])["user_id"] == _user_id(rep)
    owner.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": _user_id(mgr)})
    c = _clock(owner, lead["id"])
    assert c["status"] == "pending" and c["user_id"] == _user_id(mgr)
    with app.app_context(), bypass_scope():
        assert sorted(f.status for f in db.session.query(FirstCall).all()) == ["moved", "pending"]
    # once someone has called, handing it on doesn't start another clock
    mgr.post("/api/v1/calls", json={"lead_id": lead["id"]})
    owner.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": _user_id(rep)})
    assert _clock(owner, lead["id"])["status"] == "met"


def test_a_missed_clock_alerts_the_rep_and_their_manager_and_a_late_call_is_still_timed(app):
    owner, mgr, rep = _setup(app)
    lead = _lead(owner, owner_id=_user_id(rep))
    assert _run_job(app, minutes=0) == {"missed": 0, "excused": 0, "closed": 0}  # still ticking
    assert _run_job(app) == {"missed": 1, "excused": 0, "closed": 0}
    assert _run_job(app) == {"missed": 0, "excused": 0, "closed": 0}  # told once
    assert "Call Jasmine Kaur now" in _titles(rep)
    assert "First call missed: Jasmine Kaur" in _titles(mgr)
    assert "First call missed: Jasmine Kaur" not in _titles(owner)  # the rep reports to the manager
    assert [x["id"] for x in owner.get("/api/v1/leads", query_string={"first_call": "missed"}).get_json()["data"]] == [lead["id"]]
    assert rep.get("/api/v1/first-call/waiting").get_json()["data"]["items"][0]["status"] == "missed"  # keeps nagging
    rep.post("/api/v1/calls", json={"lead_id": lead["id"], "outcome": "connected"})
    c = _clock(owner, lead["id"])
    assert c["status"] == "missed" and c["called_at"]
    assert owner.get("/api/v1/leads", query_string={"first_call": "missed"}).get_json()["data"] == []


def test_a_call_after_the_time_but_before_the_job_still_counts_as_missed(app):
    owner, mgr, rep = _setup(app)
    lead = _lead(owner, owner_id=_user_id(rep))
    with app.app_context(), bypass_scope():
        fc = db.session.query(FirstCall).one()
        fc.due_at = fc.started_at - dt.timedelta(seconds=1)
        db.session.commit()
    rep.post("/api/v1/calls", json={"lead_id": lead["id"]})
    assert _clock(owner, lead["id"])["status"] == "missed"
    assert _run_job(app, minutes=0)["missed"] == 1  # the manager still hears about it
    assert "First call missed: Jasmine Kaur" in _titles(mgr)


def test_a_rep_on_leave_is_excused_and_their_manager_is_asked_to_hand_it_on(app):
    owner, mgr, rep = _setup(app)
    owner.put("/api/v1/attendance/settings", json={"weekly_off": [], "holidays": []})
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one()
        today = dt.datetime.now(ZoneInfo(ws.timezone)).date().isoformat()
    lv = rep.post("/api/v1/attendance/leave", json={"kind": "sick", "start_date": today, "end_date": today}).get_json()["data"]
    assert mgr.post(f"/api/v1/attendance/leave/{lv['id']}/decide", json={"approve": True}).status_code == 200
    lead = _lead(owner, owner_id=_user_id(rep))
    assert _run_job(app) == {"missed": 0, "excused": 1, "closed": 0}
    assert _clock(owner, lead["id"])["status"] == "excused"
    assert "Fresh lead waiting: Jasmine Kaur" in _titles(mgr)
    assert not any(t.startswith("Call ") for t in _titles(rep))


def test_report_per_rep_and_who_sees_it(app):
    owner, mgr, rep = _setup(app)
    quick = _lead(owner, owner_id=_user_id(rep))
    rep.post("/api/v1/calls", json={"lead_id": quick["id"]})
    _lead(owner, owner_id=_user_id(rep), first_name="Slow")
    _lead(owner, owner_id=_user_id(mgr), first_name="Mgr")
    _run_job(app)
    r = owner.get("/api/v1/first-call/report", query_string={"days": 7}).get_json()["data"]
    assert r["totals"]["leads"] == 3 and r["totals"]["met"] == 1 and r["totals"]["missed"] == 2 and r["totals"]["within_pct"] == 33
    by = {p["name"]: p for p in r["people"]}
    assert by["Rep"]["met"] == 1 and by["Rep"]["missed"] == 1 and by["Rep"]["not_called"] == 1 and by["Rep"]["within_pct"] == 50
    assert by["Rep"]["avg_seconds"] is not None and {m["lead_name"] for m in r["missed"]} == {"Slow Kaur", "Mgr Kaur"}
    assert {p["name"] for p in mgr.get("/api/v1/first-call/report").get_json()["data"]["people"]} == {"Rep", "Mgr"}
    mine = rep.get("/api/v1/first-call/report").get_json()["data"]
    assert [p["name"] for p in mine["people"]] == ["Rep"] and mine["team"] == []


def test_settings_only_the_owner_changes_and_the_time_limit_applies(app):
    owner, _, rep = _setup(app)
    assert rep.put("/api/v1/first-call/settings", json={"seconds": 300}).status_code == 403
    v = owner.put("/api/v1/first-call/settings", json={"seconds": 120}).get_json()["data"]
    assert v["settings"]["seconds"] == 120 and v["can_edit"] is True
    assert owner.put("/api/v1/first-call/settings", json={"seconds": 5}).status_code == 422
    assert _clock(owner, _lead(owner, owner_id=_user_id(rep))["id"])["limit"] == 120
    assert rep.get("/api/v1/first-call/settings").get_json()["data"]["can_edit"] is False


def test_leads_after_hours_wait_for_the_office_to_open(app):
    ws = Workspace(timezone="Asia/Kolkata", settings={"attendance": {"start_time": "10:00", "end_time": "19:00", "weekly_off": ["sun"]}})
    cfg = first_call.DEFAULTS
    ist = ZoneInfo("Asia/Kolkata")
    at = lambda *a: dt.datetime(*a, tzinfo=ist).astimezone(dt.timezone.utc)  # noqa: E731
    assert first_call.clock_start(ws, at(2026, 10, 27, 14, 5), cfg) == at(2026, 10, 27, 14, 5)  # Tuesday afternoon: now
    assert first_call.clock_start(ws, at(2026, 10, 27, 23, 30), cfg) == at(2026, 10, 28, 10, 0)  # night: next morning
    assert first_call.clock_start(ws, at(2026, 10, 28, 7, 0), cfg) == at(2026, 10, 28, 10, 0)  # early: at opening
    assert first_call.clock_start(ws, at(2026, 10, 31, 20, 0), cfg) == at(2026, 11, 2, 10, 0)  # Saturday night: Monday (Sunday off)
    assert first_call.clock_start(ws, at(2026, 10, 31, 20, 0), {**cfg, "office_hours_only": False}) == at(2026, 10, 31, 20, 0)


def test_closing_time_summary_goes_to_managers_once_a_day(app):
    owner, mgr, rep = _setup(app)
    _lead(owner, owner_id=_user_id(rep))
    _run_job(app)
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one()
        zone = ZoneInfo(ws.timezone)
        late = dt.datetime.combine(dt.datetime.now(zone).date(), dt.time(23, 50), zone)
        if late < dt.datetime.now(dt.timezone.utc):
            late = dt.datetime.now(dt.timezone.utc)
        assert first_call.send_summaries(now=late)["sent"] == 2  # the owner (everyone) and the manager (their rep)
        assert first_call.send_summaries(now=late)["sent"] == 0
    assert "Today's first-call misses" in _titles(mgr)
    assert "Today's first-call misses" not in _titles(rep)


def test_a_late_clock_stops_nagging_after_half_a_day_even_if_the_job_never_ran(app):
    owner, mgr, rep = _setup(app)
    _lead(owner, owner_id=_user_id(rep))
    assert len(rep.get("/api/v1/first-call/waiting").get_json()["data"]["items"]) == 1
    with app.app_context(), bypass_scope():
        fc = db.session.query(FirstCall).one()
        fc.started_at -= dt.timedelta(hours=75)
        fc.due_at -= dt.timedelta(hours=75)
        db.session.commit()
        assert fc.status == "pending"  # the minute job didn't run (no worker)
    assert rep.get("/api/v1/first-call/waiting").get_json()["data"]["items"] == []


def test_pressing_call_on_ones_own_phone_is_the_first_contact_and_can_be_logged_later(app):
    owner, _, rep = _setup(app)
    lead = _lead(owner, owner_id=_user_id(rep))
    url = f"/api/v1/leads/{lead['id']}"
    press = {"lead_id": lead["id"], "at": dt.datetime.now(dt.timezone.utc).isoformat()}
    call = rep.post("/api/v1/calls/dialled", json=press).get_json()["data"]
    d = owner.get(url).get_json()["data"]
    assert call["status"] == "dialled" and d["first_call"]["status"] == "met" and d["status"] == "contacted"
    assert dt.datetime.fromisoformat(d["last_contacted_at"]) == dt.datetime.fromisoformat(press["at"])
    assert d["contacted_at"] == d["last_contacted_at"] and d["contacted_days"] == 0  # the counter starts at the press

    assert rep.post("/api/v1/calls/dialled", json=press).get_json()["data"]["id"] == call["id"]  # the phone sent it twice
    again = {**press, "at": dt.datetime.now(dt.timezone.utc).isoformat()}
    assert rep.post("/api/v1/calls/dialled", json=again).get_json()["data"] is None  # only the first press is kept
    assert len(owner.get(f"/api/v1/calls?lead_id={lead['id']}").get_json()["data"]) == 1

    r = rep.patch(f"/api/v1/calls/{call['id']}", json={"status": "completed", "outcome": "no_answer", "notes": "Wants 3 BHK", "occurred_at": press["at"]})
    assert r.status_code == 200, r.get_json()
    d = owner.get(url).get_json()["data"]
    assert dt.datetime.fromisoformat(d["contacted_at"]) == dt.datetime.fromisoformat(press["at"])  # and stays there, even when nobody picked up
    titles = [a["title"] for a in owner.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"]]
    assert "First call made from their own phone" in titles and "Call logged — no answer" in titles
    assert rep.post("/api/v1/calls/dialled", json={"at": press["at"]}).status_code == 422

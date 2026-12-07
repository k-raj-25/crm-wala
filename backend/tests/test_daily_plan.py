"""Today's Plan: the owner's mandatory daily tasks, each task's clock, and the daily performance report."""
import csv
import datetime as dt
import io

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Task, Workspace
from app.services import daily_plan
from tests.conftest import signup
from tests.test_attendance import IST, _today, _user_id
from tests.test_phone_privacy import _member

R = "/api/v1/plan/routines"
ALL_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _routine(owner, **over):
    body = {"title": "Spend 30 minutes on 99acres", "days": ALL_DAYS, "due_time": "23:59", "target_minutes": 30,
            "link": "https://www.99acres.com/", **over}
    r = owner.post(R, json=body)
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _day(cl, **q):
    r = cl.get("/api/v1/tasks/day", query_string={"assignee_id": "me", **q})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _mandatory(cl):
    return [t for t in _day(cl) if t["mandatory"]]


def _team(app):
    owner, _ = signup(app)
    owner.put("/api/v1/attendance/settings", json={"weekly_off": [], "holidays": []})
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    mgr = _member(app, owner, "manager", "mona@acme.io")
    return owner, rep, mgr


def _ws_id(cl):
    return cl.get("/api/v1/auth/me").get_json()["data"]["workspace"]["id"]


def test_owner_sets_a_mandatory_task_and_everyone_gets_it_today(app):
    owner, rep, mgr = _team(app)
    made = _routine(owner)
    assert made["made_today"] == 2 and made["assign_mode"] == "everyone" and made["next_on"] == _today().isoformat()
    assert made["today"] == {"total": 2, "done": 0}
    mine = _mandatory(rep)
    assert len(mine) == 1
    t = mine[0]
    assert t["title"] == "Spend 30 minutes on 99acres" and t["source"] == "mandatory" and t["target_minutes"] == 30 and t["link"] == "https://www.99acres.com/"
    assert t["routine_day"] == _today().isoformat() and t["outcome"] == "pending" and t["created_by_name"] == "Asha Rao"
    assert len(_mandatory(mgr)) == 1
    assert _mandatory(owner) == []  # "everyone" means the team, not the owner
    # asking again makes no copies
    with app.app_context(), bypass_scope():
        ws = db.session.get(Workspace, _ws_id(owner))
        assert daily_plan.ensure_day(ws, force=True)["created"] == 0
    assert len(_mandatory(rep)) == 1


def test_staff_can_only_start_and_finish_a_mandatory_task(app):
    owner, rep, mgr = _team(app)
    _routine(owner)
    t = _mandatory(rep)[0]
    m = _mandatory(mgr)[0]
    # a manager may delete tasks, but not a mandatory one, alone or in bulk, nor give it away
    r = mgr.delete(f"/api/v1/tasks/{m['id']}")
    assert r.status_code == 403 and r.get_json()["error"]["code"] == "mandatory_task"
    assert mgr.post("/api/v1/tasks/bulk", json={"ids": [m["id"]], "action": "delete"}).status_code == 403
    assert mgr.post("/api/v1/tasks/bulk", json={"ids": [m["id"]], "action": "assign", "value": _user_id(rep)}).status_code == 403
    assert rep.patch(f"/api/v1/tasks/{t['id']}", json={"title": "Skip it"}).get_json()["error"]["code"] == "mandatory_task"
    assert rep.patch(f"/api/v1/tasks/{t['id']}", json={"due_at": "2030-01-01T10:00:00Z"}).status_code == 403
    # someone else can't tick it off for them
    assert mgr.patch(f"/api/v1/tasks/{t['id']}", json={"status": "completed"}).status_code == 403
    # its person starts it (the clock runs), pauses, then marks it done
    s = rep.post(f"/api/v1/tasks/{t['id']}/timer", json={"action": "start"}).get_json()["data"]
    assert s["status"] == "in_progress" and s["running"] is True and s["started_at"]
    p = rep.post(f"/api/v1/tasks/{t['id']}/timer", json={"action": "pause"}).get_json()["data"]
    assert p["status"] == "in_progress" and p["running"] is False and p["timer_started_at"] is None
    r = rep.post(f"/api/v1/tasks/{t['id']}/timer", json={"action": "start"}).get_json()["data"]  # resume after a pause
    assert r["status"] == "in_progress" and r["running"] is True and r["started_at"] == s["started_at"]
    d = rep.patch(f"/api/v1/tasks/{t['id']}", json={"status": "completed"}).get_json()["data"]
    assert d["status"] == "completed" and d["completed_at"] and d["outcome"] == "on_time" and d["late_seconds"] is None
    assert rep.post(f"/api/v1/tasks/{t['id']}/timer", json={"action": "start"}).status_code == 409
    # the owner can change or remove one (to excuse someone for the day), and it isn't made again
    assert owner.patch(f"/api/v1/tasks/{m['id']}", json={"title": "Spend 20 minutes on 99acres"}).status_code == 200
    assert owner.delete(f"/api/v1/tasks/{m['id']}").status_code == 204
    with app.app_context(), bypass_scope():
        ws = db.session.get(Workspace, _ws_id(owner))
        assert daily_plan.ensure_day(ws, force=True)["created"] == 0
    assert _mandatory(mgr) == []


def test_who_gets_it_by_role_or_by_name_and_not_on_leave(app):
    owner, rep, mgr = _team(app)
    other = _member(app, owner, "sales_rep", "neha@acme.io")
    _routine(owner, title="Call back today's follow-ups", assign_mode="roles", role_keys=["sales_rep"], link="/app/leads")
    assert len(_mandatory(rep)) == 1 and len(_mandatory(other)) == 1 and _mandatory(mgr) == []
    _routine(owner, title="Send the site visit plan", assign_mode="people", user_ids=[_user_id(mgr)])
    assert [t["title"] for t in _mandatory(mgr)] == ["Send the site visit plan"]
    # on approved leave today: nothing new for them
    leave = other.post("/api/v1/attendance/leave", json={"kind": "casual", "start_date": _today().isoformat(), "end_date": _today().isoformat()}).get_json()["data"]
    assert owner.post(f"/api/v1/attendance/leave/{leave['id']}/decide", json={"approve": True}).status_code == 200
    _routine(owner, title="Update lead statuses before you leave", assign_mode="roles", role_keys=["sales_rep"])
    assert sorted(t["title"] for t in _mandatory(rep)) == ["Call back today's follow-ups", "Update lead statuses before you leave"]
    assert [t["title"] for t in _mandatory(other)] == ["Call back today's follow-ups"]
    # bad picks are refused
    assert owner.post(R, json={"title": "x", "assign_mode": "roles", "role_keys": []}).status_code == 422
    assert owner.post(R, json={"title": "x", "assign_mode": "people", "user_ids": []}).status_code == 422
    assert owner.post(R, json={"title": "x", "due_time": "25:00"}).status_code == 422
    assert owner.post(R, json={"title": "x", "link": "javascript:alert(1)"}).status_code == 422
    assert owner.post(R, json={"title": "x", "days": []}).status_code == 422


def test_only_the_owner_and_admins_set_mandatory_tasks(app):
    owner, rep, mgr = _team(app)
    admin = _member(app, owner, "admin", "meera@acme.io")
    for cl in (rep, mgr):
        assert cl.post(R, json={"title": "Nope"}).status_code == 403
        assert cl.get(R).status_code == 403
    r = _routine(admin, title="Admin's routine")
    lst = owner.get(R).get_json()
    assert [x["title"] for x in lst["data"]] == ["Admin's routine"]
    assert {x["key"] for x in lst["meta"]["roles"]} >= {"sales_rep", "manager", "admin"} and "owner" not in {x["key"] for x in lst["meta"]["roles"]}
    assert "viewer" not in {x["key"] for x in lst["meta"]["roles"]}  # a viewer can't mark tasks done
    assert rep.patch(f"{R}/{r['id']}", json={"title": "Changed"}).status_code == 403
    assert rep.delete(f"{R}/{r['id']}").status_code == 403


def test_a_routine_saved_after_its_deadline_is_still_given_today_due_by_end_of_day(app):
    owner, rep, mgr = _team(app)
    now = dt.datetime.now(IST)
    if now.hour < 2 or (now.hour, now.minute) >= (23, 58):  # deadline still ahead, or the day is over: nothing to check
        return
    made = _routine(owner, due_time="01:00")
    assert made["made_today"] == 2 and made["made_late"] is True
    eod = dt.datetime.combine(_today(), dt.time(23, 59), IST)
    for cl in (rep, mgr):
        (t,) = _mandatory(cl)
        assert dt.datetime.fromisoformat(t["due_at"]) == eod and t["outcome"] == "pending"
    # the daily hand-out itself still never gives a routine out after its deadline (a member who joins later gets it tomorrow)
    with app.app_context(), bypass_scope():
        ws = db.session.get(Workspace, _ws_id(owner))
        assert daily_plan.ensure_day(ws, force=True)["created"] == 0


def test_a_manager_added_next_to_the_owner_after_the_deadline_sees_it_today(app):
    """Kamal 2026-12-04: a mandatory task for the owner and a manager showed in the owner's plan but not the manager's."""
    owner, rep, mgr = _team(app)
    now = dt.datetime.now(IST)
    if now.hour < 2:
        return
    me = owner.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]
    if now.hour >= 22:
        return
    r = _routine(owner, due_time="22:00", assign_mode="people", user_ids=[me])  # the owner's own copy, given before the deadline
    assert len(_mandatory(owner)) == 1 and _mandatory(mgr) == []
    # later in the day: an earlier deadline (already passed) and the manager added
    ch = owner.patch(f"{R}/{r['id']}", json={"due_time": "01:00", "user_ids": [me, _user_id(mgr)]}).get_json()["data"]
    assert ch["made_today"] == 1 and ch["made_late"] is True and ch["today"]["total"] == 2
    (t,) = _mandatory(mgr)
    assert t["outcome"] == "pending" and t["assignee_id"] == _user_id(mgr)
    # the owner's own copy follows the deadline they set, as before; the manager's keeps its end-of-day one on later edits
    assert _mandatory(owner)[0]["outcome"] == "overdue"
    owner.patch(f"{R}/{r['id']}", json={"title": "Check 99acres"})
    (t,) = _mandatory(mgr)
    assert t["title"] == "Check 99acres" and t["outcome"] == "pending"


def test_changing_pausing_and_removing_a_routine_follows_through_today(app):
    owner, rep, mgr = _team(app)
    r = _routine(owner)
    t = _mandatory(rep)[0]
    out = owner.patch(f"{R}/{r['id']}", json={"title": "Spend 45 minutes on 99acres", "due_time": "23:58", "target_minutes": 45}).get_json()["data"]
    assert out["title"] == "Spend 45 minutes on 99acres" and out["target_minutes"] == 45
    t2 = _mandatory(rep)[0]
    assert t2["id"] == t["id"] and t2["title"] == "Spend 45 minutes on 99acres" and t2["target_minutes"] == 45
    assert dt.datetime.fromisoformat(t2["due_at"]).astimezone(IST).strftime("%H:%M") == "23:58"
    # the manager started theirs: it stays when the routine moves to sales reps only; the rep's untouched one stays too
    m = _mandatory(mgr)[0]
    mgr.post(f"/api/v1/tasks/{m['id']}/timer", json={"action": "start"})
    owner.patch(f"{R}/{r['id']}", json={"assign_mode": "roles", "role_keys": ["sales_rep"]})
    assert len(_mandatory(mgr)) == 1 and len(_mandatory(rep)) == 1
    # paused: today's untouched copies go; resumed: they come back
    assert owner.patch(f"{R}/{r['id']}", json={"active": False}).get_json()["data"]["next_on"] is None
    assert _mandatory(rep) == [] and len(_mandatory(mgr)) == 1
    owner.patch(f"{R}/{r['id']}", json={"active": True})
    assert len(_mandatory(rep)) == 1
    assert owner.delete(f"{R}/{r['id']}").status_code == 204
    assert _mandatory(rep) == [] and owner.get(R).get_json()["data"] == []


def _move_to_yesterday(app, task_id):
    with app.app_context(), bypass_scope():
        t = db.session.get(Task, task_id)
        t.routine_day = t.routine_day - dt.timedelta(days=1)
        t.due_at = t.due_at - dt.timedelta(days=1)
        t.created_at = t.created_at - dt.timedelta(days=1)
        db.session.commit()


def test_an_unfinished_mandatory_task_is_missed_when_its_day_ends(app):
    owner, rep, mgr = _team(app)
    _routine(owner)
    t = _mandatory(rep)[0]
    rep.post(f"/api/v1/tasks/{t['id']}/timer", json={"action": "start"})
    _move_to_yesterday(app, t["id"])
    with app.app_context(), bypass_scope():
        ws = db.session.get(Workspace, _ws_id(owner))
        r = daily_plan.ensure_day(ws, force=True)
        db.session.commit()
    assert r["missed"] == 1
    yesterday = (_today() - dt.timedelta(days=1)).isoformat()
    old = [x for x in _day(rep, date=yesterday) if x["id"] == t["id"]][0]
    assert old["status"] == "missed" and old["outcome"] == "missed" and old["running"] is False
    # it isn't open any more: not in the overdue list, and its person can't tick it off now
    assert t["id"] not in [x["id"] for x in rep.get("/api/v1/tasks", query_string={"assignee_id": "me", "view": "overdue"}).get_json()["data"]]
    assert rep.patch(f"/api/v1/tasks/{t['id']}", json={"status": "completed"}).get_json()["error"]["code"] == "mandatory_task"
    assert rep.get("/api/v1/tasks/summary?mine=true").get_json()["data"]["missed"] == 1
    # yesterday's report shows it missed
    rep_day = rep.get("/api/v1/plan/report", query_string={"from": yesterday, "to": yesterday}).get_json()["data"]
    assert rep_day["scope"] == "person" and rep_day["totals"]["missed"] == 1 and rep_day["totals"]["score"] == 0
    assert [x["id"] for x in rep_day["tasks"]] == [t["id"]]
    # the owner can still mark it done (it counts as late)
    d = owner.patch(f"/api/v1/tasks/{t['id']}", json={"status": "completed"}).get_json()["data"]
    assert d["outcome"] == "late" and d["late_seconds"] > 0


def test_custom_tasks_keep_time_too_and_are_labelled_own_or_assigned(app):
    owner, rep, mgr = _team(app)
    late_due = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()
    mine = rep.post("/api/v1/tasks", json={"title": "Visit Skyline site office", "due_at": late_due, "status": "in_progress"}).get_json()["data"]
    assert mine["source"] == "own" and mine["started_at"] and mine["running"] is True and mine["outcome"] == "overdue" and mine["late_seconds"] >= 3500
    given = owner.post("/api/v1/tasks", json={"title": "Send price list to Mehta", "assignee_id": _user_id(rep)}).get_json()["data"]
    assert given["source"] == "assigned" and given["created_by_name"] == "Asha Rao"
    done = rep.patch(f"/api/v1/tasks/{mine['id']}", json={"status": "completed"}).get_json()["data"]
    assert done["outcome"] == "late" and done["late_seconds"] >= 3500 and done["running"] is False
    # employees still manage their own tasks as before (a sales rep can't delete tasks by default)
    assert rep.patch(f"/api/v1/tasks/{given['id']}", json={"title": "Send price list to Mehta ji"}).status_code == 200
    board = _day(rep)
    assert {t["id"] for t in board} >= {mine["id"], given["id"]}  # done today, and no date (still open)


def test_daily_report_for_me_and_the_team(app):
    owner, rep, mgr = _team(app)
    _routine(owner)
    t = _mandatory(rep)[0]
    rep.patch(f"/api/v1/tasks/{t['id']}", json={"status": "completed"})
    late_due = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=30)).isoformat()
    if dt.datetime.fromisoformat(late_due).astimezone(IST).date() == _today():
        rep.post("/api/v1/tasks", json={"title": "Call Jasmine back", "due_at": late_due})  # overdue, still open
    me = rep.get("/api/v1/plan/report").get_json()
    assert me["data"]["scope"] == "person" and me["meta"]["can_view_team"] is False
    tot = me["data"]["totals"]
    assert tot["mandatory"] == 1 and tot["mandatory_done"] == 1 and tot["on_time"] >= 1
    # a rep can't look at the team or at someone else
    assert rep.get("/api/v1/plan/report", query_string={"user_id": _user_id(mgr)}).status_code == 403
    assert rep.get("/api/v1/plan/report/export").status_code == 403
    assert mgr.get("/api/v1/plan/report", query_string={"user_id": _user_id(rep)}).status_code == 403
    # the owner sees everyone, and can open one person
    team = owner.get("/api/v1/plan/report").get_json()["data"]
    assert team["scope"] == "team"
    people = {p["name"]: p for p in team["people"]}
    assert set(people) == {"Ravi", "Mona"}  # the owner had no tasks, so isn't listed
    assert people["Ravi"]["mandatory_done"] == 1 and people["Mona"]["mandatory"] == 1 and people["Mona"]["mandatory_done"] == 0
    assert people["Mona"]["attendance"] == "not_in"
    one = owner.get("/api/v1/plan/report", query_string={"user_id": _user_id(rep), "from": (_today() - dt.timedelta(days=6)).isoformat()}).get_json()["data"]
    assert one["user"]["name"] == "Ravi" and len(one["days"]) == 7 and one["day"] == _today().isoformat()
    assert t["id"] in [x["id"] for x in one["tasks"]]
    # a spreadsheet of the team's days
    r = owner.get("/api/v1/plan/report/export")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    rows = list(csv.DictReader(io.StringIO(r.get_data(as_text=True))))
    assert {x["Person"] for x in rows} == {"Ravi", "Mona"} and next(x for x in rows if x["Person"] == "Ravi")["Mandatory done"] == "1"
    assert owner.get("/api/v1/plan/report", query_string={"from": "2026-01-01", "to": "2026-12-31"}).status_code == 422


def test_the_background_job_hands_out_and_closes(app):
    owner, rep, mgr = _team(app)
    _routine(owner)
    t = _mandatory(rep)[0]
    _move_to_yesterday(app, t["id"])
    with app.app_context():
        from app.jobs.tasks import daily_plan as job

        out = job()
    assert out["missed"] >= 1 and out["failed"] == 0
    assert len(_mandatory(rep)) == 1  # today's is still there


def _done_notes(cl):
    return [n["title"] for n in cl.get("/api/v1/notifications").get_json()["data"] if n["type"] == "task_completed"]


def test_owner_hears_when_a_rep_or_manager_finishes_a_task(app):
    owner, rep, mgr = _team(app)
    due = dt.datetime.now(dt.timezone.utc).isoformat()
    ids = [rep.post("/api/v1/tasks", json={"title": f"Call back {i}", "due_at": due}).get_json()["data"]["id"] for i in range(3)]
    for i in ids[:2]:
        assert rep.patch(f"/api/v1/tasks/{i}", json={"status": "completed"}).status_code == 200
    m = mgr.post("/api/v1/tasks", json={"title": "Team review", "due_at": due}).get_json()["data"]["id"]
    assert mgr.patch(f"/api/v1/tasks/{m}", json={"status": "completed"}).status_code == 200
    notes = _done_notes(owner)
    assert "Ravi (Sales Representative) has completed their 1st task today" in notes
    assert "Ravi (Sales Representative) has completed their 2nd task today" in notes
    assert "Mona (Manager) has completed their 1st task today" in notes
    # the owner finishing their own task, or ticking off someone else's, tells nobody; neither does reopening
    own = owner.post("/api/v1/tasks", json={"title": "Owner task", "due_at": due}).get_json()["data"]["id"]
    owner.patch(f"/api/v1/tasks/{own}", json={"status": "completed"})
    owner.patch(f"/api/v1/tasks/{ids[2]}", json={"status": "completed"})
    rep.patch(f"/api/v1/tasks/{ids[0]}", json={"status": "todo"})
    assert len(_done_notes(owner)) == 3
    assert _done_notes(rep) == [] and _done_notes(mgr) == []


def test_opening_99acres_ticks_a_managers_mandatory_99acres_task(app):
    """Feature 79: a manager's daily 99acres check ticks itself when they press Open on it."""
    owner, rep, mgr = _team(app)
    _routine(owner, title="Managers: open and check 99acres", target_minutes=None, assign_mode="roles", role_keys=["manager"])
    _routine(owner, title="Spend 30 minutes on 99acres", target_minutes=30)
    _routine(owner, title="Follow up today's leads", target_minutes=None, link="/app/leads")
    tasks = {t["title"]: t for t in _mandatory(mgr)}
    check, timed, leads = tasks["Managers: open and check 99acres"], tasks["Spend 30 minutes on 99acres"], tasks["Follow up today's leads"]
    assert "Managers: open and check 99acres" not in {t["title"] for t in _mandatory(rep)}

    # someone else can't tick it for them, and it stays open
    r = owner.post(f"/api/v1/tasks/{check['id']}/opened")
    assert r.status_code == 200 and r.get_json()["data"]["ticked"] is None and r.get_json()["data"]["status"] == "todo"

    # no minutes to spend: opening 99acres is the job, so it's done
    r = mgr.post(f"/api/v1/tasks/{check['id']}/opened")
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["ticked"] == "done" and d["status"] == "completed" and d["completed_at"]
    # pressing it again changes nothing
    assert mgr.post(f"/api/v1/tasks/{check['id']}/opened").get_json()["data"]["ticked"] is None

    # minutes to spend: the clock starts, and they press Done after. Checked in, it also counts as Open 99acres on attendance.
    assert mgr.post("/api/v1/attendance/check-in", json={"mode": "office"}).status_code == 200
    d = mgr.post(f"/api/v1/tasks/{timed['id']}/opened").get_json()["data"]
    assert d["ticked"] == "started" and d["status"] == "in_progress" and d["running"] is True
    assert mgr.get("/api/v1/attendance/today").get_json()["data"]["today"]["portal_opened_at"]

    # any other link: nothing happens
    d = mgr.post(f"/api/v1/tasks/{leads['id']}/opened").get_json()["data"]
    assert d["ticked"] is None and d["status"] == "todo"

    # the owner hears about it like any finished task
    assert any("has completed their" in n for n in _done_notes(owner))


def test_the_workspaces_own_99acres_page_counts_too(app):
    owner, _rep, mgr = _team(app)
    with app.app_context():
        ws = db.session.get(Workspace, _ws_id(owner))
        assert daily_plan.portal_link(ws, "https://www.99acres.com/do/seller/dashboard")
        assert daily_plan.portal_link(ws, "https://my.99acres.com/x")
        assert not daily_plan.portal_link(ws, "https://example.com/99acres.com")
        assert not daily_plan.portal_link(ws, "/app/leads")
        assert not daily_plan.portal_link(ws, None)

"""Training workspace: a practice copy with dummy data per person, practice tasks checked against what they did there, points,
badges and a timeline, nothing ever sent out, and the whole thing deleted when they finish."""
import datetime as dt
import time
from unittest import mock

from sqlalchemy import text

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Call, EmailLog, Lead, TrainingEvent, Unit, UserSession, WhatsAppMessage, Workspace, WorkspaceMember
from app.models.base import utcnow
from app.services import calling, sandbox, training
from tests.conftest import Client, signup
from tests.test_phone_privacy import _member
from tests.test_training import _pass

ME = "/api/v1/training/me"


def _start(cl):
    r = cl.post("/api/v1/training/practice/start")
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _rows(app, model, wid):
    with app.app_context(), bypass_scope():
        return db.session.query(model).filter(model.workspace_id == wid).all()


def _cleanup(app):
    with app.app_context():
        return sandbox.cleanup()


def _do_every_mission(rep):
    leads = rep.get("/api/v1/leads?per_page=50").get_json()["data"]
    divya = next(ld for ld in leads if ld["first_name"] == "Divya")
    aman = next(ld for ld in leads if ld["first_name"] == "Aman")
    assert rep.post("/api/v1/leads", json={"first_name": "Practice", "last_name": "Buyer", "phone": "+91 55500 99999"}).status_code == 201
    assert rep.patch(f"/api/v1/leads/{aman['id']}", json={"status": "contacted", "next_follow_up_at": (utcnow() + dt.timedelta(days=2)).isoformat()}).status_code == 200
    assert rep.post("/api/v1/calling/call", json={"lead_id": aman["id"]}).status_code == 201
    r = rep.post("/api/v1/whatsapp/send", json={"lead_id": aman["id"], "text": "Hello from practice"})
    assert r.status_code == 201, r.get_json()
    unit = next(u for u in rep.get("/api/v1/units?per_page=100").get_json()["data"] if u["status"] == "for_sale")
    assert rep.post(f"/api/v1/units/{unit['id']}/status", json={"status": "on_hold", "hold_hours": 24}).status_code == 200
    task = rep.get("/api/v1/tasks?per_page=20").get_json()["data"][0]
    assert rep.patch(f"/api/v1/tasks/{task['id']}", json={"status": "completed"}).status_code == 200
    r = rep.post(f"/api/v1/leads/{divya['id']}/convert", json={"create_deal": False})
    assert r.status_code in (200, 201), r.get_json()


def test_rep_trains_in_their_own_workspace_and_it_is_deleted(app):
    owner, _ = signup(app)
    real = owner.post("/api/v1/leads", json={"first_name": "Real", "last_name": "Customer", "phone": "+91 98765 43210"}).get_json()["data"]
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    home = rep.get("/api/v1/auth/me").get_json()["data"]["workspace"]["id"]

    me = rep.get(ME).get_json()["data"]
    assert me["pending"] and me["practice"]["on"] and not me["practice"]["inside"] and me["practice"]["workspace"] is None
    assert len(me["missions"]) == len(training.MISSIONS) and me["steps"] == {"done": 0, "total": 4 + len(training.MISSIONS)}

    d = _start(rep)
    assert d["made"] and d["me"]["practice"]["inside"]
    who = rep.get("/api/v1/auth/me").get_json()["data"]
    box = who["workspace"]["id"]
    assert box != home and who["workspace"]["sandbox_of"] == home
    assert [w["workspace_id"] for w in who["workspaces"]] == [home]  # never listed in the switcher
    assert "integrations.manage" not in who["permissions"] and "data.export" not in who["permissions"]

    # only dummy data in there, given to them; the company's lead isn't visible, and the company can't see the dummy leads
    leads = rep.get("/api/v1/leads?per_page=50").get_json()["data"]
    assert len(leads) == len(sandbox.LEADS) and real["id"] not in {x["id"] for x in leads}
    assert all(x["phone"].endswith(x["phone"][-2:]) for x in leads)
    assert rep.get(f"/api/v1/leads/{real['id']}").status_code == 404
    assert {x["first_name"] for x in owner.get("/api/v1/leads?per_page=50").get_json()["data"]} == {"Real"}
    assert len(rep.get("/api/v1/projects").get_json()["data"]) == 2

    # starting again (another tab) gives the same one
    assert _start(rep)["workspace_id"] == box

    # tutorials passed inside still count in the company's workspace
    for t in training.DEFAULT_TUTORIALS:
        _pass(rep, t)
    me = rep.get(ME).get_json()["data"]
    assert me["done"] == 4 and me["pending"]  # practice tasks still to do
    assert rep.post("/api/v1/training/practice/finish").status_code == 409

    with mock.patch("app.services.calling.PRACTICE_RING", dt.timedelta(0)), mock.patch("app.services.calling.PRACTICE_TALK", dt.timedelta(0)):
        _do_every_mission(rep)
        me = rep.get(ME).get_json()["data"]
        assert rep.get("/api/v1/calling/active").get_json()["data"] == []  # the practice call ended by itself
    assert all(m["done_at"] for m in me["missions"]), [m["id"] for m in me["missions"] if not m["done_at"]]
    assert {n["kind"] for n in me["new"]} >= {"mission_done", "badge"} and not me["pending"] and me["practice"]["can_finish"]
    assert rep.get(ME).get_json()["data"]["new"] == []  # each task is counted once

    f = rep.post("/api/v1/training/practice/finish")
    assert f.status_code == 200, f.get_json()
    out = f.get_json()["data"]
    assert out["deleted"] and out["me"]["finished_at"] and not out["me"]["practice"]["inside"]
    badges = {b["id"] for b in out["me"]["game"]["badges"] if b["earned_at"]}
    assert badges == {"first_steps", "sharp_mind", "hands_on", "perfect", "quick", "graduate"}
    assert out["me"]["game"]["level"]["name"] == "Star" and out["me"]["game"]["streak"] == 1
    # every step is on the timeline, and the points add up
    pts = 4 * 50 + sum(m["points"] for m in training.MISSIONS) + training.FINISH_POINTS + 6 * training.BADGE_POINTS
    assert out["me"]["game"]["points"] == pts

    # gone: the workspace, every row in it, and the session is home again
    assert rep.get("/api/v1/auth/me").get_json()["data"]["workspace"]["id"] == home
    with app.app_context(), bypass_scope():
        assert db.session.get(Workspace, box) is None
        for model in (Lead, Unit, Call, WhatsAppMessage, WorkspaceMember):
            assert db.session.query(model).filter(model.workspace_id == box).count() == 0
        assert db.session.query(Lead).filter(Lead.first_name == "Real").count() == 1  # the company's data untouched
    assert owner.get(f"/api/v1/leads/{real['id']}").status_code == 200  # still the company's
    assert rep.get(f"/api/v1/leads/{real['id']}").status_code == 404  # and still assigned to the owner, not to the rep who trained

    # deleting twice is harmless
    again = rep.post("/api/v1/training/practice/finish")
    assert again.status_code == 200 and again.get_json()["data"]["deleted"] is False

    tl = owner.get(f"/api/v1/training/team/{who['user']['id']}/timeline").get_json()["data"]
    kinds = [e["kind"] for e in tl]
    assert kinds[0] == "workspace_deleted" and kinds[-1] == "workspace_opened" and kinds.count("mission_done") == len(training.MISSIONS)
    assert "finished" in kinds and kinds.count("quiz_passed") == 4 and all(e["title"] for e in tl)
    row = next(r for r in owner.get("/api/v1/training/settings").get_json()["data"]["team"] if r["email"] == "ravi@acme.io")
    assert row["status"] == "done" and row["percent"] == 100 and row["points"] == pts and row["practice"] is None and row["badges"] == 6


def test_nothing_leaves_a_training_workspace(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    _start(rep)
    box = rep.get("/api/v1/auth/me").get_json()["data"]["workspace"]["id"]
    lead = rep.get("/api/v1/leads?per_page=50").get_json()["data"][0]
    with mock.patch("httpx.post") as post, mock.patch("app.services.email.get_provider") as provider, mock.patch("smtplib.SMTP") as smtp:
        conv = rep.get(f"/api/v1/whatsapp/conversation?lead_id={lead['id']}").get_json()["data"]
        assert conv["connected"] and conv["practice"] and conv["window_open"]
        assert rep.post("/api/v1/whatsapp/send", json={"lead_id": lead["id"], "text": "hi"}).status_code == 201
        st = rep.get("/api/v1/calling/status").get_json()["data"]
        assert st["enabled"] and st["practice"]
        assert rep.post("/api/v1/calling/call", json={"lead_id": lead["id"]}).status_code == 201
        r = rep.post("/api/v1/emails/send", json={"to": [lead["email"]], "subject": "Brochure", "body": "Here it is", "lead_id": lead["id"]})
        assert r.status_code in (200, 201), r.get_json()
        assert r.get_json()["data"]["status"] == "sent" and r.get_json()["data"]["provider"] == "practice"
        post.assert_not_called(), provider.return_value.send.assert_not_called(), smtp.assert_not_called()
    assert all(m.wa_message_id.startswith("practice.") for m in _rows(app, WhatsAppMessage, box))
    assert all(c.provider == "practice" for c in _rows(app, Call, box) if c.provider)
    with app.app_context(), bypass_scope():
        assert db.session.query(EmailLog).filter(EmailLog.workspace_id == box).count() == 0
    # the settings that could connect real services are closed
    assert rep.put("/api/v1/training/settings", json={"enabled": False}).status_code == 403
    assert rep.post("/api/v1/auth/switch-workspace", json={"workspace_id": box}).status_code == 403


def test_leave_resume_and_abandoned_cleanup(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    _start(rep)
    box = rep.get("/api/v1/auth/me").get_json()["data"]["workspace"]["id"]
    rep.post("/api/v1/leads", json={"first_name": "Mine", "phone": "+91 55500 11111"})
    assert {n["ref"] for n in rep.get(ME).get_json()["data"]["new"]} == {"add_lead", "first_steps"}

    # leave for now: back home, the practice workspace stays
    r = rep.post("/api/v1/training/practice/leave")
    assert r.status_code == 200 and not r.get_json()["data"]["me"]["practice"]["inside"]
    assert rep.get("/api/v1/auth/me").get_json()["data"]["workspace"]["sandbox_of"] is None

    # signing in again lands on the company; starting resumes the same workspace with their lead still there
    again = Client(app)
    assert again.post("/api/v1/auth/login", json={"email": "ravi@acme.io", "password": "Member#Pass123"}).status_code == 200
    assert again.get("/api/v1/auth/me").get_json()["data"]["workspace"]["sandbox_of"] is None
    d = _start(again)
    assert d["workspace_id"] == box and not d["made"]
    assert "Mine" in {x["first_name"] for x in again.get("/api/v1/leads?per_page=50").get_json()["data"]}

    # finished on one device: the other device's session follows home instead of breaking
    for t in training.DEFAULT_TUTORIALS:
        _pass(again, t)
    owner.put("/api/v1/training/settings", json={"missions": ["add_lead"]})
    assert again.post("/api/v1/training/practice/finish").get_json()["data"]["deleted"]
    assert rep.get("/api/v1/auth/me").status_code == 200

    # abandoned: idle for a month, or practice switched off, or they left the company -> cleared by the daily job, progress kept
    rep2 = _member(app, owner, "sales_rep", "sita@acme.io")
    rep3 = _member(app, owner, "sales_rep", "gita@acme.io")
    _start(rep2), _start(rep3)
    with app.app_context(), bypass_scope():
        boxes = db.session.query(Workspace).filter(Workspace.sandbox_of.isnot(None)).all()
        assert len(boxes) == 2
        old = next(b for b in boxes if b.owner.email == "sita@acme.io")
        old.last_activity_at = utcnow() - dt.timedelta(days=40)
        gita = next(b for b in boxes if b.owner.email == "gita@acme.io").owner_id
        home = old.sandbox_of
        db.session.query(WorkspaceMember).filter_by(workspace_id=home, user_id=gita).update({"status": "disabled"})
        db.session.commit()
    assert _cleanup(app) == {"left": 1, "not_needed": 0, "idle": 1}
    with app.app_context(), bypass_scope():
        assert db.session.query(Workspace).filter(Workspace.sandbox_of.isnot(None)).count() == 0
        assert db.session.query(TrainingEvent).filter_by(kind="workspace_deleted").count() >= 2
    assert _cleanup(app) == {"left": 0, "not_needed": 0, "idle": 0}  # running again finds nothing
    assert rep2.get("/api/v1/auth/me").get_json()["data"]["workspace"]["sandbox_of"] is None  # session went home

    # owner switches practice off: open ones are cleared, and people train on tutorials alone again
    _start(rep2)
    owner.put("/api/v1/training/settings", json={"practice": False})
    assert _cleanup(app)["not_needed"] == 1
    me = rep2.get(ME).get_json()["data"]
    assert me["missions"] == [] and me["practice"]["on"] is False
    assert rep2.post("/api/v1/training/practice/start").status_code == 409


def test_company_deleted_takes_training_workspaces_with_it(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    _start(rep)
    with app.app_context(), bypass_scope():
        home = db.session.query(Workspace).filter(Workspace.sandbox_of.is_(None)).one().id
        db.session.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": home})
        db.session.commit()
        assert db.session.query(Workspace).count() == 0


def test_owner_can_preview_and_choose_practice_tasks(app):
    owner, _ = signup(app)
    s = owner.put("/api/v1/training/settings", json={"missions": ["convert", "add_lead", "nope"]})
    assert s.status_code == 400
    s = owner.put("/api/v1/training/settings", json={"missions": ["convert", "add_lead"]}).get_json()["data"]["settings"]
    assert s["missions"] == ["add_lead", "convert"] and s["practice"] is True
    assert len(owner.get("/api/v1/training/settings").get_json()["data"]["missions"]) == len(training.MISSIONS)

    viewer = _member(app, owner, "viewer", "vik@acme.io")
    owner.put("/api/v1/training/settings", json={"roles": ["viewer"]})
    assert viewer.get(ME).get_json()["data"]["missions"] == []  # a viewer can't add or convert leads at work either

    # the owner can look around a practice workspace too, without owner powers, and leave it any time
    d = _start(owner)
    who = owner.get("/api/v1/auth/me").get_json()["data"]
    assert who["workspace"]["sandbox_of"] and "billing.manage" not in who["permissions"] and "leads.create" in who["permissions"]
    assert owner.get("/api/v1/training/settings").status_code == 403
    assert owner.post("/api/v1/training/practice/finish").get_json()["data"]["deleted"]
    assert d["me"]["required"] is False


def test_many_people_start_at_once_and_cleanup_is_quick(app):
    """Scale check: 40 reps opening their training workspace, then all of them deleted."""
    owner, _ = signup(app)
    with app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one()
        from app.models import User
        from app.services.workspaces import system_role

        role = system_role("sales_rep")
        users = []
        for i in range(40):
            u = User(email=f"rep{i}@acme.io", name=f"Rep {i}", email_verified_at=utcnow())
            db.session.add(u)
            users.append(u)
        db.session.flush()
        members = [WorkspaceMember(workspace_id=ws.id, user_id=u.id, role_id=role.id) for u in users]
        db.session.add_all(members)
        db.session.commit()
        t0 = time.perf_counter()
        for u, m in zip(users, members):
            sandbox.create(ws, u, m)
        db.session.commit()
        made = time.perf_counter() - t0
        rows = db.session.execute(text("SELECT count(*) FROM units WHERE workspace_id IN (SELECT id FROM workspaces WHERE sandbox_of IS NOT NULL)")).scalar()
        assert rows == 40 * (28 + 12)
        boxes = db.session.query(Workspace).filter(Workspace.sandbox_of == ws.id).all()
        t0 = time.perf_counter()
        for b in boxes:
            sandbox.delete(b)
        db.session.commit()
        gone = time.perf_counter() - t0
        assert db.session.query(Workspace).filter(Workspace.sandbox_of.isnot(None)).count() == 0
        assert db.session.execute(text("SELECT count(*) FROM leads")).scalar() == 0
    print(f"\n40 training workspaces: made in {made:.2f}s ({made / 40 * 1000:.0f} ms each), deleted in {gone:.2f}s ({gone / 40 * 1000:.0f} ms each)")
    assert made / 40 < 1.0 and gone / 40 < 1.0

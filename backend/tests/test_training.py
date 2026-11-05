"""Training: the tour, the tutorials (built from the Help guide), the owner's choice of what the team must finish, and progress."""
import datetime as dt

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Notification, WorkspaceMember
from app.services import help_guide, training
from tests.conftest import signup
from tests.test_phone_privacy import _member


def _right(tid):
    return [q["answer"] for q in training.BY_ID[tid]["quiz"]]


def _pass(cl, tid):
    r = cl.post(f"/api/v1/training/tutorials/{tid}/check", json={"answers": _right(tid)})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def test_library_is_built_from_the_guide():
    arts = {a["id"] for a in help_guide.ARTICLES}
    assert len(training.TUTORIALS) == len(training.BY_ID) >= 8
    for t in training.TUTORIALS:
        assert t["articles"] and set(t["articles"]) <= arts, t["id"]
        assert 2 <= len(t["quiz"]) <= 3 and all(0 <= q["answer"] < len(q["options"]) for q in t["quiz"]), t["id"]
    assert set(training.DEFAULT_TUTORIALS) <= set(training.BY_ID)
    lib = training.library()
    assert all("answer" not in q and "why" not in q for t in lib for q in t["quiz"])  # answers never leave the server
    assert lib[0]["lessons"][0]["steps"]


def test_new_rep_must_finish_and_owner_tracks_it(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    manager = _member(app, owner, "manager", "meena@acme.io")
    owner.put("/api/v1/training/settings", json={"practice": False})  # tutorials only; the training workspace is in test_training_sandbox.py

    me = rep.get("/api/v1/training/me").get_json()["data"]
    assert me["required"] and me["pending"] and me["mode"] == "gate" and me["assigned"] == training.DEFAULT_TUTORIALS and me["done"] == 0
    assert me["tour"]["auto"] is False  # the tour comes inside the first tutorial instead
    assert manager.get("/api/v1/training/me").get_json()["data"]["required"] is False  # only sales reps by default
    assert owner.get("/api/v1/training/me").get_json()["data"]["required"] is False

    rep.post("/api/v1/training/tutorials/basics/start")
    wrong = rep.post("/api/v1/training/tutorials/basics/check", json={"answers": [2, 2]}).get_json()["data"]
    assert wrong["passed"] is False and not any(r["correct"] for r in wrong["results"]) and wrong["results"][0]["why"]
    assert rep.post("/api/v1/training/tutorials/basics/check", json={"answers": [0]}).status_code == 400
    d = _pass(rep, "basics")
    assert d["passed"] and d["completed_at"] and d["me"]["done"] == 1

    rows = {r["email"]: r for r in owner.get("/api/v1/training/settings").get_json()["data"]["team"]}
    assert rows["ravi@acme.io"]["status"] == "in_progress" and rows["ravi@acme.io"]["percent"] == 25
    assert rows["ravi@acme.io"]["tutorials"]["basics"]["attempts"] == 2 and rows["ravi@acme.io"]["tutorials"]["basics"]["score"] == 50
    assert rows["meena@acme.io"]["status"] == "not_required" and rows["meena@acme.io"]["not_asked"] == "role"

    for t in training.DEFAULT_TUTORIALS[1:]:
        _pass(rep, t)
    me = rep.get("/api/v1/training/me").get_json()["data"]
    assert me["pending"] is False and me["done"] == me["total"] == 4
    row = next(r for r in owner.get("/api/v1/training/settings").get_json()["data"]["team"] if r["email"] == "ravi@acme.io")
    assert row["status"] == "done" and row["percent"] == 100 and row["completed_at"]

    # a new tutorial given later is pending again
    owner.put("/api/v1/training/settings", json={"tutorials": [*training.DEFAULT_TUTORIALS, "attendance"]})
    me = rep.get("/api/v1/training/me").get_json()["data"]
    assert me["pending"] and me["total"] == 5 and me["done"] == 4


def test_only_the_owner_runs_training(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    admin = _member(app, owner, "admin", "adi@acme.io")
    for cl in (rep, admin):
        assert cl.get("/api/v1/training/settings").status_code == 403
        assert cl.put("/api/v1/training/settings", json={"enabled": False}).status_code == 403
    rep_id = next(r["user_id"] for r in owner.get("/api/v1/training/settings").get_json()["data"]["team"] if r["email"] == "ravi@acme.io")
    assert admin.post(f"/api/v1/training/team/{rep_id}/remind").status_code == 403

    assert owner.put("/api/v1/training/settings", json={"tutorials": ["nope"]}).status_code == 400
    assert owner.put("/api/v1/training/settings", json={"mode": "maybe"}).status_code == 422
    s = owner.put("/api/v1/training/settings", json={"tutorials": ["calls", "basics"], "roles": ["sales_rep", "manager", "owner"], "mode": "remind"}).get_json()["data"]["settings"]
    assert s["tutorials"] == ["basics", "calls"] and s["roles"] == ["manager", "sales_rep"] and s["mode"] == "remind"

    owner.put("/api/v1/training/settings", json={"enabled": False})
    assert rep.get("/api/v1/training/me").get_json()["data"]["required"] is False
    assert rep.get("/api/v1/training/library").status_code == 200  # anyone can still take them


def test_remind_and_existing_team(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    team = owner.get("/api/v1/training/settings").get_json()["data"]["team"]
    rep_id = team[0]["user_id"]
    r = owner.post(f"/api/v1/training/team/{rep_id}/remind")
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["team"][0]["nudged_at"]
    assert owner.post(f"/api/v1/training/team/{rep_id}/remind").status_code == 400  # once an hour
    with app.app_context(), bypass_scope():
        n = db.session.query(Notification).filter_by(type="training").one()
        assert n.link == "/app/training" and "4 tutorials left" in n.body

        # someone who was on the team before training started isn't asked, until the owner says everyone
        m = db.session.query(WorkspaceMember).filter_by(user_id=n.user_id).one()
        m.created_at = training.STARTED - dt.timedelta(days=30)
        db.session.commit()
    assert rep.get("/api/v1/training/me").get_json()["data"]["required"] is False
    assert owner.get("/api/v1/training/settings").get_json()["data"]["team"][0]["not_asked"] == "existing"
    owner.put("/api/v1/training/settings", json={"everyone": True})
    assert rep.get("/api/v1/training/me").get_json()["data"]["required"] is True


def test_tour_once_for_new_people(app):
    owner, _ = signup(app)
    manager = _member(app, owner, "manager", "meena@acme.io")
    d = manager.get("/api/v1/training/me").get_json()["data"]
    assert d["tour"]["auto"] is True and d["tour"]["done_at"] is None
    d = manager.post("/api/v1/training/tour", json={"done": True}).get_json()["data"]
    assert d["tour"]["auto"] is False and d["tour"]["done_at"]
    assert owner.get("/api/v1/training/me").get_json()["data"]["tour"]["auto"] is False  # owners finish onboarding instead

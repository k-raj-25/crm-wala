import uuid

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Lead
from tests.conftest import signup
from tests.test_phone_privacy import _member


def _won_stage(cl):
    p = cl.get("/api/v1/pipelines").get_json()["data"][0]
    stages = p["stages"]
    return next(s for s in stages if s["kind"] == "won")["id"], next(s for s in stages if s["kind"] == "open")["id"]


def _deal(cl, name="Skyline 1203", value=4_500_000, owner_id=None):
    body = {"name": name, "value": value}
    if owner_id:
        body["owner_id"] = owner_id
    return cl.post("/api/v1/deals", json=body).get_json()["data"]


def _move(cl, deal_id, stage_id):
    r = cl.post(f"/api/v1/deals/{deal_id}/move", json={"stage_id": stage_id})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _uid(cl):
    return cl.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]


def test_won_deal_celebrates_once_with_first_sale_badge_and_target(app):
    owner, _ = signup(app)
    assert owner.put("/api/v1/motivation/settings", json={"target_value": 10_000_000}).status_code == 200
    won, open_ = _won_stage(owner)
    d = _deal(owner)
    r = _move(owner, d["id"], won)
    c = r["celebration"]
    assert c["value"] == 4_500_000 and c["mine"] is True
    assert c["lines"][0] == "Your first sale in the CRM!"
    assert any("45% of the" in line and "to go" in line for line in c["lines"])
    assert [b["key"] for b in c["badges"]] == ["first_sale"]
    # reopened and won again: no second celebration
    assert "celebration" not in _move(owner, d["id"], open_)
    assert _move(owner, d["id"], won)["celebration"] is None
    # a second deal crosses the target and is the second sale, not the first of the day
    d2 = _deal(owner, "Skyline 1504", 6_000_000)
    c2 = _move(owner, d2["id"], won)["celebration"]
    assert not any("first" in line.lower() for line in c2["lines"])
    assert any("target reached: 105%" in line for line in c2["lines"])
    m = owner.get("/api/v1/motivation/my-month").get_json()["data"]
    assert m["deals"] == 2 and m["value"] == 10_500_000 and m["value_pct"] == 105 and m["rank"] == 1
    assert m["earned"] == 2 and m["next_badge"]["key"] == "high_five"  # first sale + crore club
    assert m["streak"] == 1


def test_switches_company_and_personal(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    assert rep.put("/api/v1/motivation/settings", json={"sound": False}).status_code == 403
    me = rep.get("/api/v1/auth/me").get_json()["data"]["workspace"]["motivation"]
    assert me == {"celebrate": True, "sound": True, "team_wins": True}
    rep.put("/api/v1/motivation/me", json={"sound": False})
    assert rep.get("/api/v1/motivation/settings").get_json()["data"]["effective"]["sound"] is False
    # the company turning celebrations off wins over a personal on
    rep.put("/api/v1/motivation/me", json={"celebrate": True})
    owner.put("/api/v1/motivation/settings", json={"celebrate": False})
    assert rep.get("/api/v1/motivation/settings").get_json()["data"]["effective"]["celebrate"] is False
    # back to the company's choice
    rep.put("/api/v1/motivation/me", json={"sound": None})
    owner.put("/api/v1/motivation/settings", json={"celebrate": True})
    assert rep.get("/api/v1/motivation/settings").get_json()["data"]["effective"] == {"celebrate": True, "sound": True, "team_wins": True}


def test_team_wins_leaderboard_and_per_person_targets(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    rep_id = _uid(rep)
    owner.put("/api/v1/motivation/settings", json={"targets": {rep_id: {"value": 2_000_000, "deals": 0}}})
    won, _ = _won_stage(owner)
    d = _deal(rep, "Rep deal", 1_000_000)
    c = _move(owner, d["id"], won)["celebration"]  # the manager marks the rep's deal won
    assert c["mine"] is False and c["owner"]["name"] == "Rep" and c["lines"][0] == "Rep's first sale in the CRM!"
    # the rep didn't mark it, so they get the team pop-up; the owner who did doesn't
    items = rep.get("/api/v1/motivation/team-wins").get_json()["data"]["items"]
    assert items == []  # it's the rep's own deal
    other = _member(app, owner, "sales_rep", "other@acme.io")
    items = other.get("/api/v1/motivation/team-wins").get_json()["data"]["items"]
    assert [(i["name"], i["owner"]["name"]) for i in items] == [("Rep deal", "Rep")]
    assert owner.get("/api/v1/motivation/team-wins").get_json()["data"]["items"] == []
    later = other.get(f"/api/v1/motivation/team-wins?since={items[0]['at']}").get_json()["data"]["items"]
    assert later == []
    other.put("/api/v1/motivation/me", json={"team_wins": False})
    assert other.get("/api/v1/motivation/team-wins").get_json()["data"] == {"items": [], "enabled": False}
    # leads the rep is working on: two open (one hot), one lost
    ids = [rep.post("/api/v1/leads", json={"first_name": n}).get_json()["data"]["id"] for n in ("Asha", "Bina", "Chetan")]
    rep.patch(f"/api/v1/leads/{ids[2]}", json={"status": "lost"})
    with app.app_context(), bypass_scope():
        db.session.get(Lead, uuid.UUID(ids[0])).score = 85
        db.session.commit()
    board = other.get("/api/v1/motivation/leaderboard").get_json()["data"]
    rows = [(r["user"]["name"], r["closed"], r["active_leads"], r["hot_leads"]) for r in board["rows"]]
    assert rows[0] == ("Rep", 1, 2, 1)
    # no money for teammates to see
    assert all("value" not in r and "value_pct" not in r for r in board["rows"]) and "value" not in board["team"]
    owner.put("/api/v1/motivation/settings", json={"leaderboard": False})
    assert other.get("/api/v1/motivation/leaderboard").status_code == 403
    assert owner.get("/api/v1/motivation/leaderboard").status_code == 200
    # removing a person's own target falls back to the team target
    owner.put("/api/v1/motivation/settings", json={"target_value": 5_000_000, "targets": {rep_id: None}})
    assert rep.get("/api/v1/motivation/my-month").get_json()["data"]["target"] == {"value": 5_000_000, "deals": 0}


def test_commission_earned_slabs_pipeline_and_privacy(app):
    owner, _ = signup(app)
    won, open_ = _won_stage(owner)
    # no rate: no commission block, and the celebration has no commission line
    assert owner.get("/api/v1/motivation/my-month").get_json()["data"]["commission"] is None
    r = owner.put("/api/v1/motivation/settings", json={"commission_rate": 1, "commission_slabs": [
        {"from": 10_000_000, "rate": 1.5}, {"from": 0, "rate": 9}, {"from": 20_000_000, "rate": 2}]})
    assert r.status_code == 200
    s = r.get_json()["data"]["settings"]
    assert s["commission_rate"] == 1 and s["commission_slabs"] == [{"from": 10_000_000, "rate": 1.5}, {"from": 20_000_000, "rate": 2}]

    d = _deal(owner, "Skyline 1203", 4_000_000)
    c = _move(owner, d["id"], won)["celebration"]
    assert c["lines"][-1] == "₹40,000 commission for you"
    _deal(owner, "Open one", 2_000_000)  # open deal, first stage chance
    m = owner.get("/api/v1/motivation/my-month").get_json()["data"]
    k = m["commission"]
    assert k["rate"] == 1 and k["earned"] == 40_000 and k["today"] == 40_000
    assert k["possible"] == 20_000 and k["open_deals"] == 1 and 0 <= k["likely"] <= 20_000
    assert k["next_slab"]["from"] == 10_000_000 and k["next_slab"]["gap"] == 6_000_000 and k["next_slab"]["bonus"] == 50_000
    assert k["per_deal"] == 40_000
    assert [w["name"] for w in m["wins"]] == ["Skyline 1203"]

    # crossing the slab lifts the whole month to 1.5%, and the celebration counts the jump
    d2 = _deal(owner, "Skyline 1504", 6_000_000)
    c2 = _move(owner, d2["id"], won)["celebration"]
    assert c2["lines"][-1] == "₹1.1 L commission for you"  # 1.5% of 1 Cr minus the 40,000 already earned
    k = owner.get("/api/v1/motivation/my-month").get_json()["data"]["commission"]
    assert k["rate"] == 1.5 and k["earned"] == 150_000 and k["next_slab"]["from"] == 20_000_000

    # the leaderboard still carries no money
    rows = owner.get("/api/v1/motivation/leaderboard").get_json()["data"]["rows"]
    assert all(set(x) == {"rank", "user", "closed", "active_leads", "hot_leads", "me"} for x in rows)


def test_rep_cannot_set_commission(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep2@acme.io")
    assert rep.put("/api/v1/motivation/settings", json={"commission_rate": 5}).status_code == 403
    assert rep.put("/api/v1/motivation/settings", json={"commission_rate": 99}).status_code == 403
    assert owner.put("/api/v1/motivation/settings", json={"commission_rate": 99}).status_code == 422

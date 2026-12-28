"""Home's sales funnel: every lead lands in the right place, and the list behind a number always holds exactly that many leads."""
import datetime as dt

from app.extensions import db
from app.models import Lead
from app.services import attendance
from tests.conftest import signup
from tests.test_attendance import _user_id
from tests.test_lead_visibility import _lead, _team

F = "/api/v1/dashboard/sales-funnel"


def _funnel(cl, qs=""):
    r = cl.get(F + qs)
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _list(cl, key, qs=""):
    r = cl.get(f"/api/v1/leads?per_page=100&funnel={key}{qs}")
    assert r.status_code == 200, r.get_json()
    return sorted(l["first_name"] for l in r.get_json()["data"])


def _deal(cl, lead, *stages):
    """Turns the lead into a client with a deal, then moves the deal through the named stages."""
    ids = {s["name"]: s["id"] for s in cl.get("/api/v1/pipelines").get_json()["data"][0]["stages"]}
    r = cl.post(f"/api/v1/leads/{lead['id']}/convert", json={"create_deal": True, "deal_value": 100, "stage_id": ids[stages[0]]})
    assert r.status_code == 200, r.get_json()
    for s in stages[1:]:
        r2 = cl.post(f"/api/v1/deals/{r.get_json()['data']['deal_id']}/move", json={"stage_id": ids[s]})
        assert r2.status_code == 200, r2.get_json()


def _build(owner):
    """One lead for each place in the funnel."""
    _lead(owner, "New")
    rang = _lead(owner, "NoAnswer")
    spoke = _lead(owner, "Spoke")
    for l, outcome in ((rang, "no_answer"), (spoke, "connected")):
        assert owner.post("/api/v1/calls", json={"lead_id": l["id"], "outcome": outcome, "status": "completed"}).status_code == 201
    _lead(owner, "HotTag", status="contacted", tags=["hot"])
    _lead(owner, "Dead", status="unqualified")
    visited = _lead(owner, "Visited", status="contacted")
    past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)
    assert owner.post("/api/v1/meetings", json={"title": "Visit", "kind": "site_visit", "lead_id": visited["id"], "starts_at": past.isoformat(),
                                                "ends_at": (past + dt.timedelta(hours=1)).isoformat()}).status_code == 201
    _deal(owner, _lead(owner, "Nego"), "Enquiry", "Negotiation")
    _deal(owner, _lead(owner, "Token"), "Token Paid")
    _deal(owner, _lead(owner, "Won", tags=["hot"]), "Enquiry", "Closed")
    _deal(owner, _lead(owner, "LostLate"), "Enquiry", "Negotiation", "Lost")


def test_every_lead_lands_in_its_stage_and_lists_match(app):
    owner, _ = signup(app)
    _build(owner)
    d = _funnel(owner)
    assert (d["total"], d["connected"], d["not_connected"]) == (10, 8, 2)
    assert _list(owner, "not_connected") == ["New", "NoAnswer"]
    assert _list(owner, "hot") == ["HotTag", "Won"]
    assert _list(owner, "potential.site_visit") == ["LostLate", "Nego", "Token", "Visited"]
    assert _list(owner, "potential.site_visit.now") == ["Visited"]
    assert _list(owner, "potential.negotiation") == ["LostLate", "Nego", "Token"]  # a lost deal counts for the stages it had passed
    assert _list(owner, "potential.negotiation.now") == ["Nego"]
    assert _list(owner, "potential.token_paid") == ["Token"]
    assert _list(owner, "hot.closed") == ["Won"]
    assert _list(owner, "potential.lost") == ["Dead", "LostLate"]
    # every number on the card is the length of the list it opens
    assert len(_list(owner, "all")) == d["total"] and len(_list(owner, "connected")) == d["connected"]
    for p in d["pipelines"]:
        counts = [s["count"] for s in p["stages"]]
        assert counts == sorted(counts, reverse=True) and counts[0] == p["total"] == len(_list(owner, p["key"]))
        assert len(_list(owner, f"{p['key']}.lost")) == p["lost"]
        for s in p["stages"]:
            assert len(_list(owner, f"{p['key']}.{s['key']}")) == s["count"], (p["key"], s)
            assert len(_list(owner, f"{p['key']}.{s['key']}.now")) == s["now"], (p["key"], s)
        assert sum(s["now"] for s in p["stages"]) + p["lost"] == p["total"]  # everyone is standing in exactly one place


def test_counts_follow_a_status_change_and_a_lost_hot_lead_stays_hot(app):
    owner, _ = signup(app)
    lead = _lead(owner, "Rich", email="r@acme.io", source="referral", budget_max=9000000, intent="buy", bhk="3 BHK", status="new")
    assert _funnel(owner)["not_connected"] == 1
    assert owner.patch(f"/api/v1/leads/{lead['id']}", json={"status": "qualified"}).status_code == 200
    with app.app_context():
        from app.core.tenant import bypass_scope

        with bypass_scope():
            db.session.get(Lead, lead["id"]).score = 72
            db.session.commit()
    assert _list(owner, "hot") == ["Rich"]
    r = owner.patch(f"/api/v1/leads/{lead['id']}", json={"status": "lost"}).get_json()["data"]
    assert r["score"] < 70 and _list(owner, "hot.lost") == (["Rich"] if r["score"] + 20 >= 70 else [])
    d = _funnel(owner)
    assert d["connected"] == 1 and sum(p["lost"] for p in d["pipelines"]) == 1


def test_dates_are_whole_days_in_the_workspace_time_zone(app):
    owner, _ = signup(app)
    old, late = _lead(owner, "Old"), _lead(owner, "Late")
    with app.app_context():
        from app.core.tenant import bypass_scope
        from app.models import Workspace

        with bypass_scope():
            ws = db.session.query(Workspace).first()
            today = attendance.today(ws)
            midnight = dt.datetime.combine(today, dt.time(), attendance.tz(ws))
            db.session.get(Lead, old["id"]).created_at = midnight - dt.timedelta(minutes=1)
            db.session.get(Lead, late["id"]).created_at = midnight + dt.timedelta(minutes=1)
            db.session.commit()
    d = _funnel(owner, "?range=today")
    assert d["total"] == 1 and d["from"] == d["to"] == today.isoformat()
    assert _list(owner, "all", f"&funnel_from={d['from']}&funnel_to={d['to']}") == ["Late"]
    y = (today - dt.timedelta(days=1)).isoformat()
    assert _funnel(owner, f"?from={y}&to={y}")["total"] == 1 and _funnel(owner, "?range=7d")["total"] == 2
    for bad in ("?range=year", "?from=yesterday", f"?from={today}&to={y}"):
        assert owner.get(F + bad).status_code == 400, bad
    for bad in ("warm", "hot.sold", "hot.lost.now", "hot.closed.now.x"):
        assert owner.get(f"/api/v1/leads?funnel={bad}").status_code == 400, bad


def test_only_the_owner_sees_the_team_and_starter_workspaces_do_not_have_it(app):
    owner, a, b, c, mgr, L = _team(app)
    assert _funnel(owner)["total"] == 8 and _funnel(owner, f"?scope=member&member_id={_user_id(a)}")["total"] == 2
    assert _funnel(a)["total"] == 2 and _list(a, "all", "&owner_id=me") == ["A1", "A2"]
    assert a.get(F + "?scope=team").status_code == 403


def test_needs_the_reports_pack(app):
    cl, _ = signup(app, starter=True)
    assert cl.get(F).status_code == 402

"""The Pipeline page: every lead stands in one place, dead leads stay apart, and the counts always match the cards."""
from tests.conftest import signup
from tests.test_attendance import _user_id
from tests.test_lead_visibility import _lead, _team
from tests.test_sales_funnel import _build, _deal, _funnel


def _page(cl, qs="pipeline=all"):
    r = cl.get(f"/api/v1/leads?per_page=100&{qs}")
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    return {l["first_name"]: l for l in j["data"]}, j["meta"]


def test_filters_stages_and_counts_match_the_cards(app):
    owner, _ = signup(app)
    _build(owner)
    cards, meta = _page(owner)
    assert {n: l["place"]["stage"] for n, l in cards.items()} == {
        "New": "not_connected", "NoAnswer": "not_connected", "Spoke": "follow_up", "HotTag": "follow_up", "Visited": "site_visit",
        "Nego": "negotiation", "Token": "token_paid", "Won": "closed"}
    assert cards["Visited"]["place"]["visited"] and not cards["Spoke"]["place"]["visited"]
    assert cards["Nego"]["place"]["deal"]["status"] == "open" and cards["New"]["place"]["deal"] is None
    assert meta["segments"] == {"all": 8, "connected": 6, "not_connected": 2, "potential": 4, "hot": 2, "dead": 2}
    for segment, n in meta["segments"].items():
        shown, m = _page(owner, f"pipeline={segment}")
        assert len(shown) == m["total"] == n, segment
        for s in m["stages"]:
            assert len(_page(owner, f"pipeline={segment}&stage={s['key']}")[0]) == s["now"], (segment, s)
        if m["stages"]:
            assert sum(s["now"] for s in m["stages"]) == n
        if segment != "dead":  # the board sends the same leads, all stages at once
            assert _page(owner, f"pipeline={segment}&board=1")[0] == shown
    # the same "reached" numbers as Home
    home = {p["key"]: p for p in _funnel(owner)["pipelines"]}
    for k in ("potential", "hot"):
        assert [s["reached"] for s in _page(owner, f"pipeline={k}")[1]["stages"]] == [s["count"] for s in home[k]["stages"]]
    # counts follow the search and the other filters
    assert _page(owner, "pipeline=all&q=Nego")[1]["segments"] == {"all": 1, "connected": 1, "not_connected": 0, "potential": 1, "hot": 0, "dead": 0}
    for bad in ("pipeline=warm", "pipeline=all&stage=sold"):
        assert owner.get(f"/api/v1/leads?{bad}").status_code == 400


def test_dead_leads_keep_their_reason_and_can_be_reopened(app):
    owner, _ = signup(app)
    a, b = _lead(owner, "Asha", status="qualified"), _lead(owner, "Bala")
    _deal(owner, b, "Negotiation")
    deal = _page(owner)[0]["Bala"]["place"]["deal"]
    stages = {s["name"]: s["id"] for s in owner.get("/api/v1/pipelines").get_json()["data"][0]["stages"]}
    assert owner.patch(f"/api/v1/leads/{a['id']}", json={"status": "lost", "lost_reason": "Budget too low"}).status_code == 200
    assert owner.post(f"/api/v1/deals/{deal['id']}/move", json={"stage_id": stages["Lost"], "lost_reason": "Bought elsewhere"}).status_code == 200
    assert _page(owner)[0] == {}
    dead, _ = _page(owner, "pipeline=dead")
    assert dead["Asha"]["lost_reason"] == "Budget too low" and dead["Bala"]["place"]["deal"]["lost_reason"] == "Bought elsewhere"
    assert owner.patch(f"/api/v1/leads/{a['id']}", json={"status": "contacted"}).get_json()["data"]["lost_reason"] is None
    assert owner.post(f"/api/v1/deals/{deal['id']}/move", json={"stage_id": stages["Enquiry"]}).status_code == 200
    assert {n: l["place"]["stage"] for n, l in _page(owner)[0].items()} == {"Asha": "follow_up", "Bala": "follow_up"}
    timeline = owner.get(f"/api/v1/timeline?lead_id={a['id']}").get_json()["data"]
    assert any(x.get("body") == "Budget too low" for x in timeline)


def test_a_rep_only_sees_and_counts_their_own_leads(app):
    owner, a, *_ = _team(app)
    cards, meta = _page(a)
    assert sorted(cards) == ["A1", "A2", "U1", "U2"] and meta["segments"]["all"] == 4


def test_overdue_first_and_search_by_phone(app):
    owner, a, *_ = _team(app)
    old = _lead(owner, "Late", next_follow_up_at="2026-01-02T10:00:00Z")
    _lead(owner, "Later", next_follow_up_at="2099-01-02T10:00:00Z")
    _lead(owner, "Gone", status="unqualified", next_follow_up_at="2025-01-02T10:00:00Z")
    names = [l["first_name"] for l in owner.get("/api/v1/leads?per_page=100&sort=overdue").get_json()["data"]]
    assert names[:2] == ["Late", "Later"] and names[-1] == "Gone"
    number = old["phone"]
    digits = number[-10:]
    for q in (digits, digits[:6], f"%2B91 {digits[:5]} {digits[5:]}"):
        assert "Late" in _page(owner, f"pipeline=all&q={q}")[0], q
    # a rep who can't see numbers finds a lead by its whole number, not by part of it
    mine = _lead(owner, "Mine", _user_id(a))["phone"][-10:]
    assert list(_page(a, f"pipeline=all&q={mine}")[0]) == ["Mine"] and _page(a, f"pipeline=all&q={mine[:7]}")[0] == {}


def test_the_board_caps_each_column_and_keeps_the_order(app, monkeypatch):
    owner, _ = signup(app)
    monkeypatch.setattr("app.api.v1.leads.PER_STAGE", 2)
    for i in range(3):
        _lead(owner, f"New{i}")
    _lead(owner, "Spoke", status="qualified")
    cards, meta = _page(owner, "pipeline=all&board=1&sort=-created_at")
    assert list(cards) == ["Spoke", "New2", "New1"] and meta["total"] == 4
    assert next(s["now"] for s in meta["stages"] if s["key"] == "not_connected") == 3
    assert list(_page(owner, "pipeline=all&board=1&stage=follow_up")[0]) == ["Spoke"]

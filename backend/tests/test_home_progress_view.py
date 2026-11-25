"""Home's Me / Team / one-person switch: only the owner may look beyond their own numbers, and the server enforces it."""
from tests.test_attendance import _user_id
from tests.test_lead_visibility import _lead, _team

D = "/api/v1/dashboard"


def _new_leads(cl, qs=""):
    return cl.get(f"{D}{qs}").get_json()["data"]["metrics"]["new_leads"]["value"]


def test_owner_sees_me_team_and_one_member(app):
    owner, a, b, c, mgr, L = _team(app)
    aid = _user_id(a)
    assert _new_leads(owner) == 8  # no choice made: the whole team
    assert _new_leads(owner, "?scope=team") == 8
    assert _new_leads(owner, "?scope=mine") == 1  # O1 is the owner's own
    r = owner.get(f"{D}?scope=member&member_id={aid}").get_json()["data"]
    assert r["metrics"]["new_leads"]["value"] == 2 and r["view"]["scope"] == "member" and r["view"]["member_id"] == aid
    assert owner.get(f"/api/v1/leads/next-actions?scope=member&member_id={aid}").status_code == 200
    assert owner.get(f"{D}?scope=member&member_id={_user_id(owner)}").get_json()["data"]["view"]["scope"] == "mine"


def test_everyone_else_only_gets_their_own_numbers(app):
    owner, a, b, c, mgr, L = _team(app)
    for cl in (a, mgr):  # a sales rep and a manager
        me = _user_id(cl)
        assert cl.get(D).get_json()["data"]["view"]["scope"] == "mine"  # no choice made: me
        assert cl.get(f"{D}?scope=mine").status_code == 200
        assert cl.get(f"{D}?scope=member&member_id={me}").status_code == 200  # themselves is fine
        for other in (f"?scope=team", f"?scope=member&member_id={_user_id(b)}", f"?scope=member&member_id={_user_id(owner)}"):
            assert cl.get(f"{D}{other}").status_code == 403, other
            assert cl.get(f"/api/v1/leads/next-actions{other}").status_code == 403, other
            assert cl.get(f"/api/v1/dashboard/focus{other}").status_code == 403, other
        assert cl.get("/api/v1/leads/next-actions").get_json()["data"]["can_team"] is False


def test_unknown_member_and_bad_scope(app):
    owner, *_ = _team(app)
    assert owner.get(f"{D}?scope=member&member_id=00000000-0000-0000-0000-000000000000").status_code == 404
    assert owner.get(f"{D}?scope=member").status_code == 400
    assert owner.get(f"{D}?scope=everyone").status_code == 400

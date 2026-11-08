from tests.conftest import signup
from tests.test_phone_privacy import _member


def _me(cl):
    return cl.get("/api/v1/auth/me").get_json()["data"]["workspace"]["appearance"]


def test_owner_sets_the_company_look_for_everyone(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    admin = _member(app, owner, "admin", "meera@acme.io")
    d = owner.get("/api/v1/appearance").get_json()["data"]
    assert d["company"]["look"] == "glass" and d["company"]["allow_personal"] is True and d["can_edit"] is True

    r = owner.put("/api/v1/appearance", json={"look": "simple", "text": "large", "contrast": "high", "bold": True, "motion": "reduced"})
    assert r.status_code == 200, r.get_json()
    eff = _me(rep)["effective"]
    assert eff == {**eff, "look": "simple", "text": "large", "contrast": "high", "bold": True, "motion": "reduced"}
    assert _me(rep)["can_edit"] is False

    # only the owner, not even an admin, can change it
    assert rep.put("/api/v1/appearance", json={"look": "glass"}).status_code == 403
    assert admin.put("/api/v1/appearance", json={"look": "glass"}).status_code == 403
    assert owner.put("/api/v1/appearance", json={"text": "huge"}).status_code == 422


def test_employee_changes_count_only_while_allowed(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    r = rep.put("/api/v1/appearance/me", json={"mode": "dark", "text": "xl"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["effective"]["text"] == "xl"
    # null goes back to the company's choice
    d = rep.put("/api/v1/appearance/me", json={"text": None}).get_json()["data"]
    assert d["mine"] == {"mode": "dark"} and d["effective"]["text"] == "normal"

    rep.put("/api/v1/appearance/me", json={"text": "xl"})
    owner.put("/api/v1/appearance", json={"allow_personal": False, "mode": "light"})
    d = _me(rep)
    # switched off: the rep's text size is set aside, but light or dark stays their own
    assert d["can_personalise"] is False and d["mine"] == {"mode": "dark"}
    assert d["effective"]["mode"] == "dark" and d["effective"]["text"] == "normal"
    assert rep.put("/api/v1/appearance/me", json={"text": "large"}).status_code == 403
    assert rep.put("/api/v1/appearance/me", json={"mode": "light", "text": "large"}).status_code == 403
    assert rep.put("/api/v1/appearance/me", json={"mode": "system"}).get_json()["data"]["effective"]["mode"] == "system"
    # going back to the company's choice: the owner's mode is where everyone starts
    assert rep.put("/api/v1/appearance/me", json={"mode": None}).get_json()["data"]["effective"]["mode"] == "light"
    rep.put("/api/v1/appearance/me", json={"mode": "dark"})
    # the owner can still change their own view
    assert owner.put("/api/v1/appearance/me", json={"mode": "dark"}).get_json()["data"]["effective"]["mode"] == "dark"

    # allowed again: the rep's earlier choice comes back
    owner.put("/api/v1/appearance", json={"allow_personal": True})
    assert _me(rep)["effective"]["mode"] == "dark" and _me(rep)["effective"]["text"] == "xl"
    assert rep.delete("/api/v1/appearance/me").get_json()["data"]["mine"] == {}


def test_company_colour_starts_from_the_owners_old_pick(app):
    owner, _ = signup(app)
    owner.patch("/api/v1/me/preferences", json={"accent": "teal"})
    assert owner.get("/api/v1/appearance").get_json()["data"]["company"]["accent"] == "teal"


def test_default_look_reaches_everyone_and_old_looks_still_work(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    # nothing changes for a company that has not chosen: still liquid glass
    assert _me(rep)["effective"]["look"] == "glass"
    r = owner.put("/api/v1/appearance", json={"look": "default"})
    assert r.status_code == 200, r.get_json()
    assert _me(rep)["effective"]["look"] == "default"
    # an employee may pick their own while the owner allows it, and go back to the company's look
    assert rep.put("/api/v1/appearance/me", json={"look": "simple"}).get_json()["data"]["effective"]["look"] == "simple"
    assert rep.put("/api/v1/appearance/me", json={"look": None}).get_json()["data"]["effective"]["look"] == "default"
    owner.put("/api/v1/appearance", json={"allow_personal": False})
    rep.put("/api/v1/appearance/me", json={"look": "glass"})
    assert _me(rep)["effective"]["look"] == "default"          # locked: the company look wins
    # the three styles are all accepted, anything else is not
    for look in ("glass", "simple", "default"):
        assert owner.put("/api/v1/appearance", json={"look": look}).status_code == 200
    assert owner.put("/api/v1/appearance", json={"look": "neon"}).status_code == 422

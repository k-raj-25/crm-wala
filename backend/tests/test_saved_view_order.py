from tests.conftest import signup
from tests.test_phone_privacy import _member


def _view(cl, name, shared=False, entity="lead"):
    r = cl.post("/api/v1/views", json={"entity_type": entity, "name": name, "filters": {"status": "new"}, "shared": shared})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]["id"]


def _names(cl, entity="lead"):
    return [v["name"] for v in cl.get(f"/api/v1/views?entity_type={entity}").get_json()["data"]]


def test_each_person_drags_saved_views_into_their_own_order(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    a, b, c = _view(owner, "Hot"), _view(owner, "Site visits", shared=True), _view(owner, "NRI")
    mine = _view(rep, "My follow-ups")
    other = _view(owner, "Clients", entity="contact")
    assert _names(owner) == ["Hot", "Site visits", "NRI"]  # oldest first until moved

    r = owner.put("/api/v1/views/order", json={"entity_type": "lead", "ids": [c, a, b, mine, other]})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["ids"] == [c, a, b]  # views they can't see (or of another list) are dropped
    assert _names(owner) == ["NRI", "Hot", "Site visits"]

    # a new view goes at the end; the other person's order is untouched
    _view(owner, "Fresh")
    assert _names(owner) == ["NRI", "Hot", "Site visits", "Fresh"]
    assert _names(rep) == ["Site visits", "My follow-ups"]
    assert rep.put("/api/v1/views/order", json={"entity_type": "lead", "ids": [mine, b]}).status_code == 200
    assert _names(rep) == ["My follow-ups", "Site visits"]
    assert _names(owner) == ["NRI", "Hot", "Site visits", "Fresh"]

    # a deleted view just drops out of the order
    assert owner.delete(f"/api/v1/views/{a}").status_code == 204
    assert _names(owner) == ["NRI", "Site visits", "Fresh"]
    assert owner.put("/api/v1/views/order", json={"entity_type": "nope", "ids": []}).status_code == 422

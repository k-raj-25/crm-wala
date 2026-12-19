"""The owner assigns projects to managers and sales reps; they open only those projects, see every flat on the Inventory,
and flats of other projects are read-only (Settings > Project access)."""
from tests.conftest import signup
from tests.test_attendance import _user_id
from tests.test_phone_privacy import _member

SETTINGS = "/api/v1/project-access/settings"


def _project(owner, name):
    p = owner.post("/api/v1/projects", json={"name": name}).get_json()["data"]
    t = owner.post(f"/api/v1/projects/{p['id']}/towers", json={"name": "T1", "floors": 1, "units_per_floor": 2})
    assert t.status_code == 201, t.get_json()
    return p["id"], t.get_json()["data"]["id"]


def _setup(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "aman@acme.io")
    mgr = _member(app, owner, "manager", "mona@acme.io")
    mine, mine_t = _project(owner, "Mine Heights")
    other, other_t = _project(owner, "Other Greens")
    r = owner.put(f"/api/v1/project-access/people/{_user_id(rep)}", json={"project_ids": [mine]})
    assert r.status_code == 200, r.get_json()
    return owner, rep, mgr, (mine, mine_t), (other, other_t)


def _names(cl):
    return sorted(p["name"] for p in cl.get("/api/v1/projects?per_page=100").get_json()["data"])


def test_reps_and_managers_see_only_assigned_projects(app):
    owner, rep, mgr, (mine, mine_t), (other, other_t) = _setup(app)
    assert _names(owner) == ["Mine Heights", "Other Greens"]
    assert _names(rep) == ["Mine Heights"]
    assert _names(mgr) == []  # managers don't inherit; nothing assigned to Mona yet
    assert rep.get(f"/api/v1/projects/{other}").status_code == 404
    assert rep.get(f"/api/v1/projects/{other}/towers/{other_t}/building").status_code == 404
    assert rep.get(f"/api/v1/projects/{other}/media").status_code == 404
    assert rep.get(f"/api/v1/projects/{mine}/towers/{mine_t}/building").status_code == 200
    assert rep.get("/api/v1/projects/totals").get_json()["data"]["projects"] == 1
    pins = [p["name"] for p in rep.get("/api/v1/site-visits/map").get_json()["data"]["projects"]]
    assert pins == ["Mine Heights"]
    found = rep.get("/api/v1/search?q=Greens").get_json()["data"]
    assert not found.get("projects")


def test_inventory_lists_every_flat_but_others_are_read_only(app):
    owner, rep, _mgr, (mine, _), (other, _) = _setup(app)
    units = rep.get("/api/v1/units?per_page=100").get_json()["data"]
    assert len(units) == 8  # every project's flats
    ro = {u["project_id"]: u["read_only"] for u in units}
    assert ro == {mine: False, other: True}
    theirs = next(u for u in units if u["project_id"] == other)
    ours = next(u for u in units if u["project_id"] == mine)
    # the details open
    assert rep.get(f"/api/v1/units/{theirs['id']}").status_code == 200
    assert rep.get(f"/api/v1/units/{theirs['id']}/history").status_code == 200
    assert rep.get(f"/api/v1/units/{theirs['id']}/remarks").status_code == 200
    # nothing can be changed
    for r in (rep.patch(f"/api/v1/units/{theirs['id']}", json={"notes": "x"}),
              rep.post(f"/api/v1/units/{theirs['id']}/status", json={"status": "for_sale"}),
              rep.post(f"/api/v1/units/{theirs['id']}/remarks", json={"body": "hi"}),
              rep.post("/api/v1/units/bulk", json={"ids": [theirs["id"]], "action": "add_tags", "value": ["vip"]})):
        assert r.status_code == 403, r.get_json()
        assert r.get_json()["error"]["code"] == "project_not_assigned"
    assert owner.get(f"/api/v1/units/{theirs['id']}").get_json()["data"]["status"] == "vacant"
    # their own project's flats work as before
    assert rep.post(f"/api/v1/units/{ours['id']}/status", json={"status": "for_sale"}).status_code == 200
    assert rep.post(f"/api/v1/units/{ours['id']}/remarks", json={"body": "Called owner"}).status_code == 201


def test_owner_settings_and_switch_off(app):
    owner, rep, mgr, (mine, _), (other, _) = _setup(app)
    s = owner.get(SETTINGS).get_json()["data"]
    assert s["settings"] == {"enabled": True} and s["can_edit"] is True and s["limited"] is False
    people = {p["name"]: p for p in s["people"]}
    assert set(people) == {"Aman", "Mona"} and people["Aman"]["project_ids"] == [mine]
    r = rep.get(SETTINGS).get_json()["data"]
    assert r["limited"] is True and r["can_edit"] is False and r["people"] == []
    assert rep.put(SETTINGS, json={"enabled": False}).status_code == 403
    assert rep.put(f"/api/v1/project-access/people/{_user_id(rep)}", json={"project_ids": [other]}).status_code == 403
    # the manager gets a project of their own
    assert owner.put(f"/api/v1/project-access/people/{_user_id(mgr)}", json={"project_ids": [other]}).status_code == 200
    assert _names(mgr) == ["Other Greens"]
    # switched off: everyone sees every project again
    assert owner.put(SETTINGS, json={"enabled": False}).get_json()["data"]["settings"] == {"enabled": False}
    assert _names(rep) == ["Mine Heights", "Other Greens"]
    assert all(not u["read_only"] for u in rep.get("/api/v1/units?per_page=100").get_json()["data"])


def test_flat_assigned_by_name_stays_editable(app):
    owner, rep, _mgr, _, (other, _) = _setup(app)
    u = next(x for x in owner.get(f"/api/v1/units?project_id={other}").get_json()["data"])
    assert owner.patch(f"/api/v1/units/{u['id']}", json={"assigned_to_id": _user_id(rep)}).status_code == 200
    got = rep.get(f"/api/v1/units/{u['id']}").get_json()["data"]
    assert got["read_only"] is False
    assert rep.post(f"/api/v1/units/{u['id']}/remarks", json={"body": "Mine to sell"}).status_code == 201


def test_starter_mode_reps_see_every_project(app):
    # without Advanced team controls nobody can assign projects, so the default-on limit must not hide them all
    owner, _ = signup(app, starter=True)
    rep = _member(app, owner, "sales_rep", "aman@acme.io")
    _project(owner, "Mine Heights")
    assert _names(rep) == ["Mine Heights"]

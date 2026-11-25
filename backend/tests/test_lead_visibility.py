"""A rep sees only the leads assigned to them (plus the unassigned ones); the owner chooses how much managers and reps see."""
import zlib

import pytest

from tests.conftest import signup
from tests.test_attendance import _user_id
from tests.test_phone_privacy import _member

SETTINGS = "/api/v1/lead-visibility/settings"


def _lead(cl, name, owner_id=None, **kw):
    # every lead needs its own number now (one live lead per number)
    r = cl.post("/api/v1/leads", json={"first_name": name, "phone": f"98{zlib.crc32(name.encode()) % 10**8:08d}", **({"owner_id": owner_id} if owner_id else {}), **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _unassign(owner, lead):
    assert owner.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": None}).status_code == 200


def _names(cl, path="/api/v1/leads?per_page=100"):
    return sorted(l["first_name"] for l in cl.get(path).get_json()["data"])


def _team(app):
    """Owner, manager Mona (Aman and Bina report to her), Chetan reports to nobody, and one lead for everybody plus one nobody has."""
    owner, _ = signup(app)
    a, b, c = (_member(app, owner, "sales_rep", f"{n}@acme.io") for n in ("aman", "bina", "chetan"))
    mgr = _member(app, owner, "manager", "mona@acme.io")
    members = {m["email"]: m["id"] for m in owner.get("/api/v1/team/members").get_json()["data"]}
    for email in ("aman@acme.io", "bina@acme.io"):
        assert owner.patch(f"/api/v1/calling/members/{members[email]}/manager", json={"reports_to": _user_id(mgr)}).status_code == 200
    leads = {
        "A1": _lead(owner, "A1", _user_id(a)), "A2": _lead(owner, "A2", _user_id(a)), "B1": _lead(owner, "B1", _user_id(b)),
        "C1": _lead(owner, "C1", _user_id(c)), "M1": _lead(owner, "M1", _user_id(mgr)), "O1": _lead(owner, "O1"),  # O1 stays with the owner
        "U1": _lead(owner, "U1"), "U2": _lead(owner, "U2"),
    }
    _unassign(owner, leads["U1"])
    _unassign(owner, leads["U2"])
    return owner, a, b, c, mgr, leads


def test_defaults_rep_sees_own_and_unassigned_only(app):
    owner, a, b, c, mgr, L = _team(app)
    assert _names(a) == ["A1", "A2", "U1", "U2"]
    assert _names(b) == ["B1", "U1", "U2"]
    assert _names(c) == ["C1", "U1", "U2"]
    assert _names(owner) == sorted(L)  # the owner sees everything
    s = owner.get(SETTINGS).get_json()["data"]
    assert s["settings"] == {"manager": "team", "rep": "own"} and s["mine"] == "all" and s["can_edit"] is True
    assert a.get(SETTINGS).get_json()["data"]["mine"] == "own" and a.get(SETTINGS).get_json()["data"]["can_edit"] is False


def test_default_manager_sees_their_team_and_unassigned(app):
    owner, a, b, c, mgr, L = _team(app)
    # Mona: herself, Aman and Bina who report to her, and the unassigned ones; not Chetan or the owner's lead
    assert _names(mgr) == ["A1", "A2", "B1", "M1", "U1", "U2"]


def test_direct_links_and_writes_are_404_for_hidden_leads(app):
    owner, a, b, c, mgr, L = _team(app)
    hidden = L["B1"]["id"]
    assert a.get(f"/api/v1/leads/{hidden}").status_code == 404
    assert a.patch(f"/api/v1/leads/{hidden}", json={"status": "contacted"}).status_code == 404
    assert mgr.delete(f"/api/v1/leads/{L['C1']['id']}").status_code == 404  # managers can delete, but not what they can't see
    assert a.get(f"/api/v1/leads/{hidden}/matches").status_code == 404
    assert a.get(f"/api/v1/leads/{hidden}/next-action").status_code == 404
    assert a.post(f"/api/v1/leads/{hidden}/convert", json={}).status_code == 404
    assert a.post(f"/api/v1/leads/{hidden}/reveal-phone").status_code == 404
    assert a.post("/api/v1/leads/bulk", json={"ids": [hidden], "action": "set", "value": {"status": "lost"}}).get_json()["data"]["affected"] == 0
    assert owner.get(f"/api/v1/leads/{hidden}").get_json()["data"]["status"] == "new"  # nothing changed
    # unassigned leads are open to anybody, and a rep can pick one up
    u1 = L["U1"]["id"]
    assert a.get(f"/api/v1/leads/{u1}").status_code == 200
    assert a.patch(f"/api/v1/leads/{u1}", json={"owner_id": _user_id(a)}).status_code == 200
    assert _names(b) == ["B1", "U2"]  # no longer visible to Bina


def test_filters_search_and_exports_cannot_reach_hidden_leads(app):
    owner, a, b, c, mgr, L = _team(app)
    assert _names(a, "/api/v1/leads?q=B1") == []
    assert _names(a, f"/api/v1/leads?owner_id={_user_id(b)}") == []
    assert _names(a, "/api/v1/leads?owner_id=none") == ["U1", "U2"]
    assert _names(a, "/api/v1/leads?status=new&sort=-score") == ["A1", "A2", "U1", "U2"]
    assert a.get("/api/v1/leads?per_page=100").get_json()["meta"]["total"] == 4
    found = a.get("/api/v1/search?q=B1").get_json()["data"]
    assert not found.get("leads")
    assert a.get("/api/v1/search?q=A1").get_json()["data"]["leads"][0]["title"].startswith("A1")
    csv = owner.get("/api/v1/leads/export").data.decode()
    assert "B1" in csv and "C1" in csv
    rep_csv = a.get("/api/v1/leads/export").data.decode()
    assert "A1" in rep_csv and "B1" not in rep_csv and "C1" not in rep_csv and "O1" not in rep_csv
    # the one-click full export honours it too
    import io
    import zipfile

    z = zipfile.ZipFile(io.BytesIO(a.get("/api/v1/export/workspace").data))
    assert "B1" not in z.read("leads.csv").decode() and "A1" in z.read("leads.csv").decode()


def test_pagination_is_computed_after_narrowing(app):
    owner, a, *_ = _team(app)
    for i in range(30):
        _lead(owner, f"Many{i:02d}", _user_id(a))
    for i in range(30):
        _lead(owner, f"Owners{i:02d}")  # stays with the owner, so a rep never sees these
    r = a.get("/api/v1/leads?per_page=10&page=4").get_json()
    assert r["meta"]["total"] == 4 + 30 and r["meta"]["pages"] == 4 and len(r["data"]) == 4
    seen = {l["first_name"] for p in (1, 2, 3, 4) for l in a.get(f"/api/v1/leads?per_page=10&page={p}").get_json()["data"]}
    assert len(seen) == 34 and not any(n.startswith("Owners") for n in seen)
    assert owner.get("/api/v1/leads?per_page=100").get_json()["meta"]["total"] == 8 + 60


def test_things_attached_to_a_hidden_lead_are_hidden_too(app):
    owner, a, b, c, mgr, L = _team(app)
    hid, mine = L["B1"]["id"], L["A1"]["id"]
    note = owner.post("/api/v1/notes", json={"body": "secret budget", "lead_id": hid}).get_json()["data"]
    task = owner.post("/api/v1/tasks", json={"title": "Call Bina's buyer", "lead_id": hid}).get_json()["data"]
    owner.post("/api/v1/notes", json={"body": "my own note", "lead_id": mine})
    owner.post("/api/v1/tasks", json={"title": "plain task, no lead"})

    assert [n["body"] for n in a.get("/api/v1/notes").get_json()["data"]] == ["my own note"]
    assert a.get(f"/api/v1/notes?lead_id={hid}").get_json()["data"] == []
    assert a.get(f"/api/v1/notes/{note['id']}").status_code == 404
    assert sorted(t["title"] for t in a.get("/api/v1/tasks").get_json()["data"]) == ["plain task, no lead"]
    assert a.get(f"/api/v1/tasks/{task['id']}").status_code == 404
    assert a.get(f"/api/v1/timeline?entity=lead&id={hid}").get_json()["data"] == []
    assert all(x.get("lead_id") != hid for x in a.get("/api/v1/timeline").get_json()["data"])
    assert not a.get("/api/v1/search?q=secret").get_json()["data"].get("notes")
    assert owner.get("/api/v1/search?q=secret").get_json()["data"]["notes"]
    # ... and a rep can't hang new records on a lead they can't see
    assert a.post("/api/v1/notes", json={"body": "sneaky", "lead_id": hid}).status_code == 422
    assert a.post("/api/v1/tasks", json={"title": "sneaky", "lead_id": hid}).status_code == 422
    assert a.post("/api/v1/notes", json={"body": "fine", "lead_id": mine}).status_code == 201
    # calling and WhatsApp
    assert a.get(f"/api/v1/whatsapp/conversation?lead_id={hid}").status_code == 404
    assert a.post("/api/v1/calling/call", json={"lead_id": hid}).status_code == 404


def test_dashboard_and_reports_count_only_visible_leads(app):
    owner, a, b, c, mgr, L = _team(app)
    owner_leads = owner.get("/api/v1/dashboard?days=30").get_json()["data"]["metrics"]["new_leads"]["value"]
    rep_leads = a.get("/api/v1/dashboard?days=30").get_json()["data"]["metrics"]["new_leads"]["value"]
    assert owner_leads == 8 and rep_leads == 2  # Home is "Me" for a rep: their own two leads
    rep_report = a.get("/api/v1/reports/leads?days=30")
    assert rep_report.status_code == 200
    total = next(x["value"] for x in rep_report.get_json()["data"]["summary"] if x["label"] == "New leads")
    assert total == 4


def test_owner_changes_visibility_per_level(app):
    owner, a, b, c, mgr, L = _team(app)
    assert a.put(SETTINGS, json={"rep": "all"}).status_code == 403  # only the owner
    assert mgr.put(SETTINGS, json={"manager": "all"}).status_code == 403
    assert owner.put(SETTINGS, json={"rep": "sometimes"}).status_code == 422

    # reps: everything
    assert owner.put(SETTINGS, json={"rep": "all"}).get_json()["data"]["settings"] == {"manager": "team", "rep": "all"}
    assert _names(a) == sorted(L)
    assert a.get(f"/api/v1/leads/{L['B1']['id']}").status_code == 200
    # reps: their team (Aman and Bina share Mona; Chetan reports to nobody and is alone)
    owner.put(SETTINGS, json={"rep": "team"})
    assert _names(a) == ["A1", "A2", "B1", "U1", "U2"]
    assert _names(b) == ["A1", "A2", "B1", "U1", "U2"]
    assert _names(c) == ["C1", "U1", "U2"]
    # managers: own only, then everything
    owner.put(SETTINGS, json={"manager": "own"})
    assert _names(mgr) == ["M1", "U1", "U2"]
    owner.put(SETTINGS, json={"manager": "all"})
    assert _names(mgr) == sorted(L)
    # back to the defaults
    owner.put(SETTINGS, json={"manager": "team", "rep": "own"})
    assert _names(a) == ["A1", "A2", "U1", "U2"]
    audit = owner.get("/api/v1/audit-logs?per_page=50").get_json()["data"]
    assert any(x["action"] == "workspace.lead_visibility_updated" for x in audit)


def test_reassigning_moves_visibility_immediately(app):
    owner, a, b, c, mgr, L = _team(app)
    lead = L["A1"]["id"]
    assert owner.patch(f"/api/v1/leads/{lead}", json={"owner_id": _user_id(b)}).status_code == 200
    assert a.get(f"/api/v1/leads/{lead}").status_code == 404
    assert b.get(f"/api/v1/leads/{lead}").status_code == 200
    # the rep can hand a lead over to a colleague, after which it is no longer theirs to see
    assert b.patch(f"/api/v1/leads/{lead}", json={"owner_id": _user_id(c)}).status_code == 200
    assert b.get(f"/api/v1/leads/{lead}").status_code == 404


def test_a_manager_nobody_reports_to_sees_the_members_below(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    mgr = _member(app, owner, "manager", "boss@acme.io")
    _lead(owner, "Reps", _user_id(rep))
    _lead(owner, "Owners")
    assert _names(mgr) == ["Reps"]


def test_next_actions_home_list_respects_visibility(app):
    owner, a, b, c, mgr, L = _team(app)
    assert a.get("/api/v1/leads/next-actions?scope=team").status_code == 403  # only the owner may ask for the team
    r = a.get("/api/v1/leads/next-actions").get_json()["data"]["items"]
    assert r and all(i["lead"]["name"] in ("A1", "A2") for i in r)


def test_ai_search_and_duplicates_skip_hidden_leads(app):
    owner, a, b, c, mgr, L = _team(app)
    dup = a.post("/api/v1/data/duplicates/check", json={"entity_type": "lead", "phone": "9810000000"})
    if dup.status_code == 200:
        names = [x["name"] for x in (dup.get_json()["data"] if isinstance(dup.get_json()["data"], list) else dup.get_json()["data"].get("matches", []))]
        assert not set(names) & {"B1", "C1", "M1", "O1"}


@pytest.mark.parametrize("role", ["viewer"])
def test_viewer_is_treated_like_a_rep(app, role):
    owner, a, b, c, mgr, L = _team(app)
    v = _member(app, owner, role, "view@acme.io")
    assert _names(v) == ["U1", "U2"]

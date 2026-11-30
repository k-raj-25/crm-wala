"""New portal / website / WhatsApp leads go straight to a rep unless the owner reviews portal leads first."""
from tests.conftest import signup
from tests.test_attendance import _no_offs, _today, _user_id
from tests.test_phone_privacy import _member


def _token(cl):
    return cl.get("/api/v1/integrations").get_json()["data"]["lead_form"]["token"]


def _push(cl, qid, phone, name="Buyer", prop=None):
    rec = {"QueryId": qid, "SenderName": name, "SenderMobile": phone, "Message": "Need a 3 BHK", **({"Property": {"Name": prop}} if prop else {})}
    r = cl.post(f"/api/v1/inbound/99acres/{_token(cl)}", json=rec)
    assert r.status_code == 200, r.get_json()
    return cl.get(f"/api/v1/leads/{r.get_json()['data']['results'][0]['lead_id']}").get_json()["data"]


def _team(app):
    owner, _ = signup(app)
    _no_offs(owner)
    a, b = _member(app, owner, "sales_rep", "aman@acme.io"), _member(app, owner, "sales_rep", "bina@acme.io")
    mgr = _member(app, owner, "manager", "mgr@acme.io")
    return owner, a, b, mgr


def test_default_assigns_portal_leads_to_reps_in_turn(app):
    owner, a, b, mgr = _team(app)
    s = owner.get("/api/v1/lead-routing/settings").get_json()["data"]
    assert s["settings"] == {"mode": "auto", "pool": []}
    # by default the rotation is the people who sell, not the owner or the manager
    assert {p["name"]: p["in_rotation"] for p in s["people"]} == {"Aman": True, "Bina": True, "Mgr": False, "Asha Rao": False}

    first = _push(owner, "Q1", "9811100001")
    reps = {_user_id(a), _user_id(b)}
    assert first["owner_id"] in reps and first["status"] == "new"
    second = _push(owner, "Q2", "9811100002")
    assert second["owner_id"] in reps - {first["owner_id"]}  # fewest open leads: the other rep

    # logged on the timeline, the rep is told, and the owner hears who got it
    tl = owner.get(f"/api/v1/timeline?entity=lead&id={first['id']}").get_json()["data"]
    assigned = next(x for x in tl if x["type"] == "assigned")
    assert assigned["title"].startswith("Assigned to ") and assigned["title"].endswith(" automatically") and assigned["data"]["auto"] is True
    rep = a if first["owner_id"] == _user_id(a) else b
    assert any(n["title"] == "New lead for you: Buyer" for n in rep.get("/api/v1/notifications").get_json()["data"])
    assert any("given to" in n["title"] for n in owner.get("/api/v1/notifications").get_json()["data"])
    # nothing is waiting for review
    assert owner.get("/api/v1/leads?status=pending_review").get_json()["data"] == []

    # the same buyer enquiring again (same number) lands on the same lead, so stays with the same rep, and is noted on it
    again = _push(owner, "Q3", "+91 98111 00001", name="Buyer Again")
    assert again["id"] == first["id"] and again["owner_id"] == first["owner_id"]
    tl = owner.get(f"/api/v1/timeline?entity=lead&id={first['id']}").get_json()["data"]
    assert any(x["title"] == "Enquired again on 99acres" for x in tl)


def test_project_owner_and_leave(app):
    owner, a, b, mgr = _team(app)
    aid, bid = _user_id(a), _user_id(b)
    owner.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurgaon", "owner_id": bid})
    for i in range(3):  # Bina is the busier one ...
        assert _push(owner, f"P{i}", f"98222000{i:02d}", prop="3 BHK in Ireo Victory Valley")["owner_id"] == bid  # ... but owns the project

    # Bina goes on leave today: her project's enquiries go to whoever is in
    lv = b.post("/api/v1/attendance/leave", json={"kind": "casual", "start_date": _today().isoformat()}).get_json()["data"]
    assert owner.post(f"/api/v1/attendance/leave/{lv['id']}/decide", json={"approve": True}).status_code == 200
    assert _push(owner, "P9", "9822200099", prop="Ireo Victory Valley")["owner_id"] == aid
    people = {p["name"]: p for p in owner.get("/api/v1/lead-routing/settings").get_json()["data"]["people"]}
    assert people["Bina"]["on_leave"] is True and people["Bina"]["open_leads"] == 3


def test_review_first_and_who_can_change_it(app):
    owner, a, b, mgr = _team(app)
    assert a.put("/api/v1/lead-routing/settings", json={"mode": "review"}).status_code == 403
    assert owner.put("/api/v1/lead-routing/settings", json={"mode": "sometimes"}).status_code == 422
    assert owner.put("/api/v1/lead-routing/settings", json={"mode": "review"}).get_json()["data"]["settings"]["mode"] == "review"
    lead = _push(owner, "R1", "9833300001")
    assert lead["status"] == "pending_review" and lead["owner_id"] is None
    assert any(n["title"].startswith("New 99acres enquiry to review") for n in owner.get("/api/v1/notifications").get_json()["data"])
    # website form leads stay unassigned too, as before
    owner.post(f"/api/v1/public/forms/{_token(owner)}", json={"first_name": "Web", "phone": "9833300002"})
    web = next(l for l in owner.get("/api/v1/leads").get_json()["data"] if l["first_name"] == "Web")
    assert web["owner_id"] is None


def test_chosen_people_only_and_website_form(app):
    owner, a, b, mgr = _team(app)
    mid = _user_id(mgr)
    r = owner.put("/api/v1/lead-routing/settings", json={"pool": [mid, "00000000-0000-0000-0000-000000000000"]}).get_json()["data"]
    assert r["settings"]["pool"] == [mid]  # someone not in the workspace is dropped
    assert _push(owner, "C1", "9844400001")["owner_id"] == mid
    owner.post(f"/api/v1/public/forms/{_token(owner)}", json={"first_name": "Web", "phone": "9844400002"})
    web = next(l for l in owner.get("/api/v1/leads").get_json()["data"] if l["first_name"] == "Web")
    assert web["owner_id"] == mid and web["status"] == "new"


def test_owner_alone_gets_the_leads(app):
    owner, _ = signup(app)
    lead = _push(owner, "S1", "9855500001")
    assert lead["owner_id"] == _user_id(owner) and lead["status"] == "new"

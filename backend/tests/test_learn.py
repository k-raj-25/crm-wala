import io

from app.core.permissions import SYSTEM_ROLES
from tests.conftest import signup
from tests.test_phone_privacy import _member
from tests.test_realestate import _project


def test_owner_adds_training_and_team_watches(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    admin = _member(app, owner, "admin", "ana@acme.io")

    r = owner.post("/api/v1/learn/items", json={"section": "training", "title": "JJ: first call script", "kind": "video",
                                                "url": "youtu.be/abc123XYZ00", "category": "Calling and follow-ups", "minutes": 7})
    assert r.status_code == 201, r.get_json()
    vid = r.get_json()["data"]
    assert vid["url"] == "https://youtu.be/abc123XYZ00" and vid["done"] is False and vid["done_count"] == 0
    only_mgr = owner.post("/api/v1/learn/items", json={"section": "training", "title": "Approving discounts", "kind": "video",
                                                       "url": "https://vimeo.com/123456", "audience": ["manager"]}).get_json()["data"]

    # employees view only; the owner manages (admins too only when given learn.manage, which new workspaces give them)
    assert rep.post("/api/v1/learn/items", json={"section": "training", "title": "x"}).status_code == 403
    assert rep.patch(f"/api/v1/learn/items/{vid['id']}", json={"title": "x"}).status_code == 403
    assert rep.delete(f"/api/v1/learn/items/{vid['id']}").status_code == 403
    assert "learn.manage" in [p for p in SYSTEM_ROLES["admin"]["permissions"]]
    assert admin.patch(f"/api/v1/learn/items/{vid['id']}", json={"description": "Watch before your first day"}).status_code == 200

    # the rep sees what's meant for everyone, not the manager-only article
    rows = rep.get("/api/v1/learn/items?section=training").get_json()
    assert [i["title"] for i in rows["data"]] == ["JJ: first call script"] and rows["meta"]["can_manage"] is False
    assert "Calling and follow-ups" in rows["meta"]["categories"]
    assert rep.get(f"/api/v1/learn/items/{only_mgr['id']}/file").status_code == 404

    assert rep.post(f"/api/v1/learn/items/{vid['id']}/done", json={"done": True}).status_code == 200
    assert rep.get("/api/v1/learn/overview").get_json()["data"]["sections"]["training"] == {"total": 1, "done": 1, "minutes": 7, "minutes_left": 0}
    seen = {p["name"]: p["done_at"] for p in owner.get(f"/api/v1/learn/items/{vid['id']}/progress").get_json()["data"]}
    assert seen["Ravi"] and seen["Ana"] is None
    assert rep.get(f"/api/v1/learn/items/{vid['id']}/progress").status_code == 403
    assert owner.get("/api/v1/learn/items?section=training").get_json()["data"][0]["done_count"] == 1

    # the owner's order
    owner.post("/api/v1/learn/order", json={"ids": [only_mgr["id"], vid["id"]]})
    assert [i["id"] for i in owner.get("/api/v1/learn/items?section=training").get_json()["data"]] == [only_mgr["id"], vid["id"]]

    owner.delete(f"/api/v1/learn/items/{vid['id']}")
    assert rep.get("/api/v1/learn/items?section=training").get_json()["data"] == []


def test_uploaded_video_plays_from_a_signed_link(app, client):
    it = client.post("/api/v1/learn/items", json={"section": "library", "title": "Home loan basics", "kind": "video"}).get_json()["data"]
    up = client.post(f"/api/v1/learn/items/{it['id']}/file", data={"file": (io.BytesIO(b"\x00\x00\x00 ftypmp42 fake"), "loans.mp4", "video/mp4")},
                     content_type="multipart/form-data")
    assert up.status_code == 201, up.get_json()
    d = up.get_json()["data"]
    assert d["kind"] == "video" and d["file"]["name"] == "loans.mp4" and d["file"]["mime"] == "video/mp4"
    assert client.get(f"/api/v1/learn/items/{it['id']}/file").get_json()["data"]["url"]
    # learn files stay out of the general Files list
    assert all(f["doc_kind"] != "learn" for f in client.get("/api/v1/files").get_json()["data"])
    bad = client.post(f"/api/v1/learn/items/{it['id']}/file", data={"file": (io.BytesIO(b"MZ"), "x.exe", "application/x-msdownload")},
                      content_type="multipart/form-data")
    assert bad.status_code == 415


def test_society_notes_belong_to_one_society_and_workspace(app, client):
    pid, _ = _project(client)
    n = client.post("/api/v1/learn/items", json={"section": "society", "title": "Clubhouse timings", "kind": "article", "body": "6 AM to 10 PM",
                                                 "project_id": pid})
    assert n.status_code == 201 and n.get_json()["data"]["project_name"]
    assert client.post("/api/v1/learn/items", json={"section": "library", "title": "x", "project_id": pid}).status_code == 400
    assert [i["title"] for i in client.get(f"/api/v1/learn/items?section=society&project_id={pid}").get_json()["data"]] == ["Clubhouse timings"]
    assert client.get("/api/v1/learn/items?section=nope").status_code == 400

    other, _ = signup(app, email="x@other.io", company_name="Other Co")
    assert other.get("/api/v1/learn/items?section=society").get_json()["data"] == []
    assert other.post("/api/v1/learn/items", json={"section": "society", "title": "x", "project_id": pid}).status_code == 400
    assert other.post(f"/api/v1/learn/items/{n.get_json()['data']['id']}/done", json={}).status_code == 404


def test_employee_training_holds_videos_only(app, client):
    assert client.post("/api/v1/learn/items", json={"section": "training", "title": "Notes", "kind": "article", "body": "x"}).status_code == 400
    v = client.post("/api/v1/learn/items", json={"section": "training", "title": "JJ intro", "kind": "video"}).get_json()["data"]
    assert client.patch(f"/api/v1/learn/items/{v['id']}", json={"kind": "link"}).status_code == 400
    pdf = client.post(f"/api/v1/learn/items/{v['id']}/file", data={"file": (io.BytesIO(b"%PDF-1.4"), "x.pdf", "application/pdf")}, content_type="multipart/form-data")
    assert pdf.status_code == 415
    ok = client.post(f"/api/v1/learn/items/{v['id']}/file", data={"file": (io.BytesIO(b"\x00\x00 ftypmp42"), "jj.mp4", "video/mp4")}, content_type="multipart/form-data")
    assert ok.status_code == 201 and ok.get_json()["data"]["kind"] == "video"


def test_real_estate_learning_starts_with_guides_once(app, client):
    from app.services import learn_library

    lib = client.get("/api/v1/learn/items?section=library").get_json()
    rows = lib["data"]
    assert len(rows) == len(learn_library.STARTER) and all(r["starter"] for r in rows)
    assert {r["category"] for r in rows} == set(learn_library.CATEGORIES) and lib["meta"]["categories"][:4] == learn_library.CATEGORIES
    # removed guides don't come back
    client.delete(f"/api/v1/learn/items/{rows[0]['id']}")
    assert len(client.get("/api/v1/learn/items?section=library").get_json()["data"]) == len(learn_library.STARTER) - 1
    # the owner can edit a starter guide like any item
    assert client.patch(f"/api/v1/learn/items/{rows[1]['id']}", json={"title": "Our way of handling objections"}).status_code == 200


def test_overview_shows_progress_up_next_and_team(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    a = owner.post("/api/v1/learn/items", json={"section": "training", "title": "JJ 1", "kind": "video", "url": "https://youtu.be/abc123XYZ00", "minutes": 5}).get_json()["data"]
    owner.post("/api/v1/learn/items", json={"section": "training", "title": "JJ 2", "kind": "video", "url": "https://youtu.be/abc123XYZ01", "minutes": 7})
    rep.post(f"/api/v1/learn/items/{a['id']}/done", json={"done": True})
    me = rep.get("/api/v1/learn/overview").get_json()["data"]
    assert me["sections"]["training"] == {"total": 2, "done": 1, "minutes": 12, "minutes_left": 7}
    assert [i["title"] for i in me["up_next"]] == ["JJ 2"] and "team" not in me
    assert [c["name"] for c in me["library_categories"]][:2] == ["Sales training", "Property knowledge"]
    assert {i["title"] for i in me["recent"]} == {"JJ 1", "JJ 2"}  # starter guides aren't "new"
    team = {t["name"]: t for t in owner.get("/api/v1/learn/overview").get_json()["data"]["team"]}
    assert team["Ravi"]["training_done"] == 1 and team["Ravi"]["training_total"] == 2 and team["Ravi"]["last_at"]


def test_builders_filters(app, client):
    acme = client.post("/api/v1/companies", json={"name": "DLF Limited", "industry": "Developer", "location": "Gurugram", "website": "dlf.in"}).get_json()["data"]
    client.post("/api/v1/companies", json={"name": "Tiny Homes", "industry": "Contractor", "location": "Noida"})
    client.post("/api/v1/projects", json={"name": "The Crest", "developer": "dlf limited "})
    names = lambda q: sorted(r["name"] for r in client.get(f"/api/v1/companies?{q}").get_json()["data"])
    assert names("has_projects=yes") == ["DLF Limited"] and names("has_projects=no") == ["Tiny Homes"]
    assert names("location=Noida") == ["Tiny Homes"] and names("industry=Developer") == ["DLF Limited"]
    assert names("has_website=yes") == ["DLF Limited"] and names("has_deals=yes") == [] and names("has_clients=no") == ["DLF Limited", "Tiny Homes"]
    rows = {r["name"]: r for r in client.get("/api/v1/companies").get_json()["data"]}
    assert rows["DLF Limited"]["projects_count"] == 1 and rows["Tiny Homes"]["projects_count"] == 0
    f = client.get("/api/v1/companies/facets").get_json()["data"]
    assert {x["value"] for x in f["locations"]} == {"Gurugram", "Noida"} and f["industries"][0]["count"] == 1
    assert acme["id"]


def test_demo_learn_content_is_added_once(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    _project(owner)
    owner.post("/api/v1/companies", json={"name": "DLF"})
    slug = owner.get("/api/v1/workspace").get_json()["data"]["slug"]
    run = lambda: app.test_cli_runner().invoke(args=["seed-learn-demo", "--workspace", slug])
    r = run()
    assert r.exit_code == 0, r.output
    vids = owner.get("/api/v1/learn/items?section=training").get_json()["data"]
    assert len(vids) == 7 and all(v["kind"] == "video" and v["file"] for v in vids)
    assert owner.get(f"/api/v1/learn/items/{vids[0]['id']}/file").get_json()["data"]["url"]
    assert len(rep.get("/api/v1/learn/items?section=training").get_json()["data"]) == 5  # manager- and assistant-only clips hidden
    assert any(not i["starter"] for i in owner.get("/api/v1/learn/items?section=library").get_json()["data"])
    assert len(owner.get("/api/v1/learn/items?section=society").get_json()["data"]) >= 3
    team = {t["name"]: t for t in owner.get("/api/v1/learn/overview").get_json()["data"]["team"]}
    assert team["Ravi"]["training_done"] > 0
    names = sorted(c["name"] for c in owner.get("/api/v1/companies?has_projects=no").get_json()["data"])
    assert "Signature Global" in names  # builders with no project yet, for the Builders filters
    assert next(c for c in owner.get("/api/v1/companies").get_json()["data"] if c["name"] == "DLF")["size"] == "Large"
    # running it again adds nothing
    assert run().exit_code == 0 and len(owner.get("/api/v1/learn/items?section=training").get_json()["data"]) == 7

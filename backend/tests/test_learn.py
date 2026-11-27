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
    only_mgr = owner.post("/api/v1/learn/items", json={"section": "training", "title": "Approving discounts", "kind": "article",
                                                       "body": "Ask the owner first.", "audience": ["manager"]}).get_json()["data"]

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
    assert rep.get("/api/v1/learn/overview").get_json()["data"]["sections"]["training"] == {"total": 1, "done": 1}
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

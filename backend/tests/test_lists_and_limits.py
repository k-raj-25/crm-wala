"""Gap-filling API tests found while building the browser test suite: list paging at scale, the pipeline form's defaults, and who may do what."""
from tests.conftest import Client, signup


def _bulk_leads(cl, n, prefix="Bulk"):
    ids = []
    for i in range(n):
        r = cl.post("/api/v1/leads", json={"first_name": prefix, "last_name": f"L{i:03d}", "source": "website"})
        assert r.status_code == 201, r.get_json()
        ids.append(r.get_json()["data"]["id"])
    return ids


def test_paging_covers_every_row_once_and_caps_page_size(app):
    cl, _ = signup(app)
    _bulk_leads(cl, 130)
    seen = []
    page = 1
    while True:
        r = cl.get(f"/api/v1/leads?per_page=50&page={page}")
        body = r.get_json()
        seen += [x["id"] for x in body["data"]]
        if page >= body["meta"]["pages"]:
            break
        page += 1
    assert len(seen) == 130 and len(set(seen)) == 130  # no row twice, none skipped
    assert body["meta"]["total"] == 130 and body["meta"]["pages"] == 3
    assert len(cl.get("/api/v1/leads?per_page=100000").get_json()["data"]) == 100  # an absurd page size is capped
    assert cl.get("/api/v1/leads?per_page=1&page=9999").get_json()["data"] == []  # past the end is empty, not an error
    assert cl.get("/api/v1/leads?per_page=abc").status_code == 400


def test_search_and_status_filter_narrow_a_big_list(app):
    cl, _ = signup(app)
    ids = _bulk_leads(cl, 60)
    cl.post("/api/v1/leads", json={"first_name": "Zara", "last_name": "Uniqueperson"})
    assert cl.get("/api/v1/leads?q=Uniqueperson").get_json()["meta"]["total"] == 1
    assert cl.get("/api/v1/leads?q=nobodyhasthisname").get_json()["meta"]["total"] == 0
    assert cl.patch(f"/api/v1/leads/{ids[0]}", json={"status": "contacted"}).status_code == 200
    assert cl.get("/api/v1/leads?status=contacted").get_json()["meta"]["total"] == 1


def test_deal_priority_defaults_to_medium_and_rejects_nonsense(app):
    cl, _ = signup(app)
    p = cl.get("/api/v1/pipelines").get_json()["data"][0]
    stage = cl.get(f"/api/v1/pipelines/{p['id']}/board").get_json()["data"]["columns"][0]["stage"]
    ok = cl.post("/api/v1/deals", json={"name": "No priority given", "stage_id": stage["id"], "value": 100})
    assert ok.status_code == 201 and ok.get_json()["data"]["priority"] == "medium"
    bad = cl.post("/api/v1/deals", json={"name": "Odd", "stage_id": stage["id"], "priority": "Medium"})
    assert bad.status_code == 422 and "priority" in bad.get_json()["error"]["details"]
    assert cl.post("/api/v1/deals", json={"stage_id": stage["id"]}).status_code == 422  # a name is required


def test_sales_rep_limits(app):
    owner, _ = signup(app)
    roles = {r["key"]: r["id"] for r in owner.get("/api/v1/roles").get_json()["data"]}
    inv = owner.post("/api/v1/team/invitations", json={"email": "rep@acme.io", "role_id": roles["sales_rep"]}).get_json()["data"]
    rep = Client(app)
    assert rep.post("/api/v1/auth/invitations/accept", json={"token": inv["dev_token"], "name": "Rita Rep", "password": "Rep#Pass12345"}).status_code == 200
    assert rep.post("/api/v1/leads", json={"first_name": "Mine"}).status_code == 201  # reps work leads
    assert rep.get("/api/v1/audit-logs").status_code == 403
    assert rep.post("/api/v1/team/invitations", json={"email": "x@acme.io", "role_id": roles["viewer"]}).status_code == 403
    assert rep.post("/api/v1/roles", json={"name": "Sneaky", "permissions": ["leads.read"]}).status_code == 403
    assert owner.get("/api/v1/audit-logs").status_code == 200


def test_login_error_does_not_reveal_whether_the_email_exists(app):
    signup(app)
    cl = Client(app)
    wrong_pw = cl.post("/api/v1/auth/login", json={"email": "asha@acme.io", "password": "wrong-password-1"})
    no_user = cl.post("/api/v1/auth/login", json={"email": "ghost@acme.io", "password": "wrong-password-1"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.get_json()["error"]["message"] == no_user.get_json()["error"]["message"]


def test_one_company_never_sees_another_companys_leads(app):
    a, _ = signup(app)
    b, _ = signup(app, email="bela@other.io", company_name="Other Co")
    lead = a.post("/api/v1/leads", json={"first_name": "Secret", "last_name": "OfA"}).get_json()["data"]
    assert b.get("/api/v1/leads?q=Secret").get_json()["meta"]["total"] == 0
    assert b.get(f"/api/v1/leads/{lead['id']}").status_code == 404
    assert b.patch(f"/api/v1/leads/{lead['id']}", json={"status": "lost"}).status_code == 404
    assert b.delete(f"/api/v1/leads/{lead['id']}").status_code == 404
    assert a.get(f"/api/v1/leads/{lead['id']}").status_code == 200


def test_migrations_have_a_single_head(app):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config()
    cfg.set_main_option("script_location", "migrations")
    assert len(ScriptDirectory.from_config(cfg).get_heads()) == 1

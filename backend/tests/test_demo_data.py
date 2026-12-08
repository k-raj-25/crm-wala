from tests.conftest import signup
from tests.test_phone_privacy import _member
from tests.test_realestate import _project


def _run(app, *args):
    r = app.test_cli_runner().invoke(args=["demo-data", *args])
    assert r.exit_code == 0, r.output
    return r.output


def test_demo_data_fills_marketing_plan_and_learn_once_and_comes_out_again(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "ravi@acme.io")
    _member(app, owner, "manager", "mona@acme.io")
    _project(owner)
    email = "asha@acme.io"

    _run(app, "--workspace", email)  # by the owner's email
    m = owner.get("/api/v1/marketing/overview").get_json()["data"]
    t = m["totals"]
    assert t["spend"] and t["budget"] and t["leads"] > 20 and t["site_visits"] > 0 and t["impressions"]
    assert m["previous"]["spend"] and m["previous"]["sales"] > 0
    assert {r["key"] for r in m["platforms"] if r["spend"]} == {"meta_ads", "google_ads", "seo", "99acres", "magicbricks", "housing"}
    assert m["settings"]["revenue_basis"] == "commission"
    leads = owner.get("/api/v1/leads?per_page=5").get_json()
    assert leads["meta"]["total"] > 100 and all("demo" in x["tags"] for x in leads["data"])

    team = owner.get("/api/v1/plan/report?from=" + _days_ago(owner, 14)).get_json()["data"]
    people = {p["name"]: p for p in team["people"]}
    assert people["Ravi"]["mandatory"] > 5 and people["Ravi"]["done"] > 0 and people["Ravi"]["spent_seconds"] > 0
    assert sum(p["late"] for p in team["people"]) > 0 and sum(p["missed"] + p["overdue"] for p in team["people"]) > 0
    mine = rep.get("/api/v1/plan/report?from=" + _days_ago(owner, 6)).get_json()["data"]
    assert len(mine["days"]) == 7 and mine["totals"]["total"] > 0
    assert len(owner.get("/api/v1/learn/items?section=training").get_json()["data"]) == 7

    before = owner.get("/api/v1/marketing/overview").get_json()["data"]["totals"]
    _run(app, "--workspace", email)  # again: nothing new
    assert owner.get("/api/v1/marketing/overview").get_json()["data"]["totals"] == before

    out = _run(app, "--workspace", email, "--remove")
    assert "removed" in out
    m = owner.get("/api/v1/marketing/overview").get_json()["data"]
    assert m["totals"]["spend"] is None and m["totals"]["leads"] == 0 and m["settings"]["revenue_basis"] == "deal_value"
    assert owner.get("/api/v1/plan/report").get_json()["data"]["totals"]["total"] == 0
    assert owner.get("/api/v1/learn/items?section=training").get_json()["data"] == []


def test_demo_data_for_a_one_person_company_gives_the_owner_the_plan(app):
    owner, _ = signup(app)
    slug = owner.get("/api/v1/workspace").get_json()["data"]["slug"]
    _run(app, "--workspace", slug, "--only", "plan")
    uid = owner.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]
    p = owner.get(f"/api/v1/plan/report?user_id={uid}&from={_days_ago(owner, 14)}").get_json()["data"]
    assert p["totals"]["mandatory"] > 0
    assert owner.get("/api/v1/marketing/overview").get_json()["data"]["totals"]["spend"] is None  # only what was asked for


def _days_ago(cl, n):
    import datetime as dt

    today = dt.date.fromisoformat(cl.get("/api/v1/plan/report").get_json()["data"]["today"])
    return (today - dt.timedelta(days=n)).isoformat()


def test_demo_data_adds_gurgaon_societies_pinned_on_the_map_once_and_takes_them_out(app):
    from app.seeds import feature_demo

    owner, _ = signup(app)
    _project(owner)  # the workspace's own "Ireo Victory Valley" stays, and OSM's "Victory Valley" isn't added next to it
    rows = feature_demo.societies()
    assert len(rows) > 300 and len({r["name"].lower() for r in rows}) == len(rows)
    assert all(28.3 < float(r["latitude"]) < 28.6 and 76.8 < float(r["longitude"]) < 77.2 for r in rows)
    slug = owner.get("/api/v1/workspace").get_json()["data"]["slug"]

    _run(app, "--workspace", slug, "--only", "societies")
    m = owner.get("/api/v1/site-visits/map").get_json()["data"]["projects"]
    demo = [p for p in m if p["pin_status"] == "auto"]
    assert len(demo) == len(rows) - 1 and not any(p["name"] == "Victory Valley" for p in m) and all(p["latitude"] and p["longitude"] for p in demo)
    vg = next(p for p in demo if p["name"] == "Vipul Greens")
    assert vg["developer"] == "Vipul Ltd" and "Sector 48" in (vg["where"] or "")

    _run(app, "--workspace", slug, "--only", "societies")  # again: nothing new
    assert len(owner.get("/api/v1/site-visits/map").get_json()["data"]["projects"]) == len(m)

    _run(app, "--workspace", slug, "--only", "societies", "--remove")
    left = owner.get("/api/v1/site-visits/map").get_json()["data"]["projects"]
    assert len(left) == len(m) - len(demo) and {p["name"] for p in left} >= {"Ireo Victory Valley"}


def test_demo_data_adds_broker_requirements_with_follow_ups_once_and_takes_them_out(app):
    owner, _ = signup(app)
    _member(app, owner, "sales_rep", "ravi@acme.io")
    slug = owner.get("/api/v1/workspace").get_json()["data"]["slug"]
    _run(app, "--workspace", slug, "--only", "brokers")
    d = owner.get("/api/v1/broker-requirements", query_string={"view": "all"}).get_json()["data"]
    items = d["items"]
    assert len(items) == 12 and {i["kind"] for i in items} == {"has_property", "needs_property"} and {i["deal"] for i in items} == {"sale", "rent"}
    assert {i["status"] for i in items} == {"new", "working", "shared", "closed", "dropped"} and d["counts"]["due"] >= 2
    assert any(len(i["updates"]) > 2 for i in items) and any(i["shared"] for i in items)
    tasks = owner.get("/api/v1/tasks?per_page=100").get_json()["data"]
    assert sum(t["title"].startswith("Follow up with broker") for t in tasks) == 9  # one per open entry with a follow-up date

    _run(app, "--workspace", slug, "--only", "brokers")  # once only
    assert len(owner.get("/api/v1/broker-requirements", query_string={"view": "all"}).get_json()["data"]["items"]) == 12
    _run(app, "--workspace", slug, "--only", "brokers", "--remove")
    assert owner.get("/api/v1/broker-requirements", query_string={"view": "all"}).get_json()["data"]["items"] == []
    assert not any(t["title"].startswith("Follow up with broker") for t in owner.get("/api/v1/tasks?per_page=100").get_json()["data"])

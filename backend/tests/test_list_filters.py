"""Every filter in the Leads filter panel must reach the API without errors."""


def _lead(cl, **kw):
    r = cl.post("/api/v1/leads", json={"first_name": "Meera", "phone": "+919812345678", **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def test_tags_filter_matches_any_tag(client):
    hot = _lead(client, tags=["hot", "nri"])
    inv = _lead(client, first_name="Ravi", phone="+919812345679", tags=["investor"])
    _lead(client, first_name="Asha", phone="+919812345670")
    r = client.get("/api/v1/leads?tags=hot")
    assert r.status_code == 200, r.get_json()
    assert [x["id"] for x in r.get_json()["data"]] == [hot["id"]]
    ids = {x["id"] for x in client.get("/api/v1/leads?tags=nri,investor").get_json()["data"]}
    assert ids == {hot["id"], inv["id"]}


def test_every_panel_filter_answers(client):
    _lead(client, tags=["hot"], intent="buy", bhk="3 BHK", budget_max=20000000)
    for q in ["status=new", "owner_id=me", "owner_id=none", "intent=buy", "bhk=3 BHK", "budget_max_min=1000000&budget_max_max=30000000",
              "source=99acres", "tags=hot", "score_min=0&score_max=100", "follow_up=overdue", "follow_up=none", "first_call=pending",
              "created_at_from=2020-01-01&created_at_to=2099-12-31"]:
        assert client.get(f"/api/v1/leads?{q}").status_code == 200, q


def test_tags_filter_on_contacts_and_deals(client):
    for path in ["contacts", "deals", "companies"]:
        assert client.get(f"/api/v1/{path}?tags=vip").status_code == 200, path

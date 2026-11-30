"""Owner-made flat fields: per size and type, saved with the flat, filtered in Inventory, exported."""


def _flat(cl):
    p = cl.post("/api/v1/projects", json={"name": "Alpha"}).get_json()["data"]
    cl.post(f"/api/v1/projects/{p['id']}/towers", json={"name": "A", "floors": 1, "units_per_floor": 3, "has_ground": False})
    units = cl.get(f"/api/v1/units?project_id={p['id']}&page_size=10").get_json()["data"]
    return sorted(units, key=lambda u: u["number"])


def _field(cl, **kw):
    r = cl.post("/api/v1/custom-fields", json={"entity_type": "unit", **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def test_field_types_and_scope(client):
    f = _field(client, label="Servant room", field_type="checkbox", applies_sizes=["4 BHK", "Penthouse"], required=True)
    assert f["applies_sizes"] == ["4 BHK", "Penthouse"] and f["required"] is False  # a flat field only shows for some flats
    r = _field(client, label="Terrace type", field_type="radio", options=["Side", "Front"], applies_kinds=["apartment"])
    assert r["field_type"] == "radio" and r["applies_kinds"] == ["apartment"]
    bad = client.post("/api/v1/custom-fields", json={"entity_type": "unit", "label": "Wing", "field_type": "radio"})
    assert bad.status_code == 422  # a choice needs options
    lead = client.post("/api/v1/custom-fields", json={"entity_type": "lead", "label": "X", "field_type": "text", "applies_sizes": ["1 BHK"]})
    assert lead.status_code == 422  # sizes are for flats only
    g = client.patch(f"/api/v1/custom-fields/{f['id']}", json={"applies_sizes": ["3 BHK"]}).get_json()["data"]
    assert g["applies_sizes"] == ["3 BHK"]


def test_values_save_with_the_flat_and_follow_its_size(client):
    a, b, c = _flat(client)
    _field(client, label="Servant room", field_type="checkbox", applies_sizes=["4 BHK"])
    _field(client, label="Store room", field_type="dropdown", options=["Small", "Big"])
    _field(client, label="Garden", field_type="multi_select", options=["Front", "Back"], applies_kinds=["villa"])
    r = client.patch(f"/api/v1/units/{a['id']}", json={"bhk": "4 BHK", "custom": {"servant_room": True, "store_room": "Big"}})
    assert r.status_code == 200, r.get_json()
    got = client.get(f"/api/v1/units/{a['id']}").get_json()["data"]
    assert got["custom"] == {"servant_room": True, "store_room": "Big"}  # shown again whenever the flat is opened
    bad = client.patch(f"/api/v1/units/{a['id']}", json={"custom": {"store_room": "Huge"}})
    assert bad.status_code == 422
    # a flat type the field doesn't cover: the answer is dropped
    client.patch(f"/api/v1/units/{a['id']}", json={"custom": {"garden": ["Front"]}})
    assert "garden" not in client.get(f"/api/v1/units/{a['id']}").get_json()["data"]["custom"]
    # changing the size removes answers that no longer apply, and keeps the ones that still do
    client.patch(f"/api/v1/units/{a['id']}", json={"bhk": "2 BHK"})
    assert client.get(f"/api/v1/units/{a['id']}").get_json()["data"]["custom"] == {"store_room": "Big"}
    # "4BHK" typed by hand still counts as 4 BHK
    client.patch(f"/api/v1/units/{b['id']}", json={"bhk": "4BHK", "custom": {"servant_room": True}})
    assert client.get(f"/api/v1/units/{b['id']}").get_json()["data"]["custom"] == {"servant_room": True}


def test_filter_and_export(client):
    a, b, c = _flat(client)
    _field(client, label="Servant room", field_type="checkbox")
    _field(client, label="Store room", field_type="radio", options=["Small", "Big"])
    client.patch(f"/api/v1/units/{a['id']}", json={"custom": {"servant_room": True, "store_room": "Big"}})
    client.patch(f"/api/v1/units/{b['id']}", json={"custom": {"store_room": "Small"}})
    ids = lambda q: {u["id"] for u in client.get(f"/api/v1/units?{q}&page_size=10").get_json()["data"]}  # noqa: E731
    assert ids("ucf_servant_room=true") == {a["id"]}
    assert ids("ucf_servant_room=false") == {b["id"], c["id"]}
    assert ids("ucf_store_room=Big,Small") == {a["id"], b["id"]}
    assert ids("ucf_store_room=Big") == {a["id"]}
    csv = client.get("/api/v1/units/export").data.decode()
    assert "Servant room" in csv.splitlines()[0] and "Store room" in csv.splitlines()[0]


def test_only_the_owner_sets_flat_fields(app):
    from tests.conftest import signup
    from tests.test_phone_privacy import _member

    cl, _ = signup(app)
    admin = _member(app, cl, "admin", "adm@acme.io")
    body = {"entity_type": "unit", "label": "Terrace", "field_type": "checkbox"}
    assert admin.post("/api/v1/custom-fields", json=body).status_code == 403
    f = cl.post("/api/v1/custom-fields", json=body).get_json()["data"]
    assert admin.patch(f"/api/v1/custom-fields/{f['id']}", json={"label": "X"}).status_code == 403
    assert admin.delete(f"/api/v1/custom-fields/{f['id']}").status_code == 403
    assert admin.post("/api/v1/custom-fields", json={**body, "entity_type": "lead"}).status_code == 201  # other records unchanged


def test_project_size_defaults_fill_blank_answers_only(client):
    a, b, c = _flat(client)
    pid = a["project_id"]
    _field(client, label="Servant room", field_type="checkbox", applies_sizes=["4 BHK"])
    _field(client, label="Terrace", field_type="radio", options=["Front", "Side"])
    for u in (a, b):
        client.patch(f"/api/v1/units/{u['id']}", json={"bhk": "4 BHK"})
    client.patch(f"/api/v1/units/{b['id']}", json={"custom": {"servant_room": False}})  # an explicit No stays
    r = client.patch(f"/api/v1/projects/{pid}", json={"sizes": [{"label": "4 BHK", "defaults": {"servant_room": True, "terrace": "Side"}},
                                                               {"label": "2 BHK", "defaults": {"servant_room": True}}]})
    assert r.status_code == 200, r.get_json()
    sizes = r.get_json()["data"]["sizes"]
    assert sizes[0]["defaults"] == {"servant_room": True, "terrace": "Side"} and "defaults" not in sizes[1]  # Servant room isn't a 2 BHK field
    get = lambda u: client.get(f"/api/v1/units/{u['id']}").get_json()["data"]["custom"]  # noqa: E731
    assert get(a) == {"servant_room": True, "terrace": "Side"}
    assert get(b) == {"servant_room": False, "terrace": "Side"}
    assert get(c) == {}  # no size: no defaults
    client.patch(f"/api/v1/units/{c['id']}", json={"bhk": "4BHK"})  # becomes 4 BHK: gets 4 BHK's defaults
    assert get(c) == {"servant_room": True, "terrace": "Side"}
    bad = client.patch(f"/api/v1/projects/{pid}", json={"sizes": [{"label": "4 BHK", "defaults": {"terrace": "Roof"}}]})
    assert bad.status_code == 422


def test_changed_defaults_skip_hand_set_answers_unless_told(client):
    a, b, c = _flat(client)
    pid = a["project_id"]
    _field(client, label="Terrace", field_type="radio", options=["Front", "Side", "None"])
    for u in (a, b, c):
        client.patch(f"/api/v1/units/{u['id']}", json={"bhk": "3 BHK"})
    client.patch(f"/api/v1/projects/{pid}", json={"sizes": [{"label": "3 BHK", "defaults": {"terrace": "Side"}}]})
    get = lambda u: client.get(f"/api/v1/units/{u['id']}").get_json()["data"]  # noqa: E731
    client.patch(f"/api/v1/units/{a['id']}", json={"custom": {"terrace": "Front"}})  # set by hand
    client.patch(f"/api/v1/units/{b['id']}", json={"custom": {"terrace": "Side"}})  # same as the default: still follows it
    assert get(a)["custom_manual"] == ["terrace"] and get(b)["custom_manual"] == []
    sf = client.get(f"/api/v1/projects/{pid}/size-flats").get_json()["data"]
    assert sf == {"3 BHK": {"flats": 3, "by_hand": 1}}
    client.patch(f"/api/v1/projects/{pid}", json={"sizes": [{"label": "3 BHK", "defaults": {"terrace": "None"}}]})
    assert [get(u)["custom"]["terrace"] for u in (a, b, c)] == ["Front", "None", "None"]  # hand-set kept
    client.patch(f"/api/v1/projects/{pid}", json={"apply_defaults": "all", "sizes": [{"label": "3 BHK", "defaults": {"terrace": "Front"}}]})
    assert [get(u)["custom"]["terrace"] for u in (a, b, c)] == ["Front", "Front", "Front"] and get(a)["custom_manual"] == []
    client.patch(f"/api/v1/projects/{pid}", json={"sizes": [{"label": "3 BHK"}]})  # default removed: answers that came from it go
    assert [get(u)["custom"] for u in (a, b, c)] == [{}, {}, {}]

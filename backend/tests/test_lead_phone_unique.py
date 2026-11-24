from app.services.lead_dedupe import key_of
from tests.conftest import signup

LEAD = {"first_name": "Asha", "phone": "+91 98765 43210"}


def test_key_of():
    assert key_of("+91 98765-43210") == key_of("098765 43210") == key_of("9876543210") == "9876543210"
    assert key_of("123") is None and key_of(None) is None and key_of("+91 ••••• •••10") is None


def test_create_and_edit_block_same_number(client):
    a = client.post("/api/v1/leads", json=LEAD)
    assert a.status_code == 201
    r = client.post("/api/v1/leads", json={"first_name": "Bob", "phone": "9876543210"})
    assert r.status_code == 409
    err = r.get_json()["error"]
    assert err["code"] == "duplicate_phone" and err["message"] == "A lead with this number already exists"
    assert err["details"]["lead_id"] == a.get_json()["data"]["id"]
    assert "98765" not in str(err)  # the number is never repeated
    other = client.post("/api/v1/leads", json={"first_name": "Cy", "phone": "+91 91234 56789"}).get_json()["data"]["id"]
    assert client.patch(f"/api/v1/leads/{other}", json={"phone": "098765-43210"}).status_code == 409
    assert client.patch(f"/api/v1/leads/{other}", json={"phone": "+91 91234 56789", "first_name": "Cyrus"}).status_code == 200  # own number is fine
    assert client.patch(f"/api/v1/leads/{other}", json={"phone": "+91 90000 11111"}).status_code == 200
    # leads without a number never clash, and a deleted lead frees its number
    assert client.post("/api/v1/leads", json={"first_name": "N1"}).status_code == 201
    assert client.post("/api/v1/leads", json={"first_name": "N2"}).status_code == 201
    assert client.delete(f"/api/v1/leads/{a.get_json()['data']['id']}").status_code == 204
    assert client.post("/api/v1/leads", json={"first_name": "Bob", "phone": "9876543210"}).status_code == 201


def test_other_company_can_use_same_number(app, client):
    assert client.post("/api/v1/leads", json=LEAD).status_code == 201
    other, _ = signup(app, email="x@other.io", company_name="Other Co")
    assert other.post("/api/v1/leads", json=LEAD).status_code == 201


def test_import_flags_duplicates_and_never_imports_them(client):
    assert client.post("/api/v1/leads", json=LEAD).status_code == 201
    mapping = {"first_name": "First", "phone": "Phone"}
    rows = [{"First": "A", "Phone": "9876543210"}, {"First": "B", "Phone": "+91 90000 00001"}, {"First": "C", "Phone": "090000-00001"}, {"First": "D", "Phone": ""}]
    body = {"entity_type": "leads", "mapping": mapping, "rows": rows}
    v = client.post("/api/v1/import/validate", json=body).get_json()["data"]
    assert sorted(e["row"] for e in v["errors"] if e["field"] == "phone") == [0, 2]
    c = client.post("/api/v1/import/commit", json={**body, "skip_duplicates": False}).get_json()["data"]
    assert c["created"] == 2 and c["skipped"] == 2
    assert client.get("/api/v1/leads?per_page=50").get_json()["meta"]["total"] == 3


def test_website_form_attaches_to_existing_lead(client):
    lid = client.post("/api/v1/leads", json=LEAD).get_json()["data"]["id"]
    tok = client.get("/api/v1/integrations").get_json()["data"]["lead_form"]["token"]
    r = client.post(f"/api/v1/public/forms/{tok}", json={"first_name": "Asha", "phone": "9876543210", "message": "hello again"})
    assert r.status_code == 200
    assert client.get("/api/v1/leads?per_page=50").get_json()["meta"]["total"] == 1
    assert "Enquired again" in str(client.get(f"/api/v1/timeline?entity=lead&id={lid}").get_json())


def test_99acres_enquiry_attaches_to_existing_lead(client):
    lid = client.post("/api/v1/leads", json=LEAD).get_json()["data"]["id"]
    tok = client.get("/api/v1/integrations").get_json()["data"]["lead_form"]["token"]
    r = client.post(f"/api/v1/inbound/99acres/{tok}", json={"QueryId": "Q-1", "SenderName": "Asha R", "SenderMobile": "98765 43210"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["created"] == 0
    assert client.get("/api/v1/leads?per_page=50").get_json()["meta"]["total"] == 1
    assert "Enquired again on 99acres" in str(client.get(f"/api/v1/timeline?entity=lead&id={lid}").get_json())

def test_phone_rejects_letters_and_symbols(client):
    for bad in ("98765abcde", "+91 98765 43210!", "98+76543210", "123"):
        r = client.post("/api/v1/leads", json={"first_name": "Meera", "phone": bad})
        assert r.status_code == 422, (bad, r.get_json())
    for good in ("+91 98765 43210", "98765-43210", "(022) 2345 6789"):
        r = client.post("/api/v1/leads", json={"first_name": "Meera", "phone": good})
        assert r.status_code == 201, (good, r.get_json())
    lid = r.get_json()["data"]["id"]
    assert client.patch(f"/api/v1/leads/{lid}", json={"phone": "call me"}).status_code == 422
    assert client.post("/api/v1/contacts", json={"first_name": "Ravi", "phone": "abc"}).status_code == 422
    assert client.patch("/api/v1/me/preferences", json={"phone": "xyz"}).status_code == 422

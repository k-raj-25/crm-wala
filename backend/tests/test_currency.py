"""A workspace on a currency other than INR: prices read in that currency, and new deals follow it."""
from app.services.comparison import inr


def test_inr_keeps_indian_style():
    assert inr(12500000, currency="INR") == "₹1.25 Cr"
    assert inr(8500000, currency="INR") == "₹85 L"
    assert inr(12345678, currency="INR") == "₹1,23,45,678"


def test_other_currencies_use_their_sign_and_international_commas():
    assert inr(1250000, currency="USD") == "$1.25M"
    assert inr(1234567, currency="USD") == "$1,234,567"
    assert inr(45000.5, currency="EUR") == "€45,000.50"
    assert inr(2_000_000_000, currency="GBP") == "£2B"
    assert inr(950000, currency="AED") == "AED 950,000"


def test_changing_workspace_currency_moves_pipelines_and_new_deals(client):
    r = client.patch("/api/v1/workspace", json={"currency": "usd"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["data"]["currency"] == "USD"
    pipes = client.get("/api/v1/pipelines").get_json()["data"]
    assert pipes and all(p["currency"] == "USD" for p in pipes)
    d = client.post("/api/v1/deals", json={"name": "Villa 12", "value": 1250000}).get_json()["data"]
    assert d["currency"] == "USD"


def test_flat_comparison_shows_workspace_currency(client):
    from tests.test_comparisons import _flats

    client.patch("/api/v1/workspace", json={"currency": "AED"})
    ids = _flats(client)
    client.patch(f"/api/v1/units/{ids[1]}", json={"sale_price": 1500001})
    rows = {r["key"]: r for r in client.get(f"/api/v1/comparisons/preview?ids={','.join(ids)}").get_json()["data"]["rows"]}
    assert rows["price"]["values"][:2] == ["AED 15M", "AED 1,500,001"]

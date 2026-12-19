"""Reports › Marketing & ROI: platforms, budgets, spend (typed in or imported) joined with the CRM's leads, visits and deals."""
import datetime as dt
import io

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Lead, WhatsAppCampaign, WhatsAppCampaignRecipient
from app.services import marketing
from tests.conftest import signup
from tests.test_phone_privacy import _member

TODAY = dt.date.today()
MONTH = TODAY.replace(day=1)
MONTH_END = (MONTH.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)


def _plats(cl) -> dict:
    return {p["key"]: p for p in cl.get("/api/v1/marketing/platforms").get_json()["data"]["platforms"]}


def _ov(cl, **q) -> dict:
    r = cl.get("/api/v1/marketing/overview", query_string={"from": MONTH.isoformat(), "to": MONTH_END.isoformat(), **q})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def _won(cl, deal_id):
    stages = cl.get("/api/v1/pipelines").get_json()["data"][0]["stages"]
    won = next(s for s in stages if s["kind"] == "won")
    assert cl.post(f"/api/v1/deals/{deal_id}/move", json={"stage_id": won["id"]}).status_code == 200


def test_nothing_added_shows_as_not_added_never_zero(app):
    owner, _ = signup(app)
    d = _ov(owner)
    keys = [p["key"] for p in d["platforms"]]
    assert keys == ["meta_ads", "google_ads", "seo", "99acres", "magicbricks", "housing"]
    t = d["totals"]
    assert t["spend"] is None and t["budget"] is None and t["remaining"] is None and t["impressions"] is None
    assert t["cost_per_lead"] is None and t["return_per_rupee"] is None and t["roi_pct"] is None
    steps = {s["key"]: s["value"] for s in d["funnel"]}
    assert steps["impressions"] is None and steps["clicks"] is None and steps["messages"] is None and steps["leads"] == 0
    assert d["messages"]["connected"] is False and d["messages"]["sent"] == 0
    meta = next(p for p in d["platforms"] if p["key"] == "meta_ads")
    assert meta["spend_feed"]["status"] == "not_connected" and meta["spend"] is None


def test_spend_budget_and_crm_join_into_returns(app):
    owner, _ = signup(app)
    p = _plats(owner)
    acres, meta = p["99acres"]["id"], p["meta_ads"]["id"]
    # a 99acres package for the whole month and two days of Meta ads with clicks
    assert owner.post("/api/v1/marketing/spend", json={"platform_id": acres, "start_date": MONTH.isoformat(), "end_date": MONTH_END.isoformat(), "amount": 30000,
                                                        "platform_leads": 40}).status_code == 201
    assert owner.post("/api/v1/marketing/spend", json={"platform_id": meta, "start_date": MONTH.isoformat(), "campaign": "Diwali launch", "amount": 1000,
                                                        "impressions": 20000, "clicks": 300, "messages": 12}).status_code == 201
    again = owner.post("/api/v1/marketing/spend", json={"platform_id": meta, "start_date": MONTH.isoformat(), "campaign": "Diwali launch", "amount": 1500,
                                                         "impressions": 25000, "clicks": 350, "messages": 15})
    assert again.status_code == 200 and again.get_json()["data"]["updated_existing"] is True  # same day + campaign updates, never doubles
    assert owner.post("/api/v1/marketing/budgets", json={"platform_id": acres, "start_date": MONTH.isoformat(), "end_date": MONTH_END.isoformat(), "amount": 50000}).status_code == 201

    # three 99acres leads: one visits and buys a flat for 1 crore, one only gets interested; one Meta lead; one walk-in
    buyer = owner.post("/api/v1/leads", json={"first_name": "Ravi", "source": "99acres", "phone": "+919800000001"}).get_json()["data"]
    keen = owner.post("/api/v1/leads", json={"first_name": "Sita", "source": "99acres", "phone": "+919800000002"}).get_json()["data"]
    owner.post("/api/v1/leads", json={"first_name": "Nobody", "source": "99acres", "phone": "+919800000003"})
    owner.post("/api/v1/leads", json={"first_name": "Fb", "source": "facebook_ads", "phone": "+919800000004"})
    owner.post("/api/v1/leads", json={"first_name": "Walk", "source": "walk_in", "phone": "+919800000005"})
    owner.patch(f"/api/v1/leads/{keen['id']}", json={"status": "qualified"})
    start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
    assert owner.post("/api/v1/meetings", json={"title": "Site visit: Ravi", "kind": "site_visit", "lead_id": buyer["id"], "starts_at": start.isoformat(),
                                                 "ends_at": (start + dt.timedelta(hours=1)).isoformat()}).status_code == 201
    conv = owner.post(f"/api/v1/leads/{buyer['id']}/convert", json={"create_deal": True, "deal_value": 10000000})
    assert conv.status_code == 200, conv.get_json()
    deal_id = owner.get(f"/api/v1/leads/{buyer['id']}").get_json()["data"]["converted_deal_id"]
    _won(owner, deal_id)
    # a second flat bought later by the same client (a new deal on the client, not the lead) still counts for 99acres
    contact_id = owner.get(f"/api/v1/leads/{buyer['id']}").get_json()["data"]["converted_contact_id"]
    owner.post("/api/v1/deals", json={"name": "Ravi shop", "contact_id": contact_id, "value": 5000000})

    d = _ov(owner)
    rows = {r["key"]: r for r in d["platforms"]}
    a = rows["99acres"]
    assert (a["spend"], a["budget"], a["remaining"], a["used_pct"]) == (30000.0, 50000.0, 20000.0, 60.0)
    assert (a["leads"], a["qualified"], a["site_visits"], a["bookings"], a["sales"], a["revenue"]) == (3, 2, 1, 1, 1, 10000000.0)  # the open shop deal is not a booking yet
    assert a["cost_per_lead"] == 10000.0 and a["cost_per_sale"] == 30000.0 and a["return_per_rupee"] == 333.33 and a["platform_leads"] == 40
    m = rows["meta_ads"]
    assert (m["spend"], m["impressions"], m["clicks"], m["messages"], m["leads"], m["sales"]) == (1500.0, 25000, 350, 15, 1, 0)
    assert m["ctr"] == 1.4 and m["budget"] is None and m["remaining"] is None
    assert rows["google_ads"]["spend"] is None and rows["google_ads"]["cost_per_lead"] is None
    t = d["totals"]
    assert t["spend"] == 31500.0 and t["paid_platforms"] == 2 and t["paid_leads"] == 4 and t["cost_per_lead"] == 7875.0
    assert t["impressions"] == 25000 and t["with"]["impressions"] == 1  # only one platform told us its impressions
    assert t["remaining"] == 20000.0  # only 99acres has a budget
    assert [o["source"] for o in d["other_sources"]] == ["walk_in"]
    assert d["campaigns"][0]["campaign"] == "Diwali launch" and d["campaigns"][0]["spend"] == 1500.0
    assert sum(x.get("99acres", 0) for x in d["spend_series"]) == 30000.0  # the package is spread over its days

    # Home's Lead conversion: every lead from these dates and how far each got (Ravi visited and bought, Sita is interested)
    home = owner.get("/api/v1/dashboard").get_json()["data"]["lead_funnel"]
    assert [(s["key"], s["count"]) for s in home] == [("leads", 5), ("qualified", 2), ("site_visits", 1), ("bookings", 1), ("sales", 1)]

    # one platform only
    solo = _ov(owner, platform=acres)
    assert solo["totals"]["spend"] == 30000.0 and solo["totals"]["leads"] == 3 and solo["other_sources"] == []

    # half the month counts half the package and half the budget
    half = owner.get("/api/v1/marketing/overview", query_string={"from": MONTH.isoformat(), "to": (MONTH + dt.timedelta(days=14)).isoformat(), "platform": acres}).get_json()["data"]
    days = (MONTH_END - MONTH).days + 1
    assert half["totals"]["spend"] == round(30000 * 15 / days, 2) and half["totals"]["budget"] == round(50000 * 15 / days, 2)

    # a broker counts their commission, not the flat's price
    assert owner.put("/api/v1/marketing/settings", json={"revenue_basis": "commission", "commission_pct": 2}).status_code == 200
    assert {r["key"]: r for r in _ov(owner)["platforms"]}["99acres"]["revenue"] == 200000.0


def test_lead_sources_belong_to_one_platform_and_custom_platforms(app):
    owner, _ = signup(app)
    p = _plats(owner)
    bad = owner.patch(f"/api/v1/marketing/platforms/{p['google_ads']['id']}", json={"lead_sources": ["google_ads", "99acres"]})
    assert bad.status_code == 422 and "99acres" in bad.get_json()["error"]["message"]
    r = owner.post("/api/v1/marketing/platforms", json={"name": "Newspaper ads", "kind": "offline", "lead_sources": ["Newspaper"]})
    assert r.status_code == 201 and r.get_json()["data"]["lead_sources"] == ["newspaper"] and r.get_json()["data"]["key"] == "newspaper_ads"
    owner.post("/api/v1/leads", json={"first_name": "Paper", "source": "newspaper", "phone": "+919800000011"})
    rows = {x["key"]: x for x in _ov(owner)["platforms"]}
    assert rows["newspaper_ads"]["leads"] == 1
    # hiding a platform keeps its data but leaves it off the report
    assert owner.patch(f"/api/v1/marketing/platforms/{p['housing']['id']}", json={"active": False}).status_code == 200
    assert "housing" not in {x["key"] for x in _ov(owner)["platforms"]}
    # deleting one with entries asks first
    owner.post("/api/v1/marketing/spend", json={"platform_id": p["magicbricks"]["id"], "start_date": MONTH.isoformat(), "amount": 900})
    assert owner.delete(f"/api/v1/marketing/platforms/{p['magicbricks']['id']}").status_code == 409
    assert owner.delete(f"/api/v1/marketing/platforms/{p['magicbricks']['id']}?confirm=1").status_code == 204


def test_import_meta_and_google_exports_with_dry_run_and_undo(app):
    owner, _ = signup(app)
    p = _plats(owner)
    meta_csv = ("Ad performance report\n"  # a title line above the header, as some exports have
                "Reporting starts,Reporting ends,Campaign name,Amount spent (INR),Impressions,Link clicks,Leads,Messaging conversations started\n"
                f"{MONTH},{MONTH},Diwali launch,\"1,200.50\",15000,210,9,4\n"
                f"{MONTH},{MONTH},Diwali launch,300,5000,40,1,0\n"  # a second ad in the same campaign and day adds up
                f"{MONTH + dt.timedelta(days=1)},{MONTH + dt.timedelta(days=1)},Plots ad,800,9000,120,,\n"
                "Total,,,2300.50,29000,370,10,4\n")
    files = {"file": (io.BytesIO(meta_csv.encode()), "meta.csv"), "platform_id": p["meta_ads"]["id"], "dry_run": "1"}
    dry = owner.post("/api/v1/marketing/spend/import", data=files, content_type="multipart/form-data").get_json()["data"]
    assert dry["ok"] and dry["rows"] == 2 and dry["created"] == 2 and dry["batch"] is None and not dry["errors"]
    assert dry["columns"]["amount"] == "Amount spent (INR)" and dry["columns"]["end_date"] == "Reporting ends"
    assert owner.get("/api/v1/marketing/spend").get_json()["meta"]["total"] == 0  # a dry run saves nothing

    files = {"file": (io.BytesIO(meta_csv.encode()), "meta.csv"), "platform_id": p["meta_ads"]["id"]}
    done = owner.post("/api/v1/marketing/spend/import", data=files, content_type="multipart/form-data").get_json()["data"]
    assert done["created"] == 2 and done["batch"]
    t = _ov(owner)["totals"]
    assert t["spend"] == 2300.5 and t["impressions"] == 29000 and t["clicks"] == 370 and t["messages"] == 4

    # the same file again updates instead of doubling
    files = {"file": (io.BytesIO(meta_csv.encode()), "meta.csv"), "platform_id": p["meta_ads"]["id"]}
    again = owner.post("/api/v1/marketing/spend/import", data=files, content_type="multipart/form-data").get_json()["data"]
    assert again["created"] == 0 and again["updated"] == 2 and _ov(owner)["totals"]["spend"] == 2300.5

    # a Google Ads style export with a Platform column instead of a chosen platform, and one bad row
    g_csv = ("Day,Platform,Campaign,Cost,Impr.,Clicks,Conversions\n"
             f"\"{MONTH.strftime('%b')} {MONTH.day}, {MONTH.year}\",Google Ads,Search flats,\"₹2,000\",8000,300,6\n"
             f"{MONTH.strftime('%d/%m/%Y')},Snapchat,Odd one,100,1,1,0\n")
    out = owner.post("/api/v1/marketing/spend/import", data={"file": (io.BytesIO(g_csv.encode()), "google.csv")}, content_type="multipart/form-data").get_json()["data"]
    assert out["rows"] == 1 and len(out["errors"]) == 1 and "Snapchat" in out["errors"][0]["message"]
    assert {r["key"]: r for r in _ov(owner)["platforms"]}["google_ads"]["spend"] == 2000.0

    # undo the Google import
    assert owner.delete(f"/api/v1/marketing/spend?batch={out['batch']}").get_json()["data"]["deleted"] == 1
    assert {r["key"]: r for r in _ov(owner)["platforms"]}["google_ads"]["spend"] is None

    # a monthly sheet for a portal
    m_csv = f"Month,Platform,Spend,Leads\n{MONTH.strftime('%b %Y')},MagicBricks,12000,30\n"
    owner.post("/api/v1/marketing/spend/import", data={"file": (io.BytesIO(m_csv.encode()), "mb.csv")}, content_type="multipart/form-data")
    mb = {r["key"]: r for r in _ov(owner)["platforms"]}["magicbricks"]
    assert mb["spend"] == 12000.0 and mb["platform_leads"] == 30

    # a file without dates or figures explains itself
    bad = owner.post("/api/v1/marketing/spend/import", data={"file": (io.BytesIO(b"Name,Phone\nA,1\n"), "x.csv")}, content_type="multipart/form-data").get_json()["data"]
    assert not bad["ok"] and len(bad["errors"]) == 3


def test_whatsapp_campaign_message_stats(app):
    owner, me = signup(app)
    wid = me["workspace"]["id"]
    now = dt.datetime.now(dt.timezone.utc)
    with app.app_context(), bypass_scope():
        c = WhatsAppCampaign(workspace_id=wid, name="Diwali offer", status="done", total=5)
        db.session.add(c)
        db.session.flush()
        for i, (st, sent, dlv, rd, rep, code) in enumerate([("sent", 1, 1, 1, 1, None), ("sent", 1, 1, 0, 0, None), ("failed", 0, 0, 0, 0, 131049),
                                                             ("opted_out", 1, 1, 1, 1, None), ("skipped", 0, 0, 0, 0, None)]):
            db.session.add(WhatsAppCampaignRecipient(workspace_id=wid, campaign_id=c.id, name=f"P{i}", phone=f"9198000000{i}", status=st, error_code=code,
                                                     sent_at=now if sent else None, delivered_at=now if dlv else None, read_at=now if rd else None,
                                                     replied_at=now if rep else None))
        db.session.commit()
    m = _ov(owner)["messages"]
    assert (m["attempted"], m["sent"], m["delivered"], m["read"], m["replied"], m["failed"], m["blocked"], m["held_back"]) == (4, 3, 3, 2, 2, 1, 1, 1)
    assert m["campaigns"][0]["name"] == "Diwali offer" and m["campaigns"][0]["sent"] == 3


def test_who_can_see_and_change_marketing_money(app):
    owner, _ = signup(app)
    admin = _member(app, owner, "admin", "admin@acme.io")
    manager = _member(app, owner, "manager", "manager@acme.io")
    rep = _member(app, owner, "sales_rep", "rep@acme.io")
    pid = _plats(owner)["99acres"]["id"]
    for cl in (manager, rep):
        assert cl.get("/api/v1/marketing/overview").status_code == 403
        assert cl.post("/api/v1/marketing/spend", json={"platform_id": pid, "start_date": MONTH.isoformat(), "amount": 5}).status_code == 403
    assert admin.get("/api/v1/marketing/overview").status_code == 200
    assert admin.post("/api/v1/marketing/spend", json={"platform_id": pid, "start_date": MONTH.isoformat(), "amount": 5}).status_code == 201


def test_parsers():
    assert marketing.parse_month("Nov 2026") == (dt.date(2026, 11, 1), dt.date(2026, 11, 30))
    assert marketing.parse_month("2026-02") == (dt.date(2026, 2, 1), dt.date(2026, 2, 28))
    assert marketing.parse_month("hello") is None
    assert marketing.parse_day("3 Nov 2026") == dt.date(2026, 11, 3) == marketing.parse_day("Nov 3, 2026") == marketing.parse_day("03/11/2026")
    assert marketing.parse_amount("₹1.2 L") == 120000.0 and marketing.parse_amount("-") is None
    assert marketing.parse_count("12,345") == 12345
    cols = marketing.map_columns(["Day", "Campaign", "Cost", "Cost / conv.", "Impr.", "Clicks"])
    assert cols == {"start_date": 0, "campaign": 1, "amount": 2, "impressions": 4, "clicks": 5}


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._b, self.text = status, body, str(body)
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._b


def test_meta_ads_connection_brings_in_campaign_days(app, monkeypatch):
    from app.services import marketing_feeds

    owner, _ = signup(app)
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(url)
        if url.endswith("/act_123456789"):
            if params["access_token"] == "bad" * 10:
                return _Resp(400, {"error": {"code": 190, "message": "Invalid OAuth access token"}})
            return _Resp(200, {"name": "Acme Realty", "currency": "INR", "account_status": 1})
        if url.endswith("/act_123456789/insights"):
            return _Resp(200, {"data": [
                {"campaign_name": "Diwali launch", "spend": "1520.75", "impressions": "40000", "inline_link_clicks": "610", "date_start": MONTH.isoformat(), "date_stop": MONTH.isoformat(),
                 "actions": [{"action_type": "lead", "value": "11"}, {"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "7"}]},
            ], "paging": {"next": "https://graph.facebook.com/next-page"}})
        if url == "https://graph.facebook.com/next-page":
            return _Resp(200, {"data": [{"campaign_name": "Plots", "spend": "300", "impressions": "9000", "date_start": MONTH.isoformat(), "date_stop": MONTH.isoformat()}]})
        raise AssertionError(url)

    monkeypatch.setattr(marketing_feeds.httpx, "get", fake_get)
    bad = owner.post("/api/v1/marketing/connections/meta_ads", json={"ad_account_id": "act_123456789", "access_token": "bad" * 10})
    assert bad.status_code == 422 and "expired" in bad.get_json()["error"]["message"]
    r = owner.post("/api/v1/marketing/connections/meta_ads", json={"ad_account_id": "act_123456789", "access_token": "EAAG" + "x" * 30})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["result"]["rows"] == 2 and d["connection"]["status"] == "connected" and "Acme Realty" in d["connection"]["account"]
    meta = {x["key"]: x for x in _ov(owner)["platforms"]}["meta_ads"]
    assert (meta["spend"], meta["impressions"], meta["clicks"], meta["platform_leads"], meta["messages"]) == (1820.75, 49000, 610, 11, 7)
    assert meta["spend_feed"]["status"] == "connected"
    # the token never comes back out, and Integrations sends people to Reports to set it up
    assert "EAAG" not in str(owner.get("/api/v1/marketing/connections").get_json())
    assert owner.post("/api/v1/integrations/meta_ads/connect", json={}).status_code == 409
    # a later sync with an expired token asks to reconnect but keeps what came in
    monkeypatch.setattr(marketing_feeds.httpx, "get", lambda url, params=None, timeout=None: _Resp(400, {"error": {"code": 190}}))
    s = owner.post("/api/v1/marketing/connections/meta_ads/sync")
    assert s.status_code == 502
    c = next(x for x in owner.get("/api/v1/marketing/connections").get_json()["data"]["connections"] if x["provider"] == "meta_ads")
    assert c["status"] == "reconnect" and _ov(owner)["totals"]["spend"] == 1820.75
    assert owner.delete("/api/v1/marketing/connections/meta_ads").status_code == 204


def test_google_analytics_organic_visits_become_seo_clicks(app, monkeypatch):
    import time

    from app.core.tenant import tenant_scope
    from app.models import Integration
    from app.services import integrations as integ, marketing_feeds

    owner, me = signup(app)
    wid = me["workspace"]["id"]
    app.config["GOOGLE_CLIENT_ID"] = "cid"
    try:
        start = owner.post("/api/v1/marketing/connections/google_analytics").get_json()["data"]
        assert "analytics.readonly" in start["auth_url"]
    finally:
        app.config["GOOGLE_CLIENT_ID"] = ""
    with app.app_context(), tenant_scope(wid):  # what the Google callback leaves behind
        i = Integration(workspace_id=wid, provider="google_analytics", status="connected", mode="live", account_label="owner@acme.io")
        integ.set_creds(i, {"access_token": "tok", "refresh_token": "r", "expires_at": time.time() + 3600})
        db.session.add(i)
        db.session.commit()
    day = MONTH.strftime("%Y%m%d")
    monkeypatch.setattr(marketing_feeds.httpx, "post", lambda url, json=None, headers=None, timeout=None: _Resp(200, {"rows": [{"dimensionValues": [{"value": day}], "metricValues": [{"value": "321"}]}]})
                        if url.endswith("/properties/412345678:runReport") and headers["Authorization"] == "Bearer tok" else _Resp(403, {}))
    assert owner.put("/api/v1/marketing/connections/google_analytics", json={"property_id": "999999"}).status_code == 422
    r = owner.put("/api/v1/marketing/connections/google_analytics", json={"property_id": "412345678"})
    assert r.status_code == 200 and r.get_json()["data"]["result"]["rows"] == 1
    seo = {x["key"]: x for x in _ov(owner)["platforms"]}["seo"]
    assert seo["clicks"] == 321 and seo["spend"] is None  # visits, not money: SEO cost is still "not added"

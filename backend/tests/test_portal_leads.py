import pytest
import decimal

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Workspace
from app.services.portal_leads import parse_amount, parse_email

# Representative of the 99acres "response on your property" mail after an inbound-parse provider flattens it to text.
SAMPLE_SUBJECT = "You have received a response on your property: 3 BHK Apartment for Sale in Ireo Victory Valley, Sector 67, Gurgaon"
SAMPLE_TEXT = """Dear Sunrise Realty,

A user has shown interest in your property listed on 99acres.com (ID: A73912458)

Details of the user:
Name: Rahul Sharma
Email: rahul.sharma@example.com
Mobile: +91-9876543210
City: Gurgaon
Budget: 1.8 Cr - 2.2 Cr

Message: Hi, I am interested in your 3 BHK in Ireo Victory Valley. Please call me after 6 pm.

Regards,
Team 99acres
"""


def _token(cl):
    return cl.get("/api/v1/integrations").get_json()["data"]["lead_form"]["token"]


def _lead(cl, lid):
    return cl.get(f"/api/v1/leads/{lid}").get_json()["data"]


def _review_first(cl):
    """New leads are assigned straight away by default; these tests are about the review queue."""
    assert cl.put("/api/v1/lead-routing/settings", json={"mode": "review"}).status_code == 200


def test_parse_sample_email():
    e = parse_email(SAMPLE_SUBJECT, SAMPLE_TEXT)
    assert (e.name, e.email, e.phone, e.location) == ("Rahul Sharma", "rahul.sharma@example.com", "+91-9876543210", "Gurgaon")
    assert e.property.startswith("3 BHK Apartment for Sale in Ireo Victory Valley") and e.property_id == "A73912458"
    assert e.message.startswith("Hi, I am interested")
    # HTML tables flatten to "Label\nvalue"
    t = parse_email("New enquiry on 99acres", "Name\nPriya Verma\nMobile Number\n9812345678\nQuery\nIs it still available?")
    assert (t.name, t.phone, t.message) == ("Priya Verma", "9812345678", "Is it still available?")


def test_parse_amount():
    D = decimal.Decimal
    assert parse_amount("₹ 1.25 Cr") == (None, D(12500000))
    assert parse_amount("50 Lac - 1 Cr") == (D(5000000), D(10000000))
    assert parse_amount("85,00,000") == (None, D(8500000))
    assert parse_amount(None) == (None, None)


def test_99acres_email_creates_lead_awaiting_review(client):
    _review_first(client)
    pid = client.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurgaon"}).get_json()["data"]["id"]
    tok = _token(client)
    mail = {"from": "noreply@99acres.com", "to": ["leads@sunrise.in"], "subject": SAMPLE_SUBJECT, "text": SAMPLE_TEXT, "message_id": "<abc123@99acres.com>"}
    # the existing inbound e-mail webhook recognises 99acres mail and routes it to intake
    r = client.post(f"/api/v1/inbound/email/{tok}", json=mail)
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["created"] is True and d["status"] == "pending_review"

    lead = _lead(client, d["lead_id"])
    assert (lead["first_name"], lead["last_name"], lead["email"], lead["phone"]) == ("Rahul", "Sharma", "rahul.sharma@example.com", "+919876543210")
    assert lead["source"] == "99acres" and lead["status"] == "pending_review" and lead["owner_id"] is None and "99acres" in lead["tags"]
    assert (lead["bhk"], lead["property_type"], lead["intent"], lead["location"]) == ("3 BHK", "apartment", "buy", "Gurgaon")
    assert decimal.Decimal(str(lead["budget_min"])) == 18000000 and decimal.Decimal(str(lead["budget_max"])) == 22000000
    assert lead["project_id"] == pid  # the listing names a project in this workspace
    assert lead["custom"]["portal_property_id"] == "A73912458"

    # it shows in the review queue and the status exists in the workspace settings
    assert [x["id"] for x in client.get("/api/v1/leads?status=pending_review").get_json()["data"]] == [d["lead_id"]]
    # the same mail delivered twice does not make a second lead
    again = client.post(f"/api/v1/inbound/email/{tok}", json=mail).get_json()["data"]
    assert again == {**d, "created": False}

    # the owner accepts it: it becomes a normal new enquiry
    r = client.patch(f"/api/v1/leads/{d['lead_id']}", json={"status": "new"})
    assert r.status_code == 200 and r.get_json()["data"]["status"] == "new"


def test_99acres_lead_push(client):
    _review_first(client)
    tok = _token(client)
    batch = {"leads": [
        {"QueryId": "Q-1001", "SenderName": "Anita Desai", "SenderMobile": "9811122233", "SenderEmail": "anita@example.com",
         "Message": "Looking for 2 BHK on rent", "Property": {"Name": "2 BHK Builder Floor, DLF Phase 3", "Id": "R555"}, "City": "Gurgaon"},
        {"QueryId": "Q-1002", "SenderName": "No Contact"},  # nobody to call: rejected, nothing created
    ]}
    r = client.post(f"/api/v1/inbound/99acres/{tok}", json=batch)
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["received"] == 2 and d["created"] == 1 and d["results"][1]["lead_id"] is None
    lead = _lead(client, d["results"][0]["lead_id"])
    assert lead["status"] == "pending_review" and lead["first_name"] == "Anita" and lead["phone"] == "9811122233"
    assert (lead["intent"], lead["bhk"], lead["custom"]["portal_enquiry_id"], lead["custom"]["portal_property_id"]) == ("rent", "2 BHK", "Q-1001", "R555")
    # re-pushing the same enquiry id is idempotent
    assert client.post(f"/api/v1/inbound/99acres/{tok}", json=batch["leads"][0]).get_json()["data"]["created"] == 0
    assert client.post("/api/v1/inbound/99acres/not-a-token", json=batch).status_code == 404
    assert client.post(f"/api/v1/inbound/99acres/{tok}", json=[]).status_code == 422


def test_pending_status_added_to_older_workspaces(client):
    with client.app.app_context(), bypass_scope():
        ws = db.session.query(Workspace).one()
        ws.settings = {**ws.settings, "lead_statuses": [s for s in ws.settings["lead_statuses"] if s["key"] != "pending_review"]}
        db.session.commit()
    tok = _token(client)
    r = client.post(f"/api/v1/inbound/99acres/{tok}", json={"name": "Old Workspace", "mobile": "9800000000", "enquiry_id": "X1"})
    assert r.get_json()["data"]["created"] == 1
    keys = [s["key"] for s in client.get("/api/v1/workspace").get_json()["data"]["lead_statuses"]]
    assert keys[:2] == ["new", "pending_review"]


# ---- connecting a 99acres account and pulling responses ---------------------------------------------------------------

PULL_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Xml ActionStatus="true">
  <Resp>
    <QryDtl ResType="EOI" QueryId="99Q-5001">
      <CmpctLabl>3 BHK Apartment in Ireo Victory Valley, Sector 67, Gurgaon</CmpctLabl>
      <QryInfo>I am interested in this property. Please call me.</QryInfo>
      <RcvdOn>2026-10-25 10:15:00</RcvdOn>
      <ProjId>A73912458</ProjId>
    </QryDtl>
    <CntctDtl><Name>Kavita Rao</Name><Email>kavita@example.com</Email><Phone>+91-9876501234</Phone></CntctDtl>
  </Resp>
  <Resp>
    <QryDtl ResType="CV" QueryId="99Q-5002"><CmpctLabl>2 BHK for Rent in DLF Phase 3</CmpctLabl><QryInfo></QryInfo></QryDtl>
    <CntctDtl><Name>Imran Ali</Name><Phone>9811100000</Phone></CntctDtl>
  </Resp>
</Xml>"""


class _Fake99:
    def __init__(self, reply=PULL_XML, status=200):
        self.reply, self.status, self.calls = reply, status, []

    def post(self, url, data=None, timeout=None):
        import httpx

        self.calls.append(data["xml"])
        return httpx.Response(self.status, text=self.reply)


@pytest.fixture
def acres(monkeypatch):
    from app.services import portal_leads

    f = _Fake99()
    monkeypatch.setattr(portal_leads.httpx, "post", f.post)
    return f


def _card(cl):
    return next(i for i in cl.get("/api/v1/integrations").get_json()["data"]["integrations"] if i["provider"] == "99acres")


def test_connect_99acres_pulls_responses(client, acres):
    _review_first(client)
    assert _card(client)["status"] == "not_connected"
    pid = client.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurgaon"}).get_json()["data"]["id"]
    assert client.post("/api/v1/integrations/99acres/connect", json={"username": "sunrise"}).status_code == 422

    r = client.post("/api/v1/integrations/99acres/connect", json={"username": "sunrise", "password": "s3cret"})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert d["status"] == "connected" and d["account_label"] == "sunrise" and d["result"]["created"] == 2
    assert "<user_name>sunrise</user_name>" in acres.calls[0] and "<pswd>s3cret</pswd>" in acres.calls[0]

    leads = client.get("/api/v1/leads?status=pending_review").get_json()["data"]
    kavita = next(l for l in leads if l["first_name"] == "Kavita")
    assert (kavita["phone"], kavita["email"], kavita["source"], kavita["project_id"]) == ("+919876501234", "kavita@example.com", "99acres", pid)
    full = _lead(client, kavita["id"])
    assert full["custom"]["portal_enquiry_id"] == "99Q-5001" and full["custom"]["portal_property_id"] == "A73912458" and full["bhk"] == "3 BHK"
    assert full["custom"]["portal_raw"]["ResType"] == "EOI"
    imran = _lead(client, next(l["id"] for l in leads if l["first_name"] == "Imran"))
    assert imran["intent"] == "rent"

    # syncing again (or 99acres pushing the same query) never makes a second lead
    s = client.post("/api/v1/integrations/99acres/sync").get_json()["data"]
    assert s["imported"] == 0 and s["result"]["seen"] == 2
    tok = _token(client)
    push = "<Xml><QryId>99Q-5001</QryId><Name>Kavita Rao</Name><Phone>9876501234</Phone><QryInfo>again</QryInfo></Xml>"
    r = client.post(f"/api/v1/inbound/99acres/{tok}", data={"Xml": push})
    assert r.status_code == 200 and b"<status>Y</status>" in r.data
    assert len(client.get("/api/v1/leads?status=pending_review").get_json()["data"]) == 2
    # the password is stored encrypted and never sent back
    assert "s3cret" not in str(client.get("/api/v1/integrations").get_json())


def test_99acres_wrong_login_and_outage(client, acres):
    acres.reply = '<Xml ActionStatus="false"><ErrorCode>3</ErrorCode><Message>Invalid username or password</Message></Xml>'
    r = client.post("/api/v1/integrations/99acres/connect", json={"username": "sunrise", "password": "bad"})
    assert r.status_code == 422 and "Invalid username or password" in r.get_json()["error"]["message"]
    assert _card(client)["status"] != "connected"

    acres.reply = PULL_XML
    assert client.post("/api/v1/integrations/99acres/connect", json={"username": "sunrise", "password": "good"}).status_code == 200
    # 99acres down: an error that the next sync clears by itself
    acres.reply, acres.status = "<html>Service Unavailable</html>", 503
    assert client.post("/api/v1/integrations/99acres/sync").status_code == 502
    assert _card(client)["status"] == "error"
    acres.reply, acres.status = PULL_XML, 200
    assert client.post("/api/v1/integrations/99acres/sync").status_code == 200 and _card(client)["status"] == "connected"
    # later the password changes on 99acres: the card asks to reconnect instead of silently missing leads
    acres.reply = '<Xml ActionStatus="false"><ErrorCode>3</ErrorCode><Message>Invalid username or password</Message></Xml>'
    assert client.post("/api/v1/integrations/99acres/sync").status_code == 502
    c = _card(client)
    assert c["status"] == "reconnect" and "password" in c["last_error"]
    # reconnecting with a blank password keeps the saved one
    acres.reply = PULL_XML
    assert client.post("/api/v1/integrations/99acres/connect", json={"username": "sunrise", "password": ""}).status_code == 200
    assert "<pswd>good</pswd>" in acres.calls[-1]


def test_99acres_background_sync(client, acres):
    from app.jobs import tasks
    from app.models import Integration

    acres.reply = PULL_XML.replace("99Q-5002", "99Q-6002").replace("99Q-5001", "99Q-6001")
    assert client.post("/api/v1/integrations/99acres/connect", json={"username": "sunrise", "password": "good"}).status_code == 200
    n = len(acres.calls)
    with client.app.app_context(), bypass_scope():  # just synced: the job leaves it alone
        assert tasks.sync_99acres()["workspaces"] == 0
        i = db.session.query(Integration).filter_by(provider="99acres").one()
        import datetime as dt

        i.last_synced_at -= dt.timedelta(minutes=20)
        db.session.commit()
    acres.reply = acres.reply.replace("99Q-6001", "99Q-7001").replace("9876501234", "9876509999")  # one new response, from a new person
    with client.app.app_context():
        out = tasks.sync_99acres()
    assert out == {"workspaces": 1, "created": 1} and len(acres.calls) == n + 1


def test_listing_id_is_not_a_budget():
    from app.services.ai.extract import parse_budget

    assert parse_budget("Budget around 1.6 Cr. Please call after 6 pm.\nProperty ID: A81234567") == (None, 16000000.0)

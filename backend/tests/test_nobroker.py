import datetime as dt
import imaplib
from email.message import EmailMessage

import pytest

from app.core.tenant import bypass_scope
from app.extensions import db


def _mail(subject, html=None, text=None, sender="NoBroker <alerts@nobroker.in>", mid="<m1@nobroker.in>"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "sales@sunrise.in", subject, mid
    m.set_content(text or "View this email in your browser.")
    if html:
        m.add_alternative(html, subtype="html")
    return m.as_bytes()


# Representative NoBroker alert: the details sit in an HTML table, the text part only says "view in browser".
ALERT_HTML = """<html><head><style>td{padding:4px}</style></head><body>
<p>Hi Sunrise Realty,</p><p>A buyer is interested in your property <b>3 BHK Flat in Ireo Victory Valley, Sector 67, Gurgaon</b>.</p>
<table><tr><td>Name</td><td>Neha Kapoor</td></tr><tr><td>Mobile</td><td>+91 98111 22334</td></tr>
<tr><td>Email</td><td>neha.k@example.com</td></tr><tr><td>Budget</td><td>1.5 Cr - 1.9 Cr</td></tr>
<tr><td>Message</td><td>Looking to buy a 3 BHK, can visit this Sunday.</td></tr></table>
<p>Team NoBroker &middot; support@nobroker.in</p></body></html>"""
ALERT = _mail("Neha Kapoor is interested in your property", ALERT_HTML)
MASKED = _mail("New lead for your property", text="Name: Arun\nMobile: 98XXXXXX10\nMessage: Is it available?\n", mid="<m2@nobroker.in>")
NEWSLETTER = _mail("Top 10 homes in Gurgaon this week", text="Call us on 9876543210 for help.", mid="<m3@nobroker.in>")


class FakeImap:
    """Just enough IMAP4_SSL for nobroker.sync: login, read-only select, UID SEARCH and UID FETCH."""
    mails: dict = {}
    password = "app-pass"
    logins: list = []
    down = False

    def __init__(self, host, port=993, timeout=None):
        if FakeImap.down:
            raise ConnectionRefusedError("refused")
        self.host, self.untagged_responses = host, {}

    def login(self, user, pw):
        FakeImap.logins.append((self.host, user, pw))
        if pw != FakeImap.password:
            raise imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Invalid credentials (Failure)")

    def select(self, box, readonly=False):
        assert readonly
        self.untagged_responses["UIDVALIDITY"] = [b"7"]
        return "OK", [str(len(self.mails)).encode()]

    def uid(self, cmd, *args):
        if cmd == "SEARCH":
            assert args[-2:] == ("FROM", '"nobroker"')
            return "OK", [" ".join(str(u) for u in sorted(self.mails)).encode()]
        assert args[1] == "(BODY.PEEK[])"  # never marks mail as read
        return "OK", [(b"1 (UID 1 BODY[] {100}", self.mails[int(args[0])]), b")"]

    def logout(self):
        pass


@pytest.fixture
def imap(monkeypatch):
    from app.services import nobroker

    FakeImap.mails, FakeImap.logins, FakeImap.down, FakeImap.password = {11: ALERT, 12: MASKED, 13: NEWSLETTER}, [], False, "app-pass"
    monkeypatch.setattr(nobroker.imaplib, "IMAP4_SSL", FakeImap)
    return FakeImap


def _card(cl):
    return next(i for i in cl.get("/api/v1/integrations").get_json()["data"]["integrations"] if i["provider"] == "nobroker")


def _pending(cl):
    return [l for l in cl.get("/api/v1/leads?status=pending_review").get_json()["data"] if l["source"] == "nobroker"]


def test_connect_mailbox_reads_nobroker_alerts(client, imap):
    assert _card(client)["status"] == "not_connected"
    pid = client.post("/api/v1/projects", json={"name": "Ireo Victory Valley", "city": "Gurgaon"}).get_json()["data"]["id"]
    # unknown domain: the IMAP server has to be given
    r = client.post("/api/v1/integrations/nobroker/connect", json={"username": "sales@sunrise.in", "password": "app-pass"})
    assert r.status_code == 422 and "host" in r.get_json()["error"]["details"]
    r = client.post("/api/v1/integrations/nobroker/connect", json={"username": "sunrise.leads@gmail.com", "password": "app-pass"})
    assert r.status_code == 200, r.get_json()
    d = r.get_json()["data"]
    assert imap.logins[-1][0] == "imap.gmail.com"  # guessed from the address
    assert d["status"] == "connected" and d["account_label"] == "sunrise.leads@gmail.com"
    assert d["result"] == {**d["result"], "seen": 2, "created": 1, "hidden": 1}  # the newsletter is not an enquiry

    [lead] = _pending(client)
    full = client.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]
    assert (full["first_name"], full["last_name"], full["phone"], full["email"]) == ("Neha", "Kapoor", "+919811122334", "neha.k@example.com")
    assert full["tags"] and "nobroker" in full["tags"] and full["project_id"] == pid and full["bhk"] == "3 BHK" and full["intent"] == "buy"
    assert full["custom"]["portal"] == "nobroker" and full["custom"]["portal_via"] == "email"

    # the next check only reads new mail; the same alert forwarded to the email webhook is not added twice
    imap.mails[14] = _mail("Rahul wants to contact you", text="Name: Rahul Jain\nPhone: 9900011122\n", mid="<m4@nobroker.in>")
    s = client.post("/api/v1/integrations/nobroker/sync").get_json()["data"]
    assert s["imported"] == 1 and s["result"]["seen"] == 1
    tok = client.get("/api/v1/integrations").get_json()["data"]["lead_form"]["token"]
    fwd = {"from": "alerts@nobroker.in", "subject": "Rahul wants to contact you", "text": "Name: Rahul Jain\nPhone: 9900011122\n", "message_id": "<m4@nobroker.in>"}
    r = client.post(f"/api/v1/inbound/email/{tok}", json=fwd)
    assert r.status_code == 200 and r.get_json()["data"]["created"] is False
    assert len(_pending(client)) == 2
    assert "app-pass" not in str(client.get("/api/v1/integrations").get_json())


def test_wrong_password_outage_and_reconnect(client, imap):
    r = client.post("/api/v1/integrations/nobroker/connect", json={"username": "a@gmail.com", "password": "normal-password"})
    assert r.status_code == 422 and "app password" in r.get_json()["error"]["message"]
    assert _card(client)["status"] != "connected"
    assert client.post("/api/v1/integrations/nobroker/connect", json={"username": "a@gmail.com", "password": "app-pass"}).status_code == 200
    imap.down = True
    assert client.post("/api/v1/integrations/nobroker/sync").status_code == 502 and _card(client)["status"] == "error"
    imap.down = False
    assert client.post("/api/v1/integrations/nobroker/sync").status_code == 200 and _card(client)["status"] == "connected"
    imap.password = "changed"  # the app password was revoked
    assert client.post("/api/v1/integrations/nobroker/sync").status_code == 502
    assert _card(client)["status"] == "reconnect"
    imap.password = "app-pass"  # blank password on a reconnect keeps the saved one
    assert client.post("/api/v1/integrations/nobroker/connect", json={"username": "a@gmail.com", "password": ""}).status_code == 200
    assert imap.logins[-1][2] == "app-pass"


def test_use_company_email(client, imap, monkeypatch):
    from app.services import company_email

    r = client.post("/api/v1/integrations/nobroker/connect", json={"use_company_email": True})
    assert r.status_code == 422
    monkeypatch.setattr(company_email, "verify", lambda creds: None)
    r = client.put("/api/v1/emails/company", json={"preset": "zoho", "host": "smtp.zoho.in", "port": 587, "username": "sales@sunrise.in", "password": "app-pass",
                                                   "from_address": "sales@sunrise.in", "from_name": "Sunrise"})
    assert r.status_code == 200, r.get_json()
    assert client.get("/api/v1/integrations").get_json()["data"]["company_mailbox"] == "sales@sunrise.in"
    r = client.post("/api/v1/integrations/nobroker/connect", json={"use_company_email": True})
    assert r.status_code == 200, r.get_json()
    assert imap.logins[-1] == ("imap.zoho.in", "sales@sunrise.in", "app-pass")


def test_nobroker_push_and_background_check(client, imap):
    from app.jobs import tasks
    from app.models import Integration

    tok = client.get("/api/v1/integrations").get_json()["data"]["lead_form"]["token"]
    r = client.post(f"/api/v1/inbound/nobroker/{tok}", json={"lead_id": "NB-77", "name": "Sana Mirza", "phone": "9822233344", "project": "2 BHK for rent in DLF Phase 3"})
    assert r.status_code == 200 and r.get_json()["data"]["created"] == 1
    assert client.post(f"/api/v1/inbound/nobroker/{tok}", json={"lead_id": "NB-77", "name": "Sana Mirza", "phone": "9822233344"}).get_json()["data"]["created"] == 0
    assert _pending(client)[0]["first_name"] == "Sana"

    assert client.post("/api/v1/integrations/nobroker/connect", json={"username": "a@gmail.com", "password": "app-pass"}).status_code == 200
    with client.app.app_context(), bypass_scope():
        assert tasks.sync_nobroker()["workspaces"] == 0  # just checked
        i = db.session.query(Integration).filter_by(provider="nobroker").one()
        i.last_synced_at -= dt.timedelta(minutes=20)
        db.session.commit()
    imap.mails[20] = _mail("Enquiry for your property", text="Name: Vikram\nMobile: 9811000099\n", mid="<m9@nobroker.in>")
    with client.app.app_context():
        assert tasks.sync_nobroker() == {"workspaces": 1, "created": 1}


def test_html_to_text():
    from app.services.nobroker import html_to_text

    assert html_to_text("<table><tr><td>Name</td><td>A&amp;B</td></tr></table><script>x()</script>") == "Name\nA&B"

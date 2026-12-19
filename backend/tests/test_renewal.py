"""No billing for now: a 15-day trial, then "Contact sales to renew". The owner's phone emails every admin (urgent) and
shows in the admin panel until an admin extends the trial or marks it contacted."""
import datetime as dt

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import EmailLog, Workspace
from app.models.base import utcnow
from tests.conftest import signup
from tests.test_admin_and_security import admin_login, make_admin


def test_trial_ends_then_owner_asks_to_renew(app):
    adm = admin_login(app, *make_admin(app))
    assert adm.put("/admin-api/v1/settings/sales_contact", json={"value": {"phone": "+91 99999 00000", "email": "sales@crmwala.com"}}).status_code == 200
    cl, me = signup(app)
    wid = me["workspace"]["id"]
    with app.app_context(), bypass_scope():
        ws = db.session.get(Workspace, wid)
        assert 14 <= (ws.trial_ends_at - utcnow()).days <= 15
        ws.trial_ends_at = utcnow() - dt.timedelta(minutes=1)
        db.session.commit()
    assert cl.get("/api/v1/leads").status_code == 402
    assert cl.get("/api/v1/auth/me").get_json()["data"]["subscription"]["access"]["reason"] == "trial_expired"  # the app can show the screen
    r = cl.get("/api/v1/workspace/renewal").get_json()["data"]
    assert r["sales"] == {"phone": "+91 99999 00000", "email": "sales@crmwala.com"} and r["requested_at"] is None
    assert cl.post("/api/v1/workspace/renewal", json={"phone": "not a phone"}).status_code == 422
    assert cl.post("/api/v1/workspace/renewal", json={"phone": "+91 98765 43210"}).get_json()["data"]["phone"] == "+91 98765 43210"
    cl.post("/api/v1/workspace/renewal", json={"phone": "+91 98765 43211"})  # a changed number doesn't email again
    with app.app_context(), bypass_scope():
        sent = db.session.query(EmailLog).filter_by(template_key="renewal_request").all()
        assert [e.to_address for e in sent] == ["root@crmwala.dev"] and sent[0].subject.startswith("[Urgent]")
    rows = adm.get("/admin-api/v1/workspaces?status=renewal").get_json()["data"]
    assert [(w["id"], w["renewal_phone"]) for w in rows] == [(wid, "+91 98765 43211")]
    assert adm.post(f"/admin-api/v1/workspaces/{wid}/extend-trial", json={"days": 30, "reason": "renewed"}).status_code == 200
    assert adm.get("/admin-api/v1/workspaces?status=renewal").get_json()["data"] == []
    assert cl.get("/api/v1/leads").status_code == 200

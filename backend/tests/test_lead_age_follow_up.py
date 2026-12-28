"""Feature 103: lead age and working days since the first contact, the follow-up's Done button, and the alternate phone number."""
import datetime as dt
import uuid

from app.extensions import db
from app.models import Activity, Lead
from app.services import attendance
from tests.conftest import signup
from tests.test_attendance import _user_id
from tests.test_lead_visibility import _lead
from tests.test_phone_privacy import _member
from tests.test_sales_funnel import _build, _list


def _get(cl, lead):
    return cl.get(f"/api/v1/leads/{lead['id']}").get_json()["data"]


def _call(cl, lead, outcome, at):
    r = cl.post("/api/v1/calls", json={"lead_id": lead["id"], "outcome": outcome, "status": "completed", "occurred_at": at.isoformat()})
    assert r.status_code == 201, r.get_json()


def _backdate(app, lead, at):
    with app.app_context():
        from app.core.tenant import bypass_scope

        with bypass_scope():
            db.session.query(Lead).filter(Lead.id == lead["id"]).update({"created_at": at})
            db.session.query(Activity).filter(Activity.lead_id == lead["id"]).update({"occurred_at": at})
            db.session.commit()


def test_the_counter_runs_for_every_lead_someone_contacted(app):
    """Everyone the sales funnel calls Connected, plus those who were rung and didn't pick up."""
    owner, _ = signup(app)
    _build(owner)
    rows = owner.get("/api/v1/leads?per_page=100").get_json()["data"]
    assert sorted(l["first_name"] for l in rows if l["contacted_at"]) == sorted([*_list(owner, "connected"), "NoAnswer"])
    assert sorted(l["first_name"] for l in rows if l["contacted_days"] is None) == ["New"]
    assert all(l["age_days"] == 0 for l in rows)


def test_working_days_skip_weekly_offs_and_holidays_and_start_at_the_first_call(app):
    owner, _ = signup(app)
    zone = attendance.ZoneInfo("Asia/Kolkata")
    day = dt.datetime.now(zone).replace(hour=0, minute=1, second=0, microsecond=0)
    lead = _lead(owner, "Asha")
    _backdate(app, lead, day - dt.timedelta(days=20))
    assert (_get(owner, lead)["age_days"], _get(owner, lead)["contacted_days"]) == (20, None)

    _call(owner, lead, "no_answer", day - dt.timedelta(days=14))  # ringing them is enough
    _call(owner, lead, "connected", day - dt.timedelta(days=2))  # a later call doesn't restart it
    assert _get(owner, lead)["contacted_days"] == 12  # 14 days, less two Sundays

    holiday = day.date() - dt.timedelta(days=3)
    if holiday.weekday() == 6:
        holiday -= dt.timedelta(days=1)
    r = owner.put("/api/v1/attendance/settings", json={"holidays": [{"date": holiday.isoformat(), "name": "Founder's day"}]})
    assert r.status_code == 200, r.get_json()
    d = _get(owner, lead)
    assert (d["age_days"], d["contacted_days"]) == (20, 11)


def test_follow_up_done_clears_the_date_and_keeps_it_on_the_timeline(app):
    owner, _ = signup(app)
    lead = _lead(owner, "Asha", next_follow_up_at="2026-12-01T05:30:00+00:00")
    r = owner.post(f"/api/v1/leads/{lead['id']}/follow-up/done", json={})
    assert r.status_code == 200 and r.get_json()["data"]["next_follow_up_at"] is None
    line = next(a for a in owner.get(f"/api/v1/timeline?entity=lead&id={lead['id']}").get_json()["data"] if a["title"] == "Follow-up done")
    assert "01 Dec 2026, 11:00 AM" in line["body"]
    assert owner.post(f"/api/v1/leads/{lead['id']}/follow-up/done", json={}).status_code == 409  # a second press adds nothing


def test_alternate_phone_is_as_private_as_the_first_and_survives_conversion(app):
    owner, _ = signup(app)
    rep, mgr = _member(app, owner, "sales_rep", "rep@acme.io"), _member(app, owner, "manager", "mgr@acme.io")
    lead = _lead(owner, "Asha", _user_id(rep), alternate_phone="+91 98111 22334")
    url = f"/api/v1/leads/{lead['id']}"
    assert _get(owner, lead)["alternate_phone"] == "+91 98111 22334"
    assert owner.patch(url, json={"alternate_phone": "abc"}).status_code == 422
    assert "98111 22334" in owner.get("/api/v1/leads/export").get_data(as_text=True)

    masked = _get(rep, lead)["alternate_phone"]
    assert masked == "+91 ••••• •••34" and "98111" not in rep.get("/api/v1/leads").get_data(as_text=True)
    assert rep.patch(url, json={"alternate_phone": masked}).status_code == 200  # the edit form sends back what it was given
    assert rep.patch(url, json={"alternate_phone": "+91 90000 00000"}).status_code == 403
    assert rep.post(f"{url}/reveal-phone", json={}).status_code == 403
    assert _get(owner, lead)["alternate_phone"] == "+91 98111 22334"
    assert owner.put("/api/v1/lead-visibility/settings", json={"manager": "all"}).status_code == 200
    assert mgr.post(f"{url}/reveal-phone", json={}).get_json()["data"]["alternate_phone"] == "+91 98111 22334"

    contact = owner.post(f"{url}/convert", json={}).get_json()["data"]["contact_id"]
    assert owner.get(f"/api/v1/contacts/{contact}").get_json()["data"]["other_phones"] == ["+91 98111 22334"]


def test_a_message_someone_wrote_starts_the_counter_and_a_reply_or_campaign_does_not(app):
    owner, _ = signup(app)
    lead = _lead(owner, "Asha")
    now = dt.datetime.now(dt.timezone.utc)
    _backdate(app, lead, now - dt.timedelta(days=9))

    def line(days, by=None, **data):
        with app.app_context():
            from app.core.tenant import bypass_scope

            with bypass_scope():
                row = db.session.get(Lead, uuid.UUID(lead["id"]))
                db.session.add(Activity(workspace_id=row.workspace_id, type="whatsapp", title="WhatsApp", lead_id=row.id, user_id=by, data=data,
                                        occurred_at=now - dt.timedelta(days=days)))
                if by and not data:
                    row.last_contacted_at = now - dt.timedelta(days=days)
                db.session.commit()

    me = uuid.UUID(_user_id(owner))
    line(8)
    line(7, me, campaign_id="x")
    assert _get(owner, lead)["contacted_at"] is None
    line(3, me)
    assert dt.datetime.fromisoformat(_get(owner, lead)["contacted_at"]) == now - dt.timedelta(days=3)

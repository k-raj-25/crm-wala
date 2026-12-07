import datetime as dt
import itertools
import uuid

from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import Call, Lead, Meeting, Note, Workspace
from app.services import quiet_leads
from tests.conftest import signup
from tests.test_phone_privacy import _member

_phones = itertools.count(9876600100)
UTC = dt.timezone.utc


def _user_id(cl) -> str:
    return cl.get("/api/v1/auth/me").get_json()["data"]["user"]["id"]


def _lead(cl, **kw) -> dict:
    r = cl.post("/api/v1/leads", json={"first_name": "Quiet", "last_name": "Lead", "phone": f"+91{next(_phones)}", **kw})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["data"]


def _age(app, lead_id, days, contacted_days_ago=None):
    """Make a lead `days` old (and, optionally, last contacted that many days ago)."""
    with app.app_context(), bypass_scope():
        lead = db.session.get(Lead, uuid.UUID(lead_id))
        now = dt.datetime.now(UTC)
        lead.created_at = now - dt.timedelta(days=days)
        lead.last_contacted_at = now - dt.timedelta(days=contacted_days_ago) if contacted_days_ago is not None else None
        db.session.commit()


def _ws_id(app, lead_id):
    with app.app_context(), bypass_scope():
        return db.session.get(Lead, uuid.UUID(lead_id)).workspace_id


def _add(app, lead_id, model, days_ago, **kw):
    with app.app_context(), bypass_scope():
        lead = db.session.get(Lead, uuid.UUID(lead_id))
        at = dt.datetime.now(UTC) - dt.timedelta(days=days_ago)
        if model is Call:
            obj = Call(workspace_id=lead.workspace_id, lead_id=lead.id, occurred_at=at, **kw)
        elif model is Meeting:
            obj = Meeting(workspace_id=lead.workspace_id, lead_id=lead.id, title="Site visit", kind="site_visit", starts_at=at, ends_at=at + dt.timedelta(hours=1), **kw)
        else:
            obj = Note(workspace_id=lead.workspace_id, lead_id=lead.id, **kw)
            db.session.add(obj)
            db.session.flush()
            obj.created_at = at
        db.session.add(obj)
        db.session.commit()


def _quiet_ids(app, lead_id, user_id, days=15):
    with app.app_context(), bypass_scope():
        ws = db.session.get(Workspace, _ws_id(app, lead_id))
        return {str(lead.id) for lead in quiet_leads.quiet_leads(ws, uuid.UUID(user_id), days)}


def _setup(app):
    owner, _ = signup(app)
    rep = _member(app, owner, "sales_rep", "quiet-rep@acme.io")
    return owner, rep


def test_interest_in_notes_is_read_both_ways():
    assert quiet_leads.mentions_interest("Very interested in the 3 BHK, wants to visit Sunday")
    assert quiet_leads.mentions_interest("Liked tower B")
    assert not quiet_leads.mentions_interest("Not interested any more")
    assert not quiet_leads.mentions_interest("no interest, budget too low")
    assert not quiet_leads.mentions_interest("Didn't pick up")
    assert not quiet_leads.mentions_interest(None)


def test_which_leads_count_as_quiet(app):
    owner, rep = _setup(app)
    rid = _user_id(rep)
    quiet = _lead(owner, owner_id=rid, status="contacted")
    _age(app, quiet["id"], 40, contacted_days_ago=20)
    _add(app, quiet["id"], Call, 3, status="completed", outcome="no_answer", direction="outbound")  # unanswered: still quiet

    never_touched = _lead(owner, owner_id=rid)  # new and never approached: left alone
    _age(app, never_touched["id"], 40)

    called = _lead(owner, owner_id=rid, status="contacted")
    _age(app, called["id"], 40, contacted_days_ago=20)
    _add(app, called["id"], Call, 5, status="completed", outcome="connected", direction="outbound")

    visited = _lead(owner, owner_id=rid, status="qualified")
    _age(app, visited["id"], 40, contacted_days_ago=20)
    _add(app, visited["id"], Meeting, 4, status="completed")

    keen = _lead(owner, owner_id=rid, status="contacted")
    _age(app, keen["id"], 40, contacted_days_ago=20)
    _add(app, keen["id"], Note, 2, body="Client is interested, will call back after Diwali")

    cold_note = _lead(owner, owner_id=rid, status="contacted")
    _age(app, cold_note["id"], 40, contacted_days_ago=20)
    _add(app, cold_note["id"], Note, 2, body="Not interested, phone switched off")

    recent = _lead(owner, owner_id=rid, status="contacted")
    _age(app, recent["id"], 40, contacted_days_ago=3)

    closed = _lead(owner, owner_id=rid, status="lost")
    _age(app, closed["id"], 40, contacted_days_ago=20)

    someone_else = _lead(owner, status="contacted")  # the owner's lead, not the rep's
    _age(app, someone_else["id"], 40, contacted_days_ago=20)

    assert _quiet_ids(app, quiet["id"], rid) == {quiet["id"], cold_note["id"]}
    # a shorter window: the lead contacted 3 days ago is still not quiet for 7 days, the others are
    assert recent["id"] not in _quiet_ids(app, quiet["id"], rid, days=7)
    # the window is the setting: 25 days and the leads contacted 20 days ago aren't quiet yet
    assert _quiet_ids(app, quiet["id"], rid, days=25) == set()


def test_settings_only_the_owner_changes_and_limits_hold(app):
    owner, rep = _setup(app)
    v = owner.get("/api/v1/quiet-leads/settings").get_json()["data"]
    assert v["settings"] == {"enabled": True, "days": 15, "weekday": 0} and v["can_edit"]
    assert owner.put("/api/v1/quiet-leads/settings", json={"days": 6}).status_code == 422
    assert owner.put("/api/v1/quiet-leads/settings", json={"days": 31}).status_code == 422
    assert owner.put("/api/v1/quiet-leads/settings", json={"weekday": 7}).status_code == 422
    r = owner.put("/api/v1/quiet-leads/settings", json={"days": 20, "weekday": 3})
    assert r.status_code == 200 and r.get_json()["data"]["settings"] == {"enabled": True, "days": 20, "weekday": 3}
    assert rep.put("/api/v1/quiet-leads/settings", json={"days": 7}).status_code == 403
    assert not rep.get("/api/v1/quiet-leads/settings").get_json()["data"]["can_edit"]


def test_popup_shows_on_the_chosen_day_once_and_rep_marks_dead_in_bulk(app):
    owner, rep = _setup(app)
    rid = _user_id(rep)
    a = _lead(owner, owner_id=rid, status="contacted")
    b = _lead(owner, owner_id=rid, status="contacted")
    other = _lead(owner, status="contacted")  # not the rep's
    for x in (a, b, other):
        _age(app, x["id"], 30, contacted_days_ago=16)

    with app.app_context(), bypass_scope():
        ws = db.session.get(Workspace, _ws_id(app, a["id"]))
        today = quiet_leads.today_local(ws).weekday()

    owner.put("/api/v1/quiet-leads/settings", json={"days": 15, "weekday": (today + 1) % 7})
    d = rep.get("/api/v1/quiet-leads/due").get_json()["data"]
    assert d["show"] is False and d["items"] == []  # not the check day
    assert {i["id"] for i in rep.get("/api/v1/quiet-leads").get_json()["data"]["items"]} == {a["id"], b["id"]}  # the list still opens any day

    owner.put("/api/v1/quiet-leads/settings", json={"weekday": today})
    d = rep.get("/api/v1/quiet-leads/due").get_json()["data"]
    assert d["show"] is True and {i["id"] for i in d["items"]} == {a["id"], b["id"]} and d["days"] == 15

    r = rep.post("/api/v1/quiet-leads/mark-dead", json={"ids": [a["id"], other["id"]]})
    assert r.status_code == 200 and r.get_json()["data"] == {"affected": 1, "skipped": 1}
    lead = rep.get(f"/api/v1/leads/{a['id']}").get_json()["data"]
    assert lead["status"] == "lost" and lead["lost_reason"].startswith("Dead lead")
    assert owner.get(f"/api/v1/leads/{other['id']}").get_json()["data"]["status"] == "contacted"
    assert rep.get("/api/v1/quiet-leads/due").get_json()["data"]["show"] is False  # once a day

    # closing the pop-up also keeps it away for the day
    owner_due = owner.get("/api/v1/quiet-leads/due").get_json()["data"]
    assert owner_due["show"] is True and [i["id"] for i in owner_due["items"]] == [other["id"]]
    assert owner.post("/api/v1/quiet-leads/seen").status_code == 200
    assert owner.get("/api/v1/quiet-leads/due").get_json()["data"]["show"] is False

    owner.put("/api/v1/quiet-leads/settings", json={"enabled": False})
    assert rep.get("/api/v1/quiet-leads/due").get_json()["data"]["show"] is False

"""Starter mode: new workspaces see basic features only; a Super Admin switches add-on packs on per workspace."""
from app.core.features import ALL_PACKS
from app.core.tenant import bypass_scope
from app.extensions import db
from app.models import AuditLog, Notification, Workspace
from app.services import addon_usage, help_guide
from tests.conftest import signup
from tests.test_admin_and_security import admin_login, make_admin


def _ws(app):
    with app.app_context(), bypass_scope():
        return str(db.session.query(Workspace.id).filter(Workspace.sandbox_of.is_(None)).scalar())


def test_new_workspace_is_starter_and_admin_switches_packs(app):
    cl, _ = signup(app, starter=True)
    me = cl.get("/api/v1/auth/me").get_json()["data"]
    assert set(me["features"]) == {"custom_fields"}  # basic only
    # a pack that is off is refused by the server too
    assert cl.post("/api/v1/integrations/whatsapp/connect", json={}).status_code == 402
    assert cl.post("/api/v1/roles", json={"name": "Lead", "permissions": []}).status_code == 402
    guide = cl.get("/api/v1/help/guide").get_json()["data"]["articles"]
    assert not any(a["id"] == "whatsapp-campaigns" for a in guide) and any(a["id"] == "add-lead" for a in guide)

    wid = _ws(app)
    adm = admin_login(app, *make_admin(app))
    d = adm.get(f"/admin-api/v1/workspaces/{wid}").get_json()["data"]
    assert d["addons"] == [] and [p["key"] for p in d["packs"]] == ALL_PACKS
    assert adm.put(f"/admin-api/v1/workspaces/{wid}/addons", json={"addons": ["nope"]}).status_code == 422
    r = adm.put(f"/admin-api/v1/workspaces/{wid}/addons", json={"addons": ["email", "whatsapp_integration"]})
    assert r.status_code == 200 and r.get_json()["data"]["addons"] == ["whatsapp_integration", "email"]  # stored in pack order

    feats = set(cl.get("/api/v1/auth/me").get_json()["data"]["features"])
    assert {"whatsapp_integration", "email", "email_tracking", "custom_fields"} == feats
    assert any(a["id"] == "whatsapp-campaigns" for a in cl.get("/api/v1/help/guide").get_json()["data"]["articles"])
    with app.app_context(), bypass_scope():
        assert db.session.query(AuditLog).filter_by(action="admin.addons_changed").count() == 1
        assert db.session.query(Notification).filter(Notification.title.like("%is now on%")).count() == 2

    adm.put(f"/admin-api/v1/workspaces/{wid}/addons", json={"addons": []})
    assert set(cl.get("/api/v1/auth/me").get_json()["data"]["features"]) == {"custom_fields"}


def test_usage_report_finds_used_packs(app):
    signup(app, starter=True)
    wid = _ws(app)
    with app.app_context(), bypass_scope():
        from app.models import Tag
        db.session.add(Tag(workspace_id=wid, name="VIP"))
        db.session.commit()
        rows = addon_usage.report()
        assert [r["used"] for r in rows] == [["advanced_permissions"]]
        assert addon_usage.apply(rows) == 1
        assert db.session.get(Workspace, wid).addons == ["advanced_permissions"]


def test_every_help_article_pack_exists():
    assert {a["feature"] for a in help_guide.ARTICLES} - {None} <= set(ALL_PACKS)


def test_pack_off_is_refused_by_its_api_and_skipped_by_its_job(app):
    """Guards Starter mode on the server: a hidden pack can't be reached by an old link, and its jobs leave queued work waiting."""
    import datetime as dt

    from app.jobs.tasks import send_scheduled_emails
    from app.models import Email, User

    cl, _ = signup(app, starter=True)
    assert cl.get("/api/v1/rentals").status_code == 402  # blueprint-wide: the Rentals pack is off
    assert cl.get("/api/v1/leads").status_code == 200  # basic
    wid = _ws(app)
    with app.app_context(), bypass_scope():
        uid = db.session.query(User.id).scalar()
        db.session.add(Email(workspace_id=wid, user_id=uid, status="scheduled", subject="Hi", body="Hello", to_addresses=["a@b.io"],
                             scheduled_at=dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)))
        db.session.commit()
        assert send_scheduled_emails() == {"sent": 0}
        assert db.session.query(Email.status).scalar() == "scheduled"  # paused, not failed
        db.session.get(Workspace, wid).addons = ["rentals"]
        db.session.commit()
    assert cl.get("/api/v1/rentals").status_code == 200


def test_gated_blueprints_exist(app):
    from app.core.features import BLUEPRINT_FEATURE, PACKS

    assert set(BLUEPRINT_FEATURE) <= set(app.blueprints)
    assert {p for v in BLUEPRINT_FEATURE.values() for p in ((v,) if isinstance(v, str) else v)} <= set(PACKS)

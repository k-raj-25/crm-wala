"""Web push: subscribing, and an alert reaching the person's browser the moment it is saved."""
import json

import pytest

from app.services import push
from tests.conftest import signup

FCM = "https://fcm.googleapis.com/fcm/send/abc123"


@pytest.fixture()
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(push, "_webpush", lambda **kw: calls.append(kw))
    return calls


def _sub(cl, endpoint=FCM):
    return cl.post("/api/v1/push/subscribe", json={"endpoint": endpoint, "keys": {"p256dh": "BKey", "auth": "AuthKey"}})


def test_config_gives_one_public_key_that_stays_the_same(app):
    owner, _ = signup(app)
    a = owner.get("/api/v1/push/config").get_json()["data"]
    b = owner.get("/api/v1/push/config").get_json()["data"]
    assert a["enabled"] and a["public_key"] == b["public_key"] and len(a["public_key"]) > 80


def test_only_real_push_services_are_accepted(app):
    owner, _ = signup(app)
    assert _sub(owner).status_code == 200
    for bad in ("http://fcm.googleapis.com/x", "https://169.254.169.254/latest", "https://evil.example.com/fcm.googleapis.com",
                "https://fcm.googleapis.com.evil.io/x"):
        assert _sub(owner, bad).status_code == 400, bad
    assert _sub(owner, "https://updates.push.services.mozilla.com/wpush/v2/x").status_code == 200
    assert _sub(owner, "https://web.push.apple.com/QX").status_code == 200


def test_new_alert_is_pushed_after_it_is_saved(app, sent):
    owner, _ = signup(app)
    _sub(owner)
    assert owner.post("/api/v1/push/test").status_code == 200
    assert len(sent) == 1
    call = sent[0]
    assert call["subscription_info"] == {"endpoint": FCM, "keys": {"p256dh": "BKey", "auth": "AuthKey"}}
    data = json.loads(call["data"])
    assert data["title"] == "Test alert" and data["link"] == "/app/notifications" and data["id"]
    # the same alert is in the bell with the same id, so the page can show it once
    bell = owner.get("/api/v1/notifications").get_json()["data"]
    assert bell[0]["id"] == data["id"]


def test_nothing_is_pushed_when_the_save_is_rolled_back(app, sent):
    owner, _ = signup(app)
    _sub(owner)
    me = owner.get("/api/v1/auth/me").get_json()["data"]
    from app.extensions import db
    from app.services import notifications
    with app.app_context():
        from app.core.tenant import tenant_scope
        with tenant_scope(me["workspace"]["id"]):
            notifications.notify(me["workspace"]["id"], [me["user"]["id"]], "system", "Never saved")
            db.session.rollback()
            db.session.commit()
    assert sent == []


def test_a_dropped_browser_is_forgotten(app, monkeypatch):
    from pywebpush import WebPushException

    class Gone:
        status_code = 410

    def boom(**kw):
        raise WebPushException("gone", response=Gone())

    monkeypatch.setattr(push, "_webpush", boom)
    owner, _ = signup(app)
    _sub(owner)
    owner.post("/api/v1/push/test")
    from app.extensions import db
    from app.models import PushSubscription
    with app.app_context():
        assert db.session.query(PushSubscription).count() == 0


def test_unsubscribe_on_sign_out(app, sent):
    owner, _ = signup(app)
    _sub(owner)
    assert owner.post("/api/v1/push/unsubscribe", json={"endpoint": FCM}).status_code == 200
    owner.post("/api/v1/push/test")
    assert sent == []

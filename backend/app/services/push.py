"""Web push: alerts reach a person's browser or installed app the moment they are created, even when the CRM is closed.

How it fits together:
- The browser subscribes through the CRM's service worker and sends us its push address (`endpoint`) and keys.
- `notifications.notify()` queues a push for each alert it saves. Once the database commit goes through, the queue is sent
  from a short background thread, so the person whose action caused the alert never waits for it.
- Google, Mozilla, Apple and Microsoft run the push services that deliver it, so there is no extra server to run or pay for.
- The server's own key pair (VAPID) is made on first use and kept in platform_settings, the private half encrypted.
  VAPID_PRIVATE_KEY / VAPID_PUBLIC_KEY in the environment take precedence, for running several separate deployments.
"""
from __future__ import annotations

import base64
import json
import logging
import threading
import uuid
from urllib.parse import urlparse

from flask import current_app
from sqlalchemy import event
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import crypto
from app.extensions import db
from app.models import PlatformSetting, PushSubscription
from app.models.base import utcnow

log = logging.getLogger(__name__)

KEY_SETTING = "web_push_vapid"
QUEUE = "push_queue"
MAX_PER_USER = 10
# Only real push services, so the server can never be pointed at an internal address.
ALLOWED_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", ".push.services.mozilla.com", "push.services.mozilla.com",
                 ".push.apple.com", ".notify.windows.com")


def endpoint_allowed(endpoint: str) -> bool:
    try:
        u = urlparse(endpoint)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h.lstrip(".") or (h.startswith(".") and host.endswith(h)) for h in ALLOWED_HOSTS)


# ---- the server's key pair -------------------------------------------------------------------------------------------

def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _new_keys() -> dict:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    priv = ec.generate_private_key(ec.SECP256R1())
    raw_priv = priv.private_numbers().private_value.to_bytes(32, "big")
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {"public": _b64url(pub), "private_enc": crypto.encrypt(_b64url(raw_priv))}


_cache: dict | None = None


def keys() -> dict:
    """{'public': base64url, 'private': base64url}. Made once and shared by every worker."""
    global _cache
    env_pub, env_priv = current_app.config.get("VAPID_PUBLIC_KEY"), current_app.config.get("VAPID_PRIVATE_KEY")
    if env_pub and env_priv:
        return {"public": env_pub, "private": env_priv}
    if _cache:
        return _cache
    row = db.session.get(PlatformSetting, KEY_SETTING)
    if row is None or not row.value.get("public"):
        # Two workers may get here at once: the first insert wins and both read that one back.
        db.session.execute(insert(PlatformSetting).values(key=KEY_SETTING, value=_new_keys(),
                                                          description="Web push key pair (made automatically)").on_conflict_do_nothing())
        db.session.commit()
        row = db.session.get(PlatformSetting, KEY_SETTING)
        db.session.refresh(row)
    _cache = {"public": row.value["public"], "private": crypto.decrypt(row.value["private_enc"])}
    return _cache


def public_key() -> str:
    return keys()["public"]


# ---- subscriptions ---------------------------------------------------------------------------------------------------

def subscribe(user_id, endpoint: str, p256dh: str, auth: str, user_agent: str | None = None) -> PushSubscription:
    sub = db.session.query(PushSubscription).filter_by(endpoint=endpoint).one_or_none()
    if sub is None:
        sub = PushSubscription(endpoint=endpoint)
        db.session.add(sub)
    sub.user_id, sub.p256dh, sub.auth, sub.user_agent = user_id, p256dh, auth, (user_agent or "")[:300] or None
    db.session.flush()
    # keep the newest few per person, so old browsers they no longer use don't pile up
    extra = (db.session.query(PushSubscription.id).filter(PushSubscription.user_id == user_id)
             .order_by(PushSubscription.updated_at.desc()).offset(MAX_PER_USER).all())
    if extra:
        db.session.query(PushSubscription).filter(PushSubscription.id.in_([e[0] for e in extra])).delete(synchronize_session=False)
    return sub


def unsubscribe(user_id, endpoint: str) -> None:
    db.session.query(PushSubscription).filter_by(user_id=user_id, endpoint=endpoint).delete()


# ---- sending ---------------------------------------------------------------------------------------------------------

def queue(user_id, payload: dict) -> None:
    """Called while an alert is being saved. Nothing is sent unless the save is committed."""
    db.session.info.setdefault(QUEUE, []).append((str(user_id), payload))


@event.listens_for(Session, "after_commit")
def _after_commit(session):
    items = session.info.pop(QUEUE, None)
    if not items:
        return
    try:
        app = current_app._get_current_object()
    except RuntimeError:
        return
    t = threading.Thread(target=_run, args=(app, items), name="web-push", daemon=True)
    t.start()
    if app.testing:
        t.join()


@event.listens_for(Session, "after_rollback")
def _after_rollback(session):
    session.info.pop(QUEUE, None)


def _run(app, items) -> None:
    with app.app_context():
        try:
            send_now(items)
        except Exception:  # never let a push problem surface anywhere else
            log.exception("web push failed")
        finally:
            db.session.remove()


def _webpush(**kw):
    from pywebpush import webpush

    return webpush(**kw)


def send_now(items: list[tuple[str, dict]]) -> int:
    from pywebpush import WebPushException

    by_user: dict[str, list[dict]] = {}
    for uid, payload in items:
        by_user.setdefault(uid, []).append(payload)
    subs = db.session.query(PushSubscription).filter(PushSubscription.user_id.in_([uuid.UUID(u) for u in by_user])).all()
    if not subs:
        return 0
    k = keys()
    claims_sub = current_app.config.get("VAPID_SUBJECT") or current_app.config.get("WEB_ORIGIN") or "mailto:support@crmwala.app"
    if not str(claims_sub).startswith(("https://", "mailto:")):
        claims_sub = "mailto:support@crmwala.app"
    sent, gone = 0, []
    for s in subs:
        for payload in by_user.get(str(s.user_id), [])[-5:]:
            try:
                _webpush(subscription_info={"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}},
                         data=json.dumps(payload), vapid_private_key=k["private"], vapid_claims={"sub": claims_sub},
                         ttl=3600, timeout=10, headers={"Urgency": "high"})
                sent += 1
                s.last_sent_at = utcnow()
            except WebPushException as e:
                code = getattr(e.response, "status_code", None)
                if code in (404, 410):  # the browser dropped this subscription
                    gone.append(s.id)
                    break
                log.warning("web push to %s failed: %s", urlparse(s.endpoint).hostname, e)
            except Exception as e:  # network trouble: the alert is still in the bell
                log.warning("web push to %s failed: %s", urlparse(s.endpoint).hostname, e)
    if gone:
        db.session.query(PushSubscription).filter(PushSubscription.id.in_(gone)).delete(synchronize_session=False)
    db.session.commit()
    return sent

"""Web push: the browser's subscription, and a test alert (Settings, Notifications)."""
from __future__ import annotations

from flask import Blueprint, g, request

from app.core.auth import protect
from app.core.errors import bad_request
from app.core.responses import ok
from app.extensions import db, limiter
from app.services import notifications, push

bp = Blueprint("push", __name__, url_prefix="/api/v1/push")


@bp.get("/config")
@protect(workspace=False, allow_restricted=True)
def config():
    return ok({"enabled": True, "public_key": push.public_key()})


@bp.post("/subscribe")
@protect(workspace=False, allow_restricted=True)
@limiter.limit("30 per hour")
def subscribe():
    b = request.get_json(silent=True) or {}
    endpoint = str(b.get("endpoint") or "")
    k = b.get("keys") or {}
    p256dh, auth = str(k.get("p256dh") or ""), str(k.get("auth") or "")
    if not endpoint or len(endpoint) > 1000 or not p256dh or len(p256dh) > 200 or not auth or len(auth) > 100:
        raise bad_request("That browser subscription isn't complete.")
    if not push.endpoint_allowed(endpoint):
        raise bad_request("That browser's push service isn't supported.")
    push.subscribe(g.user.id, endpoint, p256dh, auth, request.headers.get("User-Agent"))
    db.session.commit()
    return ok({"ok": True})


@bp.post("/unsubscribe")
@protect(workspace=False, allow_restricted=True)
def unsubscribe():
    endpoint = str((request.get_json(silent=True) or {}).get("endpoint") or "")
    if endpoint:
        push.unsubscribe(g.user.id, endpoint)
        db.session.commit()
    return ok({"ok": True})


@bp.post("/test")
@protect(allow_restricted=True)
@limiter.limit("10 per hour")
def test():
    """Sends the person a sample alert, so they can see it arrive on this device."""
    notifications.notify(g.workspace.id, [g.user.id], "system", "Test alert", "Alerts will pop up like this, even with the CRM closed.",
                         "/app/notifications")
    db.session.commit()
    return ok({"ok": True})

"""Photos, videos, stickers, voice notes and documents that clients send on WhatsApp.

Meta's webhook never carries the file itself, only a media ID. To show it we ask the Graph API for a short-lived
download URL (it needs the access token and expires after about five minutes), download the file and keep it in our
own storage as a FileAsset linked to the lead or client. Meta keeps received media for about 30 days, so we fetch it
straight after the webhook (in the background, so Meta gets its 200 at once) and retry when someone opens the chat.

Limits: only common photo/video/audio/document types are kept, and nothing over WHATSAPP_MEDIA_MAX_MB (default 25 MB,
which covers every photo, video, sticker and voice note WhatsApp allows; only very large documents are skipped).
Kept files count towards the plan's storage like any upload.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading

import httpx
from flask import current_app

from app.extensions import db
from app.models import FileAsset, Integration, WhatsAppMessage, Workspace
from app.models.base import utcnow
from app.services import integrations, storage

log = logging.getLogger("app.whatsapp")

MEDIA_TYPES = ("image", "video", "audio", "sticker", "document")
LABELS = {"image": "Photo", "video": "Video", "audio": "Voice note", "sticker": "Sticker", "document": "Document"}
ALLOWED_MIME = {
    "image/jpeg", "image/png", "image/webp", "image/gif",
    "video/mp4", "video/3gpp", "video/quicktime",
    "audio/aac", "audio/mp4", "audio/mpeg", "audio/amr", "audio/ogg", "audio/opus",
    "application/pdf", "text/plain", "text/csv",
    "application/msword", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-powerpoint", "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif", "video/mp4": ".mp4", "video/3gpp": ".3gp",
       "video/quicktime": ".mov", "audio/aac": ".aac", "audio/mp4": ".m4a", "audio/mpeg": ".mp3", "audio/amr": ".amr", "audio/ogg": ".ogg",
       "audio/opus": ".opus", "application/pdf": ".pdf", "text/plain": ".txt", "text/csv": ".csv"}
MAX_ATTEMPTS = 3
# Meta deletes received media after about 30 days. Only a file at least this old is called "expired"; a younger file that
# Meta won't give us is a connection or permission problem, and the chat says that instead of blaming the 30 days.
META_KEEPS = dt.timedelta(days=28)
# pending: not fetched yet · ready: kept in our storage · failed: couldn't fetch yet (retried in the background)
# error: Meta refused or kept failing, with the reason in media_error (retried only when someone opens it)
# expired: Meta no longer has it (30 days) · too_large / unsupported: deliberately not kept · no_space: plan storage full
RETRYABLE = ("pending", "failed", "error")
REASONS = {
    "token": "WhatsApp's access token has expired or was revoked, so the CRM can't download files. Reconnect WhatsApp in Integrations, then try again.",
    "blocked": "Meta blocked the CRM's access to WhatsApp files ({detail}). Fix it in Meta Business settings or reconnect WhatsApp in Integrations, then try again.",
    "not_found": "WhatsApp wouldn't hand over this file ({detail}). It's too new to have expired, so the WhatsApp connection is usually missing a "
                 "permission or uses a token from another Meta app. Reconnect WhatsApp in Integrations, then try again.",
    "unreachable": "Couldn't reach WhatsApp to get this file. Try again in a minute.",
    "meta_error": "WhatsApp didn't send this file ({detail}). Try again in a minute.",
}


def max_bytes() -> int:
    return int(current_app.config.get("WHATSAPP_MEDIA_MAX_MB", 25)) * 1024 * 1024


def base_mime(mime: str | None) -> str:
    return (mime or "").split(";")[0].strip().lower()


def inbound_data(m: dict) -> dict:
    """What we remember about a received file, from the webhook message (no download yet)."""
    t = m.get("type")
    media = m.get(t) or {}
    if t not in MEDIA_TYPES or not media.get("id"):
        return {}
    d = {"media_id": str(media["id"])[:100], "mime_type": base_mime(media.get("mime_type"))[:120], "media_status": "pending"}
    if media.get("filename"):
        d["filename"] = str(media["filename"])[:200]
    if t == "audio" and media.get("voice"):
        d["voice"] = True
    if t == "sticker" and media.get("animated"):
        d["animated"] = True
    return d


def _safe_name(m: WhatsAppMessage, mime: str) -> str:
    name = (m.data or {}).get("filename") or f"whatsapp-{(m.data or {}).get('type') or 'file'}-{m.created_at:%Y%m%d-%H%M%S}{EXT.get(mime, '')}"
    return "".join(ch for ch in name if ch.isalnum() or ch in " ._-()")[:200] or "whatsapp-file"


def _set(m: WhatsAppMessage, status: str, **extra) -> str:
    m.data = {**(m.data or {}), "media_status": status, **extra}
    return status


def _age(m: WhatsAppMessage) -> dt.timedelta:
    created = m.created_at or utcnow()
    if created.tzinfo is None:
        created = created.replace(tzinfo=dt.timezone.utc)
    return utcnow() - created


def can_retry(m: WhatsAppMessage) -> bool:
    """Worth asking Meta again: still waiting, failed, refused for a fixable reason, or marked expired too early (older
    versions called every refusal "expired", even for a file received yesterday)."""
    data = m.data or {}
    status = data.get("media_status")
    return bool(data.get("media_id")) and (status in RETRYABLE or (status == "expired" and _age(m) < META_KEEPS))


def _meta_error(r: httpx.Response) -> tuple[int | None, int | None, str]:
    try:
        e = r.json().get("error", {}) or {}
    except ValueError:
        return None, None, r.text[:160]
    detail = (e.get("error_data", {}) or {}).get("details") or e.get("message") or r.text[:160]
    return e.get("code"), e.get("error_subcode"), str(detail)[:160]


def _refused(i: Integration, m: WhatsAppMessage, r: httpx.Response, attempts: int) -> str:
    """Meta answered GET /<media id> with an error. Say what really happened: only an old file can have expired."""
    code, sub, detail = _meta_error(r)
    log.warning("whatsapp media %s refused by Meta: %s code=%s sub=%s %s", (m.data or {}).get("media_id"), r.status_code, code, sub, detail)
    meta = {"media_attempts": attempts, "media_meta_code": code, "media_meta_detail": detail}
    if code == 190 or r.status_code == 401:
        i.status, i.last_error = "reconnect", "WhatsApp access token expired or was revoked. Reconnect to keep messaging."
        return _set(m, "error", media_error="token", **meta)
    if code in (3, 10, 200) or (code is not None and 200 <= code <= 299) or r.status_code == 403:
        return _set(m, "error", media_error="blocked", **meta)
    if code in (4, 80007, 130429) or r.status_code == 429 or r.status_code >= 500:
        return _set(m, "failed" if attempts < MAX_ATTEMPTS else "error", media_error="meta_error", **meta)
    if _age(m) >= META_KEEPS:  # 400/404 "does not exist" on a file this old: Meta's 30 days are up
        return _set(m, "expired", media_error=None, **meta)
    return _set(m, "error", media_error="not_found", **meta)


def fetch(i: Integration, m: WhatsAppMessage) -> str:
    """Download one received file from Meta into our storage. Returns the new media_status; never raises."""
    data = m.data or {}
    if not can_retry(m):
        return data.get("media_status") or "none"
    attempts = int(data.get("media_attempts", 0)) + 1
    token = integrations.get_creds(i).get("access_token")
    graph = f"https://graph.facebook.com/{current_app.config['WHATSAPP_GRAPH_VERSION']}"
    try:
        r = httpx.get(f"{graph}/{data['media_id']}", headers={"Authorization": f"Bearer {token}"}, timeout=15)
        if r.status_code >= 400:
            return _refused(i, m, r, attempts)
        info = r.json()
        mime = base_mime(info.get("mime_type") or data.get("mime_type"))
        size = int(info.get("file_size") or 0)
        if mime not in ALLOWED_MIME:
            return _set(m, "unsupported", mime_type=mime, media_attempts=attempts)
        if size > max_bytes():
            return _set(m, "too_large", mime_type=mime, size_bytes=size, media_attempts=attempts)
        ws = db.session.get(Workspace, m.workspace_id)
        from app.services.features import plan_limits
        from app.services.usage import current_usage

        limit_mb = plan_limits(ws).get("storage_mb") if ws else None
        if limit_mb is not None and current_usage(ws)["storage_mb"] + size / (1024 * 1024) > limit_mb:
            return _set(m, "no_space", mime_type=mime, size_bytes=size, media_attempts=attempts)
        # The download URL is only valid for a few minutes and needs the same bearer token.
        dl = httpx.get(info["url"], headers={"Authorization": f"Bearer {token}"}, timeout=60, follow_redirects=True)
        if dl.status_code >= 400:
            return _refused(i, m, dl, attempts)
        content = dl.content
        if len(content) > max_bytes():
            return _set(m, "too_large", mime_type=mime, size_bytes=len(content), media_attempts=attempts)
        if not content:
            raise ValueError("empty download")
    except (httpx.HTTPError, ValueError, KeyError) as e:
        log.warning("whatsapp media %s fetch failed (attempt %s): %r", data.get("media_id"), attempts, e)
        why = "unreachable" if isinstance(e, httpx.TransportError) else "meta_error"
        return _set(m, "failed" if attempts < MAX_ATTEMPTS else "error", media_error=why, media_attempts=attempts,
                    media_meta_detail=None if why == "unreachable" else str(e)[:160])
    import io

    name = _safe_name(m, mime)
    key = storage.new_key(m.workspace_id, name)
    storage.get_storage().put(key, io.BytesIO(content), mime)
    fa = FileAsset(workspace_id=m.workspace_id, filename=name, storage_key=key, mime_type=mime, size_bytes=len(content), uploaded_by=None,
                   doc_kind="whatsapp", lead_id=m.lead_id, contact_id=m.contact_id, company_id=m.company_id, deal_id=m.deal_id)
    db.session.add(fa)
    db.session.flush()
    m.file_id = fa.id
    return _set(m, "ready", mime_type=mime, size_bytes=len(content), media_attempts=attempts, fetched_at=utcnow().isoformat(),
                media_error=None, media_meta_code=None, media_meta_detail=None)


def reason(m: WhatsAppMessage) -> str | None:
    """Plain-English reason a received file couldn't be fetched, or None."""
    data = m.data or {}
    status = data.get("media_status")
    if status == "expired":
        if _age(m) >= META_KEEPS:
            return "No longer available. WhatsApp keeps files for about 30 days."
        return "Couldn't get this from WhatsApp. Try again."  # marked expired by an older version; it's too new for that
    if status not in ("failed", "error"):
        return None
    detail = data.get("media_meta_detail") or "no reason given"
    return REASONS.get(data.get("media_error") or "", REASONS["meta_error"]).format(detail=detail)


def refetch_lost(i: Integration, m: WhatsAppMessage, lost: FileAsset) -> str:
    """The kept copy of a received file is gone from storage (a server whose disk is wiped on every deploy or restart, or
    a moved uploads folder). Meta still has it for about 30 days, so fetch it again under a fresh attempt count."""
    lost.deleted_at = utcnow()
    m.file_id = None
    _set(m, "pending", media_attempts=0, lost_at=utcnow().isoformat())
    return fetch(i, m)


def process(workspace_id, limit: int = 20) -> dict:
    """Fetch this workspace's received files that are still waiting. Runs in a job (RLS bypassed) or a thread."""
    i = integrations.get(workspace_id, "whatsapp")
    if i is None or not i.credentials_enc:
        return {"fetched": 0}
    rows = db.session.query(WhatsAppMessage).filter(WhatsAppMessage.workspace_id == workspace_id, WhatsAppMessage.direction == "inbound",
                                                   WhatsAppMessage.data["media_status"].astext.in_(("pending", "failed"))) \
        .order_by(WhatsAppMessage.created_at.desc()).limit(limit).all()
    out: dict[str, int] = {}
    for m in rows:
        s = fetch(i, m)
        out[s] = out.get(s, 0) + 1
        db.session.commit()
    return out


def kick(workspace_id) -> None:
    """Fetch new files now that the webhook is committed, without keeping Meta waiting for our reply."""
    from app.jobs import tasks

    app = current_app._get_current_object()
    if app.testing:
        tasks.fetch_whatsapp_media(str(workspace_id))
    elif app.config.get("CELERY_ALWAYS_EAGER"):
        def run():
            with app.app_context():
                tasks.fetch_whatsapp_media(str(workspace_id))
        threading.Thread(target=run, name="wa-media", daemon=True).start()
    else:
        tasks.fetch_whatsapp_media.delay(str(workspace_id))


def media_view(m: WhatsAppMessage, file: FileAsset | None) -> dict | None:
    """The `media` part of a chat message: what kind of file, and whether it can be shown."""
    data = m.data or {}
    if m.direction == "inbound":
        t = data.get("type")
        if t not in MEDIA_TYPES or not data.get("media_id"):
            return None
        status = data.get("media_status", "pending")
        why = reason(m)
        if status == "ready" and file is None:
            status, why = "removed", "This file was deleted from the CRM."  # the kept file was deleted from the record's Files
        elif status == "expired" and can_retry(m):
            status = "error"  # an older version called it expired; it's too new, so offer a retry
        mime = file.mime_type if file else data.get("mime_type")
        return {"type": t, "status": status, "mime_type": mime, "filename": file.filename if file else data.get("filename"),
                "size_bytes": file.size_bytes if file else data.get("size_bytes"), "voice": bool(data.get("voice")), "reason": why}
    if file is None:
        if data.get("filename"):  # sent, but the file has since been deleted
            return {"type": "document", "status": "removed", "mime_type": None, "filename": data["filename"], "size_bytes": None, "voice": False,
                    "reason": "This file was deleted from the CRM."}
        return None
    m_ = file.mime_type
    t = "image" if m_.startswith("image/") else "video" if m_.startswith("video/") else "audio" if m_.startswith("audio/") else "document"
    return {"type": t, "status": "ready", "mime_type": m_, "filename": file.filename, "size_bytes": file.size_bytes, "voice": bool(data.get("voice")),
            "reason": None}

"""AI notes from a recording: what was said (transcript) and what it means (summary, key points, action items, next step).

Used for three kinds of recording:
- a call between colleagues in Team chat (recorded in the browser of whoever pressed Record),
- a call with a client through the company number (the calling provider keeps the recording; we fetch it when asked),
- a meeting or site visit recorded on the lead's Meetings tab.

Hearing the audio needs a workspace AI key that can transcribe (OpenAI's). The summary uses whichever AI the workspace set up.
Both can take longer than a web request should wait, so `run_later` does the work in a short background thread after the
request has been saved, and the screen asks again until `status` says "done" or "failed".
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
from typing import Callable

from flask import current_app, g
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.extensions import db
from app.models.base import utcnow
from app.services.ai import settings as ai_settings

log = logging.getLogger(__name__)
MAX_AUDIO = 24 * 1024 * 1024  # what the transcription service accepts in one go
MAX_TRANSCRIPT = 60_000

PROMPT = (
    "Below is the transcript of a {what} at an Indian real-estate company (it may be English, Hindi or Hinglish). Return JSON with: "
    "summary (3-6 short lines in plain English, what was discussed and agreed), key_points (up to 6 short strings), "
    "action_items (list of {{text, owner (a person's first name if one was named, else null), due (ISO date or null)}}), "
    "decisions (up to 4 short strings), next_step (one line or null), follow_up_at (ISO local date-time if a follow-up time was agreed, else null), "
    "sentiment (positive|neutral|negative, how the {other} sounded), language (english|hindi|hinglish). "
    "Never include phone numbers. Known context: {context}\n\nTranscript:\n{transcript}"
)


def can_hear() -> bool:
    cfg = ai_settings.resolve()
    return bool(ai_settings.PROVIDERS.get(cfg.provider, {}).get("audio")) and cfg.source != "basic"


def need_hearing() -> None:
    if not can_hear():
        raise ApiError(400, "ai_audio_unsupported", "AI notes from a recording need an OpenAI key in Settings → AI assistant (it is what turns the audio into text).")


def transcribe(audio: bytes, filename: str, mime: str) -> str:
    from app.services.ai import features

    if len(audio) > MAX_AUDIO:
        raise ApiError(413, "recording_too_large", "This recording is over 24 MB, too long for AI notes in one go.")
    return (features.transcribe(audio, filename, mime) or "").strip()[:MAX_TRANSCRIPT]


def _fallback(transcript: str) -> dict:
    lines = [s.strip() for s in transcript.replace("\n", " ").split(".") if s.strip()]
    return {"summary": ". ".join(lines[:4])[:600] or "Nothing clear was said in the recording.", "key_points": [], "action_items": [], "decisions": [],
            "next_step": None, "follow_up_at": None, "sentiment": "neutral", "language": "english"}


def summarize(transcript: str, *, what: str, other: str = "people", context: dict | None = None) -> dict:
    from app.services.ai import assistant

    if not transcript.strip():
        return {**_fallback(""), "summary": "The recording had no speech the AI could make out."}
    prompt = PROMPT.format(what=what, other=other, context=assistant.ctx(context or {}), transcript=transcript[-24000:])
    data = assistant.structured("call_summary", prompt, {"fallback": _fallback(transcript)}, "call_summary", tier="smart", max_tokens=1200)
    out = _fallback(transcript)
    out.update({k: data.get(k) for k in out if data.get(k) not in (None, "")})
    out["summary"] = str(out["summary"])[:1500]
    out["key_points"] = [str(x)[:200] for x in (out.get("key_points") or [])][:6]
    out["decisions"] = [str(x)[:200] for x in (out.get("decisions") or [])][:4]
    items = []
    for a in (out.get("action_items") or [])[:8]:
        if isinstance(a, str):
            a = {"text": a}
        if isinstance(a, dict) and a.get("text"):
            items.append({"text": str(a["text"])[:240], "owner": (str(a["owner"])[:60] if a.get("owner") else None), "due": a.get("due") or None})
    out["action_items"] = items
    if out.get("sentiment") not in ("positive", "neutral", "negative"):
        out["sentiment"] = "neutral"
    return out


def working(by_user_id) -> dict:
    return {"status": "working", "at": utcnow().isoformat(), "by": str(by_user_id) if by_user_id else None}


def done(result: dict, by_user_id) -> dict:
    return {**result, "status": "done", "at": utcnow().isoformat(), "by": str(by_user_id) if by_user_id else None}


def failed(message: str) -> dict:
    return {"status": "failed", "error": message[:300], "at": utcnow().isoformat()}


def stale(ai: dict | None, minutes: int = 6) -> bool:
    """A "working" mark left behind by a server restart should not block asking again."""
    if not ai or ai.get("status") != "working":
        return True
    try:
        return utcnow() - dt.datetime.fromisoformat(ai["at"]) > dt.timedelta(minutes=minutes)
    except (KeyError, ValueError, TypeError):
        return True


# ---- running after the request ---------------------------------------------------------------------------------------

def run_later(job: Callable[[], None]) -> None:
    """Run `job` once this request's changes are committed, in a background thread that acts as the same person in the same
    workspace (so AI usage, limits and the workspace's AI key are theirs). In tests it runs straight away."""
    app = current_app._get_current_object()
    ws_id, user_id = g.workspace.id, g.user.id
    perms = set(getattr(g, "permissions", set()))
    features_ = set(getattr(g, "features", set()))

    def go():
        with app.app_context():
            from app.core.tenant import set_tenant
            from app.models import User, Workspace, WorkspaceMember

            try:
                set_tenant(ws_id)
                g.workspace = db.session.get(Workspace, ws_id)
                g.user = db.session.get(User, user_id)
                g.member = db.session.query(WorkspaceMember).filter_by(workspace_id=ws_id, user_id=user_id).one_or_none()
                g.permissions, g.features = perms, features_
                job()
                db.session.commit()
            except Exception:  # the job records its own failure; this is only a last guard
                log.exception("AI recording notes failed")
                db.session.rollback()
            finally:
                db.session.remove()

    if app.testing:
        db.session.flush()
        job()
        return
    db.session.info.setdefault(QUEUE, []).append(go)  # started by _after_commit, once the rows it reads are saved


QUEUE = "ai_recording_jobs"


@event.listens_for(Session, "after_commit")
def _after_commit(session):
    for go in session.info.pop(QUEUE, None) or []:
        threading.Thread(target=go, name="ai-recording-notes", daemon=True).start()


@event.listens_for(Session, "after_rollback")
def _after_rollback(session):
    session.info.pop(QUEUE, None)


def describe_error(e: Exception) -> str:
    return e.message if isinstance(e, ApiError) else "The AI couldn't make notes from this recording. Please try again."

"""Which language the CRM's screens are shown in. It is always each person's own pick (`preferences.language`), never locked
by the owner. The owner can set the company's starting language (`workspaces.settings.language`) that everyone sees until they
pick one for themselves. The words themselves live in the web app (apps/web/src/lib/i18n) and, for the Help guide and the
tutorials, in app/i18n. Emails and WhatsApp messages to clients are not changed by this."""
from __future__ import annotations

from app.models import User, Workspace

LANGUAGES = ("en", "hi", "hi-Latn", "pa")  # English, Hindi, Hinglish (Hindi in English letters), Punjabi (Gurmukhi)
DEFAULT = "en"


def clean(v) -> str | None:
    return v if v in LANGUAGES else None


def company(ws: Workspace | None) -> str:
    return (clean((ws.settings or {}).get("language")) if ws is not None else None) or DEFAULT


def mine(user: User) -> str | None:
    return clean((user.preferences or {}).get("language"))


def save_mine(user: User, lang: str | None) -> None:
    prefs = dict(user.preferences or {})
    if clean(lang):
        prefs["language"] = lang
    else:
        prefs.pop("language", None)
    user.preferences = prefs


def save_company(ws: Workspace, lang: str) -> None:
    ws.settings = {**(ws.settings or {}), "language": clean(lang) or DEFAULT}


def view(ws: Workspace | None, user: User, is_owner: bool) -> dict:
    c, m = company(ws), mine(user)
    return {"company": c, "mine": m, "effective": m or c, "options": list(LANGUAGES), "can_set_company": bool(ws is not None and is_owner)}


def for_request() -> str:
    """The language of the person making this request, for content the server words itself (the Help guide, tutorials)."""
    from flask import g, request

    asked = clean(request.args.get("lang") or request.headers.get("X-CRM-Lang"))
    if asked:
        return asked
    user = getattr(g, "user", None)
    return (mine(user) if user is not None else None) or company(getattr(g, "workspace", None))

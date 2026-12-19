"""How-to answers from the user guide (app/services/help_guide.py): the Help page chat, and the assistant's help_topics tool.

The Help chat only explains how to use the CRM. It never sees or changes the workspace's data: the model gets the guide and
the question, nothing else. With an AI key it words an answer from the matching articles; without one (or if the key fails)
it shows the best matching article itself, so Help works for every company and every role.
"""
from __future__ import annotations

import logging

from flask import g

from app.core.errors import ApiError
from app.core.permissions import has_permission
from app.i18n import tr
from app.services import help_guide as guide
from app.services.ai import assistant, settings as ai_settings
from app.services.ai.providers import get_provider

log = logging.getLogger(__name__)

SUPPORT = "support@crmwala.com"
HELP_SYSTEM = (
    "You are the help desk inside CRM Wala, a CRM for real-estate teams in India. You explain how to use the CRM, nothing else. "
    "Answer ONLY from the guide articles you are given. Never invent menu names, buttons, steps, features, prices or limits. "
    "If the articles don't answer the question, set found to false and say plainly that the guide doesn't cover it, then point to the closest article if one helps "
    f"and suggest emailing {SUPPORT}. "
    "You cannot see or change anything in the user's CRM (leads, clients, numbers, deals, reports) and must never offer to. If they ask about their own data "
    "or ask you to do something, say the Help chat only explains how to use the CRM, then tell them where to find it or how to do it themselves. "
    "If a step needs a role the person doesn't have, say who can do it. "
    "Be short: lead with the answer, then numbered steps in the CRM's own words. Use **bold** for menu and button names. No links. "
    "Reply in the language the user writes in (English, Hindi, Hinglish or Punjabi); if unsure, use the language their screens are in. "
    "The articles are in the language of their screens, so use the menu and button names exactly as the articles write them. "
    'Return JSON: {"answer": "markdown text", "article_ids": ["ids of the articles you used, best first"], "found": true or false}.'
)


def search(query: str, limit: int = 3) -> list[dict]:
    """For the assistant's help_topics tool."""
    hits = [a for _, a in guide.search(query, limit, features=getattr(g, "features", None))] or [guide.BY_ID["find-your-way"]]
    return [{"title": a["title"], "url": a["url"], "body": " ".join([a["summary"], *a["steps"]])} for a in hits]


def _role_key() -> str:
    m = getattr(g, "member", None)
    return getattr(getattr(m, "role", None), "key", "") or ""


def can_do(a: dict) -> bool:
    if a.get("perm"):
        return has_permission(g.permissions, a["perm"])
    return not a.get("roles") or _role_key() in a["roles"] or "*" in g.permissions


def _who(a: dict) -> str:
    roles = a.get("roles") or []
    return {("owner",): "the owner", ("owner", "admin"): "the owner or an admin"}.get(tuple(roles), "a manager, admin or the owner")


def ai_available() -> bool:
    cfg = ai_settings.resolve()
    return cfg.source != "basic" and has_permission(g.permissions, "ai.use") and "ai_assistant" in (getattr(g, "features", None) or set()) and cfg.enabled("chat")


def _basic(hits: list[tuple[int, dict]], note: str | None, lang: str = "en") -> dict:
    if not hits:
        text = tr("I couldn't find that in the guide. Try other words, like *hold a flat* or *apply for leave*, browse the areas on this page, "
                  "or email {support}.", lang).replace("{support}", SUPPORT)
        return {"answer": text, "articles": [], "ai": False, "found": False, "note": note}
    a = hits[0][1]
    lines = [f"**{a['title']}**", "", a["summary"], ""] + [f"{i}. {s}" for i, s in enumerate(a["steps"], 1)]
    if a["tips"]:
        lines += [""] + [tr("Tip: {tip}", lang).replace("{tip}", t) for t in a["tips"]]
    if not can_do(a):
        lines += ["", tr("Your role can't do this one. Ask {who}.", lang).replace("{who}", tr(_who(a), lang))]
    related = [x["id"] for s, x in hits[:4] if s >= hits[0][0] * 0.5]
    return {"answer": "\n".join(lines), "articles": related, "ai": False, "found": True, "note": note}


def _ai(question: str, history: list[dict], hits: list[tuple[int, dict]], lang: str = "en") -> dict:
    assistant.meter("chat")
    full = [a for _, a in hits[:8]]
    shown = {a["id"] for a in full}
    index = "\n".join(f"[{a['id']}] {a['title']}: {a['summary']}" for a in guide.articles(lang) if a["id"] not in shown)
    role = getattr(getattr(getattr(g, "member", None), "role", None), "name", None) or "team member"
    convo = "\n".join(f"{'User' if m['role'] == 'user' else 'Help'}: {m['content'][:600]}" for m in history[-6:])
    prompt = (f"The person asking is a {role}. Their screens are in {guide.LANG_NAMES.get(lang, 'English')}.\n\n"
              + (f"Conversation so far:\n{convo}\n\n" if convo else "")
              + f"Question: {question}\n\n"
              + "Guide articles that match best:\n\n" + ("\n\n".join(guide.as_text(a) for a in full) or "(none matched)")
              + "\n\nOther articles in the guide (title and one line only):\n" + index)
    p = get_provider("fast")
    data, res = p.json("help_answer", HELP_SYSTEM, prompt, {}, None, 700)
    assistant.record_usage("help", res, p.name)
    text = str(data.get("answer") or "").strip()
    if not text:
        raise ApiError(502, "ai_bad_output", "The AI returned an empty answer.")
    ids = [i for i in (data.get("article_ids") or []) if isinstance(i, str) and i in guide.BY_ID]
    found = bool(data.get("found", True))
    if not ids and found:
        ids = [a["id"] for a in full[:3]]
    return {"answer": text, "articles": ids[:4], "ai": True, "found": found, "note": None}


def answer(question: str, history: list[dict] | None = None, lang: str = "en") -> dict:
    history = [m for m in (history or []) if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    earlier = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")[:400]
    # a short follow-up like "and on my phone?" leans on the question before it
    hits = guide.search(f"{earlier} {question}" if earlier and len(guide.tokens(question)) <= 2 else question, 8, lang, getattr(g, "features", None))
    note = None
    if ai_available():
        try:
            return _ai(question, history, hits, lang)
        except ApiError as e:
            note = e.message
        except Exception:  # a provider outage must not take Help down
            log.exception("help answer failed")
            note = "The AI couldn't answer just now."
        note = tr("{reason}. Showing the closest guide article instead.", lang).replace("{reason}", tr((note or "").rstrip("."), lang))
    return _basic(hits, note, lang)

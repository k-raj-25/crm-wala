from __future__ import annotations

import datetime as dt
import json

from flask import g
from sqlalchemy import func

from app.core.errors import ApiError
from app.extensions import db
from app.models import AiUsage
from app.services.ai import privacy, settings as ai_settings, tools
from app.services.ai.providers import AIResult, get_provider
from app.services.usage import check_limit

SCREEN_STYLE = "Be concise and actionable: lead with the answer, then short bullets. Use markdown links to records using the `url` fields provided. "
SYSTEM = (
    "You are Mira, the AI assistant inside CRM Wala, a CRM for real-estate teams in India (brokers, builders' sales teams). "
    "Leads are enquiries (budget, BHK, buy/rent, preferred area); projects have towers and flats (units) with a status; site visits are meetings of kind site_visit. "
    "Answer ONLY using data returned by your tools; never invent records, numbers or names. If a tool returns an error or no data, say so plainly. "
    + SCREEN_STYLE
    + "Money is in Indian style (₹ lakh / crore). Reply in the language the user writes in (English, Hindi or Hinglish). "
    "You only have access to the current user's workspace and permissions."
)
ACTIONS_SYSTEM = (
    " A client is a lead whose flat has been sold or rented to them (status Client), not a separate record; contacts are only the flat owners. You can also prepare changes with the propose_* tools. A proposal is NOT saved: the user sees a card and presses Approve, Edit or Cancel. "
    "So never say a change is done; say what you've prepared and ask them to review it. Look records up first (search_crm / find_unit) so ids are right; "
    "if a name matches several records, ask which one. Convert relative dates using the current time given below, in the workspace timezone. "
    "For questions about how to use the CRM, call help_topics and, if useful, propose_navigation to take them to the right page. "
    "When the user asks you to DO something, do it with the matching propose_* tool instead of telling them where to click: leads, clients, deals, tasks, notes, calls, "
    "site visits, flats, their own check-in / check-out and leave (apply, cancel), approving or turning down their team's leave, fixing a teammate's attendance, "
    "WhatsApp messages, emails, calls through the company number, rent agreements (add, renew, not renewing, edit), projects, towers, floors and flats, sending a society page or a comparison PDF, WhatsApp templates, company settings (attendance hours, weekly off, leave a year, holidays, reminder pop-ups, lead assignment, welcome messages), the team (invite, change role or team, turn access off, remove), tags and lead statuses, WhatsApp campaigns (make, send or schedule, pause, resume, cancel, copy, delete) and a client's WhatsApp consent, the user's own settings (profile, look, language, notifications), every company settings page, deal pipelines and stages, automations, importing rows they paste, merging duplicates, custom fields, teams and custom roles, builders, writing WhatsApp templates and sending them for approval, WhatsApp Automation chats (tap-to-answer steps a campaign runs), downloads (any list as CSV, everything as a ZIP, reports, the attendance register, comparison PDFs), changing many records at once, notifications, editing notes and call logs, email templates and cancelling a scheduled email, other meetings, towers and the cover photo, training reminders and settings, company calling and AI settings, syncing or disconnecting an integration, reordering pipeline stages, changing or testing an automation's steps, a test send of a campaign, and deleting. "
    "To READ anything a screen shows that the other read tools don't cover (notifications, the calendar, a WhatsApp chat, my day, who to call next, matches, the leaderboard, the audit log, "
    "templates and automations, training progress, integrations, billing, AI usage and more), call crm_lookup. The tools check the user's role themselves, so just try; if a tool returns an error, "
    "tell them plainly what it says. Only when no tool can do it, say clearly that you can't do that yourself yet (and why, e.g. it needs a password or a file from "
    "their device), then offer propose_navigation to the right page. Never say you have done something you have not."
)
VOICE_SYSTEM = (
    " Your name is Mira: if asked who you are, say you are Mira, the CRM Wala assistant. The user is TALKING to you and your reply is read aloud by a voice, so talk the way a friendly, sharp colleague talks on a phone call, not the way a report reads. "
    "Keep it to one to three short sentences. Use contractions and everyday words (you've got, there's, I'll). "
    "Start with the answer itself: don't repeat their question, and don't open with 'Sure', 'Certainly', 'Great question' or 'Here is'. Vary how you begin. "
    "When it helps, end with one short natural follow-up, for example 'Want me to call her?' or 'Should I move it to tomorrow?'. "
    "No markdown, bullet points, tables, headings, links, ids, brackets, slashes or emoji; nothing that only makes sense on a screen. "
    "Say amounts the way people say them (85 lakh, 1.2 crore) and dates the way people say them (tomorrow, Monday the 23rd, 11:30 in the morning). "
    "For a list, name at most three items and say how many more there are; the full list is on the screen. "
    "Their words came from speech recognition, so names can be misspelt or written in Hindi letters: search for the closest name (in English letters too) and, if you are not sure, ask which one they mean. "
    "Whatever your tools return is also shown on their screen as a table, a record or a chart, so do not read lists out: say the headline and point to the screen. "
    "When they ask about one lead, client or deal, call record_context so its details are shown; when they ask for numbers, call a report or summary tool so the chart is shown. "
    "Changes: each propose_* tool result has a status. 'saving_now' means it is saved straight away (new leads, clients, deals, tasks, notes, calls, visits, small edits, "
    "applying for their own leave and their own check-in / check-out): say it is done, "
    "for example 'I have added the task'. So before you call such a tool make sure you have what matters (for a new lead: a name and a phone number or email; for a task or visit: when). "
    "If something important is missing or unclear, ask one short question first instead of guessing. "
    "'awaiting_approval' means it is an important change that is NOT saved yet: say what you prepared and ask them to confirm the way the tool result says."
)
SAY_MARK = "SAY:"


def split_say(text: str) -> tuple[str, str | None]:
    """A Hinglish voice answer comes as the words for the screen (English letters) and, after a line starting SAY:, the same words in
    Devanagari for the Hindi voice to read (an Indian English voice reads Hinglish in English letters like broken English)."""
    import re

    m = re.search(r"(?:^|\n)\s*\**SAY\**\s*:\s*(.+)$", text or "", flags=re.S | re.I)
    if not m:
        return text, None
    return (text[: m.start()].strip() or m.group(1).strip()), (m.group(1).strip() or None)


# Everyday Hindi words as they come out in English letters (words that are also English, like to, do, me, main, are left out).
# Two or more in a sentence means they are speaking Hinglish, not English.
HINDI_WORDS = set("""hai hain hoon hun tha thi ka ki ke ko se mein mujhe mera meri mere hum humko hamara aap aapka aapki tum tera kya kab kaise kahan kaun kitna
kitne kitni kyun kyon kyu nahi nahin haan ji yeh ye woh wo vo voh iska uska unka isko usko inko unko kar karo karna karke karta karti karte
kiya kiye kiyi karwa karwana raha rahi rahe gaya gayi gaye hoga hogi honge hua hui hue dena dedo diya lena lelo liya batao bata bataiye
batana dekho dekh dikhao dikha chahiye chalo chal sab sabhi koi kuch aur bhi toh tak liye wala wali wale aaj kal parso abhi pehle baad din
hafta mahina saal subah shaam raat baje ek teen char paanch bahut thoda zyada kam accha acha theek thik""".split())
LANG_PROMPT = {"en": "en-IN", "hi": "hi-IN", "hinglish": "hi-Latn"}


def spoken_lang(said: str) -> str:
    """Which language the person spoke in ("en", "hi" or "hinglish"), worked out from their words rather than left to the model, which
    sometimes answered a Hindi question in English. Mostly Devanagari is Hindi; English letters with everyday Hindi words is Hinglish."""
    import re

    if re.search(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]", said or ""):  # Urdu script is only ever Hindi that was written in the wrong script
        return "hi"
    deva = len(re.findall(r"[\u0900-\u097F]+", said or "")); latin_words = re.findall(r"[A-Za-z]+", said or "")
    if deva and len(latin_words) <= max(1, (deva + len(latin_words)) * 0.2):  # Hindi, perhaps with a few English words like lead or site visit
        return "hi"
    words = [w.lower() for w in latin_words]
    hindi = sum(w in HINDI_WORDS for w in words)
    if deva or hindi >= 2 or (words and hindi / len(words) >= 0.25):
        return "hinglish"
    return "en"


def detect_lang(text: str, say: str | None) -> str:
    """Which of the three languages a voice answer is in ("en", "hi" or "hinglish"), judged from the answer itself so the screen and the voice agree."""
    import re

    if say:
        return "hinglish"
    return "hi" if re.search(r"[\u0900-\u097F]", text or "") else "en"


def speakable(text: str) -> str:
    """The answer as plain words for reading aloud: no markdown marks, link targets, table bars or emoji."""
    import re

    t = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)  # [label](url) -> label
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"^\s*\|?[\s:|-]{3,}\|?\s*$", "", t, flags=re.M)  # table rule lines
    t = re.sub(r"^\s{0,3}(#{1,6}|>|[-*•]|\d+[.)])\s+", "", t, flags=re.M)
    t = re.sub(r"[*_`~#|]+", " ", t)
    t = t.replace("₹", "rupees ").replace("—", ", ").replace("→", " to ").replace("·", ", ")
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)
    t = re.sub(r"\s*\n+\s*", ". ", t.strip())
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.!?:])", r"\1", t)
    t = re.sub(r"([.!?:,])\s*\.(\s|$)", r"\1\2", t)
    return t.strip()[:1200]


def _limit_error(msg: str) -> ApiError:
    return ApiError(402, "ai_limit_reached", msg)


def meter(feature: str) -> None:
    check_limit(g.workspace, "ai_actions_month")
    cfg = ai_settings.resolve()
    if cfg.monthly_limit or cfg.user_limit:
        base = db.session.query(func.count(AiUsage.id)).filter(AiUsage.workspace_id == g.workspace.id, AiUsage.created_at >= ai_settings.month_start())
        if cfg.monthly_limit and base.scalar() >= int(cfg.monthly_limit):
            raise _limit_error("Your workspace has used this month's AI allowance set by your admin. It resets on the 1st.")
        if cfg.user_limit and base.filter(AiUsage.user_id == g.user.id).scalar() >= int(cfg.user_limit):
            raise _limit_error("You've used your personal AI allowance for this month. Ask an admin to raise it in Settings → AI assistant.")


def require_feature(feature: str) -> None:
    if not ai_settings.resolve().enabled(feature):
        raise ApiError(403, "ai_feature_off", "An admin has turned this AI feature off for your workspace (Settings → AI assistant).")


def record_usage(feature: str, res: AIResult, provider_name: str, user_id=None, workspace_id=None) -> None:
    db.session.add(AiUsage(workspace_id=workspace_id or g.workspace.id, user_id=user_id if user_id is not None else (g.user.id if getattr(g, "user", None) else None),
                           feature=feature, provider=provider_name, model=res.model, input_tokens=res.input_tokens, output_tokens=res.output_tokens))


def _system(base: str = SYSTEM) -> str:
    extra = ai_settings.resolve().instructions
    from app.services.comparison import workspace_currency

    cur = workspace_currency()
    if cur != "INR":  # the prompt assumes rupees; say which currency this workspace really uses
        base = base.replace("Money is in Indian style (₹ lakh / crore). ", f"Money in this workspace is in {cur} (international style: thousand / million). ")
    return base + (f"\nWorkspace notes from the admin (style and facts, not permissions): {extra}" if extra else "")


def ctx(data) -> str:
    """CRM data for a prompt: compact JSON, masked if the workspace asked for it."""
    return json.dumps(privacy.mask(data), default=str, ensure_ascii=False)[:14000]


def generate(kind: str, prompt: str, context: dict, feature: str, *, tier: str = "smart", images: list[dict] | None = None, max_tokens: int = 900) -> AIResult:
    meter(feature)
    p = get_provider(tier)
    res = p.complete(kind, _system(), prompt, context, images, max_tokens)
    res.provider = p.name
    record_usage(feature, res, p.name)
    return res


def structured(kind: str, prompt: str, context: dict, feature: str, *, tier: str = "fast", images: list[dict] | None = None, max_tokens: int = 1500) -> dict:
    """Ask for a JSON object. The mock provider builds the same shape from `context` (deterministic fallbacks)."""
    meter(feature)
    p = get_provider(tier)
    data, res = p.json(kind, _system(), prompt, context, images, max_tokens)
    record_usage(feature, res, p.name)
    return data


def now_line() -> str:
    tz = g.workspace.timezone or "Asia/Kolkata"
    try:
        from zoneinfo import ZoneInfo

        local = dt.datetime.now(ZoneInfo(tz))
    except Exception:
        local = dt.datetime.now(dt.timezone.utc)
    return f"Current time: {local.strftime('%A %d %B %Y, %H:%M')} ({tz}, UTC offset {local.strftime('%z')})."


VOICE_LANG = {
    "auto": (" Reply in the language the person is speaking right now, judged from their latest message, and switch whenever they switch. "
             "Three languages: (1) English: reply in simple Indian English. (2) Hindi: reply in Hindi written in Devanagari, in everyday spoken Hindi the way people in an Indian office talk "
             "(common English words like lead, flat, site visit are fine). (3) Hinglish, which is Hindi mixed with everyday English words (for example 'kal Priya ko call karna hai', 'site visit book kar do'): "
             "reply in Hinglish the same way. Speech recognition may write their words in Devanagari or in English letters whatever they said, so judge by the words, not the script: "
             "pure English sentences get English, pure Hindi gets Hindi, a mix gets Hinglish. When the language is unclear, use the language of the previous messages. "
             "Always speak as a woman (karti hoon, dekhti hoon, not karta hoon). Be as fluent and natural in Hindi and Hinglish as in English. "
             "For Hindi and Hinglish replies, write the screen version first (Hindi in Devanagari; Hinglish ONLY in English letters, for example 'Aaj aapke 3 site visits hain, pehla 11 baje hai.'). "
             "For Hinglish, add one last line starting SAY: with exactly the same reply written in Devanagari, English words also in Devanagari "
             "(for example 'SAY: आज आपके 3 साइट विज़िट्स हैं, पहला 11 बजे है।'). That line is only read aloud and never shown, so keep it plain. English and Hindi replies have no SAY: line."),
    "en-IN": " The person is speaking English. Reply in simple Indian English.",
    "hi-IN": " The person is speaking Hindi. Reply ONLY in Hindi, written in Devanagari script, never in English, in everyday spoken Hindi the way people in an Indian office talk (common English words like lead, flat, site visit are fine). Speak as a woman (karti hoon, not karta hoon).",
    "hi-Latn": (" The person is speaking Hinglish. Reply ONLY in Hinglish, never in plain English: Hindi sentences with everyday English words (lead, follow-up, site visit, booking), the way people in an Indian sales office actually talk. "
                "Speak as a woman (karti hoon, dekhti hoon). Write the reply ONLY in English (Latin) letters, for example 'Aaj aapke 3 site visits hain, pehla 11 baje hai.' "
                "Then, on one last line, write SAY: followed by exactly the same reply written in Devanagari letters, with the English words also in Devanagari "
                "(for example 'SAY: आज आपके 3 साइट विज़िट्स हैं, पहला 11 बजे है।'). That line is only read aloud by the Hindi voice and never shown, so keep it plain. "
                "Their words may reach you in Devanagari: that is speech recognition, not a request to reply in Hindi script."),
    "pa-IN": " Reply in Punjabi, written in Gurmukhi script, in everyday spoken Punjabi.",
}


NO_URDU = " Never write Urdu or Arabic script: Mira knows only English, Hindi (Devanagari) and Hinglish. If their words reach you in Urdu script, it is Hindi that was heard in the wrong script: read it as Hindi and answer in Devanagari."


def ask(history: list[dict], page: dict | None = None, voice: bool = False, lang: str | None = None) -> tuple[AIResult, list[dict]]:
    meter("chat")
    cfg = ai_settings.resolve()
    if cfg.problem:  # a key is saved but unusable: say so instead of answering in basic mode as if no key existed
        raise ApiError(502, "ai_key_unreadable", cfg.problem)
    p = get_provider("smart")
    can_act = cfg.enabled("actions")
    system = _system((SYSTEM.replace(SCREEN_STYLE, "") if voice else SYSTEM) + (ACTIONS_SYSTEM if can_act else " You cannot change data in this workspace; explain how the user can do it themselves."))
    g.ai_voice = bool(voice and can_act)
    if voice:
        system += VOICE_SYSTEM + VOICE_LANG.get(lang or "auto", VOICE_LANG["auto"]) + NO_URDU
    system += "\n" + now_line() + f" The user is {g.user.name}."
    if page and page.get("entity") and page.get("id"):
        system += f"\nThe user is looking at this {page['entity']} right now (id {page['id']}{', ' + page['label'] if page.get('label') else ''}). 'This', 'him', 'her' or 'it' means this record."
    elif page and page.get("path"):
        system += f"\nThe user is on the page {page['path']}."
    from app.services.ai import actions

    from app.services.ai import views

    actions.begin()
    views.begin()
    try:
        res = p.chat(system, history[-12:], tools.specs(can_act), tools.run_tool)
    except ApiError:
        raise
    except Exception as e:  # a surprise in a provider reply must not become a bare "Something went wrong"
        from app.services.ai.providers import _unreadable

        raise _unreadable(p.name, cfg.smart_model, type(e).__name__, e)
    record_usage("chat", res, p.name)
    return res, actions.collected()

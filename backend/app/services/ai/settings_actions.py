""""Do it for me" for the owner's settings: the team (invites, roles, turning someone off), lead assignment, attendance
hours and leave, reminder pop-ups, welcome messages, tags and lead statuses.

Same rules as actions.py: nothing is written here. Each tool returns a proposal of the Settings screens' own API calls,
run by the browser as the signed-in person after Approve, so `settings.manage` / `team.manage`, rank rules, validation and
the audit log apply unchanged. Settings changes carry an undo that puts the old values back.
"""
from __future__ import annotations

import datetime as dt
import re

from flask import g
from sqlalchemy import func, or_

from app.extensions import db
from app.models import Invitation, Lead, Role, Tag, Team, User, WorkspaceMember
from app.services.ai.actions import ActionError, _add, _jsonable, _need, _uuid, change, find_member, proposal

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = {d: n for d, n in zip(WEEKDAYS, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])}


def _svc(area: str):
    from app.services import attendance, auto_welcome, lead_routing, reminders

    return {"attendance": attendance, "reminders": reminders, "lead_assignment": lead_routing, "welcome": auto_welcome}[area]


# area -> (API path, page, {dotted key: (kind, label)}). kind: bool | int | float | time | text | textarea | days | members | list | one of a tuple
AREAS: dict[str, tuple[str, str, dict[str, tuple]]] = {
    "attendance": ("/api/v1/attendance/settings", "/app/settings/attendance", {
        "enabled": ("bool", "Attendance on"), "start_time": ("time", "Office starts"), "end_time": ("time", "Office ends"),
        "grace_minutes": ("int", "Late after (minutes of grace)"), "half_day_hours": ("float", "Half day if under (hours)"),
        "weekly_off": ("days", "Weekly off"), "location": (("off", "ask", "require"), "Location at check-in"),
        "allowances.casual": ("int", "Casual leave a year"), "allowances.sick": ("int", "Sick leave a year"),
        "allowances.earned": ("int", "Earned leave a year"), "allowances.comp_off": ("int", "Comp off a year"),
        "track_every": ((0, 15, 30, 60), "Location every (minutes, 0 = off)"), "track_when": (("always", "checked_in"), "Track location"),
        "portal_minutes": ((0, 5, 10, 15), "99acres time after check-in (minutes)"),
    }),
    "reminders": ("/api/v1/reminders/settings", "/app/settings/reminders", {
        "enabled": ("bool", "Reminder pop-ups on"), "lead_minutes": ("int", "Pop up this many minutes before"),
        "dismiss_after_seconds": ("int", "Close button appears after (seconds)"), "snooze_minutes": ("int", "Snooze for (minutes)"),
        "sound": ("bool", "Sound"), "sound_name": (("chime", "bell", "soft"), "Sound"), "volume": ("int", "Volume (5-100)"),
        "kinds.site_visit": ("bool", "Site visits"), "kinds.meeting": ("bool", "Meetings"), "kinds.follow_up": ("bool", "Follow-ups"),
        "kinds.task": ("bool", "Tasks"), "kinds.call": ("bool", "Scheduled calls"),
    }),
    "lead_assignment": ("/api/v1/lead-routing/settings", "/app/settings/lead-assignment", {
        "mode": (("auto", "review"), "New portal leads"), "pool": ("members", "Reps who get new leads"),
    }),
    "welcome": ("/api/v1/auto-welcome/settings", "/app/settings/welcome", {
        "enabled": ("bool", "Welcome messages on"), "email.enabled": ("bool", "Welcome email"), "email.subject": ("text", "Email subject"),
        "email.body": ("textarea", "Email message"), "whatsapp.enabled": ("bool", "Welcome WhatsApp"), "daily_limit": ("int", "At most a day"),
        "rules.min_budget": ("float", "Only leads with budget from (₹)"), "rules.allow_no_budget": ("bool", "Also leads with no budget"),
        "rules.skip_duplicates": ("bool", "Skip possible duplicates"), "rules.sources": ("list", "Only from sources (empty = all)"),
        "rules.exclude_tags": ("list", "Not for leads tagged"),
    }),
    "first_call": ("/api/v1/first-call/settings", "/app/settings/first-call", {
        "enabled": ("bool", "First-call clock on"), "seconds": ((30, 60, 90, 120, 180, 300, 600), "Call within (seconds)"),
        "office_hours_only": ("bool", "Only in office hours"), "alert_rep": ("bool", "Alert the rep"), "alert_manager": ("bool", "Alert the manager"),
        "daily_summary": ("bool", "Daily summary to managers"),
    }),
    "lead_visibility": ("/api/v1/lead-visibility/settings", "/app/settings/lead-visibility", {
        "manager": (("own", "team", "all"), "Managers see"), "rep": (("own", "team", "all"), "Sales reps see"),
    }),
    "motivation": ("/api/v1/motivation/settings", "/app/settings/motivation", {
        "celebrate": ("bool", "Money rain when a deal is won"), "sound": ("bool", "Cash sound"), "team_wins": ("bool", "Show team wins to everyone"),
        "leaderboard": ("bool", "Everyone sees the leaders"), "target_value": ("int", "Monthly sales target each (₹, 0 = none)"),
        "target_deals": ("int", "Monthly deals target each (0 = none)"),
    }),
    "rentals": ("/api/v1/rentals/settings", "/app/settings/rentals", {
        "enabled": ("bool", "Rent renewal reminders on"), "days": ("ints", "Remind this many days before the end"), "on_expiry": ("bool", "Remind on the end day"),
        "overdue": ("bool", "Remind when overdue"), "create_task": ("bool", "Make a task"), "tell_manager": ("bool", "Tell the manager"),
        "escalate_days": ((30, 15, 7, 3, 0), "Escalate if undecided (days before, 0 = off)"),
    }),
    "campaigns": ("/api/v1/wa-campaigns/settings", "/app/campaigns", {
        "daily_limit": ("int", "Campaign messages a day"), "quiet_start": ("int", "No sending from (hour 0-23)"), "quiet_end": ("int", "Sending again from (hour 1-24)"),
        "gap_days": ("int", "Days between campaigns to one person"), "exclude_tags": ("list", "Never send to leads tagged"),
    }),
    "company": ("/api/v1/workspace", "/app/settings/workspace", {
        "name": ("text", "Company name"), "timezone": ("text", "Time zone"), "currency": ("text", "Currency"), "website": ("text", "Website"),
        "industry": ("text", "Industry"), "brand_color": ("text", "Brand colour (#hex)"), "hide_phones": ("bool", "Hide client phone numbers from employees"),
    }),
    "company_look": ("/api/v1/appearance", "/app/settings/appearance", {
        "look": (("glass", "simple", "ai"), "Look (ai = AI Designed)"), "mode": (("system", "light", "dark"), "Light or dark"), "accent": (("blue", "violet", "teal", "rose", "amber"), "Colour"),
        "text": (("normal", "large", "xl"), "Text size"), "density": (("normal", "compact", "roomy"), "Spacing"), "contrast": (("normal", "high"), "Contrast (sunlight)"),
        "bold": ("bool", "Bold text"), "motion": (("full", "reduced"), "Motion"), "allow_personal": ("bool", "Let employees pick their own look"),
    }),
    "company_language": ("/api/v1/language", "/app/settings/workspace", {
        "language": (("en", "hi", "hi-Latn", "pa"), "Starting language for everyone"),
    }),
    "training": ("/api/v1/training/settings", "/app/settings/training", {
        "enabled": ("bool", "Training on"), "mode": (("gate", "remind"), "New people"), "everyone": ("bool", "Also for people who joined before"),
        "practice": ("bool", "Practice workspace"),
    }),
    "calling": ("/api/v1/calling/settings", "/app/integrations", {
        "mode": (("phone", "browser"), "Employees talk on"), "inbound": (("lead_owner", "fallback"), "Incoming calls ring"), "fallback_user_id": ("member", "Back-up person"),
        "ring_fallback_too": ("bool", "Also ring the back-up person"), "create_leads": ("bool", "Unknown callers become leads"), "record": ("bool", "Record calls"),
        "ring_seconds": ("int", "Ring for (seconds, 10-60)"), "client_first": ("bool", "Ring the client first"), "greeting": ("bool", "Play the greeting"),
    }),
    "ai": ("/api/v1/ai/settings", "/app/settings/ai", {
        "mask_pii": ("bool", "Hide phone numbers and emails from the AI"), "monthly_limit": ("int", "AI requests a month (company)"),
        "user_limit": ("int", "AI requests a month (each person)"), "instructions": ("textarea", "Extra instructions for Mira"),
    }),
    # the person's own settings: anyone can change these for themselves
    "my_profile": ("/api/v1/me/preferences", "/app/settings/profile", {
        "name": ("text", "Your name"), "job_role": ("text", "Job title"), "phone": ("text", "Your mobile number"),
        "date_format": (("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"), "Date format"),
    }),
    "my_look": ("/api/v1/appearance/me", "/app/settings/appearance", {
        "look": (("glass", "simple", "ai"), "Look (ai = AI Designed)"), "mode": (("system", "light", "dark"), "Light or dark"), "accent": (("blue", "violet", "teal", "rose", "amber"), "Colour"),
        "text": (("normal", "large", "xl"), "Text size"), "density": (("normal", "compact", "roomy"), "Spacing"), "contrast": (("normal", "high"), "Contrast (sunlight)"),
        "bold": ("bool", "Bold text"), "motion": (("full", "reduced"), "Motion"),
    }),
    "my_language": ("/api/v1/language/me", "/app/settings/profile", {"language": (("en", "hi", "hi-Latn", "pa"), "Your language")}),
    "my_celebrations": ("/api/v1/motivation/me", "/app/settings/motivation", {
        "celebrate": ("bool", "Money rain when I win"), "sound": ("bool", "Cash sound"), "team_wins": ("bool", "Show me team wins"),
    }),
    "my_notifications": ("/api/v1/me/notification-preferences", "/app/settings/notifications", {}),  # filled below from NOTIFICATION_TYPES
}


def _fill_notification_fields() -> None:
    from app.services.notifications import NOTIFICATION_TYPES

    for t, label in NOTIFICATION_TYPES.items():
        AREAS["my_notifications"][2][f"prefs.{t}.in_app"] = ("bool", f"{label}: in the CRM")
        AREAS["my_notifications"][2][f"prefs.{t}.email"] = ("bool", f"{label}: by email")


def _fill_ai_features() -> None:
    from app.services.ai.settings import FEATURES

    for k, label, _ in FEATURES:
        AREAS["ai"][2][f"features.{k}"] = ("bool", f"AI: {label}")


_fill_ai_features()
_fill_notification_fields()
PERSONAL = {"my_profile", "my_look", "my_language", "my_celebrations", "my_notifications"}
METHOD = {"company": "PATCH", "my_profile": "PATCH", "calling": "PATCH"}
PERM = {"campaigns": "campaigns.manage", "lead_visibility": "owner", "company_look": "owner", "company_language": "owner", "training": "owner",
        "calling": "integrations.manage"}
LANG_LABELS = {"en": "English", "hi": "Hindi", "hi-Latn": "Hinglish", "pa": "Punjabi"}
TITLES = {"attendance": "Change attendance settings", "reminders": "Change reminder pop-ups", "lead_assignment": "Change how new leads are assigned",
          "welcome": "Change welcome messages", "first_call": "Change the first-call clock", "lead_visibility": "Change who sees which leads",
          "motivation": "Change celebrations and targets", "rentals": "Change rent renewal reminders", "campaigns": "Change campaign sending rules",
          "company": "Change company details", "company_look": "Change how the CRM looks for everyone", "company_language": "Change the starting language",
          "my_profile": "Change your profile", "my_look": "Change how the CRM looks for you", "my_language": "Change your language",
          "my_celebrations": "Change your celebrations", "my_notifications": "Change your notifications", "training": "Change team training",
          "calling": "Change how company calls work", "ai": "Change the AI assistant's settings"}


def _current(a: str) -> dict:
    """The values the page shows now (for "from → to" and for undo)."""
    from app.services import (appearance, attendance, auto_welcome, first_call, language, lead_routing, lead_visibility, motivation, reminders, rentals,
                              wa_campaigns)
    from app.services.notifications import NOTIFICATION_TYPES, prefs_for

    ws, u = g.workspace, g.user
    if a == "company":
        return {"name": ws.name, "timezone": ws.timezone, "currency": ws.currency, "website": ws.website, "industry": ws.industry,
                "brand_color": ((ws.settings or {}).get("branding") or {}).get("brand_color") or getattr(ws, "brand_color", None),
                "hide_phones": bool((ws.settings or {}).get("hide_phones"))}
    if a == "company_look":
        return appearance.company_for(ws)
    if a == "company_language":
        return {"language": language.company(ws)}
    if a == "my_profile":
        return {"name": u.name, "job_role": u.job_role, "phone": u.phone, "date_format": (u.preferences or {}).get("date_format") or "DD/MM/YYYY"}
    if a == "my_look":
        return {**appearance.company_for(ws), **appearance.personal_for(u)}
    if a == "my_language":
        return {"language": language.mine(u) or language.company(ws)}
    if a == "my_celebrations":
        return {**{k: v for k, v in motivation.settings_for(ws).items() if k in ("celebrate", "sound", "team_wins")}, **motivation.personal_for(u)}
    if a == "my_notifications":
        return {"prefs": {t: prefs_for(g.member, t) for t in NOTIFICATION_TYPES}}
    if a == "training":
        from app.services import training

        return training.settings_for(ws)
    if a == "calling":
        from app.services import calling

        i = calling.find_connection(ws.id)
        if i is None:
            raise ActionError("Company calling isn't connected yet. Connecting needs the provider's keys, typed in Settings > Integrations.")
        return calling.routing(i)
    if a == "ai":
        from app.services.ai import settings as ai_settings

        return ai_settings.public_view(ws.id)
    return {"attendance": attendance, "reminders": reminders, "lead_assignment": lead_routing, "welcome": auto_welcome, "first_call": first_call,
            "lead_visibility": lead_visibility, "motivation": motivation, "rentals": rentals, "campaigns": wa_campaigns}[a].settings_for(ws)


def _check_perm(a: str) -> None:
    if a in PERSONAL:
        return
    p = PERM.get(a, "settings.manage")
    if p == "owner":
        if g.member.role.key != "owner":
            raise ActionError("Only the owner can change this.")
        return
    _need(p, "change the company's settings")
AREA_ALIASES = {"leave": "attendance", "office hours": "attendance", "office_hours": "attendance", "holidays": "attendance", "reminder": "reminders",
                "popups": "reminders", "pop-ups": "reminders", "lead_routing": "lead_assignment", "assignment": "lead_assignment",
                "welcome_messages": "welcome", "auto_welcome": "welcome", "first_call_sla": "first_call", "sla": "first_call", "visibility": "lead_visibility",
                "lead_access": "lead_visibility", "celebrations": "motivation", "targets": "motivation", "rent_reminders": "rentals", "wa_campaigns": "campaigns",
                "workspace": "company", "company_details": "company", "phone_privacy": "company", "appearance": "my_look", "theme": "my_look", "look": "my_look",
                "language": "my_language", "profile": "my_profile", "me": "my_profile", "notifications": "my_notifications", "my_appearance": "my_look",
                "company_appearance": "company_look", "tutorials": "training", "onboarding": "training", "calls": "calling", "telephony": "calling",
                "phone_calls": "calling", "assistant": "ai", "mona": "ai", "mira": "ai", "ai_assistant": "ai"}
LABELS = {"off": "Off", "ask": "Ask (can skip)", "require": "Required", "always": "Whenever the CRM is open", "checked_in": "Only while checked in",
          "en": "English", "hi": "Hindi", "hi-Latn": "Hinglish", "pa": "Punjabi", "own": "Only their own leads", "team": "Their team's leads", "all": "All leads",
          "glass": "Glass", "simple": "Simple", "system": "Same as the device", "light": "Light", "dark": "Dark", "large": "Large", "xl": "Extra large",
          "normal": "Normal", "compact": "Compact", "roomy": "Roomy", "high": "High", "full": "Full", "reduced": "Less motion",
          "auto": "Assigned to a rep automatically", "review": "Reviewed first (Awaiting review)", "chime": "Chime", "bell": "Bell", "soft": "Soft",
          "gate": "Must finish it before using the CRM", "remind": "Reminders only", "phone": "Their own mobile", "browser": "This browser",
          "lead_owner": "The lead's owner", "fallback": "The back-up person"}


def _area(area: str) -> str:
    a = str(area or "").strip().lower().replace(" ", "_")
    a = AREA_ALIASES.get(a, AREA_ALIASES.get(a.replace("_", " "), a))
    if a not in AREAS:
        raise ActionError("Settings I can change: " + ", ".join(AREAS) + ". "
                          "For anything else, offer propose_navigation to Settings.")
    return a


def _get(d: dict, dotted: str):
    for k in dotted.split("."):
        d = (d or {}).get(k)
    return d


def _put(d: dict, dotted: str, v) -> None:
    *path, last = dotted.split(".")
    for k in path:
        d = d.setdefault(k, {})
    d[last] = v


def _time(v) -> str:
    s = str(v).strip().lower().replace(".", ":")
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", s)
    if not m:
        raise ActionError(f"“{v}” isn't a time. Say it like 9:30 am or 18:30.")
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3) == "pm" and h < 12:
        h += 12
    if m.group(3) == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        raise ActionError(f"“{v}” isn't a time.")
    return f"{h:02d}:{mi:02d}"


def _days(v) -> list[str]:
    items = v if isinstance(v, list) else re.split(r"[,\s/&]+|\band\b", str(v or ""))
    out = []
    for x in items:
        s = str(x).strip().lower()[:3]
        if not s:
            continue
        if s not in WEEKDAYS:
            raise ActionError(f"“{x}” isn't a day of the week.")
        out.append(s)
    out = sorted(set(out), key=WEEKDAYS.index)
    if len(out) > 6:
        raise ActionError("At least one day a week has to be a working day.")
    return out


def _bool(v) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("on", "yes", "true", "1", "enable", "enabled", "haan", "chalu"):
        return True
    if s in ("off", "no", "false", "0", "disable", "disabled", "nahi", "band"):
        return False
    raise ActionError(f"“{v}” should be on or off.")


def _value(kind, v, label: str):
    if isinstance(kind, tuple):
        for opt in kind:
            if str(v).strip().lower() in (str(opt), LABELS.get(str(opt), "").lower()):
                return opt
        raise ActionError(f"{label} must be one of: " + ", ".join(LABELS.get(str(o), str(o)) for o in kind) + ".")
    if kind == "bool":
        return _bool(v)
    if kind in ("int", "float"):
        try:
            n = float(str(v).replace(",", "").strip())
        except ValueError as e:
            raise ActionError(f"{label} needs a number.") from e
        return int(n) if kind == "int" else n
    if kind == "time":
        return _time(v)
    if kind == "days":
        return _days(v)
    if kind == "members":
        return [str(find_member(x).id) for x in (v if isinstance(v, list) else [v])]
    if kind == "member":
        return str(find_member(v).id)
    if kind == "list":
        return [str(x).strip().lower() for x in (v if isinstance(v, list) else str(v).split(",")) if str(x).strip()]
    if kind == "ints":
        try:
            return sorted({int(float(x)) for x in (v if isinstance(v, list) else re.split(r"[,\s]+", str(v))) if str(x).strip()}, reverse=True)
        except ValueError as e:
            raise ActionError(f"{label} needs numbers, like 60, 30, 7.") from e
    return str(v).strip()


def _diff(key: str, label: str, old, new) -> dict:
    """A read-only row showing old → new (the card only strikes through old values on editable rows)."""
    return change(key, label, None, None, input="readonly", display_from=old, display_to=f"{old if old not in (None, '') else 'None'} → {new}")


def _show(kind, v):
    if kind == "bool":
        return "On" if v else "Off"
    if kind == "days":
        return ", ".join(DAY_NAMES[d] for d in v) if v else "None"
    if kind == "members":
        names = dict(db.session.query(User.id, User.name).filter(User.id.in_([_uuid(x) for x in v if _uuid(x)])).all()) if v else {}
        return ", ".join(names.get(_uuid(x), "?") for x in v) if v else "Everyone who sells (no one picked)"
    if kind == "member":
        return _show("members", [v])[0:200] if v else "None"
    if kind in ("list", "ints"):
        return ", ".join(str(x) for x in v) if v else "None"
    if isinstance(kind, tuple):
        return LABELS.get(str(v), str(v))
    return v


def settings_view(area: str) -> dict:
    """Current values of one settings page, as the assistant reads them (read tool)."""
    try:
        a = _area(area)
        if a in ("welcome", "campaigns", "training", "calling", "ai"):
            _check_perm(a)
        cur = _current(a)
    except ActionError as e:
        return {"error": str(e)}
    out = {"area": a, "url": AREAS[a][1], "settings": {label: _show(kind, _get(cur, k)) for k, (kind, label) in AREAS[a][2].items()}}
    if a == "attendance":
        out["settings"]["Holidays"] = [f"{h['date']} {h['name']}" for h in cur.get("holidays") or []]
    return out


def propose_update_settings(area: str, changes: dict, add_holidays: list[dict] | None = None, remove_holidays: list[str] | None = None) -> dict:
    """Change the workspace's settings in one area. Only the keys given change; undo puts the old values back."""
    a = _area(area)
    _check_perm(a)
    path, page, fields = AREAS[a]
    cur = _current(a)
    body: dict = {}
    before: dict = {}
    rows = []
    aliases = {label.lower(): k for k, (_, label) in fields.items()} | {k.split(".")[-1]: k for k in fields if k.count(".") == 1 and k.split(".")[-1] not in fields}
    for raw, v in (changes or {}).items():
        k = raw if raw in fields else aliases.get(str(raw).lower().replace(" ", "_"), aliases.get(str(raw).lower()))
        if k is None:
            raise ActionError(f"“{raw}” isn't a setting on the {a.replace('_', ' ')} page. These are: " + ", ".join(fields) + ".")
        kind, label = fields[k]
        new, old = _value(kind, v, label), _get(cur, k)
        if new == old:
            continue
        _put(body, k, new)
        _put(before, k, old)
        rows.append(_diff(k.replace(".", "__"), label, _show(kind, old), _show(kind, new)))
    if a == "attendance" and (add_holidays or remove_holidays):
        hol = list(cur.get("holidays") or [])
        drop = {str(_day(x)) for x in remove_holidays or []}
        for d in drop:
            if not any(h["date"] == d for h in hol):
                raise ActionError(f"There's no holiday on {d}.")
        hol = [h for h in hol if h["date"] not in drop]
        for h in add_holidays or []:
            d = str(_day(h.get("date")))
            name = str(h.get("name") or "Holiday").strip()[:60]
            hol = [x for x in hol if x["date"] != d] + [{"date": d, "name": name}]
        hol.sort(key=lambda h: h["date"])
        body["holidays"], before["holidays"] = hol, cur.get("holidays") or []
        rows.append(_diff("holidays", "Holidays", ", ".join(f"{h['date']} {h['name']}" for h in before["holidays"]) or "None",
                           new=", ".join(f"{h['date']} {h['name']}" for h in hol) or "None"))
    if not body:
        raise ActionError("Those settings already have those values, so there's nothing to change.")
    if a == "welcome" and _get(body, "whatsapp.enabled") and not (cur.get("whatsapp") or {}).get("template"):
        raise ActionError("The welcome WhatsApp needs an approved template picked first, which is done on the Welcome messages page. Offer propose_navigation there.")
    if a == "attendance":
        start, end = body.get("start_time", cur["start_time"]), body.get("end_time", cur["end_time"])
        if end <= start:
            raise ActionError("The office must close after it opens.")
    if a == "my_notifications":  # the page saves both switches of a kind together
        for t, sw in (body.get("prefs") or {}).items():
            for k in ("in_app", "email"):
                sw.setdefault(k, cur["prefs"][t][k])
                before["prefs"][t].setdefault(k, cur["prefs"][t][k])
    if a in PERSONAL:  # undo goes back to following the company where the person hadn't picked their own
        from app.services import appearance, language, motivation

        mine = {"my_look": appearance.personal_for(g.user), "my_celebrations": motivation.personal_for(g.user),
                "my_language": {"language": language.mine(g.user)}}.get(a)
        if mine is not None:
            before = {k: mine.get(k) for k in body}
    if a == "company" and "hide_phones" in body and g.member.role.key != "owner":
        raise ActionError("Only the owner can change who sees client phone numbers.")
    method = METHOD.get(a, "PUT")
    return _add(proposal("update_my_settings" if a in PERSONAL else "update_settings", TITLES[a], changes=rows, url=page,
                         record={"type": "settings", "id": a, "name": TITLES[a], "url": page},
                         description=("Only for you. " if a in PERSONAL else "This changes it for everyone in the company. ") + "Undo puts the old values back.",
                         ops=[{"method": method, "path": path, "body": _jsonable(body)}], undo=[{"method": method, "path": path, "body": _jsonable(before)}]))


def _day(v) -> dt.date:
    from app.services.ai.more_actions import _day as day

    return day(v, "date")


# ---- team -------------------------------------------------------------------------------------------------------------------

def _my_rank() -> int:
    return 10_000 if g.member.role.key == "owner" else g.member.role.rank


def find_role(ref) -> Role:
    roles = db.session.query(Role).filter(or_(Role.workspace_id.is_(None), Role.workspace_id == g.workspace.id)).order_by(Role.rank.desc()).all()
    s = str(ref or "").strip().lower().replace("-", " ").replace("_", " ")
    alias = {"rep": "sales rep", "sales": "sales rep", "salesperson": "sales rep", "executive": "sales rep", "agent": "sales rep", "boss": "admin"}
    s = alias.get(s, s)
    for r in roles:
        if s in (r.key.replace("_", " "), r.name.lower()) or (s and r.name.lower().startswith(s)):
            return r
    raise ActionError(f"“{ref}” isn't a role here. Roles: " + ", ".join(r.name for r in roles if r.key != "owner") + ".")


def _membership(ref) -> WorkspaceMember:
    """A teammate by name or email, also one whose access is off (so it can be turned back on)."""
    s = str(ref or "").strip()
    if not s:
        raise ActionError("Which teammate?")
    if s.lower() in ("me", "myself"):
        raise ActionError("You can't change your own role or access here.")
    q = db.session.query(WorkspaceMember).join(User, User.id == WorkspaceMember.user_id).filter(WorkspaceMember.workspace_id == g.workspace.id)
    uid = _uuid(s)
    rows = q.filter(or_(User.id == uid, WorkspaceMember.id == uid)).all() if uid else (
        q.filter(or_(func.lower(User.name) == s.lower(), func.lower(User.email) == s.lower())).all() or q.filter(User.name.ilike(f"%{s}%")).all())
    if not rows:
        raise ActionError(f"“{s}” isn't in this company.")
    if len(rows) > 1:
        raise ActionError(f"More than one teammate matches “{s}”: " + ", ".join(f"{m.user.name} ({m.user.email})" for m in rows[:6]) + ". Ask which one.")
    m = rows[0]
    if m.user_id == g.user.id:
        raise ActionError("You can't change your own role or access here.")
    if m.role.key == "owner":
        raise ActionError("The owner's role and access can't be changed.")
    if m.role.rank >= _my_rank():
        raise ActionError(f"{m.user.name}'s role is the same as or higher than yours, so you can't change it.")
    return m


def propose_invite_member(email: str, role: str, name: str | None = None) -> dict:
    """Invite someone to the company by email with a role (an email goes out with a link to join)."""
    _need("team.manage", "invite people")
    e = str(email or "").strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e):
        raise ActionError("I need their email address to send the invite.")
    r = find_role(role)
    if r.key == "owner" or r.rank > _my_rank():
        raise ActionError(f"You can't invite someone as {r.name}.")
    if db.session.query(WorkspaceMember).join(User, User.id == WorkspaceMember.user_id).filter(WorkspaceMember.workspace_id == g.workspace.id, User.email == e).first():
        raise ActionError(f"{e} is already in this company.")
    rows = [change("email", "Email", None, e, input="readonly"), change("role", "Role", None, r.name, input="readonly")]
    return _add(proposal("invite_member", f"Invite {name or e} as {r.name}", changes=rows, url="/app/settings/team",
                         description="An email with a link to join goes out when you approve (valid 7 days). It can be withdrawn on Settings > Team.",
                         ops=[{"method": "POST", "path": "/api/v1/team/invitations", "body": {"email": e, "role_id": str(r.id)}}]))


def propose_update_member(member: str, role: str | None = None, status: str | None = None, team: str | None = None) -> dict:
    """Change a teammate's role, team, or turn their access off / back on."""
    _need("team.manage", "manage the team")
    m = _membership(member)
    body, before, rows, warning = {}, {}, [], None
    if role:
        r = find_role(role)
        if r.key == "owner" or r.rank > _my_rank():
            raise ActionError(f"You can't make someone {r.name}.")
        if r.id != m.role_id:
            body["role_id"], before["role_id"] = str(r.id), str(m.role_id)
            rows.append(_diff("role", "Role", m.role.name, new=r.name))
    if status:
        s = str(status).strip().lower()
        new = "disabled" if s in ("disabled", "disable", "off", "inactive", "remove access", "block", "deactivate") else "active" if s in ("active", "enable", "on", "activate") else None
        if new is None:
            raise ActionError("Access can be turned off (disabled) or back on (active).")
        if new != m.status:
            body["status"], before["status"] = new, m.status
            rows.append(_diff("status", "Access", m.status.title(), new=new.title()))
            if new == "disabled":
                warning = f"{m.user.name} is signed out at once and can't sign in until access is turned back on. Their leads stay with them."
    if team is not None:
        t = None
        if str(team).strip().lower() not in ("", "none", "no team"):
            tid = _uuid(team)
            q = db.session.query(Team).filter(Team.workspace_id == g.workspace.id)
            t = q.filter(Team.id == tid).first() if tid else q.filter(Team.name.ilike(str(team).strip())).first()
            if t is None:
                names = [x.name for x in q.order_by(Team.name)]
                raise ActionError(f"There's no team called “{team}”." + (" Teams: " + ", ".join(names) + "." if names else " No teams are set up yet."))
        if (t.id if t else None) != m.team_id:
            old = db.session.get(Team, m.team_id) if m.team_id else None
            body["team_id"], before["team_id"] = (str(t.id) if t else None), (str(m.team_id) if m.team_id else None)
            rows.append(_diff("team", "Team", old.name if old else "None", new=t.name if t else "None"))
    if not body:
        raise ActionError(f"Nothing to change for {m.user.name}: say the new role, team, or turn access off or on.")
    path = f"/api/v1/team/members/{m.id}"
    return _add(proposal("update_member", f"Change {m.user.name}'s " + ", ".join(r["label"].lower() for r in rows), changes=rows, warning=warning,
                         record={"type": "member", "id": str(m.user_id), "name": m.user.name, "url": "/app/settings/team"}, url="/app/settings/team",
                         ops=[{"method": "PATCH", "path": path, "body": body}], undo=[{"method": "PATCH", "path": path, "body": before}]))


def propose_remove_member(member: str) -> dict:
    """Remove someone from the company. Their leads, clients, deals and tasks come to you."""
    _need("team.manage", "remove people")
    m = _membership(member)
    return _add(proposal("remove_member", f"Remove {m.user.name} from the company", url="/app/settings/team",
                         record={"type": "member", "id": str(m.user_id), "name": m.user.name, "url": "/app/settings/team"},
                         changes=[change("member", "Person", None, f"{m.user.name} ({m.role.name})", input="readonly")],
                         warning="They're signed out at once. Their leads, clients, deals and tasks move to you. This can't be undone; to bring them back, invite them again.",
                         ops=[{"method": "DELETE", "path": f"/api/v1/team/members/{m.id}"}]))


def propose_cancel_invite(email: str) -> dict:
    _need("team.manage", "manage invites")
    from app.models.base import utcnow

    inv = db.session.query(Invitation).filter(Invitation.workspace_id == g.workspace.id, Invitation.email == str(email).strip().lower(),
                                              Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None), Invitation.expires_at > utcnow()).first()
    if inv is None:
        raise ActionError(f"There's no open invite for {email}.")
    return _add(proposal("cancel_invite", f"Withdraw the invite for {inv.email}", url="/app/settings/team",
                         changes=[change("email", "Invite", None, f"{inv.email} as {inv.role.name}", input="readonly")],
                         description="The link in their email stops working.", ops=[{"method": "DELETE", "path": f"/api/v1/team/invitations/{inv.id}"}]))


# ---- tags -------------------------------------------------------------------------------------------------------------------

COLOURS = {"red": "#ef4444", "orange": "#f97316", "amber": "#f59e0b", "yellow": "#eab308", "green": "#22c55e", "teal": "#14b8a6", "blue": "#3b82f6",
           "indigo": "#6366f1", "purple": "#a855f7", "pink": "#ec4899", "grey": "#6b7280", "gray": "#6b7280"}


def _colour(v) -> str | None:
    if not v:
        return None
    s = str(v).strip().lower()
    if re.match(r"^#[0-9a-f]{6}$", s):
        return s
    if s in COLOURS:
        return COLOURS[s]
    raise ActionError("Colours: " + ", ".join(k for k in COLOURS if k != "gray") + ", or a code like #22c55e.")


def _tag(name) -> Tag:
    t = db.session.query(Tag).filter(Tag.workspace_id == g.workspace.id, Tag.name.ilike(str(name or "").strip())).first()
    if t is None:
        names = [x.name for x in db.session.query(Tag).filter_by(workspace_id=g.workspace.id).order_by(Tag.name).limit(30)]
        raise ActionError(f"There's no tag called “{name}”." + (" Tags: " + ", ".join(names) + "." if names else ""))
    return t


def propose_manage_tag(action: str, name: str, new_name: str | None = None, color: str | None = None) -> dict:
    """Add a tag, rename or recolour one (renaming changes it on every record), or delete one (taken off every record)."""
    _need("settings.manage", "change tags")
    act = str(action or "").strip().lower()
    if act in ("add", "create", "new"):
        n = str(name or "").strip()[:40]
        if not n:
            raise ActionError("What should the tag be called?")
        if db.session.query(Tag).filter(Tag.workspace_id == g.workspace.id, Tag.name.ilike(n)).first():
            raise ActionError(f"A tag called “{n}” already exists.")
        body = {"name": "{{name}}"} | ({"color": _colour(color)} if color else {})
        return _add(proposal("add_tag", f"Add the tag {n}", changes=[change("name", "Tag", None, n)], url="/app/settings/tags",
                             ops=[{"method": "POST", "path": "/api/v1/tags", "body": body}], undo=[{"method": "DELETE", "path": "/api/v1/tags/{{result.0.id}}"}]))
    t = _tag(name)
    if act in ("delete", "remove"):
        used = sum(db.session.query(m).filter(m.workspace_id == g.workspace.id, m.tags.any(t.name)).count() for m in (Lead,))
        return _add(proposal("delete_tag", f"Delete the tag {t.name}", changes=[change("name", "Tag", None, t.name, input="readonly")], url="/app/settings/tags",
                             warning=f"It comes off every lead, client and deal that has it ({used} lead{'s' if used != 1 else ''}). This can't be undone.",
                             ops=[{"method": "DELETE", "path": f"/api/v1/tags/{t.id}"}]))
    if act in ("rename", "edit", "recolour", "recolor", "colour", "color", "update"):
        rows, renaming = [], bool(new_name and new_name.strip() != t.name)
        if renaming:
            if db.session.query(Tag).filter(Tag.workspace_id == g.workspace.id, Tag.name.ilike(new_name.strip()), Tag.id != t.id).first():
                raise ActionError(f"A tag called “{new_name.strip()}” already exists.")
            rows.append(change("name", "Name", t.name, new_name.strip()[:40]))
        body = {"name": "{{name}}" if renaming else t.name, "color": _colour(color) or t.color or "#6366f1"}
        if color:
            rows.append(_diff("color", "Colour", t.color, new=body["color"]))
        if not rows:
            raise ActionError("Give the tag a new name or colour.")
        path = f"/api/v1/tags/{t.id}"
        return _add(proposal("update_tag", f"Change the tag {t.name}", changes=rows, url="/app/settings/tags",
                             description="The new name changes on every lead, client and deal that has it." if renaming else None,
                             ops=[{"method": "PATCH", "path": path, "body": body}],
                             undo=[{"method": "PATCH", "path": path, "body": {"name": t.name, "color": t.color or "#6366f1"}}]))
    raise ActionError("For a tag I can add, rename, recolour or delete.")


# ---- lead statuses ------------------------------------------------------------------------------------------------------------

REQUIRED_STATUSES = ("new", "converted", "lost")


def propose_manage_lead_status(action: str, status: str | None = None, label: str | None = None, color: str | None = None, after: str | None = None) -> dict:
    """Add a lead status, rename or recolour one, or remove one no lead uses. New, Converted and Lost always stay."""
    _need("settings.manage", "change lead statuses")
    cur = [dict(s) for s in (g.workspace.settings or {}).get("lead_statuses", [])]
    act = str(action or "").strip().lower()

    def find(ref) -> int:
        s = str(ref or "").strip().lower().replace("-", " ")
        for i, st in enumerate(cur):
            if s in (st["key"], st["key"].replace("_", " "), st["label"].lower()):
                return i
        raise ActionError(f"“{ref}” isn't a lead status. Statuses: " + ", ".join(st["label"] for st in cur) + ".")

    new = [dict(s) for s in cur]
    if act in ("add", "create", "new"):
        name = str(label or status or "").strip()[:40]
        if not name:
            raise ActionError("What should the new status be called?")
        key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30]
        if len(key) < 2 or any(st["key"] == key or st["label"].lower() == name.lower() for st in cur):
            raise ActionError(f"A status like “{name}” already exists." if len(key) >= 2 else "Use a longer name.")
        if len(cur) >= 20:
            raise ActionError("There can be at most 20 statuses.")
        pos = find(after) + 1 if after else next((i for i, st in enumerate(new) if st["key"] in ("converted", "lost")), len(new))
        new.insert(pos, {"key": key, "label": name, "color": _colour(color) or "#6366f1"})
        title, rows = f"Add the lead status {name}", [change("status", "New status", None, name, input="readonly")]
    elif act in ("rename", "edit", "recolour", "recolor", "colour", "color", "update"):
        i = find(status)
        rows = []
        if label and label.strip() != new[i]["label"]:
            rows.append(_diff("label", "Name", new[i]["label"], new=label.strip()[:40]))
            new[i]["label"] = label.strip()[:40]
        if color:
            new[i]["color"] = _colour(color)
            rows.append(_diff("color", "Colour", cur[i].get("color"), new=new[i]["color"]))
        if not rows:
            raise ActionError("Give the status a new name or colour.")
        title = f"Change the lead status {cur[i]['label']}"
    elif act in ("delete", "remove"):
        i = find(status)
        if cur[i]["key"] in REQUIRED_STATUSES:
            raise ActionError(f"{cur[i]['label']} is needed by the CRM and can't be removed. It can be renamed.")
        n = db.session.query(Lead).filter(Lead.workspace_id == g.workspace.id, Lead.deleted_at.is_(None), Lead.status == cur[i]["key"]).count()
        if n:
            raise ActionError(f"{n} lead{'s are' if n != 1 else ' is'} still {cur[i]['label']}. Move them to another status first (I can do that with a bulk update).")
        del new[i]
        title, rows = f"Remove the lead status {cur[i]['label']}", [change("status", "Remove", None, cur[i]["label"], input="readonly")]
    else:
        raise ActionError("For a lead status I can add, rename, recolour or remove.")
    rows.append(_diff("order", "Statuses", ", ".join(s["label"] for s in cur), new=", ".join(s["label"] for s in new)))
    return _add(proposal("update_lead_statuses", title, changes=rows, url="/app/settings/lead-statuses", description="Statuses are the same for the whole company.",
                         ops=[{"method": "PUT", "path": "/api/v1/settings/lead-statuses", "body": {"statuses": new}}],
                         undo=[{"method": "PUT", "path": "/api/v1/settings/lead-statuses", "body": {"statuses": cur}}]))


PROPOSERS = {"propose_update_settings": propose_update_settings, "propose_invite_member": propose_invite_member, "propose_update_member": propose_update_member,
             "propose_remove_member": propose_remove_member, "propose_cancel_invite": propose_cancel_invite, "propose_manage_tag": propose_manage_tag,
             "propose_manage_lead_status": propose_manage_lead_status}

_ACT = {"type": "string"}
SPECS: list[dict] = [
    {"name": "propose_update_settings",
     "description": "Change any setting the user could change on the Settings pages. The user's OWN settings (anyone): my_profile (name, job_role, phone, date_format), "
                    "my_look (mode light/dark/system, accent, text size, density, contrast, bold, motion, look), my_language (en, hi, hi-Latn, pa), my_celebrations, "
                    "my_notifications (prefs.<type>.in_app / .email). Company settings (owner/admin): attendance (start_time, end_time, grace_minutes, half_day_hours, weekly_off, "
                    "location, allowances.casual/sick/earned/comp_off, holidays via add_holidays/remove_holidays), reminders, lead_assignment (mode auto|review, pool = rep names), "
                    "welcome, first_call, lead_visibility, motivation (targets), rentals, campaigns (sending hours, daily limit), company (name, timezone, currency, hide_phones), "
                    "company_look, company_language, training (enabled, mode gate|remind, everyone, practice; owner), calling (mode phone|browser, inbound "
                    "lead_owner|fallback, fallback_user_id = a teammate, record, ring_seconds, create_leads, client_first, greeting), ai (mask_pii, monthly_limit, "
                    "user_limit, instructions, features.<chat|actions|capture|…>). Call get_settings first to see the keys and current values. Only the keys given change.",
     "input_schema": {"type": "object", "properties": {"area": {"type": "string", "enum": list(AREAS)}, "changes": {"type": "object", "description": "{key: new value}, e.g. {\"start_time\": \"9:30 am\", \"weekly_off\": [\"sun\", \"sat\"]}"},
                                                       "add_holidays": {"type": "array", "items": {"type": "object", "properties": {"date": {"type": "string"}, "name": {"type": "string"}}}},
                                                       "remove_holidays": {"type": "array", "items": {"type": "string"}}}, "required": ["area"]}},
    {"name": "propose_invite_member", "description": "Invite a new teammate by email with a role (Sales Rep, Manager, Admin, Viewer or a custom role). Sends an email.",
     "input_schema": {"type": "object", "properties": {"email": {"type": "string"}, "role": {"type": "string"}, "name": {"type": "string"}}, "required": ["email", "role"]}},
    {"name": "propose_update_member", "description": "Change a teammate's role or team, or turn their access off (disabled) or back on (active).",
     "input_schema": {"type": "object", "properties": {"member": {"type": "string", "description": "Name or email"}, "role": {"type": "string"},
                                                       "status": {"type": "string", "enum": ["active", "disabled"]}, "team": {"type": "string"}}, "required": ["member"]}},
    {"name": "propose_remove_member", "description": "Remove a teammate from the company for good (their records move to the person removing them).",
     "input_schema": {"type": "object", "properties": {"member": {"type": "string"}}, "required": ["member"]}},
    {"name": "propose_cancel_invite", "description": "Withdraw an open invite.",
     "input_schema": {"type": "object", "properties": {"email": {"type": "string"}}, "required": ["email"]}},
    {"name": "propose_manage_tag", "description": "Add, rename, recolour or delete a tag used on leads, clients and deals.",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["add", "rename", "recolour", "delete"]}, "name": {"type": "string"},
                                                       "new_name": {"type": "string"}, "color": {"type": "string"}}, "required": ["action", "name"]}},
    {"name": "propose_manage_lead_status", "description": "Add, rename, recolour or remove a lead status (New, Converted and Lost always stay; a status in use can't be removed).",
     "input_schema": {"type": "object", "properties": {"action": {"type": "string", "enum": ["add", "rename", "recolour", "remove"]}, "status": {"type": "string"},
                                                       "label": {"type": "string"}, "color": {"type": "string"}, "after": {"type": "string", "description": "Put a new status after this one"}},
                      "required": ["action"]}},
]

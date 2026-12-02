"""How the CRM looks. The owner sets one company look that every employee sees, and decides whether employees may change
it for themselves. A personal choice is kept on the user (`preferences.appearance`, only the keys they changed) and is used
only while the owner allows it. The owner can always change their own view, and light or dark (`mode`) is always each
person's own pick: the company's mode is only where everyone starts."""
from __future__ import annotations

from app.extensions import db
from app.models import User, Workspace, WorkspaceMember

# every setting and its allowed values; the first value is the default
OPTIONS: dict[str, tuple] = {
    "look": ("glass", "simple", "ai"),  # liquid glass (frosted), simple (solid, no blur) or ai ("AI Designed": aurora backdrop, violet-to-cyan)
    "mode": ("system", "light", "dark"),
    "accent": ("blue", "violet", "teal", "rose", "amber"),
    "text": ("normal", "large", "xl"),      # text size across the CRM
    "density": ("normal", "compact", "roomy"),  # roomy = bigger buttons and tap targets
    "contrast": ("normal", "high"),         # high = darker text and firmer edges, for sunlight
    "bold": (False, True),
    "motion": ("full", "reduced"),          # reduced = no drifting background or animations
}
KEYS = tuple(OPTIONS)
ALWAYS_MINE = ("mode",)  # everyone may pick these for themselves, even when the owner has turned personal changes off
DEFAULTS = {k: v[0] for k, v in OPTIONS.items()}


def _clean(d: dict | None) -> dict:
    return {k: v for k, v in (d or {}).items() if k in OPTIONS and v in OPTIONS[k]}


def is_owner(member: WorkspaceMember | None) -> bool:
    return member is not None and member.role.key == "owner"


def company_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("appearance")
    if saved is None:
        # before this setting existed the owner picked a colour for themselves; start the company look from it
        owner = db.session.get(User, ws.owner_id) if ws.owner_id else None
        saved = {"accent": (owner.preferences or {}).get("accent")} if owner else {}
    return {**DEFAULTS, **_clean(saved), "allow_personal": bool(saved.get("allow_personal", True))}


def save_company(ws: Workspace, changes: dict) -> dict:
    cur = company_for(ws)
    ws.settings = {**(ws.settings or {}), "appearance": {**cur, **_clean(changes),
                                                         **({"allow_personal": changes["allow_personal"]} if "allow_personal" in changes else {})}}
    return company_for(ws)


def personal_for(user: User) -> dict:
    prefs = user.preferences or {}
    mine = _clean(prefs.get("appearance"))
    # light/dark used to be a personal choice on its own; keep it as one
    if "mode" not in mine and prefs.get("theme") in OPTIONS["mode"] and prefs.get("theme") != "system":
        mine["mode"] = prefs["theme"]
    return mine


def save_personal(user: User, changes: dict) -> dict:
    """`changes` maps a key to a value, or to None to go back to the company's choice."""
    prefs = dict(user.preferences or {})
    mine = _clean(prefs.get("appearance"))
    for k, v in changes.items():
        if k not in OPTIONS:
            continue
        if v is None:
            mine.pop(k, None)
            if k == "mode":
                prefs.pop("theme", None)
        elif v in OPTIONS[k]:
            mine[k] = v
            if k == "mode":
                prefs["theme"] = v
    prefs["appearance"] = mine
    user.preferences = prefs
    return personal_for(user)


def reset_personal(user: User) -> None:
    prefs = dict(user.preferences or {})
    prefs.pop("appearance", None); prefs.pop("theme", None)
    user.preferences = prefs


def view(ws: Workspace, user: User, member: WorkspaceMember | None) -> dict:
    company = company_for(ws)
    owner = is_owner(member)
    can_personalise = owner or company["allow_personal"]
    mine = personal_for(user)
    if not can_personalise:
        mine = {k: v for k, v in mine.items() if k in ALWAYS_MINE}
    return {
        "company": company, "mine": mine, "effective": {**{k: company[k] for k in KEYS}, **mine},
        "can_edit": owner, "can_personalise": can_personalise, "options": {k: list(v) for k, v in OPTIONS.items()},
    }

"""Who may see which lead.

A lead belongs to the rep it is assigned to. The owner chooses, per level, how much of the rest each person sees
(Settings > Lead visibility, stored in `Workspace.settings["lead_visibility"]`):

- "own":  the leads assigned to me, plus every lead nobody is assigned to yet
- "team": my leads, my team's leads, plus the unassigned ones
- "all":  every lead

Defaults: sales reps (and Viewers) "own", managers "team". The owner and admins always see every lead.
Unassigned leads are always visible, so any rep can pick one up.

"My team" = the people who report to me (`WorkspaceMember.reports_to`, and the people who report to them); a manager nobody
reports to gets the members ranked below them; a rep's team is the people who report to the same manager, plus anyone under them.

Everything runs on the server. `apply` narrows a query of leads, `apply_to_lead_id` narrows records that hang off a lead
(notes, calls, tasks, activity, WhatsApp...), `ensure_visible` turns a lead the person may not see into a plain "not found".
Outside a signed-in request (background jobs, public forms, webhooks) nothing is narrowed.
"""
from __future__ import annotations

import uuid

from flask import g, has_request_context
from sqlalchemy import or_, select

from app.extensions import db
from app.models import Lead, Workspace, WorkspaceMember

LEVELS = ("own", "team", "all")
GROUPS = ("manager", "rep")
DEFAULTS = {"manager": "team", "rep": "own"}
ADMIN_RANK, MANAGER_RANK = 80, 60  # role ranks: Admin and above see everything; Manager; below that is rep level


def settings_for(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("lead_visibility") or {}
    return {k: saved[k] if saved.get(k) in LEVELS else DEFAULTS[k] for k in GROUPS}


def save_settings(ws: Workspace, changes: dict) -> dict:
    ws.settings = {**(ws.settings or {}), "lead_visibility": {**settings_for(ws), **{k: v for k, v in changes.items() if k in GROUPS and v in LEVELS}}}
    return settings_for(ws)


def group_of(member: WorkspaceMember, permissions=()) -> str | None:
    """"manager" or "rep" (the two the owner can configure); None for the owner and admins, who always see everything."""
    if "*" in permissions or member.role.key in ("owner", "admin") or member.role.rank >= ADMIN_RANK:
        return None
    return "manager" if member.role.rank >= MANAGER_RANK else "rep"


def level_for(ws: Workspace, member: WorkspaceMember, permissions=()) -> str:
    grp = group_of(member, permissions)
    return "all" if grp is None else settings_for(ws)[grp]


def team_of(member: WorkspaceMember) -> set[uuid.UUID]:
    """The user ids on this person's team, including themselves: the people under them (reports to, and who report to those),
    everyone in the same Team (Settings > Team), a rep's peers under the same manager, and, for a manager nobody
    reports to and with no Team, the members ranked below them."""
    from app.models import Role

    rows = db.session.query(WorkspaceMember.user_id, WorkspaceMember.reports_to, WorkspaceMember.team_id, WorkspaceMember.role_id).filter(
        WorkspaceMember.workspace_id == member.workspace_id, WorkspaceMember.status == "active").all()
    under: set = set()
    frontier = {member.user_id}
    while frontier:
        nxt = {u for u, boss, _, _ in rows if boss in frontier and u not in under and u != member.user_id}
        under |= nxt
        frontier = nxt
    team = {member.user_id} | under
    if member.team_id:
        team |= {u for u, _, t, _ in rows if t == member.team_id}
    if member.reports_to and group_of(member) == "rep":
        team |= {u for u, boss, _, _ in rows if boss == member.reports_to}
    if team == {member.user_id} and member.role.rank >= MANAGER_RANK:
        ranks = dict(db.session.query(Role.id, Role.rank).filter(or_(Role.workspace_id == member.workspace_id, Role.workspace_id.is_(None))))
        team |= {u for u, _, _, rid in rows if ranks.get(rid, 0) < member.role.rank}
    return team


def scope() -> set[uuid.UUID] | None:
    """None = every lead is visible. Otherwise the user ids whose leads (and unassigned ones) the signed-in person may see."""
    if not has_request_context():
        return None
    member = getattr(g, "member", None)
    ws = getattr(g, "workspace", None)
    if member is None or ws is None:
        return None
    if hasattr(g, "_lead_scope"):
        return g._lead_scope
    level = level_for(ws, member, getattr(g, "permissions", ()))
    out = None if level == "all" else ({member.user_id} if level == "own" else team_of(member))
    g._lead_scope = out
    return out


def clause(col=None):
    """A SQL condition on a lead's owner column, or None when this person sees every lead."""
    ids = scope()
    if ids is None:
        return None
    col = Lead.owner_id if col is None else col
    return or_(col.is_(None), col.in_(list(ids)))


def apply(q, col=None):
    """Narrow a query that selects from Lead (pass the owner column when it is aliased)."""
    c = clause(col)
    return q if c is None else q.where(c) if hasattr(q, "where") and not hasattr(q, "filter") else q.filter(c)


def filters() -> list:
    """The same condition as a list, to splat into `.filter(Lead.workspace_id == ..., Lead.deleted_at.is_(None), *filters())`."""
    c = clause()
    return [] if c is None else [c]


def visible_lead_ids():
    """A sub-select of the lead ids this person may see."""
    return select(Lead.id).where(Lead.workspace_id == g.workspace.id, Lead.deleted_at.is_(None), clause())


def apply_to_lead_id(q, lead_id_col):
    """Narrow records that point at a lead: those pointing at no lead stay, those pointing at a hidden lead go."""
    if scope() is None:
        return q
    c = or_(lead_id_col.is_(None), lead_id_col.in_(visible_lead_ids()))
    return q.where(c) if hasattr(q, "where") and not hasattr(q, "filter") else q.filter(c)


def can_see(lead: Lead) -> bool:
    ids = scope()
    return ids is None or lead.owner_id is None or lead.owner_id in ids


def ensure_visible(lead_id) -> None:
    """Raise the same "not found" a missing lead gives when this person may not see it."""
    if lead_id is None or scope() is None:
        return
    from app.core.errors import not_found

    owner = db.session.query(Lead.owner_id).filter(Lead.id == lead_id, Lead.workspace_id == g.workspace.id).first()
    if owner is not None and owner[0] is not None and owner[0] not in scope():
        raise not_found("Lead")

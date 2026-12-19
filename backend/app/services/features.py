from __future__ import annotations

import hashlib
import uuid

from app.core.features import ALL_PACKS, BASIC, PACKS
from app.extensions import db
from app.models import FeatureFlag, Plan, Workspace


def get_plan(key: str) -> Plan | None:
    return db.session.query(Plan).filter_by(key=key).one_or_none()


def _flag_on(flag: FeatureFlag | None, workspace_id: str) -> bool:
    if flag is None:
        return True
    override = (flag.workspace_overrides or {}).get(workspace_id)
    if override is not None:
        return bool(override)
    if not flag.enabled:
        return False
    if flag.rollout_percent >= 100:
        return True
    bucket = int(hashlib.sha256(f"{flag.key}:{workspace_id}".encode()).hexdigest(), 16) % 100
    return bucket < flag.rollout_percent


def pack_features(packs) -> set[str]:
    """Basic features plus the feature keys of the given add-on packs (unknown keys ignored)."""
    out = set(BASIC)
    for p in packs or ():
        if p in PACKS:
            out |= {p, *PACKS[p].get("also", ())}
    return out


def workspace_features(ws: Workspace) -> set[str]:
    """Effective features = basic + the add-on packs a Super Admin switched on (all for the demo), minus any feature flagged off.
    A practice (training) workspace follows the workspace it belongs to."""
    src = (db.session.get(Workspace, ws.sandbox_of) if ws.sandbox_of else None) or ws
    flags = {f.key: f for f in db.session.query(FeatureFlag).all()}
    return {f for f in pack_features(ALL_PACKS if src.is_demo else src.addons) if _flag_on(flags.get(f), str(ws.id))}


def ws_has(workspace_id, feature: str | tuple[str, ...]) -> bool:
    """For background jobs and hooks, which run without a signed-in user (g.features). A tuple = any of them.
    shortcut: reads the flags table on each call; fine for tens of workspaces per job run, cache per run if jobs get slow."""
    ws = db.session.get(Workspace, workspace_id if isinstance(workspace_id, uuid.UUID) else uuid.UUID(str(workspace_id)))
    return ws is not None and bool(workspace_features(ws).intersection((feature,) if isinstance(feature, str) else feature))


def only_with(workspace_ids, feature: str | tuple[str, ...]) -> list:
    """Starter mode: the workspaces (of these) that have the feature on. Jobs skip the rest and leave their queued work waiting."""
    return [w for w in workspace_ids if ws_has(w, feature)]


def plan_limits(ws: Workspace) -> dict:
    plan = get_plan(ws.plan_key)
    limits = dict(plan.limits) if plan else {}
    limits.update(ws.limit_overrides or {})
    return limits

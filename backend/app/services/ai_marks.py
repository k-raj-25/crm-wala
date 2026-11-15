"""Which records the AI assistant created or changed, so every screen can say so ("made by AI, check it").

Nothing extra is stored: every change the assistant makes runs as the person's own request with ?via=ai, and the audit log
already labels those "Name (via AI assistant)". This reads that label back for the records being shown."""
from __future__ import annotations

from flask import g, has_request_context

SUFFIX = "(via AI assistant)"


def attach(entity_type: str, rows: list[dict]) -> list[dict]:
    """Adds `ai` to each row the assistant touched: {created, updated, at, by}. Rows it never touched get nothing."""
    if not rows or not has_request_context() or getattr(g, "workspace", None) is None:
        return rows
    ids = [str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")]
    if not ids:
        return rows
    from app.extensions import db
    from app.models import AuditLog

    try:
        logs = db.session.query(AuditLog.entity_id, AuditLog.action, AuditLog.created_at, AuditLog.actor_label).filter(
            AuditLog.workspace_id == g.workspace.id, AuditLog.entity_type == entity_type, AuditLog.entity_id.in_(ids),
            AuditLog.actor_label.like(f"%{SUFFIX}")).order_by(AuditLog.created_at).all()
    except Exception:  # a mark must never stop a list from loading
        return rows
    marks: dict[str, dict] = {}
    for eid, action, at, label in logs:
        m = marks.setdefault(eid, {"created": False, "updated": False})
        if action.endswith(".created"):
            m["created"] = True
        else:
            m["updated"] = True
        m["at"], m["by"] = at.isoformat(), (label or "").replace(SUFFIX, "").strip() or None
    for r in rows:
        m = marks.get(str(r.get("id"))) if isinstance(r, dict) else None
        if m:
            r["ai"] = m
    return rows

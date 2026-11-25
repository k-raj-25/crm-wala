"""Which records the AI assistant created or changed, so every screen can say so ("made by AI, check it").

Nothing extra is stored: every change the assistant makes runs as the person's own request with ?via=ai, and the audit log
already labels those "Name (via AI assistant)". This reads that label back for the records being shown."""
from __future__ import annotations

from flask import g, has_request_context, request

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


# ---- every record the assistant touches, on any screen ----------------------------------------------------------------------
#
# The audit label above only covers records that write an audit row. So that EVERYTHING Mira creates or changes can say so (a
# campaign, a project, a rental, a team member...), every change made with ?via=ai also writes one small row to `ai_marks`, and
# `annotate()` (called by `ok()`) adds `ai` to any record in any API answer that has such a row.

import uuid as _uuid

from sqlalchemy import event
from sqlalchemy.dialects.postgresql import insert as _pg_insert
from sqlalchemy.orm import Session

from app.models.system import AiMark

# bookkeeping and per-message rows nobody looks at
_SKIP_TABLES = {"audit_logs", "analytics_events", "ai_marks", "notifications", "ai_conversations", "job_logs", "api_error_logs", "auth_events",
                "email_logs", "webhook_events", "usage_events", "whatsapp_campaign_recipients", "whatsapp_messages", "activities"}
_MAX_PER_TABLE = 25  # a bulk change (200 leads, a campaign's recipients) is not marked row by row


def _ai_request() -> bool:
    try:
        return has_request_context() and request.args.get("via") == "ai" and getattr(g, "user", None) is not None and getattr(g, "workspace", None) is not None
    except Exception:
        return False


@event.listens_for(Session, "after_flush")
def _remember(session: Session, _ctx) -> None:
    if not _ai_request():
        return
    try:
        by = g.user.name
        seen: dict[tuple[str, _uuid.UUID], dict] = {}
        counts: dict[str, int] = {}
        for objs, field in ((session.new, "created"), (session.dirty, "updated")):
            for obj in list(objs):
                t = getattr(obj, "__tablename__", None)
                if not t or t in _SKIP_TABLES or not hasattr(obj, "workspace_id") or getattr(obj, "id", None) is None:
                    continue
                if field == "updated" and not session.is_modified(obj, include_collections=False):
                    continue
                counts[t] = counts.get(t, 0) + 1
                seen.setdefault((t, obj.id), {"created": False, "updated": False})[field] = True
        for (t, eid), flags in seen.items():
            if counts.get(t, 0) > _MAX_PER_TABLE:
                continue
            ins = _pg_insert(AiMark.__table__).values(workspace_id=g.workspace.id, entity_id=eid, entity_type=t, created=flags["created"], updated=flags["updated"], by=by)
            session.connection().execute(ins.on_conflict_do_update(
                constraint="uq_ai_marks_entity",
                set_={"created": AiMark.__table__.c.created | ins.excluded.created, "updated": AiMark.__table__.c.updated | ins.excluded.updated,
                      "at": func_now(), "by": by}))
    except Exception:  # a mark must never break the change itself
        import logging
        logging.getLogger(__name__).exception("couldn't record an AI mark")


def func_now():
    from sqlalchemy import func
    return func.now()


def annotate(data):
    """Adds `ai` ({created, updated, at, by}) to every record in an API answer that the assistant created or changed."""
    if not has_request_context() or getattr(g, "workspace", None) is None or data is None:
        return data
    holders: list[dict] = []
    budget = [4000]

    def walk(x, depth=0):
        if budget[0] <= 0 or depth > 6:
            return
        budget[0] -= 1
        if isinstance(x, dict):
            if "ai" not in x and x.get("id") and isinstance(x.get("id"), (str, _uuid.UUID)):
                holders.append(x)
            for v in x.values():
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(x, list):
            for v in x:
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)

    walk(data)
    if not holders:
        return data
    ids = {}
    for h in holders:
        try:
            ids.setdefault(_uuid.UUID(str(h["id"])), []).append(h)
        except ValueError:
            continue
    if not ids or len(ids) > 1500:
        return data
    from app.extensions import db

    try:
        rows = db.session.query(AiMark.entity_id, AiMark.created, AiMark.updated, AiMark.at, AiMark.by).filter(
            AiMark.workspace_id == g.workspace.id, AiMark.entity_id.in_(list(ids))).all()
    except Exception:  # a mark must never stop an answer
        db.session.rollback()
        return data
    for eid, created, updated, at, by in rows:
        for h in ids.get(eid, []):
            h["ai"] = {"created": created, "updated": updated, "at": at.isoformat() if at else None, "by": by}
    return data

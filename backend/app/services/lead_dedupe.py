"""One live lead per phone number, per company.

Numbers are compared on their last 10 digits (`Lead.phone_key`), so `+91 98765-43210`, `098765 43210` and `9876543210` are the
same number. Deleted leads don't count. Everything that makes or edits a lead goes through here:

- people (add / edit / import / AI assistant): `ensure_free` refuses with a safe 409 that never repeats the number, and links the
  existing lead only when this person is allowed to see that lead;
- machines (99acres, website form, WhatsApp, calls): `find` the existing lead and attach to it instead of making a second one.
"""
from __future__ import annotations

import re
import uuid

from flask import g, has_request_context

from app.core.errors import ApiError
from app.extensions import db
from app.models import Lead

MESSAGE = "A lead with this number already exists"


def key_of(raw) -> str | None:
    """Last 10 digits of a phone number, or None when it's blank, masked or too short to be a number."""
    digits = re.sub(r"\D", "", raw or "") if isinstance(raw, str) else ""
    return digits[-10:] if len(digits) >= 6 else None


def find(workspace_id, phone, exclude_id=None) -> Lead | None:
    k = key_of(phone)
    if k is None:
        return None
    q = db.session.query(Lead).filter(Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None), Lead.phone_key == k)
    if exclude_id is not None:
        q = q.filter(Lead.id != exclude_id)
    return q.order_by(Lead.created_at).first()


def _visible(lead: Lead) -> bool:
    if not has_request_context() or getattr(g, "user", None) is None:
        return True
    from app.services import lead_visibility

    return lead_visibility.can_see(lead)


def conflict_error(existing: Lead) -> ApiError:
    """409 for a person. No number in the text; the lead id only when they may open that lead."""
    link = {"lead_id": str(existing.id), "lead_name": existing.name} if _visible(existing) else {}
    return ApiError(409, "duplicate_phone", MESSAGE, {"phone": MESSAGE, **link})


def ensure_free(phone, exclude_id=None, workspace_id=None) -> None:
    """Raise `duplicate_phone` when another live lead already has this number."""
    ws = workspace_id or g.workspace.id
    existing = find(ws, phone, exclude_id)
    if existing is not None:
        raise conflict_error(existing)


def duplicate_keys(workspace_id) -> set[str]:
    """Numbers (keys) already used by live leads in this company, for checking a whole file at once."""
    rows = db.session.query(Lead.phone_key).filter(Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None), Lead.phone_key.isnot(None))
    return {k for (k,) in rows}


def report(workspace_id=None) -> list[dict]:
    """Existing duplicates (read-only): one row per number used by more than one live lead. Never merges or deletes."""
    from sqlalchemy import func

    q = db.session.query(Lead.workspace_id, Lead.phone_key, func.count(Lead.id), func.array_agg(Lead.id)).filter(Lead.deleted_at.is_(None), Lead.phone_key.isnot(None))
    if workspace_id is not None:
        q = q.filter(Lead.workspace_id == workspace_id)
    q = q.group_by(Lead.workspace_id, Lead.phone_key).having(func.count(Lead.id) > 1)
    return [{"workspace_id": str(w), "phone_key": k, "leads": n, "lead_ids": [str(i) for i in ids]} for w, k, n, ids in q]

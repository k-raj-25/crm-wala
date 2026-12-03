"""Quiet leads: the owner's weekly check settings, a rep's pop-up of their quiet leads, and marking them dead in bulk."""
from __future__ import annotations

import uuid

from flask import Blueprint, g
from pydantic import Field

from app.core.auth import protect
from app.core.errors import ApiError, bad_request
from app.core.responses import ok
from app.extensions import db
from app.models import Lead
from app.schemas.common import Schema, parse
from app.services import audit, quiet_leads as svc

bp = Blueprint("quiet_leads", __name__, url_prefix="/api/v1/quiet-leads")


def _view() -> dict:
    return {"settings": svc.settings_for(g.workspace), "min_days": svc.MIN_DAYS, "max_days": svc.MAX_DAYS, "weekdays": list(svc.WEEKDAYS),
            "can_edit": "*" in g.permissions or "settings.manage" in g.permissions}


@bp.get("/settings")
@protect()
def get_settings():
    return ok(_view())


class SettingsIn(Schema):
    enabled: bool | None = None
    days: int | None = Field(default=None, ge=svc.MIN_DAYS, le=svc.MAX_DAYS)
    weekday: int | None = Field(default=None, ge=0, le=6)


@bp.put("/settings")
@protect("settings.manage")
def put_settings():
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    before = svc.settings_for(g.workspace)
    after = svc.save_settings(g.workspace, ch)
    audit.record("workspace.quiet_leads_updated", entity_type="workspace", entity_id=g.workspace.id, summary="Quiet-lead check settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_view())


@bp.get("/due")
@protect("leads.read")
def due():
    """For the pop-up: on the check day, my leads that have gone quiet (once per day, until I close it)."""
    return ok(svc.due_for(g.workspace, g.user))


@bp.get("")
@protect("leads.read")
def mine():
    """My quiet leads right now, whatever the day (for opening the list again after closing the pop-up)."""
    cfg = svc.settings_for(g.workspace)
    return ok({"days": cfg["days"], "items": svc.serialize(svc.quiet_leads(g.workspace, g.user.id, cfg["days"]))})


@bp.post("/seen")
@protect("leads.read")
def seen():
    """The rep closed the pop-up: don't show it again today."""
    svc.mark_seen(g.workspace, g.user)
    db.session.commit()
    return ok({"seen": True})


class MarkIn(Schema):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=svc.LIMIT)


@bp.post("/mark-dead")
@protect("leads.update")
def mark_dead():
    """Mark the chosen leads as dead (status "lost"). Only the rep's own open leads; anything else in the list is skipped."""
    from app.api.v1.leads import lead_statuses, res

    ids = parse(MarkIn).ids
    if svc.DEAD_STATUS not in lead_statuses():
        raise ApiError(422, "validation_error", "Your company has no “Lost” lead status. Ask the owner to add it back in Settings → Lead statuses.")
    rows = db.session.scalars(res.base_query().where(Lead.id.in_(ids), Lead.owner_id == g.user.id, Lead.status.notin_(svc.NOT_OPEN))).unique().all()
    if not rows:
        raise bad_request("None of these leads can be marked dead: they aren't yours, or they're already closed.", "invalid_selection")
    days = svc.settings_for(g.workspace)["days"]
    reason = f"Dead lead: no response for {days}+ days"
    for lead in rows:
        changes = res.prepare_update(lead, {"status": svc.DEAD_STATUS, "lost_reason": reason})
        before = lead.to_dict()
        for k, v in changes.items():
            setattr(lead, k, v)
        db.session.flush()
        res.after_update(lead, before, changes)
    svc.mark_seen(g.workspace, g.user)
    audit.record("lead.bulk_marked_dead", entity_type="lead", summary=f"Marked {len(rows)} quiet lead{'s' if len(rows) != 1 else ''} as dead",
                 after={"ids": [str(lead.id) for lead in rows], "reason": reason})
    db.session.commit()
    return ok({"affected": len(rows), "skipped": len(set(ids)) - len(rows)})

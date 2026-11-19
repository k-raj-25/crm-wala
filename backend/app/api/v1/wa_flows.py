"""WhatsApp flows: chats with tap-to-answer options that run inside a campaign. Owner-only (`campaigns.manage`)."""
from __future__ import annotations

from flask import Blueprint, g
from pydantic import Field
from sqlalchemy import func

from app.core.auth import protect
from app.core.errors import ApiError, not_found
from app.core.responses import created, ok
from app.extensions import db
from app.models import WhatsAppCampaign, WhatsAppFlow
from app.schemas.common import Schema, parse
from app.services import audit
from app.services import wa_flows as svc

bp = Blueprint("wa_flows", __name__, url_prefix="/api/v1/wa-flows")
PERM = "campaigns.manage"


def _feature() -> None:
    if "whatsapp_integration" not in g.features:
        raise ApiError(402, "feature_unavailable", "WhatsApp isn't included in your current plan.", {"feature": "whatsapp_integration"})


def _flow(fid) -> WhatsAppFlow:
    f = db.session.query(WhatsAppFlow).filter_by(id=fid, workspace_id=g.workspace.id).one_or_none()
    if f is None:
        raise not_found("Flow")
    return f


def _used(ids: list) -> dict:
    if not ids:
        return {}
    return dict(db.session.query(WhatsAppCampaign.flow_id, func.count()).filter(WhatsAppCampaign.workspace_id == g.workspace.id, WhatsAppCampaign.flow_id.in_(ids))
                .group_by(WhatsAppCampaign.flow_id).all())


@bp.get("")
@protect(PERM)
def list_flows():
    _feature()
    rows = db.session.query(WhatsAppFlow).filter_by(workspace_id=g.workspace.id).order_by(WhatsAppFlow.updated_at.desc()).limit(200).all()
    used = _used([f.id for f in rows])
    return ok([svc.serialize(f, used_by=used.get(f.id, 0)) for f in rows])


class FlowNew(Schema):
    name: str = Field(min_length=1, max_length=120)


@bp.post("")
@protect(PERM)
def create_flow():
    _feature()
    d = parse(FlowNew)
    f = WhatsAppFlow(workspace_id=g.workspace.id, name=d.name.strip(), steps=svc.starter_steps(), created_by=g.user.id)
    db.session.add(f)
    db.session.commit()
    return created(svc.serialize(f))


@bp.get("/<uuid:fid>")
@protect(PERM)
def get_flow(fid):
    _feature()
    f = _flow(fid)
    return ok(svc.serialize(f, used_by=_used([f.id]).get(f.id, 0)) | {"lead_statuses": [{"key": s["key"], "label": s.get("label") or s["key"]}
                                                                                         for s in (g.workspace.settings or {}).get("lead_statuses") or [] if s.get("key")]})


class FlowPut(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    steps: list[dict] | None = Field(default=None, max_length=svc.MAX_STEPS)


@bp.put("/<uuid:fid>")
@protect(PERM)
def update_flow(fid):
    _feature()
    f = _flow(fid)
    d = parse(FlowPut)
    if d.name:
        f.name = d.name.strip()
    if d.steps is not None:
        f.steps = svc.clean_steps(d.steps, svc.lead_status_keys(g.workspace))
    db.session.commit()
    return ok(svc.serialize(f, used_by=_used([f.id]).get(f.id, 0)))


@bp.post("/<uuid:fid>/copy")
@protect(PERM)
def copy_flow(fid):
    _feature()
    f = _flow(fid)
    n = WhatsAppFlow(workspace_id=g.workspace.id, name=f"{f.name} (copy)"[:120], steps=f.steps, created_by=g.user.id)
    db.session.add(n)
    db.session.commit()
    return created(svc.serialize(n))


@bp.delete("/<uuid:fid>")
@protect(PERM)
def delete_flow(fid):
    _feature()
    f = _flow(fid)
    waiting = db.session.query(WhatsAppCampaign.name).filter(WhatsAppCampaign.flow_id == f.id, WhatsAppCampaign.status.in_(("draft", "scheduled"))).first()
    if waiting:
        raise ApiError(409, "flow_in_use", f"The campaign “{waiting[0]}” hasn't started yet and uses this flow. Remove the flow from it first.")
    audit.record("whatsapp.flow_deleted", entity_type="whatsapp_flow", entity_id=f.id, summary=f"WhatsApp flow “{f.name}” deleted")
    db.session.delete(f)
    db.session.commit()
    return ok({"deleted": True})

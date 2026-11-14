"""WhatsApp campaigns page: templates written in the CRM, campaigns (audience, blanks, schedule), sending controls,
reports, and WhatsApp-offer consent on leads and clients. Everything except consent is owner-only (`campaigns.manage`)."""
from __future__ import annotations

import datetime as dt
import uuid

from flask import Blueprint, g, request
from pydantic import Field
from sqlalchemy import func, or_

from app.core import cache
from app.core.auth import protect
from app.core.errors import ApiError, bad_request, forbidden, not_found
from app.core.permissions import has_permission
from app.core.responses import created, ok
from app.extensions import db, limiter
from app.models import (
    Contact, FileAsset, Lead, Project, Tag, User, WhatsAppCampaign, WhatsAppCampaignRecipient, WhatsAppTemplate, WorkspaceMember,
)
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.services import audit, integrations, privacy
from app.services import wa_campaigns as svc
from app.services import wa_template_rules
from app.services import wa_templates as tpl
from app.services import whatsapp

bp = Blueprint("wa_campaigns", __name__, url_prefix="/api/v1/wa-campaigns")
PERM = "campaigns.manage"


def _feature() -> None:
    if "whatsapp_integration" not in g.features:
        raise ApiError(402, "feature_unavailable", "WhatsApp isn't included in your current plan.", {"feature": "whatsapp_integration"})


def _connection():
    i = integrations.get(g.workspace.id, "whatsapp")
    return i if i is not None and i.status in ("connected", "error") and i.credentials_enc else None


# ---- overview + settings -------------------------------------------------------------------------------------------

def _overview() -> dict:
    i = _connection()
    cfg = svc.settings_for(g.workspace)
    by_status = dict(db.session.query(WhatsAppCampaign.status, func.count()).filter(WhatsAppCampaign.workspace_id == g.workspace.id)
                     .group_by(WhatsAppCampaign.status).all())
    return {"connected": i is not None, "account_label": i.account_label if i else None, "health": svc.health(i) if i else None,
            "settings": cfg, "sent_today": svc.sent_today(g.workspace), "quiet_now": svc.in_quiet_hours(g.workspace, cfg),
            "timezone": g.workspace.timezone, "campaigns": by_status, "placeholders": svc.PLACEHOLDERS, "languages": tpl.LANGUAGES}


@bp.get("/overview")
@protect(PERM)
def overview():
    _feature()
    return ok(_overview())


class SettingsIn(Schema):
    daily_limit: int | None = Field(default=None, ge=1, le=100000)
    quiet_start: int | None = Field(default=None, ge=0, le=23)
    quiet_end: int | None = Field(default=None, ge=1, le=24)
    gap_days: int | None = Field(default=None, ge=0, le=60)
    exclude_tags: list[str] | None = Field(default=None, max_length=50)
    price_marketing: float | None = Field(default=None, ge=0, le=100)
    price_utility: float | None = Field(default=None, ge=0, le=100)
    gst: float | None = Field(default=None, ge=0, le=40)


@bp.put("/settings")
@protect(PERM)
def put_settings():
    _feature()
    ch = parse(SettingsIn).model_dump(exclude_none=True)
    if "exclude_tags" in ch:
        ch["exclude_tags"] = list(dict.fromkeys(t.strip().lower()[:60] for t in ch["exclude_tags"] if t.strip()))
    before = svc.settings_for(g.workspace)
    after = {**before, **ch}
    if after["quiet_start"] == after["quiet_end"]:
        raise ApiError(422, "validation_error", "Sending hours can't start and end at the same time.", {"quiet_end": "Same as start"})
    svc.save_settings(g.workspace, ch)
    audit.record("workspace.wa_campaign_settings_updated", entity_type="workspace", entity_id=g.workspace.id, summary="WhatsApp campaign settings updated",
                 before=before, after=after)
    db.session.commit()
    return ok(_overview())


# ---- templates ---------------------------------------------------------------------------------------------------

def _template(tid) -> WhatsAppTemplate:
    t = db.session.query(WhatsAppTemplate).filter_by(id=tid, workspace_id=g.workspace.id).one_or_none()
    if t is None:
        raise not_found("Template")
    return t


def _file(fid) -> FileAsset | None:
    if not fid:
        return None
    f = db.session.query(FileAsset).filter(FileAsset.id == fid, FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None)).one_or_none()
    if f is None:
        raise not_found("File")
    return f


def _check_header_file(header_type: str | None, f: FileAsset | None) -> None:
    if f is None or header_type not in tpl.HEADER_MIME:
        return
    if f.mime_type not in tpl.HEADER_MIME[header_type]:
        raise ApiError(415, "unsupported_file_type", "Use a JPG or PNG photo." if header_type == "IMAGE" else "Use a PDF.", {"header_file_id": "Wrong file type"})
    limit = 5 if header_type == "IMAGE" else 100
    if f.size_bytes > limit * 1024 * 1024:
        raise ApiError(413, "file_too_large", f"WhatsApp takes {'photos' if header_type == 'IMAGE' else 'PDFs'} up to {limit} MB.", {"header_file_id": "Too large"})


def _files_map(ids) -> dict:
    ids = {i for i in ids if i}
    return {f.id: f for f in db.session.query(FileAsset).filter(FileAsset.id.in_(ids))} if ids else {}


def _templates_view(i) -> dict:
    rows = db.session.query(WhatsAppTemplate).filter_by(workspace_id=g.workspace.id).order_by(WhatsAppTemplate.created_at.desc()).all()
    files = _files_map(t.header_file_id for t in rows)
    approved, error = [], None
    if i is not None:
        try:
            approved = whatsapp.list_templates(i)
        except ApiError as e:
            error = e.message
    by_key = {(t.name, t.language): t for t in rows}
    for a in approved:
        mine = by_key.get((a["name"], a["language"]))
        a["crm_template_id"] = str(mine.id) if mine else None
        a["header_file"] = tpl.serialize(mine, files)["header_file"] if mine else None
    return {"crm": [tpl.serialize(t, files) for t in rows], "approved": approved, "error": error}


@bp.get("/templates")
@protect(PERM)
def list_templates():
    _feature()
    i = _connection()
    if i is not None and cache.set_once(f"wa-tpl-sync:{g.workspace.id}", 30):
        try:
            if tpl.sync(i, g.workspace.id):
                db.session.commit()
        except ApiError:
            db.session.rollback()
    return ok(_templates_view(i))


class ButtonIn(Schema):
    type: str = Field(max_length=20)
    text: str = Field(max_length=40)
    url: str | None = Field(default=None, max_length=2000)
    phone: str | None = Field(default=None, max_length=30)


class TemplateIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    language: str = Field(max_length=15)
    category: str = Field(max_length=20)
    body: str = Field(max_length=4000)
    examples: list[str] = Field(default_factory=list, max_length=20)
    header_type: str | None = Field(default=None, max_length=10)
    header_text: str | None = Field(default=None, max_length=200)
    header_file_id: uuid.UUID | None = None
    footer: str | None = Field(default=None, max_length=200)
    buttons: list[ButtonIn] = Field(default_factory=list, max_length=10)
    submit: bool = False


def _save_template(t: WhatsAppTemplate | None, d: TemplateIn) -> WhatsAppTemplate:
    clean = tpl.validate(d.model_dump(mode="json"))
    f = _file(clean["header_file_id"])
    _check_header_file(clean["header_type"], f)
    clash = db.session.query(WhatsAppTemplate.id).filter(WhatsAppTemplate.workspace_id == g.workspace.id, WhatsAppTemplate.name == clean["name"],
                                                         WhatsAppTemplate.language == clean["language"], WhatsAppTemplate.id != (t.id if t else None)).first()
    if clash:
        raise ApiError(409, "validation_error", "You already have a template with this name and language. Give it another name.", {"name": "Taken"})
    if t is not None and t.meta_id and clean["name"] != t.name:
        raise ApiError(422, "validation_error", "A template's name can't change once it has been sent to Meta.", {"name": "Locked"})
    if t is None:
        t = WhatsAppTemplate(workspace_id=g.workspace.id, created_by=g.user.id, status="draft", **{**clean, "header_file_id": f.id if f else None})
        db.session.add(t)
    else:
        for k, v in clean.items():
            setattr(t, k, f.id if k == "header_file_id" and f else v)
    db.session.flush()
    return t


def _submit(t: WhatsAppTemplate) -> None:
    i = whatsapp.connection(g.workspace.id)
    tpl.submit(i, t)
    audit.record("whatsapp.template_submitted", entity_type="whatsapp_template", entity_id=t.id, summary=f"WhatsApp template “{t.name}” sent to Meta for approval")


@bp.post("/templates")
@protect(PERM)
@limiter.limit("60 per hour")
def create_template():
    _feature()
    d = parse(TemplateIn)
    t = _save_template(None, d)
    db.session.commit()  # keep the draft even if Meta refuses it
    if d.submit:
        _submit(t)
        db.session.commit()
    return created(tpl.serialize(t, _files_map([t.header_file_id])))


@bp.patch("/templates/<uuid:tid>")
@protect(PERM)
def update_template(tid):
    _feature()
    t = _template(tid)
    if t.status not in tpl.EDITABLE:
        raise ApiError(409, "template_locked", "Templates in review or approved can't be changed. Make a copy instead.")
    d = parse(TemplateIn)
    _save_template(t, d)
    if t.status == "rejected" and not d.submit:
        t.status = "rejected"
    db.session.commit()
    if d.submit:
        _submit(t)
        db.session.commit()
    return ok(tpl.serialize(t, _files_map([t.header_file_id])))


class CheckButton(Schema):  # lenient: the editor checks half-written buttons too
    type: str | None = Field(default=None, max_length=20)
    text: str | None = Field(default=None, max_length=40)
    url: str | None = Field(default=None, max_length=2000)


class CheckIn(Schema):
    category: str = Field(max_length=20)
    body: str = Field(default="", max_length=4000)
    header_type: str | None = Field(default=None, max_length=10)
    header_text: str | None = Field(default=None, max_length=200)
    footer: str | None = Field(default=None, max_length=200)
    buttons: list[CheckButton] = Field(default_factory=list, max_length=10)


@bp.post("/templates/check")
@protect(PERM)
@limiter.limit("600 per hour")
def check_template():
    """Hints that an Update (Utility) template reads like Marketing, shown live in the editor. Never blocks saving."""
    return ok({"warnings": wa_template_rules.check(parse(CheckIn).model_dump(mode="json"))})


@bp.post("/templates/<uuid:tid>/submit")
@protect(PERM)
@limiter.limit("60 per hour")
def submit_template(tid):
    _feature()
    t = _template(tid)
    _submit(t)
    db.session.commit()
    return ok(tpl.serialize(t, _files_map([t.header_file_id])))


@bp.post("/templates/<uuid:tid>/copy")
@protect(PERM)
def copy_template(tid):
    _feature()
    t = _template(tid)
    base, n = f"{t.name}_copy", 1
    name = base
    while db.session.query(WhatsAppTemplate.id).filter_by(workspace_id=g.workspace.id, name=name, language=t.language).first():
        n += 1
        name = f"{base}_{n}"
    c = WhatsAppTemplate(workspace_id=g.workspace.id, created_by=g.user.id, status="draft", name=name, language=t.language, category=t.category,
                         header_type=t.header_type, header_text=t.header_text, header_file_id=t.header_file_id, body=t.body, footer=t.footer,
                         buttons=list(t.buttons or []), examples=list(t.examples or []))
    db.session.add(c)
    db.session.commit()
    return created(tpl.serialize(c, _files_map([c.header_file_id])))


@bp.delete("/templates/<uuid:tid>")
@protect(PERM)
def delete_template(tid):
    _feature()
    t = _template(tid)
    if t.meta_id:
        tpl.delete_at_meta(whatsapp.connection(g.workspace.id), t)
    audit.record("whatsapp.template_deleted", entity_type="whatsapp_template", entity_id=t.id, summary=f"WhatsApp template “{t.name}” deleted")
    db.session.delete(t)
    db.session.commit()
    return ok({"deleted": True})


# ---- audience ----------------------------------------------------------------------------------------------------

@bp.get("/audience-options")
@protect(PERM)
def audience_options():
    _feature()
    ws_id = g.workspace.id
    statuses = (g.workspace.settings or {}).get("lead_statuses") or []
    sources = [s for (s,) in db.session.query(Lead.source).filter(Lead.workspace_id == ws_id, Lead.deleted_at.is_(None), Lead.source.isnot(None))
               .group_by(Lead.source).order_by(func.count().desc()).limit(40)]
    projects = db.session.query(Project.id, Project.name).filter(Project.workspace_id == ws_id, Project.deleted_at.is_(None)).order_by(Project.name).limit(500).all()
    area = func.unnest(Lead.locations).label("area")
    sub = db.session.query(area).filter(Lead.workspace_id == ws_id, Lead.deleted_at.is_(None)).subquery()
    areas = [a for (a, _) in db.session.query(sub.c.area, func.count()).group_by(sub.c.area).order_by(func.count().desc()).limit(200)]
    tags = [t for (t,) in db.session.query(Tag.name).filter(Tag.workspace_id == ws_id).order_by(Tag.name).limit(300)]
    team = db.session.query(User.id, User.name).join(WorkspaceMember, WorkspaceMember.user_id == User.id) \
        .filter(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.status == "active").order_by(User.name).all()
    return ok({"statuses": [{"key": s["key"], "label": s.get("label") or s["key"]} for s in statuses], "sources": sources,
               "projects": [{"id": str(i), "name": n} for i, n in projects], "areas": areas, "tags": tags,
               "team": [{"id": str(i), "name": n} for i, n in team],
               "intents": ["buy", "rent", "invest", "sell", "lease"], "bhks": ["1 BHK", "2 BHK", "3 BHK", "4 BHK", "5+ BHK"],
               "default_exclude_tags": svc.settings_for(g.workspace)["exclude_tags"]})


class PreviewIn(Schema):
    audience: dict = Field(default_factory=dict)
    category: str | None = Field(default=None, max_length=20)


@bp.post("/preview")
@protect(PERM)
@limiter.limit("240 per hour")
def preview():
    _feature()
    d = parse(PreviewIn)
    try:
        return ok(svc.preview(g.workspace, d.audience, d.category))
    except (ValueError, TypeError):
        raise bad_request("Some filters aren't valid")


# ---- campaigns ---------------------------------------------------------------------------------------------------

def _campaign(cid) -> WhatsAppCampaign:
    c = db.session.query(WhatsAppCampaign).filter_by(id=cid, workspace_id=g.workspace.id).one_or_none()
    if c is None:
        raise not_found("Campaign")
    return c


def _full(c: WhatsAppCampaign) -> dict:
    d = svc.serialize(c, g.workspace, full=True)
    f = _files_map([c.header_file_id]).get(c.header_file_id)
    d["header_file"] = {"id": str(f.id), "filename": f.filename, "mime_type": f.mime_type} if f else None
    names = {u.id: u.name for u in db.session.query(User).filter(User.id.in_({x for x in (c.created_by, c.launched_by) if x}))} if (c.created_by or c.launched_by) else {}
    d["launched_by_name"] = names.get(c.launched_by)
    d["created_by_name"] = names.get(c.created_by)
    return d


@bp.get("/campaigns")
@protect(PERM)
def list_campaigns():
    _feature()
    q = db.session.query(WhatsAppCampaign).filter(WhatsAppCampaign.workspace_id == g.workspace.id)
    view = request.args.get("view")
    if view == "active":
        q = q.filter(WhatsAppCampaign.status.in_(svc.ACTIVE))
    elif view == "drafts":
        q = q.filter(WhatsAppCampaign.status == "draft")
    elif view == "finished":
        q = q.filter(WhatsAppCampaign.status.in_(("done", "cancelled")))
    rows = q.order_by(WhatsAppCampaign.created_at.desc()).limit(200).all()
    n = svc.counts_many([c.id for c in rows])
    return ok([svc.serialize(c, g.workspace, n.get(c.id, {"total": 0, "sent": 0, "delivered": 0, "read": 0, "replied": 0, "not_sent": 0, "waiting": 0}))
               for c in rows])


class CampaignNew(Schema):
    name: str = Field(min_length=1, max_length=120)


@bp.post("/campaigns")
@protect(PERM)
def create_campaign():
    _feature()
    d = parse(CampaignNew)
    cfg = svc.settings_for(g.workspace)
    c = WhatsAppCampaign(workspace_id=g.workspace.id, name=d.name.strip(), status="draft", created_by=g.user.id, params=[],
                         audience=svc.clean_audience({}, cfg))
    db.session.add(c)
    db.session.commit()
    return created(_full(c))


@bp.get("/campaigns/<uuid:cid>")
@protect(PERM)
def get_campaign(cid):
    _feature()
    return ok(_full(_campaign(cid)))


class TemplatePick(Schema):
    name: str = Field(min_length=1, max_length=512)
    language: str = Field(min_length=1, max_length=15)


class CampaignPatch(Schema):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    template: TemplatePick | None = None
    clear_template: bool | None = None
    params: list[str] | None = Field(default=None, max_length=20)
    header_file_id: uuid.UUID | None = None
    clear_header_file: bool | None = None
    audience: dict | None = None
    scheduled_at: dt.datetime | None = None


@bp.patch("/campaigns/<uuid:cid>")
@protect(PERM)
def update_campaign(cid):
    _feature()
    c = _campaign(cid)
    d = parse(CampaignPatch)
    if c.status == "scheduled" and set(d.model_dump(exclude_none=True)) - {"name", "scheduled_at"}:
        raise ApiError(409, "campaign_locked", "A scheduled campaign can only be renamed or moved to another time. Cancel it to change more.")
    if c.status not in ("draft", "scheduled") and set(d.model_dump(exclude_none=True)) - {"name"}:
        raise ApiError(409, "campaign_locked", "This campaign has started; only its name can change.")
    if d.name:
        c.name = d.name.strip()
    if d.clear_template:
        c.template, c.params, c.header_media = None, [], None
    if d.template:
        live = svc._live_template(whatsapp.connection(g.workspace.id), {"name": d.template.name, "language": d.template.language})
        c.template = {k: live.get(k) for k in ("name", "language", "category", "body", "header", "header_text", "footer", "buttons", "body_params", "param_names")}
        c.params, c.header_media = (list(d.params) if d.params is not None else [""] * int(live["body_params"])), None
        if live["header"] in ("IMAGE", "DOCUMENT") and not c.header_file_id and d.header_file_id is None:
            mine = db.session.query(WhatsAppTemplate).filter_by(workspace_id=g.workspace.id, name=live["name"], language=live["language"]).first()
            if mine and mine.header_file_id:
                c.header_file_id = mine.header_file_id
    elif d.params is not None:
        need = int((c.template or {}).get("body_params") or 0)
        c.params = [p[:1000] for p in d.params][:need] + [""] * max(0, need - len(d.params))
    for p in c.params or []:
        unknown = sorted({v for v in svc.placeholder_names(p) if v not in svc.PLACEHOLDERS})
        if unknown:
            raise ApiError(422, "validation_error", f"Unknown field {{{{{unknown[0]}}}}}. Use the field buttons to insert one.", {"params": "Unknown field"})
    if d.clear_header_file:
        c.header_file_id, c.header_media = None, None
    if d.header_file_id:
        f = _file(d.header_file_id)
        _check_header_file((c.template or {}).get("header"), f)
        if f.id != c.header_file_id:
            c.header_file_id, c.header_media = f.id, None
    if d.audience is not None:
        try:
            c.audience = svc.clean_audience(d.audience, svc.settings_for(g.workspace))
        except (ValueError, TypeError):
            raise bad_request("Some filters aren't valid")
    if d.scheduled_at is not None and c.status == "scheduled":
        when = d.scheduled_at if d.scheduled_at.tzinfo else d.scheduled_at.replace(tzinfo=dt.timezone.utc)
        if when <= utcnow():
            raise ApiError(422, "validation_error", "Pick a time in the future.", {"scheduled_at": "In the past"})
        c.scheduled_at = when
    db.session.commit()
    return ok(_full(c))


class LaunchIn(Schema):
    scheduled_at: dt.datetime | None = None


@bp.post("/campaigns/<uuid:cid>/launch")
@protect(PERM)
@limiter.limit("30 per hour")
def launch(cid):
    _feature()
    c = _campaign(cid)
    d = parse(LaunchIn)
    when = d.scheduled_at
    if when is not None and when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    n = svc.launch(c, g.workspace, g.user, when)
    audit.record("whatsapp.campaign_launched", entity_type="whatsapp_campaign", entity_id=c.id,
                 summary=f"WhatsApp campaign “{c.name}” {'scheduled' if c.status == 'scheduled' else 'started'} for {n} people")
    db.session.commit()
    if c.status == "sending":
        svc.kick(g.workspace.id)
        db.session.refresh(c)
    return ok(_full(c))


class TestIn(Schema):
    phone: str | None = Field(default=None, max_length=30)


@bp.post("/campaigns/<uuid:cid>/test")
@protect(PERM)
@limiter.limit("20 per hour")
def send_test(cid):
    _feature()
    c = _campaign(cid)
    svc.check_ready(c)
    d = parse(TestIn)
    phone = whatsapp.normalize_phone(d.phone or g.user.phone)
    if not phone:
        raise ApiError(422, "validation_error", "Add your mobile number to your profile, or type the number to send the test to.", {"phone": "Needed"})
    i = whatsapp.connection(g.workspace.id)
    live = svc._live_template(i, c.template)
    ctx = svc.sample_context(g.workspace, g.user)
    params = [svc.fill(p, ctx).strip()[:1000] or "-" for p in c.params or []][: int(live["body_params"])]
    media = svc.header_media(i, c)
    whatsapp.send_test(i, phone, {**live, "params": params}, media)
    db.session.commit()
    return ok({"sent_to": privacy.mask_value(f"+{phone}") if not d.phone else f"+{phone}", "body": whatsapp._render(live["body"], live["param_names"], params)})


def _transition(cid, allowed: tuple[str, ...], fn, summary: str):
    _feature()
    c = _campaign(cid)
    if c.status not in allowed:
        raise ApiError(409, "campaign_state", "That can't be done to this campaign right now.")
    fn(c)
    audit.record(f"whatsapp.campaign_{summary}", entity_type="whatsapp_campaign", entity_id=c.id, summary=f"WhatsApp campaign “{c.name}” {summary}")
    db.session.commit()
    return c


@bp.post("/campaigns/<uuid:cid>/pause")
@protect(PERM)
def pause(cid):
    c = _transition(cid, ("sending", "scheduled"), lambda c: svc.pause(c, None), "paused")
    return ok(_full(c))


@bp.post("/campaigns/<uuid:cid>/resume")
@protect(PERM)
def resume(cid):
    def go(c):
        if c.scheduled_at and c.scheduled_at > utcnow() and not c.started_at:
            c.status = "scheduled"
        else:
            c.status, c.started_at = "sending", c.started_at or utcnow()
        c.paused_reason = None
        cache.set_json(f"wa-health:{c.workspace_id}", None, ttl=1)  # look at Meta's quality again
    c = _transition(cid, ("paused",), go, "resumed")
    if c.status == "sending":
        svc.kick(g.workspace.id)
        db.session.refresh(c)
    return ok(_full(c))


@bp.post("/campaigns/<uuid:cid>/cancel")
@protect(PERM)
def cancel(cid):
    c = _transition(cid, ("sending", "scheduled", "paused"), svc.cancel, "cancelled")
    return ok(_full(c))


@bp.post("/campaigns/<uuid:cid>/copy")
@protect(PERM)
def copy(cid):
    _feature()
    c = _campaign(cid)
    n = WhatsAppCampaign(workspace_id=g.workspace.id, name=f"{c.name} (copy)"[:120], status="draft", created_by=g.user.id, template=c.template,
                         params=list(c.params or []), header_file_id=c.header_file_id, audience=dict(c.audience or {}))
    db.session.add(n)
    db.session.commit()
    return created(_full(n))


@bp.delete("/campaigns/<uuid:cid>")
@protect(PERM)
def delete(cid):
    _feature()
    c = _campaign(cid)
    if c.status not in ("draft", "cancelled", "done"):
        raise ApiError(409, "campaign_state", "Pause or cancel the campaign before deleting it.")
    audit.record("whatsapp.campaign_deleted", entity_type="whatsapp_campaign", entity_id=c.id, summary=f"WhatsApp campaign “{c.name}” deleted")
    db.session.delete(c)
    db.session.commit()
    return ok({"deleted": True})


VIEWS = {
    "waiting": lambda R: R.status.in_(("queued", "sending")), "sent": lambda R: R.sent_at.isnot(None), "delivered": lambda R: R.delivered_at.isnot(None),
    "read": lambda R: R.read_at.isnot(None), "replied": lambda R: R.replied_at.isnot(None), "failed": lambda R: R.status == "failed",
    "opted_out": lambda R: R.status == "opted_out", "skipped": lambda R: R.status == "skipped",
}


@bp.get("/campaigns/<uuid:cid>/recipients")
@protect(PERM)
def recipients(cid):
    _feature()
    c = _campaign(cid)
    R = WhatsAppCampaignRecipient
    q = db.session.query(R).filter(R.campaign_id == c.id)
    view = request.args.get("view") or "all"
    if view in VIEWS:
        q = q.filter(VIEWS[view](R))
    term = (request.args.get("q") or "").strip()
    if term:
        q = q.filter(R.name.ilike(f"%{term.replace('%', '')[:80]}%"))
    try:
        page = max(int(request.args.get("page", 1)), 1)
    except ValueError:
        raise bad_request("page must be a number")
    per = 50
    total = q.count()
    rows = q.order_by(R.replied_at.desc().nullslast(), R.sent_at.desc().nullslast(), R.created_at, R.id).limit(per).offset((page - 1) * per).all()
    out = [{"id": str(r.id), "name": r.name, "phone": privacy.mask_value(f"+{r.phone}"), "lead_id": str(r.lead_id) if r.lead_id else None,
            "contact_id": str(r.contact_id) if r.contact_id else None, "status": r.status, "detail": r.detail,
            "sent_at": r.sent_at.isoformat() if r.sent_at else None, "delivered_at": r.delivered_at.isoformat() if r.delivered_at else None,
            "read_at": r.read_at.isoformat() if r.read_at else None, "replied_at": r.replied_at.isoformat() if r.replied_at else None} for r in rows]
    return ok(out, {"page": page, "per_page": per, "total": total, "pages": max((total + per - 1) // per, 1)})


# ---- consent (anyone who can edit the record) ------------------------------------------------------------------------

class ConsentIn(Schema):
    entity_type: str = Field(pattern="^(lead|contact)$")
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    status: str | None = Field(default=None, pattern="^(allowed|stopped)$")
    note: str | None = Field(default=None, max_length=60)


@bp.post("/consent")
@protect()
def consent():
    d = parse(ConsentIn)
    model, perm = (Lead, "leads.update") if d.entity_type == "lead" else (Contact, "contacts.update")
    if not has_permission(g.permissions, perm):
        raise forbidden(f"Your role doesn't allow this action ({perm})", "permission_denied")
    rows = db.session.query(model).filter(model.workspace_id == g.workspace.id, model.id.in_(d.ids), model.deleted_at.is_(None)).all()
    if not rows:
        raise not_found(d.entity_type.capitalize())
    source = f"Marked by {g.user.name}" + (f": {d.note.strip()}" if d.note and d.note.strip() else "")
    changed = sum(svc.set_consent(r, d.status, source, user_id=g.user.id) for r in rows)
    if changed > 1:
        audit.record("whatsapp.consent_bulk", entity_type=d.entity_type, summary=f"WhatsApp offers set to “{d.status or 'not asked'}” for {changed} {d.entity_type}s")
    db.session.commit()
    return ok({"changed": changed, "status": d.status, "at": utcnow().isoformat() if d.status else None, "source": source if d.status else None})

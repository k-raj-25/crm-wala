"""WhatsApp Business: settings, approved templates, sending from a record or the unit drawer, and Meta's inbound webhook."""
from __future__ import annotations

import io
import logging
import uuid
from urllib.parse import quote

from flask import Blueprint, Response, current_app, g, request
from sqlalchemy import and_, or_
from pydantic import Field

from app.core.auth import protect
from app.core.crud import users_map
from app.core.errors import ApiError, bad_request, not_found
from app.core.responses import created, ok
from app.core.tenant import bypass_scope, set_tenant
from app.extensions import db, limiter
from app.models.base import utcnow
from app.models import Contact, FileAsset, Integration, Lead, Unit, WhatsAppCampaign, WhatsAppMessage, WhatsAppTemplate
from app.schemas.common import Schema, parse
from app.services import audit, integrations, lead_visibility, privacy, sandbox, storage, wa_calling, wa_media, whatsapp as svc

log = logging.getLogger("app.whatsapp")

bp = Blueprint("whatsapp", __name__, url_prefix="/api/v1/whatsapp")
inbound_bp = Blueprint("whatsapp_inbound", __name__, url_prefix="/api/v1/inbound/whatsapp")


def _feature() -> None:
    if "whatsapp_integration" not in g.features:
        raise ApiError(402, "feature_unavailable", "WhatsApp isn't included in your current plan.", {"feature": "whatsapp_integration"})


def webhook_url(i: Integration) -> str:
    return f"{current_app.config['WEB_ORIGIN']}/api/v1/inbound/whatsapp/{(i.config or {}).get('webhook_token', '')}"


# ---- connect (called from POST /api/v1/integrations/whatsapp/connect) ----------------------------------------------

class ConnectIn(Schema):
    phone_number_id: str | None = Field(default=None, max_length=40)
    waba_id: str | None = Field(default=None, max_length=40)
    access_token: str | None = Field(default=None, max_length=1000)
    app_secret: str | None = Field(default=None, max_length=200)


def connect(i: Integration, body: dict) -> dict:
    """Verify the organisation's own Meta app details and store them encrypted. On a reconnect, blank fields keep
    the stored values, so rotating just the access token is one field."""
    d = parse(ConnectIn, body)
    old = integrations.get_creds(i) if i.credentials_enc else {}
    creds = {k: (v or "").strip() or old.get(k, "") for k, v in d.model_dump().items()}
    missing = {k: "Required" for k, v in creds.items() if not v}
    if missing:
        raise ApiError(422, "validation_error", "Fill in all four details from your Meta app.", missing)
    info = svc.verify_and_subscribe(creds)
    keep = ("webhook_token", "verify_token") + (("media_template",) if old.get("waba_id") == creds["waba_id"] else ())
    cfg = {**svc.new_webhook_config(), **{k: v for k, v in (i.config or {}).items() if k in keep}}
    integrations.set_creds(i, creds)
    i.config, i.mode = cfg, "live"
    i.account_label = f"{info.get('verified_name') or 'WhatsApp'} · {info.get('display_phone_number') or creds['phone_number_id']}"
    i.status, i.last_error, i.connected_by = "connected", None, g.user.id
    audit.record("integration.connected", entity_type="integration", entity_id=i.id, summary=f"Connected WhatsApp Business ({i.account_label})")
    db.session.commit()
    return {**integrations.public_view("whatsapp", i), "webhook": {"url": webhook_url(i), "verify_token": cfg["verify_token"]}}


# ---- settings ----------------------------------------------------------------------------------------------------

@bp.get("/settings")
@protect("integrations.manage")
def get_settings():
    _feature()
    i = svc.connection(g.workspace.id)
    return ok({"account_label": i.account_label, "webhook": {"url": webhook_url(i), "verify_token": (i.config or {}).get("verify_token")},
               "media_template": (i.config or {}).get("media_template"), "calling": wa_calling.enabled(i)})


class SettingsIn(Schema):
    media_template: str | None = Field(default=None, max_length=120)  # "name|language", or null to clear
    calling: bool | None = None  # switch WhatsApp calling on or off for the number (in Meta too)


@bp.patch("/settings")
@protect("integrations.manage")
def update_settings():
    _feature()
    i = svc.connection(g.workspace.id)
    d = parse(SettingsIn)
    if d.calling is not None:
        wa_calling.set_enabled(i, d.calling)
        audit.record("integration.updated", entity_type="integration", entity_id=i.id, summary=f"WhatsApp calling turned {'on' if d.calling else 'off'}")
        if set(d.model_fields_set) == {"calling"}:
            db.session.commit()
            return ok({"media_template": (i.config or {}).get("media_template"), "calling": d.calling})
    cfg = dict(i.config or {})
    if d.media_template:
        name, _, lang = d.media_template.partition("|")
        t = next((t for t in svc.list_templates(i) if t["name"] == name and (not lang or t["language"] == lang)), None)
        if t is None or t["header"] not in ("DOCUMENT", "IMAGE") or not t["supported"] or t["body_params"] > 2:
            raise ApiError(422, "validation_error", "Pick an approved template with a document or image header and at most two placeholders "
                           "(client's first name, then the flat or project).", {"media_template": "Not a usable brochure template"})
        cfg["media_template"] = {k: t[k] for k in ("name", "language", "body", "body_params", "param_names", "header")}
    else:
        cfg.pop("media_template", None)
    i.config = cfg
    db.session.commit()
    return ok({"media_template": cfg.get("media_template"), "calling": wa_calling.enabled(i)})


# ---- calling on WhatsApp -----------------------------------------------------------------------------------------

@bp.get("/calls/status")
@protect("calls.place")
def call_status():
    """Whether the Call-on-WhatsApp button shows for this person, and what it does (call, or ask their permission first)."""
    _feature()
    try:
        etype, e = _recipient(*(uuid.UUID(request.args[k]) if request.args.get(k) else None for k in ("lead_id", "contact_id")))
    except ValueError:
        raise bad_request("Invalid id")
    if sandbox.current():
        return ok({"state": "off"})
    return ok(wa_calling.status(etype, e))


class CallAskIn(Schema):
    lead_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None


@bp.post("/calls/ask")
@protect("calls.place")
@limiter.limit("60 per hour")
def call_ask():
    _feature()
    d = parse(CallAskIn)
    etype, e = _recipient(d.lead_id, d.contact_id)
    wa_calling.ask_permission(etype, e)
    audit.record("whatsapp.call_permission_asked", entity_type=etype, entity_id=e.id, summary=f"Asked {e.name} for permission to call on WhatsApp")
    db.session.commit()
    return ok(wa_calling.status(etype, e))


class CallStartIn(Schema):
    lead_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    sdp: str = Field(min_length=20, max_length=60000)  # the browser's WebRTC offer


@bp.post("/calls")
@protect("calls.place")
@limiter.limit("120 per hour")
def call_start():
    _feature()
    d = parse(CallStartIn)
    etype, e = _recipient(d.lead_id, d.contact_id)
    call = wa_calling.start(etype, e, d.sdp)
    audit.record("whatsapp.call_started", entity_type=etype, entity_id=e.id, summary=f"Started a WhatsApp call to {e.name}", after={"call_id": call.id})
    db.session.commit()
    return created(wa_calling.view(call))


@bp.get("/calls/<uuid:call_id>")
@protect("calls.place")
def call_get(call_id):
    _feature()
    c = wa_calling.mine(g.workspace.id, call_id, g.user.id)
    out = wa_calling.view(c)
    db.session.commit()
    return ok(out)


@bp.post("/calls/<uuid:call_id>/end")
@protect("calls.place")
def call_end(call_id):
    _feature()
    c = wa_calling.mine(g.workspace.id, call_id, g.user.id)
    out = wa_calling.hang_up(c)
    audit.record("whatsapp.call_ended", entity_type="whatsapp_call", entity_id=c.id, summary="Ended a WhatsApp call")
    db.session.commit()
    return ok(out)


@bp.get("/templates")
@protect()
def templates():
    _feature()
    if sandbox.current():
        return ok([])
    out = svc.list_templates(svc.connection(g.workspace.id))
    # A template written in the CRM with a photo / PDF header keeps the file Meta approved it with: the chat offers it as the
    # ready-made header, so a rep can send it to one buyer without hunting for the file again.
    saved = {(t.name, t.language): t.header_file_id for t in db.session.query(WhatsAppTemplate.name, WhatsAppTemplate.language, WhatsAppTemplate.header_file_id)
             .filter(WhatsAppTemplate.workspace_id == g.workspace.id, WhatsAppTemplate.header_file_id.isnot(None))}
    files = {f.id: f for f in db.session.query(FileAsset).filter(FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None),
                                                                 FileAsset.id.in_(set(saved.values())))} if saved else {}
    for t in out:
        f = files.get(saved.get((t["name"], t["language"]))) if t["header"] in ("IMAGE", "DOCUMENT") else None
        t["header_file"] = _header_choice(f) if f else None
    return ok(out)


HEADER_MIME = ("application/pdf", "image/jpeg", "image/png")


def _header_choice(f: FileAsset, store=None) -> dict:
    """A file that can go at the top of a template, and whether its saved copy is still in storage (a server whose
    local disk is wiped on deploy loses uploads; WhatsApp can't be sent a file that's gone)."""
    try:
        missing = not (store or storage.get_storage()).exists(f.storage_key)
    except Exception:
        log.exception("Couldn't check file %s in storage", f.id)
        missing = False
    return {"id": str(f.id), "filename": f.filename, "mime_type": f.mime_type, "missing": missing}


@bp.get("/header-files")
@protect("files.read")
def header_files():
    """Photos and PDFs on this lead or client that a template can carry at the top, each marked if its copy is lost."""
    _feature()
    try:
        etype, e = _recipient(*(uuid.UUID(request.args[k]) if request.args.get(k) else None for k in ("lead_id", "contact_id")))
    except ValueError:
        raise bad_request("Invalid id")
    rows = db.session.query(FileAsset).filter(FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None),
                                              getattr(FileAsset, f"{etype}_id") == e.id, FileAsset.mime_type.in_(HEADER_MIME)) \
        .order_by(FileAsset.created_at.desc()).limit(50).all()
    store = storage.get_storage()
    return ok([_header_choice(f, store) for f in rows])


PROPERTY_KINDS = ("brochure", "price_list", "floor_plan", "photo", "other")
LIST_MAX = 60
KIND_LABEL = {"brochure": "Brochure", "price_list": "Price list", "floor_plan": "Floor plan", "photo": "Society photo", "other": "Document"}


def _linked_places(etype: str, e) -> tuple[set, set]:
    """Projects and flats this lead / client is tied to (their own fields, plus their deals), so their documents come first."""
    from app.models import Deal

    projects = {e.project_id} if getattr(e, "project_id", None) else set()
    units = {e.unit_id} if getattr(e, "unit_id", None) else set()
    deals = db.session.query(Deal.project_id, Deal.unit_id).filter(Deal.workspace_id == g.workspace.id, Deal.deleted_at.is_(None),
                                                                   getattr(Deal, f"{etype}_id") == e.id).limit(20).all()
    for p, u in deals:
        if p:
            projects.add(p)
        if u:
            units.add(u)
    if units:
        projects |= {p for (p,) in db.session.query(Unit.project_id).filter(Unit.id.in_(units)).all()}
    return projects, units


@bp.get("/documents")
@protect("units.read")
def property_documents():
    """Brochures, price lists, floor plans and society photos saved on projects and flats, for the chat's Attach → Property
    document picker. Ones for this person's own projects and flats (from the record and its deals) come first (`for_them`);
    `q` searches file, project, tower and flat; `kind` keeps one document type."""
    from sqlalchemy import case, func, or_

    from app.models import Project, Tower

    _feature()
    try:
        etype, e = _recipient(*(uuid.UUID(request.args[k]) if request.args.get(k) else None for k in ("lead_id", "contact_id")))
    except ValueError:
        raise bad_request("Invalid id")
    linked_p, linked_u = _linked_places(etype, e)
    qy = db.session.query(FileAsset, Project.name, Unit.number, Tower.name) \
        .join(Project, Project.id == FileAsset.project_id) \
        .outerjoin(Unit, Unit.id == FileAsset.unit_id).outerjoin(Tower, Tower.id == Unit.tower_id) \
        .filter(FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None), Project.deleted_at.is_(None),
                FileAsset.doc_kind.in_(PROPERTY_KINDS))
    kind = request.args.get("kind")
    if kind:  # the type filter runs here, not in the browser: the list is capped, and a brochure must not fall off it behind a pile of photos
        if kind not in PROPERTY_KINDS:
            raise bad_request("Unknown document type")
        qy = qy.filter(FileAsset.doc_kind == kind)
    q = (request.args.get("q") or "").strip()[:80]
    if q:
        like = f"%{q.replace('%', '').replace('_', ' ')}%"
        qy = qy.filter(or_(FileAsset.filename.ilike(like), Project.name.ilike(like), Unit.number.ilike(like), Tower.name.ilike(like)))
    mine = or_(FileAsset.unit_id.in_(list(linked_u)), FileAsset.project_id.in_(list(linked_p)))
    kind_order = case({k: i for i, k in enumerate(PROPERTY_KINDS)}, value=FileAsset.doc_kind, else_=9)
    rows = qy.order_by(case((mine, 0), else_=1), func.lower(Project.name), FileAsset.unit_id.isnot(None), FileAsset.unit_id.notin_(list(linked_u)),
                       kind_order, FileAsset.created_at.desc()) \
        .limit(LIST_MAX).all()
    store = storage.get_storage()
    out = []
    for f, pname, unum, tname in rows:  # checking storage per file is a request each on S3, so the list stays short; search finds the rest
        out.append({**_header_choice(f, store), "size_bytes": f.size_bytes, "doc_kind": f.doc_kind, "kind_label": KIND_LABEL.get(f.doc_kind, "Document"),
                    "project": {"id": str(f.project_id), "name": pname},
                    "unit": {"id": str(f.unit_id), "name": " · ".join(x for x in (tname, f"Unit {unum}") if x)} if f.unit_id else None,
                    "sendable": f.mime_type in HEADER_MIME, "for_them": f.unit_id in linked_u or f.project_id in linked_p})
    return ok(out)


# ---- messages ----------------------------------------------------------------------------------------------------

def _recipient(lead_id, contact_id) -> tuple[str, Lead | Contact]:
    if bool(lead_id) == bool(contact_id):
        raise bad_request("Choose one lead or contact to message")
    model, etype, ident = (Lead, "lead", lead_id) if lead_id else (Contact, "contact", contact_id)
    e = db.session.query(model).filter(model.id == ident, model.workspace_id == g.workspace.id, model.deleted_at.is_(None)).one_or_none()
    if e is None or (etype == "lead" and not lead_visibility.can_see(e)):
        raise not_found(etype.capitalize())
    return etype, e


@bp.get("/conversation")
@protect("activities.read")
def conversation():
    _feature()
    try:
        etype, e = _recipient(*(uuid.UUID(request.args[k]) if request.args.get(k) else None for k in ("lead_id", "contact_id")))
    except ValueError:
        raise bad_request("Invalid id")
    col = WhatsAppMessage.lead_id if etype == "lead" else WhatsAppMessage.contact_id
    # The chat opens on the newest page and loads older ones as the rep scrolls up: ?limit= (1-100, default 100) and
    # ?before=<message id> for the page just older than that message. has_more says whether anything older is left.
    try:
        limit = max(1, min(int(request.args.get("limit") or 100), 100))
    except ValueError:
        raise bad_request("Invalid limit")
    qy = db.session.query(WhatsAppMessage).filter(WhatsAppMessage.workspace_id == g.workspace.id, col == e.id)
    if request.args.get("before"):
        try:
            pivot = db.session.query(WhatsAppMessage).filter(WhatsAppMessage.id == uuid.UUID(request.args["before"]), WhatsAppMessage.workspace_id == g.workspace.id,
                                                             col == e.id).one_or_none()
        except ValueError:
            raise bad_request("Invalid message id")
        if pivot is None:
            raise not_found("Message")
        qy = qy.filter(or_(WhatsAppMessage.created_at < pivot.created_at, and_(WhatsAppMessage.created_at == pivot.created_at, WhatsAppMessage.id < pivot.id)))
    rows = qy.order_by(WhatsAppMessage.created_at.desc(), WhatsAppMessage.id.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    msgs = _messages(list(reversed(rows[:limit])))
    if request.args.get("before"):  # an older page: just the messages, the rest hasn't changed
        return ok({"messages": msgs, "has_more": has_more})
    phone = svc.normalize_phone(e.phone)
    if sandbox.current():  # training workspace: practise freely, nothing leaves the CRM
        return ok({"phone": privacy.mask_value(phone and f"+{phone}"), "connected": True, "practice": True, "window_open": bool(phone),
                   "messages": msgs, "has_more": has_more})
    i = integrations.get(g.workspace.id, "whatsapp")
    return ok({"phone": privacy.mask_value(phone and f"+{phone}"), "connected": bool(i and i.status in ("connected", "error")),
               "window_open": bool(phone) and svc.window_open(g.workspace.id, phone), "messages": msgs, "has_more": has_more,
               # a brochure template is set, so a document can still go after 24 hours (it goes out inside that template)
               "doc_template": bool(i and (i.config or {}).get("media_template")),
               "wa_marketing": {"status": e.wa_marketing, "at": e.wa_marketing_at.isoformat() if e.wa_marketing_at else None, "source": e.wa_marketing_source}})


def _messages(rows: list[WhatsAppMessage]) -> list[dict]:
    """Serialize messages with `sender`: the employee who sent an outbound one (everyone shares one business number)."""
    names = users_map({m.user_id for m in rows if m.direction == "outbound"})
    cids = {m.campaign_id for m in rows if m.campaign_id}
    campaigns = dict(db.session.query(WhatsAppCampaign.id, WhatsAppCampaign.name).filter(WhatsAppCampaign.id.in_(cids)).all()) if cids else {}
    fids = {m.file_id for m in rows if m.file_id}
    files = {f.id: f for f in db.session.query(FileAsset).filter(FileAsset.id.in_(fids), FileAsset.deleted_at.is_(None)).all()} if fids else {}
    out = []
    for m in rows:
        d = m.to_dict()
        d["media"] = wa_media.media_view(m, files.get(m.file_id))
        d["data"] = {k: v for k, v in (d.get("data") or {}).items() if k not in ("media_id", "media_attempts")}
        d["phone"] = privacy.mask_value(f"+{m.phone}")
        d["error_from_meta"] = bool(m.error) and m.error != svc.NO_META_TEXT  # Meta's own words, so the chat shows Meta's icon
        u = names.get(m.user_id)
        d["sender"] = {"id": u["id"], "name": u["name"]} if u else None
        d["campaign"] = {"id": str(m.campaign_id), "name": campaigns.get(m.campaign_id) or "Campaign"} if m.campaign_id else None
        out.append(d)
    return out


class TemplateIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    language: str = Field(min_length=2, max_length=15)
    params: list[str] = Field(default_factory=list, max_length=10)


class SendIn(Schema):
    lead_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    text: str | None = Field(default=None, max_length=4096)
    template: TemplateIn | None = None
    file_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    caption: str | None = Field(default=None, max_length=1000)


@bp.post("/send")
@protect("emails.create")
@limiter.limit("120 per hour")
def send():
    _feature()
    d = parse(SendIn)
    if sum(bool(x) for x in (d.text, d.template, d.file_id)) != 1 and not (d.template and d.file_id):
        raise bad_request("Send a message, a template or a file")
    if sandbox.current() and d.template:
        raise bad_request("Templates aren't part of practice. Send a message instead.", "practice_template")
    i = None if sandbox.current() else svc.connection(g.workspace.id)
    etype, e = _recipient(d.lead_id, d.contact_id)
    unit = file = None
    if d.unit_id:
        unit = db.session.query(Unit).filter(Unit.id == d.unit_id, Unit.workspace_id == g.workspace.id, Unit.deleted_at.is_(None)).one_or_none()
        if unit is None:
            raise not_found("Unit")
    if d.file_id:
        file = db.session.query(FileAsset).filter(FileAsset.id == d.file_id, FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None)).one_or_none()
        if file is None:
            raise not_found("File")
        if file.mime_type not in ("application/pdf", "image/jpeg", "image/png"):
            raise ApiError(415, "unsupported_file_type", "WhatsApp can send PDFs and JPG/PNG images. Upload the brochure as a PDF.")
    template = None
    if d.template:
        known = {(t["name"], t["language"]): t for t in svc.list_templates(i)}
        t = known.get((d.template.name, d.template.language))
        if t is None:
            raise ApiError(422, "whatsapp_template_missing", "That template isn't approved for this number or language.")
        if not t["supported"]:
            raise ApiError(422, "whatsapp_template_unsupported", "This template needs header text or button values, which can't be filled from the CRM yet.")
        if (t.get("category") or "").upper() == "MARKETING" and getattr(e, "wa_marketing", None) == "stopped":
            # WhatsApp refuses offers to someone who said STOP anyway (error 131050); say so before trying.
            raise ApiError(409, "whatsapp_marketing_stopped", f"{e.name} asked not to get offers on WhatsApp, so a Marketing template can't go to them. "
                           "Send an Update template instead, or change \"WhatsApp offers\" above the chat if they said yes again.")
        if len(d.template.params) != t["body_params"] or any(not p.strip() for p in d.template.params):
            raise ApiError(422, "validation_error", f"Fill in all {t['body_params']} placeholders in the template.", {"params": "Incomplete"})
        if (t["header"] in ("DOCUMENT", "IMAGE")) != (file is not None):
            raise ApiError(422, "validation_error", "This template needs a document or image. Send it from the unit drawer." if file is None
                           else "This template has no document header, so it can't carry a file.", {"file_id": "Mismatch"})
        template = {**t, "params": d.template.params}
    m = svc.send(i, etype, e, text=d.text, template=template, file=file, caption=d.caption, unit=unit)
    # What was sent, never the text itself: the chat keeps the message, the audit row only says who sent what kind to whom.
    what = f"template “{template['name']}”" if template else (f"file {file.filename}" if file else "a message")
    audit.record("whatsapp.message_sent", entity_type=etype, entity_id=e.id, summary=f"Sent {what} to {e.name} on WhatsApp",
                 after={"message_id": getattr(m, "id", None), "kind": "template" if template else ("file" if file else "text"), "unit_id": d.unit_id})
    db.session.commit()
    return created(_messages([m])[0])


@bp.post("/send-voice")
@protect("emails.create")
@limiter.limit("120 per hour")
def send_voice():
    """A voice note recorded in the chat. Browser recordings are made into Ogg Opus so WhatsApp shows them as a voice note."""
    _feature()
    from app.services import voice_notes

    f = request.files.get("file")
    if f is None:
        raise bad_request("Record a voice note first", "no_file")
    content = f.read(voice_notes.MAX_BYTES + 1)
    if len(content) > voice_notes.MAX_BYTES:
        raise ApiError(413, "file_too_large", "That voice note is too long. Keep it under about 5 minutes.")
    try:
        content, mime = voice_notes.prepare(content, f.mimetype or "")
    except voice_notes.NotAVoiceNote:
        raise ApiError(415, "unsupported_file_type", "This recording couldn't be read. Try recording again, or use Chrome, Edge, Firefox or Safari.")
    try:
        ids = {k: uuid.UUID(request.form[k]) if request.form.get(k) else None for k in ("lead_id", "contact_id")}
    except ValueError:
        raise bad_request("Invalid id")
    i = None if sandbox.current() else svc.connection(g.workspace.id)
    etype, e = _recipient(ids["lead_id"], ids["contact_id"])
    from app.services.features import plan_limits
    from app.services.usage import current_usage

    limit_mb = plan_limits(g.workspace).get("storage_mb")
    if limit_mb is not None and current_usage(g.workspace)["storage_mb"] + len(content) / (1024 * 1024) > limit_mb:
        raise ApiError(402, "plan_limit_reached", f"Your plan includes {limit_mb} MB of storage. Upgrade to send more voice notes.", {"limit": "storage_mb"})
    ext = {"audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/aac": ".aac", "audio/mpeg": ".mp3"}.get(mime, "")
    name = f"voice-note-{utcnow():%Y%m%d-%H%M%S}{ext}"
    key = storage.new_key(g.workspace.id, name)
    storage.get_storage().put(key, io.BytesIO(content), mime)
    fa = FileAsset(workspace_id=g.workspace.id, filename=name, storage_key=key, mime_type=mime, size_bytes=len(content), uploaded_by=g.user.id,
                   doc_kind="whatsapp", **{f"{etype}_id": e.id})
    db.session.add(fa)
    db.session.flush()
    m = svc.send(i, etype, e, file=fa)
    audit.record("whatsapp.voice_note_sent", entity_type=etype, entity_id=e.id, summary=f"Sent a voice note to {e.name} on WhatsApp",
                 after={"message_id": getattr(m, "id", None), "file_id": fa.id})
    db.session.commit()
    return created(_messages([m])[0])


@bp.get("/messages/<uuid:mid>/media")
@protect("activities.read")
@limiter.limit("600 per minute")
def message_media(mid):
    """The photo, video, sticker, voice note or document in one chat message, for anyone who can see that lead or client.
    A received file that wasn't fetched yet (or failed) is fetched from Meta now. `?download=1` saves it instead of showing it."""
    _feature()
    m = db.session.query(WhatsAppMessage).filter(WhatsAppMessage.id == mid, WhatsAppMessage.workspace_id == g.workspace.id).one_or_none()
    if m is None:
        raise not_found("Message")
    lead_visibility.ensure_visible(m.lead_id)
    if m.file_id is None and m.direction == "inbound" and wa_media.can_retry(m):
        i = integrations.get(g.workspace.id, "whatsapp")
        if i is not None and i.credentials_enc:
            wa_media.fetch(i, m)
            db.session.commit()
    fa = db.session.query(FileAsset).filter(FileAsset.id == m.file_id, FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None)).one_or_none() if m.file_id else None
    if fa is None:
        status = (m.data or {}).get("media_status")
        msg = {"too_large": "This file is too big to keep in the CRM. Open it in WhatsApp on your phone.",
               "unsupported": "The CRM can't show this kind of file. Open it in WhatsApp on your phone.",
               "no_space": "Your plan's storage is full, so this file wasn't kept. Free up space or upgrade."}.get(status)
        msg = msg or wa_media.reason(m) or "This file is no longer available."
        raise ApiError(502 if status in ("failed", "error") else 404, f"media_{status or 'missing'}", msg)
    try:
        content = storage.get_storage().read(fa.storage_key)
    except storage.MissingFile:
        content, fa = _recover_lost(m, fa)
    download = request.args.get("download") == "1" or not fa.mime_type.startswith(("image/", "video/", "audio/"))
    resp = Response(content, mimetype=fa.mime_type)
    ascii_name = fa.filename.encode("ascii", "ignore").decode() or "whatsapp-file"
    resp.headers["Content-Disposition"] = f'{"attachment" if download else "inline"}; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(fa.filename)}'
    resp.headers["Content-Security-Policy"] = "sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


def _recover_lost(m: WhatsAppMessage, fa: FileAsset) -> tuple[bytes, FileAsset]:
    """The saved copy of this chat file is missing from storage. A received file, or one we sent (we keep the id Meta gave
    it on upload), is fetched again from WhatsApp while Meta still has it; otherwise say plainly what happened."""
    log.warning("whatsapp media %s: saved file %s missing from storage", m.id, fa.storage_key)
    i = integrations.get(g.workspace.id, "whatsapp")
    if (m.data or {}).get("media_id") and i is not None and i.credentials_enc:
        status = wa_media.refetch_lost(i, m, fa)
        db.session.commit()
        if status == "ready":
            new = db.session.get(FileAsset, m.file_id)
            return storage.get_storage().read(new.storage_key), new
        if status in ("failed", "error"):
            raise ApiError(502, "media_failed", f"The CRM's saved copy of this file is gone, and WhatsApp didn't send it again. {wa_media.reason(m)}")
        if status != "expired":
            raise ApiError(404, f"media_{status}", wa_media.reason(m) or "This file can't be shown. Open it in WhatsApp on your phone.")
        raise ApiError(404, "media_lost", "The CRM's saved copy of this file is gone from the server, and WhatsApp no longer has it "
                                          "(WhatsApp keeps files for about 30 days). Open it in WhatsApp on your phone.")
    raise ApiError(404, "media_lost", "The CRM's saved copy of this file is gone from the server, so it can't be shown. "
                                      "Usually this means the server's file storage was reset. Ask your admin to keep files on cloud storage.")


# ---- Meta webhook ------------------------------------------------------------------------------------------------

def _integration(token: str) -> Integration:
    with bypass_scope():
        i = svc.integration_for_token(token)
    if i is None or i.status == "not_connected":
        raise not_found("Webhook")
    return i


@inbound_bp.get("/<token>")
@limiter.limit("30 per minute")
def verify(token):
    """Meta's one-time subscription check: echo hub.challenge when the verify token matches."""
    i = _integration(token)
    a = request.args
    if a.get("hub.mode") != "subscribe" or a.get("hub.verify_token") != (i.config or {}).get("verify_token"):
        raise ApiError(403, "invalid_verify_token", "Verify token doesn't match.")
    return Response(a.get("hub.challenge", ""), mimetype="text/plain")


@inbound_bp.post("/<token>")
@limiter.limit("3000 per minute")  # a 1,000-person campaign brings ~3,000 receipts (sent, delivered, read) within minutes
def receive(token):
    i = _integration(token)
    raw = request.get_data(cache=True)
    if not svc.valid_signature(i, raw, request.headers.get("X-Hub-Signature-256")):
        raise ApiError(401, "invalid_signature", "Signature check failed.")
    ws_id = i.workspace_id
    set_tenant(ws_id)
    from app.models import Workspace

    g.workspace, g.user, g.permissions, g.features, g.member = db.session.get(Workspace, ws_id), None, set(), set(), None
    i = db.session.get(Integration, i.id)
    payload = request.get_json(silent=True) or {}
    stats = svc.handle_webhook(i, payload)
    db.session.commit()
    if stats.get("messages") and _has_media(payload):
        wa_media.kick(ws_id)  # fetch photos / videos / stickers from Meta after we've answered
    return ok(stats)


def _has_media(payload: dict) -> bool:
    return any(m.get("type") in wa_media.MEDIA_TYPES for e in payload.get("entry", []) for c in e.get("changes", [])
               for m in (c.get("value") or {}).get("messages", []))

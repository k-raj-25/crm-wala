"""Shortlists: a rep sends a lead or client a no-login page of picked flats; the client likes or rejects each one.

Signed-in: the picker's candidates, create + send (WhatsApp chat / email / link), list for a lead or client, turn a link off.
Public (no login, rate-limited, noindex): the page, its photos / floor plans, opened, viewed, react and submit.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Literal

from flask import Blueprint, g, redirect, request, send_file
from pydantic import Field

from app.api.v1.comparisons import _disposition, chat_url
from app.core.auth import protect, require
from app.core.crud import ensure_ref
from app.core.errors import ApiError, not_found
from app.core.responses import created, ok
from app.core.tenant import bypass_scope, set_tenant
from app.extensions import db, limiter
from app.models import Contact, FileAsset, Lead, Shortlist, ShortlistItem, Workspace
from app.models.base import utcnow
from app.schemas.common import Email, Schema, parse
from app.services import activities, audit, lead_visibility, mailbox, storage
from app.services import shortlists as svc
from app.services.access import compute_access
from app.services.usage import check_limit

bp = Blueprint("shortlists", __name__, url_prefix="/api/v1/shortlists")
public_bp = Blueprint("public_shortlists", __name__, url_prefix="/api/v1/public/shortlists")


def _rel_from_args() -> dict:
    try:
        if request.args.get("lead_id"):
            lid = uuid.UUID(request.args["lead_id"])
            ensure_ref(Lead, lid, "lead_id")
            return {"lead_id": lid}
        if request.args.get("contact_id"):
            cid = uuid.UUID(request.args["contact_id"])
            ensure_ref(Contact, cid, "contact_id")
            return {"contact_id": cid}
    except ValueError as e:
        raise ApiError(422, "validation_error", "That link isn't valid.") from e
    return {}


@bp.get("/candidates")
@protect("units.read")
def candidates():
    """?lead_id= (its matches come first) & q= (search flats, societies and broker flats)."""
    rel = _rel_from_args()
    lead = db.session.get(Lead, rel["lead_id"]) if rel.get("lead_id") else None
    return ok(svc.candidates(lead, request.args.get("q", "")))


@bp.get("")
@protect("units.read")
def list_shortlists():
    """The shortlists sent to one lead or client (?lead_id= or ?contact_id=), newest first."""
    rel = _rel_from_args()
    if not rel:
        raise ApiError(422, "validation_error", "Pick a lead or client.")
    q = db.session.query(Shortlist).filter(Shortlist.workspace_id == g.workspace.id, Shortlist.deleted_at.is_(None),
                                           *(getattr(Shortlist, k) == v for k, v in rel.items()))
    return ok(svc.rep_rows(q.order_by(Shortlist.created_at.desc()).limit(30).all()))


class PickIn(Schema):
    kind: Literal["unit", "project", "broker"]
    id: uuid.UUID
    note: str | None = Field(default=None, max_length=300)


class CreateIn(Schema):
    channel: Literal["link", "whatsapp", "email"] = "link"
    lead_id: uuid.UUID | None = None
    contact_id: uuid.UUID | None = None
    items: list[PickIn] = Field(min_length=1, max_length=svc.MAX_ITEMS)
    hide_prices: bool = False
    title: str | None = Field(default=None, max_length=160)
    intro: str | None = Field(default=None, max_length=2000)  # shown at the top of the page
    message: str | None = Field(default=None, max_length=5000)  # the WhatsApp / email text
    to: list[Email] = Field(default_factory=list, max_length=10)
    subject: str | None = Field(default=None, max_length=300)


@bp.post("")
@protect("units.read")
@limiter.limit("120 per hour")
def create_shortlist():
    d = parse(CreateIn)
    rel: dict = {}
    if d.lead_id:
        ensure_ref(Lead, d.lead_id, "lead_id")
        rel["lead_id"] = d.lead_id
    elif d.contact_id:
        ensure_ref(Contact, d.contact_id, "contact_id")
        rel["contact_id"] = d.contact_id
        c = db.session.get(Contact, d.contact_id)
        if c.company_id:
            rel["company_id"] = c.company_id
    else:
        raise ApiError(422, "validation_error", "Pick the lead or client it's for.", {"lead_id": "Pick a lead or client"})
    if d.channel == "email":
        require("emails.create")
        if not d.to:
            raise ApiError(422, "validation_error", "Add the client's email address", {"to": "Add an email address"})
        if not g.user.email_verified_at:
            raise ApiError(403, "email_not_verified", "Verify your email address to send emails. Check your inbox for the link, or request a new one.")
        check_limit(g.workspace, "emails_month", len(d.to))

    s = svc.create(rel, [p.model_dump() for p in d.items], hide_prices=d.hide_prices, message=d.intro, title=d.title)
    url = svc.page_url(s.token)
    rec = svc.recipient(s)
    first = ((rec.first_name if rec else "") or "").strip().split(" ")[0] or "there"
    n = len(svc.items_of(s))
    what = f"{n} {'flat' if n == 1 else 'flats'}"
    out = {"id": str(s.id), "channel": d.channel, "url": url}

    if d.channel == "email":
        subject = d.subject or f"{what.capitalize()} picked for you"
        body = d.message or f"Hi {{{{first_name}}}},\n\nI've picked {what} that fit what you're looking for. Have a look and tap Like or Not for me on each one, so I know what to show you next.\n\n{{{{link}}}}\n\n{{{{sender_name}}}}"
        ctx = {"first_name": first, "sender_name": g.user.name, "link": url}
        body = mailbox.merge_fields(body, ctx)
        if url not in body:
            body = f"{body.rstrip()}\n\n{url}"
        email = mailbox.send_crm_email(g.user, to=d.to, cc=[], subject=mailbox.merge_fields(subject, ctx), body=body, track=True, related=rel, attachment_file_ids=[])
        if email.status == "failed":
            db.session.rollback()
            raise ApiError(502, "delivery_failed", f"The email couldn't be delivered: {email.error or 'unknown error'}")
        out.update(status=email.status, email_id=str(email.id))
    elif d.channel == "whatsapp":
        text = (d.message or f"Hi {first}, I've picked {what} for you. Tap Like or Not for me on each one so I know what you think.").replace("{{first_name}}", first).strip()
        text = text if url in text else f"{text}\n\n{url}"
        out.update(text=text, chat_url=chat_url(rel, text))

    if d.channel != "email":  # a sent email files itself on the timeline
        title = f"Shortlist of {what} sent on WhatsApp" if d.channel == "whatsapp" else f"Shortlist of {what} made for them"
        activities.log_activity("shortlist", title, body="\n".join(i.label for i in svc.items_of(s)) + f"\n\n{url}",
                                data={"shortlist_id": str(s.id), "event": "sent", "channel": d.channel}, **rel)
        if d.channel == "whatsapp":
            mailbox.touch_contacted(SimpleNamespace(lead_id=rel.get("lead_id"), contact_id=rel.get("contact_id")), utcnow())
    audit.record("shortlist.created", entity_type="shortlist", entity_id=s.id, summary=f"Sent a shortlist of {what} ({d.channel})")
    db.session.commit()
    return created(out)


def _mine(sid) -> Shortlist:
    s = db.session.query(Shortlist).filter(Shortlist.id == sid, Shortlist.workspace_id == g.workspace.id, Shortlist.deleted_at.is_(None)).one_or_none()
    if s is None or (s.lead_id and not lead_visibility_ok(s.lead_id)):
        raise not_found("Shortlist")
    return s


def lead_visibility_ok(lead_id) -> bool:
    try:
        lead_visibility.ensure_visible(lead_id)
        return True
    except ApiError:
        return False


@bp.post("/<uuid:sid>/off")
@protect("units.read")
def turn_off(sid):
    """Turn the link off: the page then says it's no longer available. `{"on": true}` turns it back on for another 30 days."""
    s = _mine(sid)
    if (request.get_json(silent=True) or {}).get("on"):
        s.revoked_at = None
        import datetime as dt

        s.expires_at = utcnow() + dt.timedelta(days=svc.EXPIRES_DAYS)
    else:
        s.revoked_at = utcnow()
    db.session.commit()
    return ok(svc.rep_rows([s])[0])


# ---- public, no login ------------------------------------------------------------------------

def _resolve(token: str, *, live: bool = False) -> Shortlist:
    if not token or len(token) > 64:
        raise not_found("Page")
    with bypass_scope():
        s = db.session.query(Shortlist).filter(Shortlist.token == token, Shortlist.deleted_at.is_(None)).one_or_none()
        ws = db.session.get(Workspace, s.workspace_id) if s else None
    if s is None or ws is None or ws.deleted_at is not None or not compute_access(ws).allowed:
        raise not_found("Page")
    set_tenant(ws.id)
    if live and svc.state(s) != "live":
        raise ApiError(410, "link_closed", "This shortlist is no longer available. Ask your advisor for a new link.")
    return s


def _no_index(resp):
    resp.headers["X-Robots-Tag"] = "noindex"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@public_bp.get("/<token>")
@limiter.limit("120 per minute")
def public_page(token):
    s = _resolve(token)
    if svc.state(s) != "live":  # say so, but show nothing of the flats
        data = svc.build(s)
        return _no_index(ok({**{k: data[k] for k in ("state", "company", "advisor", "shared_with")}, "items": [], "reasons": []}))
    return _no_index(ok(svc.build(s)))


@public_bp.get("/<token>/files/<uuid:fid>")
@limiter.limit("240 per minute")
def public_file(token, fid):
    s = _resolve(token, live=True)
    f = db.session.query(FileAsset).filter(FileAsset.id == fid, FileAsset.workspace_id == s.workspace_id).one_or_none()
    if f is None or not svc.file_allowed(s, f):
        raise not_found("File")
    download = request.args.get("download") == "1"
    st = storage.get_storage()
    if isinstance(st, storage.LocalStorage):
        path = st.open(f.storage_key)
        if not path.exists():
            raise not_found("File")
        resp = send_file(path, mimetype=f.mime_type or "application/octet-stream", as_attachment=download, download_name=f.filename, max_age=3600)
        if download:
            resp.headers["Content-Disposition"] = _disposition(f.filename)
        resp.headers["Content-Security-Policy"] = "sandbox"
        resp.headers["X-Robots-Tag"] = "noindex"
        return resp
    return redirect(st.signed_url(f.storage_key, f.filename, expires=3600))


@public_bp.post("/<token>/opened")
@limiter.limit("30 per minute")
def opened(token):
    """Sent by the page once it's on screen (link-preview bots don't run it)."""
    s = _resolve(token, live=True)
    noted = svc.note_open(s)
    db.session.commit()
    return ok({"noted": noted})


def _item(s: Shortlist, iid) -> ShortlistItem:
    i = db.session.query(ShortlistItem).filter(ShortlistItem.id == iid, ShortlistItem.shortlist_id == s.id).one_or_none()
    if i is None:
        raise not_found("Flat")
    return i


@public_bp.post("/<token>/items/<uuid:iid>/viewed")
@limiter.limit("120 per minute")
def viewed(token, iid):
    s = _resolve(token, live=True)
    i = _item(s, iid)
    if i.viewed_at is None:
        i.viewed_at = utcnow()
        db.session.commit()
    return ok({"viewed": True})


class ReactIn(Schema):
    reaction: Literal["like", "maybe", "no"] | None = None
    reason: str | None = Field(default=None, max_length=40)
    comment: str | None = Field(default=None, max_length=500)


@public_bp.post("/<token>/items/<uuid:iid>/react")
@limiter.limit("120 per minute")
def react(token, iid):
    s = _resolve(token, live=True)
    d = parse(ReactIn)
    i = _item(s, iid)
    svc.react(i, d.reaction, d.reason, d.comment)
    if i.viewed_at is None:
        i.viewed_at = utcnow()
    db.session.commit()
    return ok({"id": str(i.id), "reaction": i.reaction, "reason": i.reason, "comment": i.comment})


class SubmitIn(Schema):
    visit: bool = False
    note: str | None = Field(default=None, max_length=1000)


@public_bp.post("/<token>/submit")
@limiter.limit("10 per minute")
def submit(token):
    """"Send my choices": the rep hears which flats they liked, and "Book a visit" makes a task for them."""
    s = _resolve(token, live=True)
    d = parse(SubmitIn)
    svc.submit(s, visit=d.visit, note=d.note)
    db.session.commit()
    return ok({"answered_at": s.answered_at.isoformat(), "visit_requested_at": s.visit_requested_at.isoformat() if s.visit_requested_at else None})

"""Notes, calls, meetings, emails and email templates (everything that shows on a record's timeline)."""
from __future__ import annotations

import datetime as dt
import uuid

from flask import Blueprint, Response, g, request

from app.core import search_expr
from app.core.auth import protect, require
from app.core.crud import CrudResource
from app.core.errors import ApiError, not_found
from app.core.responses import created, no_content, ok
from app.extensions import db, limiter
from app.models import Call, Company, Contact, Deal, Email, EmailTemplate, FileAsset, Lead, Meeting, Note, Project, Task, Unit, User, VisitFeedback
from app.models.base import utcnow
from app.schemas.common import parse
from app.schemas.crm import (
    CallIn, CallPatch, DialledIn, EmailLogIn, EmailSendIn, EmailTemplateIn, MeetingIn, MeetingPatch, NoteIn, NotePatch,
)
from app.services import activities, audit, events, inventory, lead_visibility, mailbox, notifications, visit_feedback
from app.services.related import attach_related
from app.services.usage import check_limit

notes_bp = Blueprint("notes", __name__, url_prefix="/api/v1/notes")
calls_bp = Blueprint("calls", __name__, url_prefix="/api/v1/calls")
meetings_bp = Blueprint("meetings", __name__, url_prefix="/api/v1/meetings")
emails_bp = Blueprint("emails", __name__, url_prefix="/api/v1/emails")

REL_FILTERS = lambda m: {  # noqa: E731
    "lead_id": ("eq", m.lead_id), "contact_id": ("eq", m.contact_id), "company_id": ("eq", m.company_id), "deal_id": ("eq", m.deal_id),
}
REL_REFS = {"lead_id": Lead, "contact_id": Contact, "company_id": Company, "deal_id": Deal}


def _rel(o) -> dict:
    return dict(lead_id=o.lead_id, contact_id=o.contact_id, company_id=o.company_id, deal_id=o.deal_id)


def _fill_company(data: dict) -> dict:
    """If only a contact/deal is given, also link its company and lead so their timelines show it too."""
    if data.get("contact_id") and not data.get("company_id"):
        c = db.session.get(Contact, data["contact_id"])
        if c and c.company_id:
            data["company_id"] = c.company_id
    if data.get("deal_id") and not (data.get("company_id") and data.get("lead_id")):
        d = db.session.get(Deal, data["deal_id"])
        if d:
            data.setdefault("company_id", None)
            data["company_id"] = data["company_id"] or d.company_id
            lead = db.session.get(Lead, d.lead_id) if d.lead_id and not data.get("contact_id") else None
            if lead and lead_visibility.can_see(lead):  # on someone else's lead it stays with the deal only, or its writer couldn't see it
                data["lead_id"] = data.get("lead_id") or lead.id
    return data


class _Related(CrudResource):
    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        attach_related(objs, out)
        return out


class NoteResource(_Related):
    name, entity_type, model = "notes", "note", Note
    create_schema, patch_schema = NoteIn, NotePatch
    owner_field = "author_id"
    search_cols = [search_expr.NOTES]
    sort_fields = {"created_at": Note.created_at, "updated_at": Note.updated_at}
    filters = REL_FILTERS(Note)
    refs = REL_REFS

    def label(self, o):
        return o.body[:40]

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        for d in out:
            d["author"] = d.pop("owner")
        return out

    def prepare_create(self, data):
        data["author_id"] = g.user.id
        return _fill_company(data)

    def after_create(self, n, data):
        activities.log_activity("note", "Note added", body=n.body[:500], lead_id=n.lead_id, contact_id=n.contact_id, company_id=n.company_id,
                                deal_id=n.deal_id, data={"note_id": str(n.id)})


class CallResource(_Related):
    name, entity_type, model = "calls", "call", Call
    perm = "meetings"
    create_schema, patch_schema = CallIn, CallPatch
    owner_field = "user_id"
    sort_fields = {"created_at": Call.created_at, "occurred_at": Call.occurred_at, "scheduled_at": Call.scheduled_at}
    default_sort = "-created_at"
    filters = {**REL_FILTERS(Call), "status": ("in", Call.status), "outcome": ("in", Call.outcome), "scheduled_at": ("date", Call.scheduled_at),
               "occurred_at": ("date", Call.occurred_at), "user_id": ("in", Call.user_id)}
    refs = REL_REFS

    def label(self, o):
        return f"call {o.outcome or ''}"

    def serialize_many(self, objs):
        out = super().serialize_many(objs)
        from app.services import calling

        from app.services import privacy

        for d, o in zip(out, objs):
            d.pop("recording_url", None)  # a provider's own link is never handed out; recordings are played through /recording
            d["has_recording"] = calling.has_recording(o)
            if isinstance(d.get("data"), dict):
                d["data"].pop("ai_transcript", None)  # long; asked for on its own at /calls/<id>/transcript
                if d["data"].get("ai"):
                    d["data"]["ai"] = privacy.scrub(d["data"]["ai"])
        return out

    def prepare_create(self, data):
        data["user_id"] = g.user.id
        if data["status"] == "completed" and not data.get("occurred_at"):
            data["occurred_at"] = utcnow()
        if data["status"] == "scheduled" and not data.get("scheduled_at"):
            raise ApiError(422, "validation_error", "Choose when the call is scheduled", {"scheduled_at": "Required"})
        return _fill_company(data)

    def after_create(self, c, data):
        self._log(c)

    def _log(self, c: Call):
        if c.status == "completed":
            label = (c.outcome or "completed").replace("_", " ")
            activities.log_activity("call", f"Call logged — {label}", body=c.notes, occurred_at=c.occurred_at, lead_id=c.lead_id,
                                    contact_id=c.contact_id, company_id=c.company_id, deal_id=c.deal_id, data={"call_id": str(c.id), "outcome": c.outcome})
            mailbox.touch_contacted(c, c.occurred_at or utcnow())
            if c.outcome == "follow_up_required":
                t = Task(workspace_id=g.workspace.id, title="Follow up after call", assignee_id=g.user.id, created_by=g.user.id, kind="follow_up",
                         due_at=utcnow() + dt.timedelta(days=1), priority="high", lead_id=c.lead_id, contact_id=c.contact_id,
                         company_id=c.company_id, deal_id=c.deal_id)
                db.session.add(t)
        elif c.status == "scheduled":
            activities.log_activity("call", "Call scheduled", occurred_at=c.scheduled_at, lead_id=c.lead_id, contact_id=c.contact_id,
                                    company_id=c.company_id, deal_id=c.deal_id, data={"call_id": str(c.id)}, touch=False)

    def prepare_update(self, c, changes):
        if changes.get("status") == "completed" and c.status != "completed" and not changes.get("occurred_at") and not c.occurred_at:
            changes["occurred_at"] = utcnow()
        return changes

    def after_update(self, c, before, changes):
        if before["status"] in ("scheduled", "dialled") and c.status == "completed":
            self._log(c)


class MeetingResource(_Related):
    name, entity_type, model = "meetings", "meeting", Meeting

    def serialize_many(self, objs):
        from app.services import privacy

        out = super().serialize_many(objs)
        for d in out:
            d["has_transcript"] = bool(d.pop("transcript", None))  # long; asked for on its own at /meetings/<id>/transcript
            if d.get("ai"):
                d["ai"] = privacy.scrub(d["ai"])
        visits = [o.id for o in objs if o.kind == "site_visit"]
        if visits:  # the feedback badge on each site visit: Feedback Pending / Follow-up Required / Feedback Completed
            fbs = visit_feedback.summary(db.session.query(VisitFeedback).filter(VisitFeedback.meeting_id.in_(visits)).all())
            for o, d in zip(objs, out):
                d["feedback"] = fbs.get(o.id)
        return out

    create_schema, patch_schema = MeetingIn, MeetingPatch
    owner_field = "organizer_id"
    sort_fields = {"created_at": Meeting.created_at, "starts_at": Meeting.starts_at}
    default_sort = "starts_at"
    filters = {**REL_FILTERS(Meeting), "status": ("in", Meeting.status), "starts_at": ("date", Meeting.starts_at), "organizer_id": ("in", Meeting.organizer_id),
               "kind": ("in", Meeting.kind), "project_id": ("in", Meeting.project_id), "unit_id": ("in", Meeting.unit_id)}
    refs = {**REL_REFS, "project_id": Project, "unit_id": Unit}

    def label(self, o):
        return o.title

    def prepare_create(self, data):
        data["organizer_id"] = g.user.id
        return _fill_company(inventory.link_project(data))

    def after_create(self, m, data):
        if m.unit_id and m.kind == "site_visit":
            unit = db.session.get(Unit, m.unit_id)
            if unit is not None:
                inventory.log_event(unit, "visit", note=f"Site visit scheduled for {m.starts_at:%d %b, %H:%M}", lead_id=m.lead_id, contact_id=m.contact_id)
        activities.log_activity("meeting", f"{'Site visit' if m.kind == 'site_visit' else 'Meeting'} scheduled: {m.title}", occurred_at=m.starts_at, lead_id=m.lead_id, contact_id=m.contact_id,
                                company_id=m.company_id, deal_id=m.deal_id, data={"meeting_id": str(m.id)}, touch=False)

    def after_update(self, m, before, changes):
        if before["status"] != "completed" and m.status == "completed":
            activities.log_activity("meeting", f"Meeting completed: {m.title}", body=m.summary, lead_id=m.lead_id, contact_id=m.contact_id,
                                    company_id=m.company_id, deal_id=m.deal_id, data={"meeting_id": str(m.id)})
            mailbox.touch_contacted(m, utcnow())
            visit_feedback.on_visit_completed(m)  # a site visit done: the client's feedback is now pending


class EmailResource(_Related):
    name, entity_type, model = "emails", "email", Email
    create_schema, patch_schema = EmailLogIn, EmailLogIn
    owner_field = "user_id"
    sort_fields = {"created_at": Email.created_at, "sent_at": Email.sent_at}
    filters = {**REL_FILTERS(Email), "status": ("in", Email.status), "direction": ("in", Email.direction), "user_id": ("in", Email.user_id)}
    refs = REL_REFS
    search_cols = [Email.subject]

    def label(self, o):
        return o.subject

    def prepare_create(self, data):
        data = _fill_company(data)
        if not any(data.get(k) for k in ("lead_id", "contact_id", "company_id", "deal_id")):
            addr = [data["from_address"]] if data.get("from_address") else data.get("to_addresses", [])
            data.update(mailbox.match_records(addr))
        data.update(user_id=g.user.id, status="received" if data["direction"] == "inbound" else "sent", sent_at=utcnow(),
                    to_addresses=data.get("to_addresses") or [])
        return data

    def after_create(self, e, data):
        activities.log_activity("email", f"Email {'received' if e.direction == 'inbound' else 'logged'}: {e.subject}", body=(e.body or "")[:500],
                                lead_id=e.lead_id, contact_id=e.contact_id, company_id=e.company_id, deal_id=e.deal_id, data={"email_id": str(e.id)})

    def register(self, bp):
        n = self.name
        bp.add_url_rule("", "emails_list", protect("emails.read")(self.list), methods=["GET"])
        bp.add_url_rule("/<uuid:ident>", "emails_get", protect("emails.read")(self.get), methods=["GET"])
        bp.add_url_rule("/<uuid:ident>", "emails_delete", protect("emails.delete")(self.delete), methods=["DELETE"])
        bp.add_url_rule("/log", "emails_log", protect("emails.create")(self.create), methods=["POST"])


for resource, bp_ in ((NoteResource(), notes_bp), (CallResource(), calls_bp), (MeetingResource(), meetings_bp)):
    resource.register(bp_)
@calls_bp.post("/dialled")
@protect("meetings.create")
def call_dialled():
    """Call was pressed and the person's own phone app opened. The first press on a lead or client is kept as the first contact:
    it stops the first-call clock and moves a new lead to Contacted. How it went is asked afterwards and is optional.
    Gives back the call this press made (also when the phone sends it twice), or nothing for a later press."""
    d = parse(DialledIn)
    if (d.lead_id is None) == (d.contact_id is None):
        raise ApiError(422, "validation_error", "Choose a lead or a client", {"lead_id": "Required"})
    res = CallResource()
    data = {"lead_id": d.lead_id} if d.lead_id else {"contact_id": d.contact_id}
    res.validate_refs(data)
    model, col, ident = (Lead, Call.lead_id, d.lead_id) if d.lead_id else (Contact, Call.contact_id, d.contact_id)
    db.session.query(model.id).filter(model.id == ident).with_for_update().one()  # a double tap waits here
    now = utcnow()
    at = min(d.at, now)
    tried = db.session.query(Call).filter(col == ident, Call.direction == "outbound", Call.deleted_at.is_(None), Call.status.notin_(("scheduled", "canceled")))
    first = tried.order_by(Call.created_at).first()
    if first is not None:
        same = first.status == "dialled" and first.user_id == g.user.id and first.occurred_at == at
        return ok(res.serialize(first) if same else None)
    c = Call(workspace_id=g.workspace.id, direction="outbound", status="dialled", occurred_at=at, user_id=g.user.id, **_fill_company(data))
    db.session.add(c)
    db.session.flush()
    activities.log_activity("call", "First call made from their own phone", occurred_at=at, lead_id=c.lead_id, contact_id=c.contact_id, company_id=c.company_id,
                            data={"call_id": str(c.id)})
    mailbox.touch_contacted(c, at)
    audit.record("call.created", entity_type="call", entity_id=c.id, summary="Pressed Call and rang from their own phone", after=c.to_dict())
    db.session.commit()
    return ok(res.serialize(c))


@calls_bp.get("/<uuid:cid>/recording")
@protect("meetings.read")
@limiter.limit("120 per hour")
def call_recording(cid):
    """The audio of a call made through the company number, fetched from the calling provider for whoever may see the call."""
    from app.services import calling

    call = CallResource().get_or_404(cid)
    audio, kind = calling.recording_audio(call)
    db.session.commit()  # the audit entry
    r = Response(audio, mimetype=kind)
    r.headers["Cache-Control"] = "private, no-store"
    r.headers["Content-Disposition"] = 'inline; filename="call-recording"'
    return r


# ---- AI notes from recordings: client calls through the company number, and meetings recorded in the CRM ----------------

@calls_bp.post("/<uuid:cid>/ai-notes")
@protect("ai.use", feature="ai_assistant")
@limiter.limit("30 per hour")
def call_ai_notes(cid):
    """Transcribe a client call's recording and write its summary, next step and follow-up. Kept on the call (data.ai)."""
    from app.services import call_insights, calling

    call = CallResource().get_or_404(cid)
    ai = (call.data or {}).get("ai")
    if not call_insights.stale(ai):
        return ok({"ai": ai})
    call_insights.need_hearing()
    audio, kind = calling.recording_audio(call)
    call.data = {**(call.data or {}), "ai": call_insights.working(g.user.id)}
    call_id, lead_id, contact_id, uid = call.id, call.lead_id, call.contact_id, g.user.id

    def job():
        c = db.session.get(Call, call_id)
        try:
            text = call_insights.transcribe(audio, "call-recording." + (kind.split("/")[-1].split(";")[0] or "mp3"), kind)
            who = db.session.get(Lead, lead_id) if lead_id else db.session.get(Contact, contact_id) if contact_id else None
            client = f"{who.first_name} {who.last_name or ''}".strip() if who is not None else None
            ctx = {"client": client, "agent": db.session.get(User, uid).name, "direction": c.direction}
            res = call_insights.summarize(text, what="phone call between a sales agent and a client", other="client", context=ctx)
            c.data = {**(c.data or {}), "ai": call_insights.done(res, uid), "ai_transcript": text}
            activities.log_activity("call", "AI notes from the call recording", body=res["summary"][:500], lead_id=c.lead_id, contact_id=c.contact_id,
                                    company_id=c.company_id, deal_id=c.deal_id, data={"call_id": str(c.id), "ai_notes": True}, touch=False)
        except Exception as e:  # noqa: BLE001  shown on the call; they can try again
            c.data = {**(c.data or {}), "ai": call_insights.failed(call_insights.describe_error(e))}
        db.session.flush()

    call_insights.run_later(job)
    db.session.commit()
    from app.services import privacy

    return ok({"ai": privacy.scrub((db.session.get(Call, call_id).data or {}).get("ai"))})


@calls_bp.get("/<uuid:cid>/transcript")
@protect("meetings.read")
def call_transcript(cid):
    from app.services import privacy

    call = CallResource().get_or_404(cid)
    return ok({"transcript": privacy.scrub((call.data or {}).get("ai_transcript"))})


@meetings_bp.post("/<uuid:mid>/recording")
@protect("meetings.update")
@limiter.limit("30 per hour")
def meeting_recording(mid):
    """A recording of a meeting or site visit made on the lead's Meetings tab. It is kept with the lead's files;
    `summarize=1` also asks AI for notes (summary, action items, next step), which fill the meeting's summary if it has none."""
    from app.api.v1.team_chat import _save_upload
    from app.core.permissions import has_permission
    from app.services import call_insights

    m = MeetingResource().get_or_404(mid)
    f = request.files.get("file")
    if f is None:
        raise ApiError(400, "no_file", "Attach the recording.")
    if not (f.mimetype or "").startswith("audio/"):
        raise ApiError(415, "unsupported_file_type", "Meeting recordings must be audio.")
    fa = _save_upload(f)
    fa.doc_kind = None  # a lead's file like any other, not a chat file
    fa.filename = f"Meeting recording {m.starts_at:%d %b %Y}.{(fa.filename.rsplit('.', 1)[-1] if '.' in fa.filename else 'webm')}"[:300]
    fa.lead_id, fa.contact_id, fa.company_id, fa.deal_id = m.lead_id, m.contact_id, m.company_id, m.deal_id
    m.recording_file_id = fa.id
    activities.log_activity("file", f"Meeting recorded: {m.title}", lead_id=m.lead_id, contact_id=m.contact_id, company_id=m.company_id, deal_id=m.deal_id,
                            data={"file_id": str(fa.id), "meeting_id": str(m.id)}, touch=False)
    audit.record("meeting.recorded", entity_type="meeting", entity_id=m.id, summary=f"Recorded the meeting {m.title}")
    if request.form.get("summarize") == "1" and call_insights.can_hear() and has_permission(g.permissions, "ai.use"):
        _meeting_notes(m, fa)
    db.session.commit()
    return created(MeetingResource().serialize_many([m])[0])


def _meeting_notes(m: Meeting, fa: FileAsset) -> None:
    from app.services import call_insights, storage

    m.ai = call_insights.working(g.user.id)
    mid, fid, uid = m.id, fa.id, g.user.id

    def job():
        mt = db.session.get(Meeting, mid)
        f = db.session.get(FileAsset, fid)
        try:
            text = call_insights.transcribe(storage.get_storage().read(f.storage_key), f.filename, f.mime_type)
            lead = db.session.get(Lead, mt.lead_id) if mt.lead_id else None
            res = call_insights.summarize(text, what="site visit or meeting with a client" if mt.kind == "site_visit" else "meeting", other="client",
                                          context={"meeting": mt.title, "client": lead.name if lead else None})
            mt.transcript, mt.ai = text, call_insights.done(res, uid)
            if not (mt.summary or "").strip():
                mt.summary = res["summary"]
            activities.log_activity("meeting", f"AI notes from the recording: {mt.title}", body=res["summary"][:500], lead_id=mt.lead_id, contact_id=mt.contact_id,
                                    company_id=mt.company_id, deal_id=mt.deal_id, data={"meeting_id": str(mt.id), "ai_notes": True}, touch=False)
        except Exception as e:  # noqa: BLE001
            mt.ai = call_insights.failed(call_insights.describe_error(e))
        db.session.flush()

    call_insights.run_later(job)


@meetings_bp.post("/<uuid:mid>/ai-notes")
@protect("ai.use", feature="ai_assistant")
@limiter.limit("30 per hour")
def meeting_ai_notes(mid):
    from app.services import call_insights

    m = MeetingResource().get_or_404(mid)
    if not m.recording_file_id:
        raise ApiError(400, "no_recording", "Record the meeting first: AI notes are made from the recording.")
    if call_insights.stale(m.ai):
        call_insights.need_hearing()
        fa = db.session.get(FileAsset, m.recording_file_id)
        if fa is None or fa.deleted_at:
            raise not_found("Recording")
        _meeting_notes(m, fa)
        db.session.commit()
    return ok(MeetingResource().serialize_many([db.session.get(Meeting, mid)])[0])


@meetings_bp.get("/<uuid:mid>/transcript")
@protect("meetings.read")
def meeting_transcript(mid):
    from app.services import privacy

    m = MeetingResource().get_or_404(mid)
    return ok({"transcript": privacy.scrub(m.transcript)})


email_res = EmailResource()
email_res.register(emails_bp)


@emails_bp.get("/sender")
@protect("emails.read")
def email_sender():
    return ok(mailbox.sender_info(g.user))


@emails_bp.post("/send")
@protect("emails.create")
def send_email():
    if not g.user.email_verified_at and not g.workspace.sandbox_of:  # email goes out in this person's name, so their address must be proven first (practice email never goes out)
        raise ApiError(403, "email_not_verified", "Verify your email address to send emails. Check your inbox for the link, or request a new one.")
    data = parse(EmailSendIn)
    check_limit(g.workspace, "emails_month", len(data.to))
    related = _fill_company({k: getattr(data, k) for k in ("lead_id", "contact_id", "company_id", "deal_id")})
    for f, m in REL_REFS.items():
        if related.get(f):
            from app.core.crud import ensure_ref

            ensure_ref(m, related[f], f)
    if data.scheduled_at and data.scheduled_at <= utcnow():
        raise ApiError(422, "validation_error", "Schedule time must be in the future", {"scheduled_at": "Must be in the future"})
    sender_name = g.user.name
    ctx = {"sender_name": sender_name}
    if related.get("contact_id"):
        c = db.session.get(Contact, related["contact_id"])
        ctx.update(first_name=c.first_name, last_name=c.last_name or "", company=c.company.name if c.company else "")
    elif related.get("lead_id"):
        l = db.session.get(Lead, related["lead_id"])
        ctx.update(first_name=l.first_name, last_name=l.last_name or "", company=l.company_name or "")
    email = mailbox.send_crm_email(
        g.user, to=data.to, cc=data.cc, subject=mailbox.merge_fields(data.subject, ctx), body=mailbox.merge_fields(data.body, ctx),
        track=data.track, scheduled_at=data.scheduled_at, related=related, attachment_file_ids=[str(i) for i in data.attachment_file_ids])
    audit.record("email.sent" if not data.scheduled_at else "email.scheduled", entity_type="email", entity_id=email.id,
                 summary=f"Email “{email.subject}” {'sent' if not data.scheduled_at else 'scheduled'} to {', '.join(email.to_addresses)}")
    db.session.commit()
    return created(email_res.serialize(email))


@emails_bp.post("/<uuid:ident>/cancel")
@protect("emails.update")
def cancel_scheduled(ident):
    e = email_res.get_or_404(ident)
    if e.status != "scheduled":
        raise ApiError(409, "not_scheduled", "Only scheduled emails can be canceled")
    e.deleted_at = utcnow()
    db.session.commit()
    return no_content()


# ---- templates ---------------------------------------------------------------------------

@emails_bp.get("/templates")
@protect("emails.read")
def list_templates():
    rows = db.session.query(EmailTemplate).filter_by(workspace_id=g.workspace.id).order_by(EmailTemplate.name).all()
    return ok([r.to_dict() for r in rows])


@emails_bp.post("/templates")
@protect("emails.create")
def create_template():
    d = parse(EmailTemplateIn)
    t = EmailTemplate(workspace_id=g.workspace.id, created_by=g.user.id, **d.model_dump())
    db.session.add(t)
    db.session.commit()
    return created(t.to_dict())


@emails_bp.patch("/templates/<uuid:tid>")
@protect("emails.update")
def update_template(tid):
    t = db.session.query(EmailTemplate).filter_by(id=tid, workspace_id=g.workspace.id).one_or_none()
    if t is None:
        raise not_found("Template")
    d = parse(EmailTemplateIn)
    t.name, t.subject, t.body = d.name, d.subject, d.body
    db.session.commit()
    return ok(t.to_dict())


@emails_bp.delete("/templates/<uuid:tid>")
@protect("emails.delete")
def delete_template(tid):
    t = db.session.query(EmailTemplate).filter_by(id=tid, workspace_id=g.workspace.id).one_or_none()
    if t is None:
        raise not_found("Template")
    db.session.delete(t)
    db.session.commit()
    return no_content()

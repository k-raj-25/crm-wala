"""Team chat API: conversations, messages, files and voice notes, shared records, calls between colleagues and AI notes.

Everyone in a workspace can use it (no permission needed); each call checks the person is a member of the conversation.
See services/team_chat.py for how messages arrive quickly and what stays private.
"""
from __future__ import annotations

import uuid
from urllib.parse import quote

from flask import Blueprint, Response, current_app, g, request
from pydantic import Field

from app.core.auth import protect
from app.core.crud import parse_date
from app.core.errors import ApiError, bad_request, forbidden, not_found
from app.core.permissions import has_permission
from app.core.responses import created, no_content, ok
from app.extensions import db, limiter
from app.models import ChatCall, ChatConversation, ChatMember, ChatMessage, Contact, Deal, FileAsset, Lead, Note
from app.models.base import utcnow
from app.schemas.common import Schema, parse
from app.services import audit, call_insights, lead_visibility, privacy, storage, team_chat as svc

bp = Blueprint("team_chat", __name__, url_prefix="/api/v1/chat")
# Client numbers typed into a chat are masked for people who may not see them (phone privacy).
# Connection data for calls is left as it is: browser session descriptions are full of number runs that look like phone
# numbers, and masking them breaks the call for anyone who may not see client numbers. They never hold a client's number.
_UNMASKED = {"team_chat.signals", "team_chat.config"}


@bp.after_request
def _mask(resp):
    return resp if request.endpoint in _UNMASKED else privacy.mask_response(resp)



def _uuid(v, what="id") -> uuid.UUID:
    try:
        return uuid.UUID(str(v))
    except (ValueError, TypeError):
        raise bad_request(f"Invalid {what}")


def _conv(cid) -> tuple[ChatConversation, ChatMember]:
    return svc.membership(cid, g.user.id)


def _msg(mid) -> tuple[ChatMessage, ChatConversation, ChatMember]:
    m = db.session.query(ChatMessage).filter(ChatMessage.id == mid, ChatMessage.workspace_id == g.workspace.id).one_or_none()
    if m is None:
        raise not_found("Message")
    conv, member = _conv(m.conversation_id)
    return m, conv, member


def _call(call_id) -> tuple[ChatCall, ChatConversation, ChatMember]:
    c = db.session.query(ChatCall).filter(ChatCall.id == call_id, ChatCall.workspace_id == g.workspace.id).one_or_none()
    if c is None:
        raise not_found("Call")
    conv, member = svc.membership(c.conversation_id, g.user.id, allow_left=True)
    if str(g.user.id) not in (c.participants or {}) and member.left_at:
        raise not_found("Call")
    return c, conv, member


# ---- people, pulse ------------------------------------------------------------------------------------------------------

@bp.get("/people")
@protect()
def people():
    return ok([p for p in svc.people(g.workspace) if p["id"] != str(g.user.id)])


@bp.get("/pulse")
@protect(allow_restricted=True)
@limiter.limit("240 per minute")
def pulse():
    """Unread counts for the menu, new messages to pop up, and any call ringing for this person. Asked every few seconds."""
    idle = request.args.get("idle")
    data = svc.pulse(g.workspace, g.user, g.member, parse_date(request.args.get("since")), None if idle is None else idle == "1")
    db.session.commit()
    return ok(data)


class StatusIn(Schema):
    status: str = Field(pattern="^(auto|busy|away|offline)$")
    minutes: int | None = Field(default=None, ge=5, le=7 * 24 * 60)


@bp.put("/status")
@protect(allow_restricted=True)
def set_status():
    """The person's own chat status: Automatic, Busy (for a while or until changed), Away, or Appear offline."""
    d = parse(StatusIn)
    mine = svc.set_status(g.user, d.status, d.minutes)
    db.session.commit()
    return ok({"me_status": mine, "presence": svc.presence(g.workspace, [g.user.id]).get(str(g.user.id))})


@bp.get("/config")
@protect()
def config():
    return ok({"ice_servers": svc.ice_servers(), "max_call": svc.MAX_CALL, "max_upload_mb": current_app.config["MAX_UPLOAD_MB"],
               "ai_notes": call_insights.can_hear() and has_permission(g.permissions, "ai.use") and "ai_assistant" in g.features,
               "ai": has_permission(g.permissions, "ai.use") and "ai_assistant" in g.features})


# ---- conversations ------------------------------------------------------------------------------------------------------

class ConversationIn(Schema):
    kind: str = Field(pattern="^(direct|group|record)$")
    user_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    member_ids: list[uuid.UUID] = Field(default_factory=list, max_length=svc.MAX_GROUP)
    record_type: str | None = None
    record_id: uuid.UUID | None = None


@bp.get("/conversations")
@protect()
def list_conversations():
    return ok(svc.list_conversations(g.workspace, g.user))


@bp.post("/conversations")
@protect()
@limiter.limit("120 per hour")
def create_conversation():
    d = parse(ConversationIn)
    if d.kind == "direct":
        if not d.user_id:
            raise bad_request("Pick a colleague to chat with.")
        conv = svc.get_or_create_direct(g.workspace, g.user, d.user_id)
    elif d.kind == "group":
        conv = svc.create_group(g.workspace, g.user, d.title or "", d.member_ids, d.description)
    else:
        if not d.record_type or not d.record_id:
            raise bad_request("Which record is this discussion about?")
        conv = svc.get_or_create_record_room(g.workspace, g.user, d.record_type, d.record_id)
        if d.member_ids:
            svc.add_members(conv, g.user, d.member_ids)
    _, me = _conv(conv.id)
    if d.kind == "group":
        _chat_audit("group_created", conv, f"Created {_where(conv)}", after={"member_ids": d.member_ids})
    elif d.kind != "direct" and d.member_ids:
        _chat_audit("members_added", conv, f"Added {len(d.member_ids)} people to {_where(conv)}", after={"user_ids": d.member_ids})
    db.session.commit()
    return created(svc.conversation_view(g.workspace, conv, me))


@bp.get("/conversations/<uuid:cid>")
@protect()
def get_conversation(cid):
    conv, me = _conv(cid)
    return ok(svc.conversation_view(g.workspace, conv, me))


class ConversationPatch(Schema):
    title: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=300)


@bp.patch("/conversations/<uuid:cid>")
@protect()
def update_conversation(cid):
    conv, me = _conv(cid)
    if conv.kind != "group":
        raise bad_request("Only groups can be renamed.")
    if not svc.is_admin(conv, me):
        raise forbidden("Only the group's admins can change its name.")
    d = parse(ConversationPatch)
    raw = request.get_json(silent=True) or {}
    before = {"title": conv.title, "description": conv.description}
    if "title" in raw:
        if not d.title:
            raise bad_request("Give the group a name.")
        if d.title != conv.title:
            svc.system_message(conv, f"{g.user.name} renamed the group to “{d.title}”.", sender_id=g.user.id)
        conv.title = d.title
    if "description" in raw:
        conv.description = d.description
    b, a = audit.diff(before, {"title": conv.title, "description": conv.description})
    if a:
        _chat_audit("group_updated", conv, f"Changed the name or description of {_where(conv)}", before=b, after=a)
    db.session.commit()
    return ok(svc.conversation_view(g.workspace, conv, me))


class MembersIn(Schema):
    user_ids: list[uuid.UUID] = Field(min_length=1, max_length=svc.MAX_GROUP)


@bp.post("/conversations/<uuid:cid>/members")
@protect()
def add_members(cid):
    conv, me = _conv(cid)
    if conv.kind == "group" and not svc.is_admin(conv, me):
        raise forbidden("Only the group's admins can add people.")
    ids = parse(MembersIn).user_ids
    svc.add_members(conv, g.user, ids)
    _chat_audit("members_added", conv, f"Added {len(ids)} people to {_where(conv)}", after={"user_ids": ids})
    db.session.commit()
    return ok(svc.conversation_view(g.workspace, conv, me))


@bp.delete("/conversations/<uuid:cid>/members/<uuid:uid>")
@protect()
def remove_member(cid, uid):
    conv, me = _conv(cid)
    svc.remove_member(conv, g.user, me, uid)
    _chat_audit("member_left" if uid == g.user.id else "member_removed", conv,
                f"Left {_where(conv)}" if uid == g.user.id else f"Removed a member from {_where(conv)}", before={"user_id": uid})
    db.session.commit()
    return no_content()


class RoleIn(Schema):
    role: str = Field(pattern="^(admin|member)$")


@bp.post("/conversations/<uuid:cid>/members/<uuid:uid>/role")
@protect()
def member_role(cid, uid):
    conv, me = _conv(cid)
    if conv.kind == "direct" or not svc.is_admin(conv, me):
        raise forbidden("Only the group's admins can do that.")
    target = db.session.query(ChatMember).filter_by(conversation_id=conv.id, user_id=uid, left_at=None).one_or_none()
    if target is None:
        raise not_found("Member")
    old_role, target.role = target.role, parse(RoleIn).role
    if old_role != target.role:
        _chat_audit("member_role_changed", conv, f"Made a member {target.role} of {_where(conv)}", before={"user_id": uid, "role": old_role}, after={"user_id": uid, "role": target.role})
    db.session.commit()
    return ok(svc.conversation_view(g.workspace, conv, me))


class MuteIn(Schema):
    minutes: int | None = Field(default=None, ge=0, le=60 * 24 * 365 * 5)  # None or 0 = unmute


@bp.post("/conversations/<uuid:cid>/mute")
@protect()
def mute(cid):
    import datetime as dt

    _, me = _conv(cid)
    mins = parse(MuteIn).minutes
    me.muted_until = utcnow() + dt.timedelta(minutes=mins) if mins else None
    db.session.commit()
    return ok({"muted_until": me.muted_until.isoformat() if me.muted_until else None})


class StarIn(Schema):
    starred: bool


@bp.post("/conversations/<uuid:cid>/star")
@protect()
def star(cid):
    _, me = _conv(cid)
    me.starred = parse(StarIn).starred
    db.session.commit()
    return ok({"starred": me.starred})


@bp.post("/conversations/<uuid:cid>/read")
@protect()
def mark_read(cid):
    conv, me = _conv(cid)
    svc.mark_read(conv, me)
    db.session.commit()
    return ok({"last_read_at": me.last_read_at.isoformat()})


@bp.post("/conversations/<uuid:cid>/typing")
@protect()
@limiter.limit("60 per minute")
def typing(cid):
    _, me = _conv(cid)
    me.typing_at = utcnow()
    db.session.commit()
    return no_content()


# ---- messages -------------------------------------------------------------------------------------------------------------

@bp.get("/conversations/<uuid:cid>/messages")
@protect()
@limiter.limit("300 per minute")
def list_messages(cid):
    conv, me = _conv(cid)
    a = request.args
    around = _uuid(a["around"]) if a.get("around") else None
    rows, meta = svc.messages(conv, g.user.id, before=parse_date(a.get("before")), after=parse_date(a.get("after")), around=around,
                              limit=min(int(a.get("limit", svc.PAGE)), 100))
    meta.update(svc.live_meta(conv, g.user.id))
    if a.get("read") == "1":  # the person is looking at it
        svc.mark_read(conv, me)
    elif not me.delivered_at or (conv.last_message_at and me.delivered_at < conv.last_message_at):
        me.delivered_at = utcnow()
    svc.touch_seen(g.member)
    db.session.commit()
    return ok(rows, meta)


class CardIn(Schema):
    type: str
    id: uuid.UUID


class MessageIn(Schema):
    body: str | None = Field(default=None, max_length=svc.MAX_BODY)
    reply_to_id: uuid.UUID | None = None
    mentions: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    card: CardIn | None = None


def _where(conv: ChatConversation) -> str:
    """How an audit row names a chat: the group's name, or the kind of chat (no message text ever goes in the audit log)."""
    if conv.kind == "group":
        return f"group “{conv.title}”"
    return "a one-to-one chat" if conv.kind == "direct" else f"the {conv.record_type or 'record'} discussion"


def _chat_audit(action: str, conv: ChatConversation, summary: str, **kw) -> None:
    audit.record(f"chat.{action}", entity_type="chat_conversation", entity_id=conv.id, summary=summary, **kw)


def _send(conv: ChatConversation, d: MessageIn) -> ChatMessage:
    card = svc.build_card(d.card.type, d.card.id) if d.card else None
    return svc.post_message(conv, g.user, kind="card" if card else "text", body=d.body, card=card, reply_to_id=d.reply_to_id, mentions=d.mentions)


@bp.post("/conversations/<uuid:cid>/messages")
@protect()
@limiter.limit("600 per hour")
def send_message(cid):
    conv, _ = _conv(cid)
    m = _send(conv, parse(MessageIn))
    _chat_audit("message_sent", conv, f"Sent a message in {_where(conv)}", after={"message_id": m.id, "kind": m.kind})
    db.session.commit()
    return created(svc.message_views([m], g.user.id)[0])


class SendIn(MessageIn):
    user_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None


@bp.post("/send")
@protect()
@limiter.limit("600 per hour")
def send_to():
    """Send to a colleague (opens your one-to-one chat with them) or to a chat. Used by Share in team chat and by Mira."""
    d = parse(SendIn)
    if d.conversation_id:
        conv, _ = _conv(d.conversation_id)
    elif d.user_id:
        conv = svc.get_or_create_direct(g.workspace, g.user, d.user_id)
    else:
        raise bad_request("Who should it go to?")
    m = _send(conv, d)
    _chat_audit("message_sent", conv, f"Sent a message in {_where(conv)}", after={"message_id": m.id, "kind": m.kind})
    db.session.commit()
    return created({**svc.message_views([m], g.user.id)[0], "conversation_id": str(conv.id)})


def _save_upload(f) -> FileAsset:
    mime = (f.mimetype or "").split(";")[0].lower()
    allowed = current_app.config["ALLOWED_UPLOAD_MIME"] | svc.CHAT_MIME_EXTRA
    if mime not in allowed:
        raise ApiError(415, "unsupported_file_type", "That file type can't be shared. Send a photo, video, PDF, Office document, text file or audio.")
    f.stream.seek(0, 2)
    size = f.stream.tell()
    f.stream.seek(0)
    if size == 0:
        raise bad_request("That file is empty", "empty_file")
    from app.services.features import plan_limits
    from app.services.usage import current_usage

    limit_mb = plan_limits(g.workspace).get("storage_mb")
    if limit_mb is not None and current_usage(g.workspace)["storage_mb"] + size / (1024 * 1024) > limit_mb:
        raise ApiError(402, "plan_limit_reached", f"Your plan includes {limit_mb} MB of storage. Upgrade to share more files.", {"limit": "storage_mb"})
    safe = "".join(ch for ch in (f.filename or "file") if ch.isalnum() or ch in " ._-()")[:200] or "file"
    key = storage.new_key(g.workspace.id, safe)
    storage.get_storage().put(key, f.stream, mime)
    fa = FileAsset(workspace_id=g.workspace.id, filename=safe, storage_key=key, mime_type=mime, size_bytes=size, uploaded_by=g.user.id, doc_kind="team_chat")
    db.session.add(fa)
    db.session.flush()
    return fa


@bp.post("/conversations/<uuid:cid>/files")
@protect()
@limiter.limit("200 per hour")
def send_file(cid):
    """A photo, video, document or voice note. `voice=1` marks a recorded voice note (with `seconds`)."""
    conv, _ = _conv(cid)
    f = request.files.get("file")
    if f is None or not f.filename:
        raise bad_request("Choose a file to send", "no_file")
    voice = request.form.get("voice") == "1"
    fa = _save_upload(f)
    try:
        seconds = max(0, min(int(float(request.form.get("seconds") or 0)), 3600))
    except ValueError:
        seconds = 0
    att = {"file_id": str(fa.id), "name": fa.filename, "mime": fa.mime_type, "size": fa.size_bytes, "voice": voice, "seconds": seconds or None}
    reply = _uuid(request.form["reply_to_id"]) if request.form.get("reply_to_id") else None
    mentions = [x for x in (request.form.get("mentions") or "").split(",") if x]
    m = svc.post_message(conv, g.user, kind="voice" if voice else "file", body=request.form.get("body"), attachments=[att], reply_to_id=reply, mentions=mentions)
    _chat_audit("voice_note_sent" if voice else "file_sent", conv, f"Sent {'a voice note' if voice else f'file {fa.filename}'} in {_where(conv)}",
                after={"message_id": m.id, "file_id": fa.id})
    db.session.commit()
    return created(svc.message_views([m], g.user.id)[0])


@bp.get("/files/<uuid:fid>")
@protect()
@limiter.limit("600 per minute")
def file(fid):
    """A file shared in a chat, for the chat's members only. `?download=1` saves it instead of showing it."""
    fa = db.session.query(FileAsset).filter(FileAsset.id == fid, FileAsset.workspace_id == g.workspace.id, FileAsset.deleted_at.is_(None),
                                            FileAsset.doc_kind == "team_chat").one_or_none()
    if fa is None:
        raise not_found("File")
    msg = (db.session.query(ChatMessage.conversation_id).join(ChatMember, ChatMember.conversation_id == ChatMessage.conversation_id)
           .filter(ChatMessage.workspace_id == g.workspace.id, ChatMessage.attachments.contains([{"file_id": str(fid)}]), ChatMember.user_id == g.user.id,
                   ChatMember.left_at.is_(None), ChatMessage.deleted_at.is_(None)).first())
    if msg is None:
        raise not_found("File")
    try:
        content = storage.get_storage().read(fa.storage_key)
    except storage.MissingFile:
        raise ApiError(404, "file_lost", "This file is no longer on the server.")
    download = request.args.get("download") == "1" or not fa.mime_type.startswith(("image/", "video/", "audio/"))
    resp = Response(content, mimetype=fa.mime_type)
    resp.make_conditional(request, accept_ranges=True, complete_length=len(content))  # lets a player jump to any point of a recording
    ascii_name = fa.filename.encode("ascii", "ignore").decode() or "chat-file"
    resp.headers["Content-Disposition"] = f'{"attachment" if download else "inline"}; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(fa.filename)}'
    resp.headers["Content-Security-Policy"] = "sandbox"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


class EditIn(Schema):
    body: str = Field(max_length=svc.MAX_BODY)


class CabinIn(Schema):
    user_id: uuid.UUID
    note: str | None = Field(default=None, max_length=200)


@bp.post("/cabin")
@protect()
@limiter.limit("30 per hour")
def call_to_cabin():
    """Owner or manager: ask a colleague to come to your cabin. They get a pop-up with a sound, and a push on their phone."""
    d = parse(CabinIn)
    m = svc.call_to_cabin(g.workspace, g.user, d.user_id, d.note)
    audit.record("chat.cabin_call", entity_type="user", entity_id=d.user_id, summary="Called a colleague to the cabin")
    db.session.commit()
    return created(svc.message_views([m], g.user.id)[0])


class CabinAnswerIn(Schema):
    answer: str = Field(pattern="^(coming|soon|busy)$")


@bp.post("/cabin/<uuid:mid>/answer")
@protect(allow_restricted=True)
def answer_cabin(mid):
    m, conv, _ = _msg(mid)
    reply = svc.answer_cabin(m, conv, g.user, parse(CabinAnswerIn).answer)
    db.session.commit()
    return ok(svc.message_views([reply], g.user.id)[0])


@bp.get("/messages/<uuid:mid>/receipts")
@protect()
def message_receipts(mid):
    """Message info: who read your message and when, who has it but hasn't read it, and who hasn't got it yet."""
    m, conv, _ = _msg(mid)
    if m.sender_id != g.user.id:
        raise forbidden("Only the person who sent a message can see who read it.")
    return ok(svc.receipts(m, conv))


@bp.patch("/messages/<uuid:mid>")
@protect()
def edit_message(mid):
    m, conv, _ = _msg(mid)
    svc.edit_message(m, g.user.id, parse(EditIn).body)
    _chat_audit("message_edited", conv, f"Edited a message in {_where(conv)}", after={"message_id": m.id})
    db.session.commit()
    return ok(svc.message_views([m], g.user.id)[0])


@bp.delete("/messages/<uuid:mid>")
@protect()
def delete_message(mid):
    m, conv, me = _msg(mid)
    had_files = [a.get("name") for a in (m.attachments or []) if isinstance(a, dict)]
    svc.delete_message(conv, me, m)
    _chat_audit("message_deleted", conv, f"Deleted {'a file' if had_files else 'a message'} in {_where(conv)}"
                + ("" if m.sender_id == g.user.id else " (sent by someone else)"), before={"message_id": m.id, "sender_id": m.sender_id, "files": had_files or None})
    db.session.commit()
    return no_content()


class ReactIn(Schema):
    emoji: str = Field(min_length=1, max_length=16)


@bp.post("/messages/<uuid:mid>/react")
@protect()
@limiter.limit("300 per hour")
def react(mid):
    m, _, _ = _msg(mid)
    svc.toggle_reaction(m, g.user.id, parse(ReactIn).emoji)
    db.session.commit()
    return ok(svc.message_views([m], g.user.id)[0])


@bp.post("/messages/<uuid:mid>/pin")
@protect()
def pin(mid):
    m, conv, _ = _msg(mid)
    if m.deleted_at or m.kind == "system":
        raise bad_request("That message can't be pinned.")
    on = (request.get_json(silent=True) or {}).get("pinned", True)
    if on and not m.pinned_at:
        m.pinned_at, m.pinned_by = utcnow(), g.user.id
        svc.system_message(conv, f"{g.user.name} pinned a message.", sender_id=g.user.id, data={"pinned": str(m.id)})
    elif not on:
        m.pinned_at = m.pinned_by = None
    _chat_audit("message_pinned" if on else "message_unpinned", conv, f"{'Pinned' if on else 'Unpinned'} a message in {_where(conv)}", after={"message_id": m.id})
    db.session.commit()
    return ok(svc.message_views([m], g.user.id)[0])


class ToNoteIn(Schema):
    record_type: str | None = Field(default=None, pattern="^(lead|contact|deal)$")
    record_id: uuid.UUID | None = None


@bp.post("/messages/<uuid:mid>/to-note")
@protect("notes.create")
def to_note(mid):
    """Keep a chat message on a lead, client or deal as a note (with who said it), so it shows on that record's timeline."""
    from app.services import activities

    m, conv, _ = _msg(mid)
    if m.deleted_at or not (m.body or m.card):
        raise bad_request("That message has nothing to save.")
    d = parse(ToNoteIn, request.get_json(silent=True) or {})
    rtype, rid = d.record_type, d.record_id
    if not rid:
        if m.card and m.card.get("type") in ("lead", "contact", "deal"):
            rtype, rid = m.card["type"], _uuid(m.card["id"])
        elif conv.record_type in ("lead", "contact", "deal"):
            rtype, rid = conv.record_type, conv.record_id
    if not rid or rtype not in ("lead", "contact", "deal"):
        raise bad_request("Which lead, client or deal should the note go on?", "no_record")
    model = {"lead": Lead, "contact": Contact, "deal": Deal}[rtype]
    row = db.session.query(model).filter(model.id == rid, model.workspace_id == g.workspace.id, model.deleted_at.is_(None)).one_or_none()
    if row is None:
        raise not_found("Record")
    if rtype == "lead":
        lead_visibility.ensure_visible(row.id)
    who = svc.users([m.sender_id]).get(m.sender_id, {}).get("name", "Team chat") if m.sender_id else "Team chat"
    body = f"From team chat, {who}: {m.body or m.card.get('title')}"
    n = Note(workspace_id=g.workspace.id, body=body[:10000], author_id=g.user.id, **{f"{rtype}_id": row.id})
    db.session.add(n)
    db.session.flush()
    activities.log_activity("note", "Note added from team chat", body=body[:500], **{f"{rtype}_id": row.id}, data={"note_id": str(n.id), "chat_message_id": str(m.id)})
    _chat_audit("message_saved_as_note", conv, f"Saved a chat message as a note on a {rtype}", after={"message_id": m.id, "note_id": n.id, f"{rtype}_id": row.id})
    db.session.commit()
    return created({"note_id": str(n.id), "record_type": rtype, "record_id": str(row.id), "url": svc.record_url(rtype, row.id)})


@bp.get("/search")
@protect()
@limiter.limit("120 per minute")
def search():
    cid = _uuid(request.args["conversation_id"]) if request.args.get("conversation_id") else None
    if cid:
        _conv(cid)
    return ok(svc.search(g.workspace, g.user.id, request.args.get("q", ""), cid))


class CardPreviewIn(Schema):
    type: str
    id: uuid.UUID


@bp.post("/card-preview")
@protect()
def card_preview():
    d = parse(CardPreviewIn)
    return ok(svc.build_card(d.type, d.id))


# ---- calls ----------------------------------------------------------------------------------------------------------------

class CallIn(Schema):
    media: str = Field(default="audio", pattern="^(audio|video)$")


@bp.post("/conversations/<uuid:cid>/calls")
@protect()
@limiter.limit("60 per hour")
def start_call(cid):
    conv, _ = _conv(cid)
    call = svc.start_call(g.workspace, conv, g.user, parse(CallIn, request.get_json(silent=True) or {}).media)
    _chat_audit("call_started", conv, f"Started {'a video' if call.media == 'video' else 'an audio'} call in {_where(conv)}", after={"call_id": call.id})
    db.session.commit()
    return created(svc.call_view(call, g.user.id))


@bp.get("/calls")
@protect()
def calls():
    return ok(svc.call_history(g.workspace.id, g.user.id, min(int(request.args.get("limit", 50)), 100)))


@bp.get("/calls/<uuid:call_id>")
@protect()
def get_call(call_id):
    """The call's details: who was in it, how long, its recordings, and its AI notes. `?details=1` adds the recordings and
    whether a transcript exists (for the call details window)."""
    call, conv, me = _call(call_id)
    svc.expire(call)
    db.session.commit()
    v = svc.call_view(call, g.user.id)
    if request.args.get("details") == "1":
        v.update(recordings=svc.call_recordings(call), has_transcript=bool(call.transcript), conversation_title=conv.title if conv.kind != "direct" else None,
                 incoming=call.started_by != g.user.id)
    return ok(v)


@bp.post("/calls/<uuid:call_id>/join")
@protect()
def join_call(call_id):
    call, _, _ = _call(call_id)
    svc.expire(call)
    svc.join(call, g.user)
    db.session.commit()
    return ok(svc.call_view(call, g.user.id))


@bp.post("/calls/<uuid:call_id>/decline")
@protect()
def decline_call(call_id):
    call, _, _ = _call(call_id)
    svc.decline(call, g.user)
    db.session.commit()
    return ok(svc.call_view(call, g.user.id))


@bp.post("/calls/<uuid:call_id>/leave")
@protect()
def leave_call(call_id):
    call, _, _ = _call(call_id)
    svc.leave(call, g.user)
    db.session.commit()
    return ok(svc.call_view(call, g.user.id))


class SignalIn(Schema):
    to: uuid.UUID
    kind: str = Field(max_length=12)
    payload: dict = Field(default_factory=dict)


@bp.post("/calls/<uuid:call_id>/signal")
@protect()
@limiter.limit("3000 per hour")
def signal(call_id):
    call, _, _ = _call(call_id)
    d = parse(SignalIn)
    svc.send_signal(call, g.user.id, d.to, d.kind, d.payload)
    db.session.commit()
    return no_content()


@bp.get("/calls/<uuid:call_id>/signals")
@protect()
@limiter.limit("600 per minute")
def signals(call_id):
    """Connection messages for this person, plus the call's state. Also tells the server they're still in the call."""
    call, _, _ = _call(call_id)
    a = request.args
    flag = lambda k: None if a.get(k) is None else a.get(k) == "1"  # noqa: E731
    svc.heartbeat(call, g.user.id, muted=flag("muted"), video=flag("video"), screen=flag("screen"), hand=flag("hand"))
    svc.expire(call)
    out = svc.take_signals(call, g.user.id, int(a.get("after", 0) or 0))
    db.session.commit()
    return ok({"signals": out, "call": svc.call_view(call, g.user.id)})


@bp.post("/calls/<uuid:call_id>/recording/start")
@protect()
def start_recording(call_id):
    """Everyone in the call sees a red Recording sign from now on, and the chat says who started it."""
    call, conv, _ = _call(call_id)
    if call.status != "live" or (call.participants or {}).get(str(g.user.id), {}).get("state") != "joined":
        raise bad_request("Recording starts once the call is answered.", "call_not_live")
    if call.recording_by and call.recording_by != g.user.id:
        raise ApiError(409, "already_recording", "Someone else is already recording this call.")
    call.recording_by, call.recording_started_at = g.user.id, utcnow()
    svc.system_message(conv, f"{g.user.name} started recording this call.", sender_id=g.user.id, data={"call_id": str(call.id), "recording": True})
    _chat_audit("recording_started", conv, f"Started recording a call in {_where(conv)}", after={"call_id": call.id})
    db.session.commit()
    return ok(svc.call_view(call, g.user.id))


@bp.post("/calls/<uuid:call_id>/recording/stop")
@protect()
def stop_recording(call_id):
    call, conv, _ = _call(call_id)
    if call.recording_by == g.user.id:
        call.recording_by = None
        _chat_audit("recording_stopped", conv, f"Stopped recording a call in {_where(conv)}", after={"call_id": call.id})
    db.session.commit()
    return ok(svc.call_view(call, g.user.id))


@bp.post("/calls/<uuid:call_id>/recording")
@protect()
@limiter.limit("30 per hour")
def upload_recording(call_id):
    """The recording the browser made (the whole call window: everyone's tiles, names and who is talking, with the sound),
    posted into the chat. An `audio` part, the sound alone, is kept for the AI notes. `summarize=1` also starts the notes."""
    request.max_content_length = current_app.config["CHAT_RECORDING_MAX_MB"] * 1024 * 1024  # video is bigger than a normal upload
    call, conv, _ = _call(call_id)
    f = request.files.get("file")
    if f is None:
        raise bad_request("Attach the recording.", "no_file")
    if (call.participants or {}).get(str(g.user.id), {}).get("state") not in ("joined", "left"):
        raise forbidden("Only people in the call can add its recording.")
    fa = _save_upload(f)
    sound = _save_upload(request.files["audio"]) if request.files.get("audio") else None
    try:
        seconds = max(0, min(int(float(request.form.get("seconds") or 0)), 6 * 3600))
    except ValueError:
        seconds = 0
    call.recording_file_id = fa.id
    if call.recording_by == g.user.id:
        call.recording_by = None
    att = {"file_id": str(fa.id), "name": fa.filename, "mime": fa.mime_type, "size": fa.size_bytes, "voice": False, "seconds": seconds or None, "recording": True}
    atts = [att] + ([{"file_id": str(sound.id), "name": sound.filename, "mime": sound.mime_type, "size": sound.size_bytes, "hidden": True}] if sound else [])
    m = svc.post_message(conv, g.user, kind="file", body=None, attachments=atts,
                         data={"call_id": str(call.id), "recording": True, "audio_file_id": str(sound.id) if sound else None}, notify=False)
    audit.record("chat.call_recorded", entity_type="chat_call", entity_id=call.id, summary="Recorded a team call")
    if request.form.get("summarize") == "1" and call_insights.can_hear() and has_permission(g.permissions, "ai.use"):
        _start_summary(call, conv, sound or fa)
    db.session.commit()
    return created({"call": svc.call_view(call, g.user.id), "message": svc.message_views([m], g.user.id)[0]})


def _sound_of(call: ChatCall) -> FileAsset | None:
    """The file AI listens to: the sound-only copy saved next to a video recording, or the recording itself."""
    m = (db.session.query(ChatMessage).filter(ChatMessage.conversation_id == call.conversation_id,
                                              ChatMessage.attachments.contains([{"file_id": str(call.recording_file_id)}]))
         .order_by(ChatMessage.created_at.desc()).first())
    fid = (m.data or {}).get("audio_file_id") if m else None
    fa = db.session.get(FileAsset, uuid.UUID(fid)) if fid else None
    if fa is None or fa.deleted_at:
        fa = db.session.get(FileAsset, call.recording_file_id)
    return None if fa is None or fa.deleted_at else fa


def _start_summary(call: ChatCall, conv: ChatConversation, fa: FileAsset) -> None:
    call.summary = call_insights.working(g.user.id)
    call_id, conv_id, fid, uid = call.id, conv.id, fa.id, g.user.id

    def job():
        c = db.session.get(ChatCall, call_id)
        f = db.session.get(FileAsset, fid)
        try:
            audio = storage.get_storage().read(f.storage_key)
            text = call_insights.transcribe(audio, f.filename, f.mime_type)
            names = [p["name"] for p in svc.call_view(c, uid)["participants"]]
            res = call_insights.summarize(text, what="call between colleagues", other="people", context={"people_on_the_call": names})
            c.transcript = text
            c.summary = call_insights.done(res, uid)
            conv_ = db.session.get(ChatConversation, conv_id)
            svc.post_message(conv_, None, kind="ai", body="AI notes from the call", data={"call_id": str(call_id), "summary": res}, notify=False)
        except Exception as e:  # noqa: BLE001  (shown on the call's card; the person can try again)
            c.summary = call_insights.failed(call_insights.describe_error(e))
        db.session.flush()

    call_insights.run_later(job)


@bp.post("/calls/<uuid:call_id>/summary")
@protect("ai.use", feature="ai_assistant")
@limiter.limit("20 per hour")
def summarize_call(call_id):
    call, conv, _ = _call(call_id)
    if not call.recording_file_id:
        raise bad_request("Record the call first: AI notes are made from the recording.", "no_recording")
    if not call_insights.stale(call.summary):
        return ok(svc.call_view(call, g.user.id))
    call_insights.need_hearing()
    fa = _sound_of(call)
    if fa is None:
        raise not_found("Recording")
    _start_summary(call, conv, fa)
    db.session.commit()
    return ok(svc.call_view(call, g.user.id))


@bp.get("/calls/<uuid:call_id>/transcript")
@protect("ai.use")
def call_transcript(call_id):
    call, _, _ = _call(call_id)
    return ok({"transcript": call.transcript})


# ---- AI in the chat ---------------------------------------------------------------------------------------------------------

@bp.post("/conversations/<uuid:cid>/catch-up")
@protect("ai.use", feature="ai_assistant")
@limiter.limit("30 per hour")
def catch_up(cid):
    """A short summary of what was said (the unread part, or the last 80 messages), only for the person asking."""
    from app.services.ai import assistant

    conv, me = _conv(cid)
    since = me.last_read_at
    q = db.session.query(ChatMessage).filter(ChatMessage.conversation_id == conv.id, ChatMessage.deleted_at.is_(None), ChatMessage.kind != "system")
    rows = q.filter(ChatMessage.created_at > since).order_by(ChatMessage.created_at).limit(200).all() if since else []
    scope = "unread"
    if len(rows) < 3:
        rows = list(reversed(q.order_by(ChatMessage.created_at.desc()).limit(80).all()))
        scope = "recent"
    if not rows:
        raise bad_request("There's nothing to catch up on yet.", "empty")
    names = svc.users({r.sender_id for r in rows})
    lines = [f"{names.get(r.sender_id, {}).get('name', 'CRM')}: {svc._preview(r)}" + (f" [shared {r.card.get('label')}: {r.card.get('title')}]" if r.card and r.body else "")
             for r in rows]
    text = "\n".join(lines)[-12000:]
    fb = {"summary": " / ".join(lines[-4:])[:600], "action_items": [], "questions": []}
    data = assistant.structured("chat_catch_up", "Summarise this team chat for a colleague who was away, in 2-5 short lines. Return JSON: summary, "
                                "action_items (list of {text, owner}), questions (open questions still waiting for an answer, up to 4).\n\nChat:\n" + text,
                                {"fallback": fb}, "chat_catch_up")
    db.session.commit()
    items = [a if isinstance(a, dict) else {"text": str(a)} for a in (data.get("action_items") or [])][:8]
    return ok({"scope": scope, "count": len(rows), "summary": str(data.get("summary") or fb["summary"])[:1500],
               "action_items": [{"text": str(a.get("text", ""))[:240], "owner": a.get("owner")} for a in items if a.get("text")],
               "questions": [str(x)[:240] for x in (data.get("questions") or [])][:4]})


@bp.post("/messages/<uuid:mid>/smart-replies")
@protect("ai.use", feature="ai_assistant")
@limiter.limit("60 per hour")
def smart_replies(mid):
    """Three short replies to a colleague's message, in the language they wrote in."""
    from app.services.ai import assistant

    m, conv, _ = _msg(mid)
    earlier = list(reversed(db.session.query(ChatMessage).filter(ChatMessage.conversation_id == conv.id, ChatMessage.created_at <= m.created_at,
                                                                 ChatMessage.deleted_at.is_(None)).order_by(ChatMessage.created_at.desc()).limit(8).all()))
    names = svc.users({r.sender_id for r in earlier})
    convo = "\n".join(f"{'Me' if r.sender_id == g.user.id else names.get(r.sender_id, {}).get('name', 'CRM')}: {svc._preview(r)}" for r in earlier)
    fb = {"replies": ["Okay, on it 👍", "Thanks!", "Can we talk in 10 minutes?"]}
    data = assistant.structured("chat_replies", "Suggest 3 short, friendly replies (under 12 words each) I could send to the last message in this team chat, "
                                "in the same language and tone (English, Hindi or Hinglish). Return JSON: replies (list of strings).\n\n" + convo[-4000:],
                                {"fallback": fb}, "chat_replies")
    db.session.commit()
    replies = [str(x)[:160] for x in (data.get("replies") or fb["replies"]) if str(x).strip()][:3]
    return ok({"replies": replies or fb["replies"]})

"""Mira and Team chat: read what colleagues wrote, and (after Approve) send a colleague or group a message, optionally with a
lead, client or deal attached as a card. Same rules as actions.py: sending is a proposal the browser runs as the person."""
from __future__ import annotations

from flask import g
from sqlalchemy import func

from app.extensions import db
from app.models import ChatConversation, ChatMember, ChatMessage, User
from app.services import team_chat as chat
from app.services.ai.actions import ActionError, _add, change, find_member, proposal, record_ref


def _find_conversation(ref: str) -> ChatConversation:
    """A colleague's name (their one-to-one chat) or a group's or discussion's name."""
    s = str(ref or "").strip()
    if not s:
        raise ActionError("Which chat: a colleague's name or a group's name?")
    mine = (db.session.query(ChatConversation).join(ChatMember, ChatMember.conversation_id == ChatConversation.id)
            .filter(ChatConversation.workspace_id == g.workspace.id, ChatMember.user_id == g.user.id, ChatMember.left_at.is_(None)))
    groups = mine.filter(ChatConversation.kind != "direct", func.lower(ChatConversation.title).like(f"%{s.lower()}%")).limit(6).all()
    if len(groups) == 1:
        return groups[0]
    try:
        person = find_member(s)
    except ActionError:
        person = None
    if person is not None and person.id != g.user.id:
        conv = mine.filter(ChatConversation.direct_key == chat.direct_key(g.user.id, person.id)).one_or_none()
        if conv is None:
            raise ActionError(f"You haven't chatted with {person.name} yet.")
        return conv
    if len(groups) > 1:
        raise ActionError("Several chats match: " + ", ".join(c.title or "Group" for c in groups) + ". Which one?")
    raise ActionError(f"I couldn't find a chat called “{s}”.")


def read_team_chat(chat_with: str | None = None, unread_only: bool = False, limit: int = 20) -> dict:
    """Without `chat_with`: the person's chats with unread counts. With it: the latest messages in that chat."""
    if not chat_with:
        rows = chat.list_conversations(g.workspace, g.user)
        if unread_only:
            rows = [r for r in rows if r["unread"]]
        return {"chats": [{"title": r["title"], "kind": r["kind"], "unread": r["unread"], "last": r["last_preview"], "last_from": r["last_sender"],
                           "at": r["last_message_at"], "url": f"/app/chat/{r['id']}"} for r in rows[:15]],
                "unread_total": sum(r["unread"] for r in rows)}
    try:
        conv = _find_conversation(chat_with)
    except ActionError as e:
        return {"error": str(e)}
    _, me = chat.membership(conv.id, g.user.id)
    q = db.session.query(ChatMessage).filter(ChatMessage.conversation_id == conv.id, ChatMessage.deleted_at.is_(None))
    if unread_only and me.last_read_at:
        q = q.filter(ChatMessage.created_at > me.last_read_at)
    rows = list(reversed(q.order_by(ChatMessage.created_at.desc()).limit(max(1, min(int(limit or 20), 50))).all()))
    names = chat.users({r.sender_id for r in rows})
    title = chat.conversation_view(g.workspace, conv, me)["title"]
    return {"chat": title, "url": f"/app/chat/{conv.id}",
            "messages": [{"from": "me" if r.sender_id == g.user.id else names.get(r.sender_id, {}).get("name", "CRM"), "text": chat._preview(r),
                          "card": r.card.get("title") if r.card else None, "at": r.created_at.isoformat()} for r in rows]}


SPEC_READ = {"name": "read_team_chat", "description": "Team chat with colleagues (not clients). Without chat_with: the person's chats and unread counts. "
                                                     "With chat_with (a colleague's or group's name): the latest messages there.",
             "input_schema": {"type": "object", "properties": {"chat_with": {"type": "string"}, "unread_only": {"type": "boolean"}, "limit": {"type": "integer"}}}}


def propose_send_team_message(to: str, message: str, record: dict | str | None = None) -> dict:
    """Send a colleague (their one-to-one chat) or a group a message in Team chat, optionally with a lead, client or deal attached."""
    text = str(message or "").strip()
    if not text:
        raise ActionError("What should the message say?")
    body: dict = {"body": "{{message}}"}
    try:
        person = find_member(to)
    except ActionError:
        person = None
    if person is not None and person.id != g.user.id:
        body["user_id"] = str(person.id)
        to_label = person.name
    else:
        conv = _find_conversation(to)
        body["conversation_id"] = str(conv.id)
        to_label = conv.title or "the chat"
    rows = [change("to", "To", None, to_label, input="readonly"), change("message", "Message", None, text, input="textarea")]
    rec = None
    if record:
        fk, row = record_ref(record)
        if row is not None:
            body["card"] = {"type": fk[:-3], "id": str(row.id)}
            rows.append(change("record", "Attached", None, row.name, input="readonly"))
            rec = {"type": fk[:-3], "id": str(row.id), "name": row.name}
    return _add(proposal("send_team_message", f"Message {to_label} in Team chat", record=rec, changes=rows,
                         ops=[{"method": "POST", "path": "/api/v1/chat/send", "body": body}],
                         undo=[{"method": "DELETE", "path": "/api/v1/chat/messages/{{result.0.id}}"}],
                         description="Goes to your colleague in Team chat (not to a client)."))


PROPOSERS = {"propose_send_team_message": propose_send_team_message}
SPECS = [
    {"name": "propose_send_team_message", "description": "Prepare a Team chat message to a colleague or a group (internal, never to a client), optionally with a lead, client or deal attached as a card.",
     "input_schema": {"type": "object", "properties": {"to": {"type": "string", "description": "Colleague's name or a group's name"}, "message": {"type": "string"},
                                                       "record": {"type": "object", "properties": {"type": {"type": "string", "enum": ["lead", "contact", "deal"]},
                                                                                                   "id": {"type": "string"}, "name": {"type": "string"}}}},
                      "required": ["to", "message"]}},
]

__all__ = ["read_team_chat", "propose_send_team_message", "PROPOSERS", "SPECS", "SPEC_READ", "User"]

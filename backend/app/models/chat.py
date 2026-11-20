"""Team chat: colleagues talking to each other inside the CRM (not to clients; that is WhatsApp).

- A conversation is a one-to-one chat (`direct`), a named group (`group`), or a room about one record (`record`: a lead,
  client, deal, project or flat, opened with "Discuss with team").
- Members carry their own read marker, mute and typing time, so unread counts and "typing…" need no extra tables.
- Calls between colleagues run browser to browser (WebRTC). The server only keeps the call's state and passes the
  connection messages (offer, answer, network candidates) between the browsers through `chat_signals`.
"""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import ARRAY, BigInteger, Boolean, DateTime, ForeignKey, Identity, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import Base
from app.models.base import Serializable, Tenant, Timestamps, UUIDPk


class ChatConversation(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "chat_conversations"

    kind: Mapped[str] = mapped_column(String(10), default="group")  # direct|group|record
    title: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(300))
    # one-to-one chats: the two user ids, smaller first, so the same pair always finds the same chat
    direct_key: Mapped[str | None] = mapped_column(String(80))
    # "Discuss with team" rooms: the record they are about
    record_type: Mapped[str | None] = mapped_column(String(10))  # lead|contact|deal|project|unit
    record_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    last_message_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_preview: Mapped[str | None] = mapped_column(String(200))
    last_sender_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


Index("uq_chat_direct", ChatConversation.workspace_id, ChatConversation.direct_key, unique=True, postgresql_where=text("direct_key IS NOT NULL"))
Index("uq_chat_record", ChatConversation.workspace_id, ChatConversation.record_type, ChatConversation.record_id, unique=True,
      postgresql_where=text("record_id IS NOT NULL"))


class ChatMember(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "chat_members"
    __table_args__ = (UniqueConstraint("conversation_id", "user_id", name="uq_chat_member"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_conversations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="member", server_default="member")  # member|admin
    last_read_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    muted_until: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    starred: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))  # kept at the top of their list
    typing_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    left_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # when their CRM last fetched their chats: messages sent before this reached them (the second grey tick)
    delivered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class ChatMessage(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "chat_messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_conversations.id", ondelete="CASCADE"))
    sender_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))  # None = the CRM itself
    kind: Mapped[str] = mapped_column(String(10), default="text")  # text|file|voice|card|system|call|ai
    body: Mapped[str | None] = mapped_column(Text)
    # [{"file_id", "name", "mime", "size", "voice": bool, "seconds"}]; the bytes are a FileAsset with doc_kind "team_chat"
    attachments: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    # a shared lead, client, deal, project or flat: {"type", "id", "title", "subtitle", "lines": [[label, value]], "url"}
    card: Mapped[dict | None] = mapped_column(JSONB)
    reply_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("chat_messages.id", ondelete="SET NULL"))
    mentions: Mapped[list[str]] = mapped_column(ARRAY(String), default=list, server_default=text("'{}'"))
    reactions: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # {"👍": [user ids]}
    pinned_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    pinned_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    edited_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))  # call id, AI summary, hand-over...


Index("ix_chat_messages_conv_created", ChatMessage.conversation_id, ChatMessage.created_at)
Index("ix_chat_messages_conv_updated", ChatMessage.conversation_id, ChatMessage.updated_at)


class ChatCall(Base, UUIDPk, Timestamps, Tenant, Serializable):
    __tablename__ = "chat_calls"

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_conversations.id", ondelete="CASCADE"), index=True)
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    media: Mapped[str] = mapped_column(String(5), default="audio")  # audio|video
    status: Mapped[str] = mapped_column(String(10), default="ringing", index=True)  # ringing|live|ended|missed
    answered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # {user_id: {"state": invited|joined|left|declined|missed, "at", "muted", "video", "seen"}}
    participants: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    recording_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    recording_started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    recording_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("files.id", ondelete="SET NULL"))
    transcript: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict | None] = mapped_column(JSONB)
    message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the call's line in the chat


class ChatSignal(Base, Tenant):
    """One connection message from one browser in a call to another. Read once by `seq`, deleted when the call ends."""

    __tablename__ = "chat_signals"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_calls.id", ondelete="CASCADE"))
    from_user: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    to_user: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(12))  # offer|answer|ice|bye
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


Index("ix_chat_signals_call_to", ChatSignal.call_id, ChatSignal.to_user, ChatSignal.seq)

class ChatReceipt(Base, Tenant):
    """When one person read one message (shown to its sender in "Message info"). Written once, when they open the chat."""

    __tablename__ = "chat_receipts"

    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


__all__ = ["ChatConversation", "ChatMember", "ChatMessage", "ChatCall", "ChatSignal", "ChatReceipt"]

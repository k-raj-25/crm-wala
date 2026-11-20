"""Team chat between colleagues (one-to-one, groups and rooms about a record), calls between colleagues, and meeting recordings.

Revision ID: 0027_team_chat
Revises: 0026_whatsapp_flow_followups
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0027_team_chat"
down_revision = "0026_whatsapp_flow_followups"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)
TABLES = ("chat_conversations", "chat_members", "chat_messages", "chat_calls", "chat_signals")


def _id() -> sa.Column:
    return sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _ws() -> sa.Column:
    return sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)


def _times() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "chat_conversations", _id(), _ws(),
        sa.Column("kind", sa.String(10), nullable=False, server_default="group"),
        sa.Column("title", sa.String(120)),
        sa.Column("description", sa.String(300)),
        sa.Column("direct_key", sa.String(80)),
        sa.Column("record_type", sa.String(10)),
        sa.Column("record_id", pg.UUID(as_uuid=True)),
        sa.Column("created_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("last_message_at", sa.DateTime(timezone=True), index=True),
        sa.Column("last_preview", sa.String(200)),
        sa.Column("last_sender_id", pg.UUID(as_uuid=True)),
        *_times(),
    )
    op.create_index("uq_chat_direct", "chat_conversations", ["workspace_id", "direct_key"], unique=True, postgresql_where=sa.text("direct_key IS NOT NULL"))
    op.create_index("uq_chat_record", "chat_conversations", ["workspace_id", "record_type", "record_id"], unique=True,
                    postgresql_where=sa.text("record_id IS NOT NULL"))
    op.create_table(
        "chat_members", _id(), _ws(),
        sa.Column("conversation_id", pg.UUID(as_uuid=True), sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("role", sa.String(10), nullable=False, server_default="member"),
        sa.Column("last_read_at", sa.DateTime(timezone=True)),
        sa.Column("muted_until", sa.DateTime(timezone=True)),
        sa.Column("starred", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("typing_at", sa.DateTime(timezone=True)),
        sa.Column("left_at", sa.DateTime(timezone=True)),
        *_times(),
        sa.UniqueConstraint("conversation_id", "user_id", name="uq_chat_member"),
    )
    op.create_table(
        "chat_messages", _id(), _ws(),
        sa.Column("conversation_id", pg.UUID(as_uuid=True), sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sender_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(10), nullable=False, server_default="text"),
        sa.Column("body", sa.Text()),
        sa.Column("attachments", pg.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("card", pg.JSONB()),
        sa.Column("reply_to_id", pg.UUID(as_uuid=True), sa.ForeignKey("chat_messages.id", ondelete="SET NULL")),
        sa.Column("mentions", pg.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("reactions", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("pinned_at", sa.DateTime(timezone=True)),
        sa.Column("pinned_by", pg.UUID(as_uuid=True)),
        sa.Column("edited_at", sa.DateTime(timezone=True)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("data", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *_times(),
    )
    op.create_index("ix_chat_messages_conv_created", "chat_messages", ["conversation_id", "created_at"])
    op.create_index("ix_chat_messages_conv_updated", "chat_messages", ["conversation_id", "updated_at"])
    op.create_table(
        "chat_calls", _id(), _ws(),
        sa.Column("conversation_id", pg.UUID(as_uuid=True), sa.ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("started_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("media", sa.String(5), nullable=False, server_default="audio"),
        sa.Column("status", sa.String(10), nullable=False, server_default="ringing", index=True),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("participants", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("recording_by", pg.UUID(as_uuid=True)),
        sa.Column("recording_started_at", sa.DateTime(timezone=True)),
        sa.Column("recording_file_id", pg.UUID(as_uuid=True), sa.ForeignKey("files.id", ondelete="SET NULL")),
        sa.Column("transcript", sa.Text()),
        sa.Column("summary", pg.JSONB()),
        sa.Column("message_id", pg.UUID(as_uuid=True)),
        *_times(),
    )
    op.create_table(
        "chat_signals",
        sa.Column("seq", sa.BigInteger(), sa.Identity(), primary_key=True),
        _ws(),
        sa.Column("call_id", pg.UUID(as_uuid=True), sa.ForeignKey("chat_calls.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_user", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("to_user", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("payload", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chat_signals_call_to", "chat_signals", ["call_id", "to_user", "seq"])
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING {PREDICATE} WITH CHECK {PREDICATE}")
    op.add_column("meetings", sa.Column("recording_file_id", pg.UUID(as_uuid=True), sa.ForeignKey("files.id", ondelete="SET NULL")))
    op.add_column("meetings", sa.Column("transcript", sa.Text()))
    op.add_column("meetings", sa.Column("ai", pg.JSONB()))


def downgrade() -> None:
    op.drop_column("meetings", "ai")
    op.drop_column("meetings", "transcript")
    op.drop_column("meetings", "recording_file_id")
    for t in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.drop_table(t)

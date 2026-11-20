"""Team chat read receipts: when each person read each message, and when their CRM last received their chats.

Revision ID: 0028_chat_receipts
Revises: 0027_team_chat
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0028_chat_receipts"
down_revision = "0027_team_chat"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.add_column("chat_members", sa.Column("delivered_at", sa.DateTime(timezone=True)))
    op.create_table(
        "chat_receipts",
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("message_id", pg.UUID(as_uuid=True), sa.ForeignKey("chat_messages.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("read_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.execute("ALTER TABLE chat_receipts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE chat_receipts FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON chat_receipts USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON chat_receipts")
    op.drop_table("chat_receipts")
    op.drop_column("chat_members", "delivered_at")

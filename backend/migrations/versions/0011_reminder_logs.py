"""Follow-up reminder pop-ups: who saw which reminder, and which button they pressed.

Revision ID: 0011_reminder_logs
Revises: 0010_project_video_url
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0011_reminder_logs"
down_revision = "0010_project_video_url"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "reminder_logs",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("item_type", sa.String(15), nullable=False),
        sa.Column("item_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("seconds_open", sa.Integer),
        sa.Column("snooze_until", sa.DateTime(timezone=True)),
        sa.Column("data", pg.JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
    )
    op.create_index("ix_reminder_logs_ws_user_item", "reminder_logs", ["workspace_id", "user_id", "item_id"])
    op.execute("ALTER TABLE reminder_logs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE reminder_logs FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON reminder_logs USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON reminder_logs")
    op.drop_table("reminder_logs")

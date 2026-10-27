"""Automatic welcome WhatsApp / email for new leads: one row per lead and channel, so nobody is welcomed twice.

Revision ID: 0015_auto_welcome
Revises: 0014_lead_areas
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0015_auto_welcome"
down_revision = "0014_lead_areas"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "welcome_messages",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), server_default="pending", nullable=False, index=True),
        sa.Column("via", sa.String(20)),
        sa.Column("detail", sa.String(300)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("data", pg.JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("lead_id", "channel", name="uq_welcome_messages_lead_channel"),
    )
    op.execute("ALTER TABLE welcome_messages ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE welcome_messages FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON welcome_messages USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON welcome_messages")
    op.drop_table("welcome_messages")

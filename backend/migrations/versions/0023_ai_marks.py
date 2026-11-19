"""Marks for records the AI assistant (Mona) created or changed, so every screen can say so.

Revision ID: 0023_ai_marks
Revises: 0021_whatsapp_campaigns
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0023_ai_marks"
down_revision = "0021_whatsapp_campaigns"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "ai_marks",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("entity_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.String(60), nullable=False),
        sa.Column("created", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("updated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("by", sa.String(200)),
        sa.UniqueConstraint("workspace_id", "entity_id", name="uq_ai_marks_entity"),
    )
    op.execute("ALTER TABLE ai_marks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_marks FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON ai_marks USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON ai_marks")
    op.drop_table("ai_marks")

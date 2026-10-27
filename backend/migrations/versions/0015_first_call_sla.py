"""First-call speed: a clock on every fresh lead, from when it reaches its owner to their first call.

Revision ID: 0015_first_call_sla
Revises: 0014_lead_areas
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0015_first_call_sla"
down_revision = "0014_lead_areas"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "first_calls",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("trigger", sa.String(10), nullable=False),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("status", sa.String(10), server_default="pending", nullable=False, index=True),
        sa.Column("called_at", sa.DateTime(timezone=True)),
        sa.Column("called_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("call_id", pg.UUID(as_uuid=True)),
        sa.Column("reason", sa.String(120)),
        sa.Column("alerted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
    )
    op.create_index("ix_first_calls_ws_status_due", "first_calls", ["workspace_id", "status", "due_at"])
    op.create_index("ix_first_calls_ws_user_started", "first_calls", ["workspace_id", "user_id", "started_at"])
    op.execute("ALTER TABLE first_calls ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE first_calls FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON first_calls USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON first_calls")
    op.drop_table("first_calls")

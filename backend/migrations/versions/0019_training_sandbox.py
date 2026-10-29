"""Training workspace: a throwaway practice copy of the CRM for one person (workspaces.sandbox_of), and a timeline of every
training step with its points (training_events). The practice workspace is deleted when they finish; the timeline stays.

Revision ID: 0019_training_sandbox
Revises: 0018_rental_agreements
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0019_training_sandbox"
down_revision = "0018_rental_agreements"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("sandbox_of", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_workspaces_sandbox_of", "workspaces", ["sandbox_of"])
    # one practice workspace per person per company
    op.create_index("uq_workspaces_sandbox_owner", "workspaces", ["sandbox_of", "owner_id"], unique=True,
                    postgresql_where=sa.text("sandbox_of IS NOT NULL"))
    op.create_table(
        "training_events",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("ref", sa.String(40)),
        sa.Column("points", sa.Integer, server_default="0", nullable=False),
        sa.Column("data", pg.JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_training_events_ws_user", "training_events", ["workspace_id", "user_id", "created_at"])
    op.execute("ALTER TABLE training_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE training_events FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON training_events USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON training_events")
    op.drop_table("training_events")
    op.drop_index("uq_workspaces_sandbox_owner", table_name="workspaces")
    op.drop_index("ix_workspaces_sandbox_of", table_name="workspaces")
    op.drop_column("workspaces", "sandbox_of")

"""Location pings: where each person was, about every 30 minutes while they had the CRM open.

Revision ID: 0013_location_pings
Revises: 0012_attendance
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0013_location_pings"
down_revision = "0012_attendance"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "location_pings",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("lat", sa.Numeric(9, 6)),
        sa.Column("lng", sa.Numeric(9, 6)),
        sa.Column("accuracy", sa.Integer),
        sa.Column("status", sa.String(12), server_default="ok", nullable=False),
        sa.Column("source", sa.String(10), server_default="auto", nullable=False),
    )
    op.create_index("ix_location_pings_ws_user_at", "location_pings", ["workspace_id", "user_id", "at"])
    op.execute("ALTER TABLE location_pings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE location_pings FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON location_pings USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON location_pings")
    op.drop_table("location_pings")

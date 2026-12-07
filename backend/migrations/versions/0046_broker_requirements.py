"""Broker Requirements: queries from outside brokers (a flat looking for a buyer or tenant, or a client looking for a flat).

Revision ID: 0046_broker_requirements
Revises: 0045_project_assignments
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0046_broker_requirements"
down_revision = "0045_project_assignments"
branch_labels = None
depends_on = None
PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "broker_requirements",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(15), nullable=False),
        sa.Column("deal", sa.String(6), server_default="sale", nullable=False),
        sa.Column("broker_name", sa.String(160), nullable=False),
        sa.Column("broker_phone", sa.String(40)),
        sa.Column("broker_firm", sa.String(160)),
        sa.Column("client_name", sa.String(160)),
        sa.Column("property_type", sa.String(20)),
        sa.Column("bhk", sa.String(20)),
        sa.Column("area_sqft", sa.Numeric(10, 2)),
        sa.Column("location", sa.String(300)),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True),
        sa.Column("price_min", sa.Numeric(16, 2)),
        sa.Column("price_max", sa.Numeric(16, 2)),
        sa.Column("details", sa.Text()),
        sa.Column("commission", sa.String(120)),
        sa.Column("status", sa.String(10), server_default="new", nullable=False, index=True),
        sa.Column("follow_up_date", sa.Date(), index=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("task_id", sa.Uuid()),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("updates", pg.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("shared", pg.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), index=True),
    )
    op.create_index("ix_broker_requirements_ws_kind_status", "broker_requirements", ["workspace_id", "kind", "status"])
    op.execute("ALTER TABLE broker_requirements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE broker_requirements FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON broker_requirements USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.drop_table("broker_requirements")

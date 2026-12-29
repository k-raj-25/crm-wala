"""The Database page: one list of real projects shared by every workspace, and who opened which (for the daily limits).

The projects themselves are never in this repository: a Super Admin uploads the Excel file (Admin panel > Project database).

Revision ID: 0055_project_database
Revises: 0054_clients_into_leads
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0055_project_database"
down_revision = "0054_clients_into_leads"
branch_labels = None
depends_on = None


def _json(name: str, empty: str) -> sa.Column:
    return sa.Column(name, pg.JSONB(), server_default=sa.text(f"'{empty}'::jsonb"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "database_projects",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("source_no", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("developer", sa.String(160)),
        sa.Column("sector", sa.String(120)),
        sa.Column("market", sa.String(120)),
        sa.Column("property_type", sa.String(120)),
        sa.Column("building_type", sa.String(40)),
        sa.Column("status", sa.String(40)),
        sa.Column("possession", sa.String(20)),
        sa.Column("rera_possession", sa.String(20)),
        sa.Column("rera_approved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("launch_year", sa.Integer()),
        sa.Column("price_min", sa.BigInteger()),
        sa.Column("price_max", sa.BigInteger()),
        _json("prices", "{}"),
        sa.Column("acres", sa.Float()),
        sa.Column("towers", sa.Integer()),
        sa.Column("units", sa.Integer()),
        sa.Column("plots", sa.Integer()),
        sa.Column("plot_size", sa.String(60)),
        sa.Column("ceiling_height", sa.String(40)),
        sa.Column("lift_ratio", sa.String(20)),
        sa.Column("open_area_pct", sa.Integer()),
        sa.Column("carpet_pct", sa.Integer()),
        sa.Column("builtup_pct", sa.Integer()),
        sa.Column("club_sqft", sa.Integer()),
        sa.Column("bhks", pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False),
        _json("sizes", "[]"),
        sa.Column("amenities", pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False),
        _json("nearby", "[]"),
        sa.UniqueConstraint("city", "source_no", name="uq_database_project_source"),
    )
    op.create_table(
        "database_opens",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("database_projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "workspace_id", "project_id", name="uq_database_open"),
    )
    op.create_index("ix_database_opens_workspace_opened", "database_opens", ["workspace_id", "opened_at"])


def downgrade() -> None:
    op.drop_table("database_opens")
    op.drop_table("database_projects")

"""Marketing platforms, budgets and spend for Reports › Marketing & ROI.

Revision ID: 0035_marketing_spend
Revises: 0033_unit_custom_manual
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0035_marketing_spend"
down_revision = "0033_unit_custom_manual"
branch_labels = None
depends_on = None
PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)
TABLES = ("marketing_platforms", "marketing_budgets", "marketing_spend")


def _stamps():
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "marketing_platforms",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(12), server_default="other", nullable=False),
        sa.Column("lead_sources", pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
        *_stamps(),
        sa.UniqueConstraint("workspace_id", "key", name="uq_marketing_platforms_key"),
    )
    op.create_table(
        "marketing_budgets",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("platform_id", sa.Uuid(), sa.ForeignKey("marketing_platforms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(16, 2), nullable=False),
        sa.Column("note", sa.String(300)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_stamps(),
    )
    op.create_index("ix_marketing_budgets_ws_dates", "marketing_budgets", ["workspace_id", "start_date", "end_date"])
    op.create_table(
        "marketing_spend",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("platform_id", sa.Uuid(), sa.ForeignKey("marketing_platforms.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("campaign", sa.String(200), server_default="", nullable=False),
        sa.Column("amount", sa.Numeric(16, 2)),
        sa.Column("impressions", sa.BigInteger()),
        sa.Column("clicks", sa.BigInteger()),
        sa.Column("messages", sa.BigInteger()),
        sa.Column("platform_leads", sa.BigInteger()),
        sa.Column("origin", sa.String(20), server_default="manual", nullable=False),
        sa.Column("import_batch", sa.Uuid(), index=True),
        sa.Column("note", sa.String(300)),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_stamps(),
        sa.UniqueConstraint("workspace_id", "platform_id", "start_date", "end_date", "campaign", name="uq_marketing_spend_row"),
    )
    op.create_index("ix_marketing_spend_ws_dates", "marketing_spend", ["workspace_id", "start_date", "end_date"])
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    for t in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.drop_table(t)

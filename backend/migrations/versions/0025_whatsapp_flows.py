"""WhatsApp reply-button flows: the flows owners design, and each person's progress through one inside a campaign.

Revision ID: 0025_whatsapp_flows
Revises: 0024_push_subscriptions
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0025_whatsapp_flows"
down_revision = "0024_push_subscriptions"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)
TABLES = ("whatsapp_flows", "whatsapp_flow_runs")


def _base() -> list:
    return [
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
    ]


def _times() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "whatsapp_flows", *_base(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("steps", pg.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("created_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_times(),
    )
    op.add_column("whatsapp_campaigns", sa.Column("flow_id", pg.UUID(as_uuid=True), sa.ForeignKey("whatsapp_flows.id", ondelete="SET NULL")))
    op.add_column("whatsapp_campaigns", sa.Column("flow", pg.JSONB()))
    op.create_table(
        "whatsapp_flow_runs", *_base(),
        sa.Column("campaign_id", pg.UUID(as_uuid=True), sa.ForeignKey("whatsapp_campaigns.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("recipient_id", pg.UUID(as_uuid=True), sa.ForeignKey("whatsapp_campaign_recipients.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL")),
        sa.Column("contact_id", pg.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL")),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("step_id", sa.String(20), nullable=False),
        sa.Column("status", sa.String(12), server_default="waiting", nullable=False),
        sa.Column("strikes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True)),
        sa.Column("path", pg.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        *_times(),
    )
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    for t in ("whatsapp_flow_runs",):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.drop_table(t)
    op.drop_column("whatsapp_campaigns", "flow")
    op.drop_column("whatsapp_campaigns", "flow_id")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON whatsapp_flows")
    op.drop_table("whatsapp_flows")

"""WhatsApp campaigns: templates written in the CRM, bulk campaigns and their recipients, and WhatsApp marketing
consent on leads and clients.

Revision ID: 0019_whatsapp_campaigns
Revises: 0018_rental_agreements
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0019_whatsapp_campaigns"
down_revision = "0018_rental_agreements"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)
TABLES = ("whatsapp_templates", "whatsapp_campaigns", "whatsapp_campaign_recipients")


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
    for t in ("leads", "contacts"):
        op.add_column(t, sa.Column("wa_marketing", sa.String(10)))
        op.add_column(t, sa.Column("wa_marketing_at", sa.DateTime(timezone=True)))
        op.add_column(t, sa.Column("wa_marketing_source", sa.String(80)))

    op.create_table(
        "whatsapp_templates", *_base(),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("language", sa.String(15), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("header_type", sa.String(10)),
        sa.Column("header_text", sa.String(60)),
        sa.Column("header_file_id", pg.UUID(as_uuid=True), sa.ForeignKey("files.id", ondelete="SET NULL")),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("footer", sa.String(60)),
        sa.Column("buttons", pg.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("examples", pg.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("meta_id", sa.String(40)),
        sa.Column("rejected_reason", sa.String(400)),
        sa.Column("created_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        *_times(),
        sa.UniqueConstraint("workspace_id", "name", "language", name="uq_whatsapp_templates_name_lang"),
    )

    op.create_table(
        "whatsapp_campaigns", *_base(),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(12), server_default="draft", nullable=False, index=True),
        sa.Column("template", pg.JSONB()),
        sa.Column("params", pg.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("header_file_id", pg.UUID(as_uuid=True), sa.ForeignKey("files.id", ondelete="SET NULL")),
        sa.Column("header_media", pg.JSONB()),
        sa.Column("audience", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("paused_reason", sa.String(300)),
        sa.Column("total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("launched_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        *_times(),
    )

    op.create_table(
        "whatsapp_campaign_recipients", *_base(),
        sa.Column("campaign_id", pg.UUID(as_uuid=True), sa.ForeignKey("whatsapp_campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL")),
        sa.Column("contact_id", pg.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("status", sa.String(12), server_default="queued", nullable=False),
        sa.Column("detail", sa.String(300)),
        sa.Column("error_code", sa.Integer()),
        sa.Column("whatsapp_message_id", pg.UUID(as_uuid=True), index=True),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("replied_at", sa.DateTime(timezone=True)),
        *_times(),
        sa.UniqueConstraint("campaign_id", "phone", name="uq_wa_campaign_recipients_phone"),
    )
    op.create_index("ix_wa_campaign_recipients_campaign_status", "whatsapp_campaign_recipients", ["campaign_id", "status"])
    op.create_index("ix_wa_campaign_recipients_ws_phone_sent", "whatsapp_campaign_recipients", ["workspace_id", "phone", "sent_at"])

    op.add_column("whatsapp_messages", sa.Column("campaign_id", pg.UUID(as_uuid=True), sa.ForeignKey("whatsapp_campaigns.id", ondelete="SET NULL")))
    op.create_index("ix_whatsapp_messages_campaign_id", "whatsapp_messages", ["campaign_id"])

    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.drop_index("ix_whatsapp_messages_campaign_id", "whatsapp_messages")
    op.drop_column("whatsapp_messages", "campaign_id")
    for t in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.drop_table(t)
    for t in ("leads", "contacts"):
        for c in ("wa_marketing_source", "wa_marketing_at", "wa_marketing"):
            op.drop_column(t, c)

"""WhatsApp flows: a follow-up message when someone doesn't tap an answer in time.

Revision ID: 0026_whatsapp_flow_followups
Revises: 0025_whatsapp_flows
"""
import sqlalchemy as sa
from alembic import op

revision = "0026_whatsapp_flow_followups"
down_revision = "0025_whatsapp_flows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("whatsapp_flow_runs", sa.Column("followup_due", sa.DateTime(timezone=True)))
    op.add_column("whatsapp_flow_runs", sa.Column("followup_sent_at", sa.DateTime(timezone=True)))
    op.create_index("ix_whatsapp_flow_runs_followup_due", "whatsapp_flow_runs", ["followup_due"])


def downgrade() -> None:
    op.drop_index("ix_whatsapp_flow_runs_followup_due", "whatsapp_flow_runs")
    op.drop_column("whatsapp_flow_runs", "followup_sent_at")
    op.drop_column("whatsapp_flow_runs", "followup_due")

"""Broker Requirements: a follow-up time (with the date) and payment terms (Cheque or Cash).

Revision ID: 0048_broker_followup_pay
Revises: 0046_broker_requirements
"""
import sqlalchemy as sa
from alembic import op

revision = "0048_broker_followup_pay"
down_revision = "0046_broker_requirements"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("broker_requirements", sa.Column("follow_up_time", sa.Time()))
    op.add_column("broker_requirements", sa.Column("payment_terms", sa.String(10)))


def downgrade():
    op.drop_column("broker_requirements", "payment_terms")
    op.drop_column("broker_requirements", "follow_up_time")

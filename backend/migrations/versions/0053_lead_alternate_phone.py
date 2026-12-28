"""A second phone number on a lead (feature 103). Hidden from people who can't see client numbers, like the first.

Revision ID: 0053_lead_alternate_phone
Revises: 0052_renewal_requests
"""
import sqlalchemy as sa
from alembic import op

revision = "0053_lead_alternate_phone"
down_revision = "0052_renewal_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("leads", sa.Column("alternate_phone", sa.String(40)))


def downgrade() -> None:
    op.drop_column("leads", "alternate_phone")

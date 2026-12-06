"""A flat's History keeps every Edit details change: which fields, old value -> new value, who and when.

Revision ID: 0043_unit_event_changes
Revises: 0041_unit_event_custom
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0043_unit_event_changes"
down_revision = "0041_unit_event_custom"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("unit_events", sa.Column("changes", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))


def downgrade():
    op.drop_column("unit_events", "changes")

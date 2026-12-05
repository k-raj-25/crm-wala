"""Keep the owner's own flat status (Settings > Flat statuses) in a flat's History, not only the built-in one it behaves like.

Revision ID: 0041_unit_event_custom
Revises: 0040_retry_not_found_pins
"""
import sqlalchemy as sa
from alembic import op

revision = "0041_unit_event_custom"
down_revision = "0040_retry_not_found_pins"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("unit_events", sa.Column("from_custom", sa.String(40), nullable=True))
    op.add_column("unit_events", sa.Column("to_custom", sa.String(40), nullable=True))


def downgrade():
    op.drop_column("unit_events", "to_custom")
    op.drop_column("unit_events", "from_custom")

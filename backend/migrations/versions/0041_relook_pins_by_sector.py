"""Look again at every project the map placed by itself: lookups now put the sector first, so a society the map knows
elsewhere in the city isn't used. Pins a person placed or dragged are left alone.

Revision ID: 0041_relook_pins_by_sector
Revises: 0040_retry_not_found_pins
"""
from alembic import op

revision = "0041_relook_pins_by_sector"
down_revision = "0040_retry_not_found_pins"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE projects SET pin_status = NULL, pin_label = NULL, latitude = NULL, longitude = NULL "
               "WHERE pin_status IN ('auto', 'approx', 'not_found')")


def downgrade():
    pass

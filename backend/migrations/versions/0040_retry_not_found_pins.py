"""Look again at projects the map couldn't place: the lookup now also tries shorter searches (sector + city, the city's
other name, spelled-out short forms), which finds many it missed.

Revision ID: 0040_retry_not_found_pins
Revises: 0039_project_pin_status
"""
from alembic import op

revision = "0040_retry_not_found_pins"
down_revision = "0039_project_pin_status"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE projects SET pin_status = NULL, pin_label = NULL WHERE pin_status = 'not_found'")


def downgrade():
    pass

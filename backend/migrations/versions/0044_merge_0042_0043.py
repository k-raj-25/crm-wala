"""Join the two migrations that both follow 0041 (sector re-lookup and flat edit history) so `flask db upgrade` has one head again.

Revision ID: 0044_merge_0042_0043
Revises: 0042_relook_pins_by_sector, 0043_unit_event_changes
"""

revision = "0044_merge_0042_0043"
down_revision = ("0042_relook_pins_by_sector", "0043_unit_event_changes")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass

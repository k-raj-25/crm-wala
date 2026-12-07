"""Projects placed on the Map by themselves from their address: how each pin was set and what the map search found.

Revision ID: 0039_project_pin_status
Revises: 0038_merge_0037_heads
"""
import sqlalchemy as sa
from alembic import op

revision = "0039_project_pin_status"
down_revision = "0038_merge_0037_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # auto = found by name at this address | approx = only the area (sector/locality) was found | manual = a person placed it
    # not_found = the address couldn't be matched | NULL = not looked up yet
    op.add_column("projects", sa.Column("pin_status", sa.String(12)))
    op.add_column("projects", sa.Column("pin_label", sa.String(300)))
    # projects pinned by hand before this existed count as placed by a person
    op.execute("UPDATE projects SET pin_status = 'manual' WHERE latitude IS NOT NULL AND longitude IS NOT NULL")


def downgrade() -> None:
    op.drop_column("projects", "pin_label")
    op.drop_column("projects", "pin_status")

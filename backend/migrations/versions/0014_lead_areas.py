"""Leads can have several preferred areas: a `locations` list, with `location` kept as the same areas joined by "; ".

Revision ID: 0014_lead_areas
Revises: 0013_location_pings
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0014_lead_areas"
down_revision = "0013_location_pings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("leads", sa.Column("locations", pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False))
    op.alter_column("leads", "location", type_=sa.String(1300), existing_type=sa.String(160))
    # Each existing area becomes a one-item list (or several, if someone already typed "A; B").
    op.execute(r"""
        UPDATE leads SET locations = ARRAY(
            SELECT btrim(a) FROM unnest(regexp_split_to_array(location, '[;|\n]+')) AS a WHERE btrim(a) <> '')
        WHERE location IS NOT NULL AND btrim(location) <> ''
    """)


def downgrade() -> None:
    op.execute("UPDATE leads SET location = left(location, 160)")
    op.alter_column("leads", "location", type_=sa.String(160), existing_type=sa.String(1300))
    op.drop_column("leads", "locations")

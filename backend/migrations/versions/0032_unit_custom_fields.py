"""Flats get owner-defined custom fields, and a field can be limited to some flat sizes and types.

Revision ID: 0032_unit_custom_fields
Revises: 0031_unit_remarks
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0032_unit_custom_fields"
down_revision = "0031_unit_remarks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("units", sa.Column("custom", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.execute("CREATE INDEX ix_units_custom ON units USING gin (custom jsonb_path_ops)")
    for col in ("applies_sizes", "applies_kinds"):
        op.add_column("custom_field_defs", sa.Column(col, pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False))


def downgrade() -> None:
    op.drop_column("custom_field_defs", "applies_kinds")
    op.drop_column("custom_field_defs", "applies_sizes")
    op.execute("DROP INDEX IF EXISTS ix_units_custom")
    op.drop_column("units", "custom")

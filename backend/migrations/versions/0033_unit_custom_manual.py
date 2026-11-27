"""Remember which flat-field answers were set by hand, so a changed project size default can skip them.

Revision ID: 0033_unit_custom_manual
Revises: 0032_unit_custom_fields
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0033_unit_custom_manual"
down_revision = "0032_unit_custom_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("units", sa.Column("custom_manual", pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False))


def downgrade() -> None:
    op.drop_column("units", "custom_manual")

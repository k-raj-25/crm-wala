"""Projects get `facts`: the society details the comparison page lines up (target market, land, ceiling height, lifts, clubhouse,
nearby places with distances, the team's scores and verdict). Sizes keep their carpet and built-up areas in the existing JSON.

Revision ID: 0049_project_facts
Revises: 0047_shortlists
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0049_project_facts"
down_revision = "0047_shortlists"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("facts", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column("projects", "facts")

"""Project-level facts buyers compare on (distances, charges, lifestyle, investment outlook, pros and cons).

Revision ID: 0022_project_specs
Revises: 0021_whatsapp_campaigns
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0022_project_specs"
down_revision = "0021_whatsapp_campaigns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("specs", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column("projects", "specs")

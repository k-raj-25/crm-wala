"""Trial and renewal (no billing for now, Kamal 2026-12-17): the free trial is 15 days, and when it ends the owner leaves a phone
number on "Contact sales to renew". The workspace keeps that phone and when they asked, for the admin panel's Renewal requests.

Revision ID: 0052_renewal_requests
Revises: 0051_workspace_addons
"""
import sqlalchemy as sa
from alembic import op

revision = "0052_renewal_requests"
down_revision = "0051_workspace_addons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("renewal_phone", sa.String(32)))
    op.add_column("workspaces", sa.Column("renewal_requested_at", sa.DateTime(timezone=True)))
    # the old 3-day default becomes 15; a length an admin chose on purpose is kept
    op.execute("""UPDATE platform_settings SET value = '{"value": 15}'::jsonb WHERE key = 'trial_days' AND value->>'value' = '3'""")


def downgrade() -> None:
    op.drop_column("workspaces", "renewal_requested_at")
    op.drop_column("workspaces", "renewal_phone")

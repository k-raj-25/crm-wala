"""Starter mode: workspaces get `addons`, the add-on packs a Super Admin switched on. Every workspace starts with none
(basic features only), existing ones included (Kamal, 2026-12-17); the demo workspace sees everything through is_demo.

Revision ID: 0051_workspace_addons
Revises: 0050_merge_0048_0049
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0051_workspace_addons"
down_revision = "0050_merge_0048_0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspaces", sa.Column("addons", pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False))


def downgrade() -> None:
    op.drop_column("workspaces", "addons")

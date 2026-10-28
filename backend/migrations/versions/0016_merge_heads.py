"""Join the two 0015 migrations back into one line, so `flask db upgrade` (and the test suite) work again. No schema change.

Revision ID: 0016_merge_heads
Revises: 0015_auto_welcome, 0015_first_call_sla
"""
from __future__ import annotations

revision = "0016_merge_heads"
down_revision = ("0015_auto_welcome", "0015_first_call_sla")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

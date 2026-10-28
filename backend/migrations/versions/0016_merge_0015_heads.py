"""Join the two 0015 migrations (auto welcome, first-call SLA) back into one head, so plain `flask db upgrade` works again.

Revision ID: 0016_merge_0015_heads
Revises: 0015_auto_welcome, 0015_first_call_sla
"""

revision = "0016_merge_0015_heads"
down_revision = ("0015_auto_welcome", "0015_first_call_sla")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

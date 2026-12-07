"""Join the two 0037 migrations (site visit map, visit feedback) back into one head, so plain `flask db upgrade` works again.

Revision ID: 0038_merge_0037_heads
Revises: 0037_site_visit_map, 0037_visit_feedback
"""

revision = "0038_merge_0037_heads"
down_revision = ("0037_site_visit_map", "0037_visit_feedback")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

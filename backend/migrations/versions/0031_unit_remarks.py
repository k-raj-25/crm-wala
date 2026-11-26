"""Conversation remarks on a flat, and the flat a follow-up task belongs to.

Revision ID: 0031_unit_remarks
Revises: 0030_unit_approval_assignee
"""
import sqlalchemy as sa
from alembic import op

revision = "0031_unit_remarks"
down_revision = "0030_unit_approval_assignee"
PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "unit_remarks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("unit_id", sa.Uuid(), sa.ForeignKey("units.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_unit_remarks_unit_created", "unit_remarks", ["unit_id", "created_at"])
    op.execute("ALTER TABLE unit_remarks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE unit_remarks FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON unit_remarks USING {PREDICATE} WITH CHECK {PREDICATE}")
    op.add_column("tasks", sa.Column("unit_id", sa.Uuid(), sa.ForeignKey("units.id", ondelete="CASCADE")))
    op.create_index("ix_tasks_unit_id", "tasks", ["unit_id"])


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON unit_remarks")
    op.drop_index("ix_tasks_unit_id", table_name="tasks")
    op.drop_column("tasks", "unit_id")
    op.drop_index("ix_unit_remarks_unit_created", table_name="unit_remarks")
    op.drop_table("unit_remarks")

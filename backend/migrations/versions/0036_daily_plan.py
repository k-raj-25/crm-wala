"""Today's Plan: mandatory daily tasks the owner sets (task_routines), and each task's own clock (started, time spent, late).

Revision ID: 0036_daily_plan
Revises: 0034_learn_grow

0035_marketing_spend (PR #289) also revises 0034_learn_grow. Whichever of the two merges second must point its down_revision
at the other, or plain `flask db upgrade` (Render) stops with two heads.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0036_daily_plan"
down_revision = "0034_learn_grow"
branch_labels = None
depends_on = None
PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {table} USING {PREDICATE} WITH CHECK {PREDICATE}")


def upgrade() -> None:
    op.create_table(
        "task_routines",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("assign_mode", sa.String(10), nullable=False, server_default="everyone"),
        sa.Column("role_keys", postgresql.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("user_ids", postgresql.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("days", postgresql.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{mon,tue,wed,thu,fri,sat}'")),
        sa.Column("due_time", sa.String(5), nullable=False, server_default="11:00"),
        sa.Column("target_minutes", sa.Integer()),
        sa.Column("priority", sa.String(10), nullable=False, server_default="high"),
        sa.Column("link", sa.String(500)),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), index=True),
    )
    _rls("task_routines")

    op.add_column("tasks", sa.Column("routine_id", sa.Uuid(), sa.ForeignKey("task_routines.id", ondelete="SET NULL")))
    op.add_column("tasks", sa.Column("routine_day", sa.Date()))
    op.add_column("tasks", sa.Column("mandatory", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("tasks", sa.Column("started_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("timer_started_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("time_spent_seconds", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("tasks", sa.Column("target_minutes", sa.Integer()))
    op.add_column("tasks", sa.Column("link", sa.String(500)))
    op.create_index("ix_tasks_routine_id", "tasks", ["routine_id"])
    op.create_unique_constraint("uq_tasks_routine_person_day", "tasks", ["routine_id", "assignee_id", "routine_day"])
    op.create_index("ix_tasks_ws_assignee_due", "tasks", ["workspace_id", "assignee_id", "due_at"])


def downgrade() -> None:
    op.drop_index("ix_tasks_ws_assignee_due", table_name="tasks")
    op.drop_constraint("uq_tasks_routine_person_day", "tasks", type_="unique")
    op.drop_index("ix_tasks_routine_id", table_name="tasks")
    for col in ("link", "target_minutes", "time_spent_seconds", "timer_started_at", "started_at", "mandatory", "routine_day", "routine_id"):
        op.drop_column("tasks", col)
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON task_routines")
    op.drop_table("task_routines")

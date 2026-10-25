"""Attendance: each person's check-in / check-out per day, and their leave requests.

Revision ID: 0012_attendance
Revises: 0011_reminder_logs
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0012_attendance"
down_revision = "0011_reminder_logs"
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)
TABLES = ("attendance_days", "leave_requests")


def _base() -> list:
    return [
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "attendance_days", *_base(),
        sa.Column("day", sa.Date, nullable=False, index=True),
        sa.Column("check_in_at", sa.DateTime(timezone=True)),
        sa.Column("check_out_at", sa.DateTime(timezone=True)),
        sa.Column("check_in_loc", pg.JSONB),
        sa.Column("check_out_loc", pg.JSONB),
        sa.Column("mode", sa.String(10), server_default="office", nullable=False),
        sa.Column("note", sa.String(300)),
        sa.Column("status", sa.String(12)),
        sa.Column("edited_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("edited_at", sa.DateTime(timezone=True)),
        sa.Column("data", pg.JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.UniqueConstraint("workspace_id", "user_id", "day", name="uq_attendance_ws_user_day"),
    )
    op.create_table(
        "leave_requests", *_base(),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("half_day", sa.Boolean, server_default=sa.text("false"), nullable=False),
        sa.Column("days", sa.Numeric(5, 1), nullable=False),
        sa.Column("reason", sa.String(500)),
        sa.Column("status", sa.String(10), server_default="pending", nullable=False),
        sa.Column("decided_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_note", sa.String(300)),
    )
    op.create_index("ix_leave_requests_ws_user_dates", "leave_requests", ["workspace_id", "user_id", "start_date"])
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
    op.drop_table("leave_requests")
    op.drop_table("attendance_days")

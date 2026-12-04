"""Site-visit feedback: one row per completed site visit, filled in by the sales rep (survey, client confirmation, next follow-up).

Revision ID: 0037_visit_feedback
Revises: 0036_daily_plan
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0037_visit_feedback"
down_revision = "0036_daily_plan"
branch_labels = None
depends_on = None
PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "visit_feedback",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("lead_id", sa.Uuid(), sa.ForeignKey("leads.id", ondelete="CASCADE"), index=True),
        sa.Column("contact_id", sa.Uuid(), sa.ForeignKey("contacts.id", ondelete="CASCADE"), index=True),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="CASCADE"), index=True),
        sa.Column("deal_id", sa.Uuid(), sa.ForeignKey("deals.id", ondelete="CASCADE"), index=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True),
        sa.Column("unit_id", sa.Uuid(), sa.ForeignKey("units.id", ondelete="SET NULL"), index=True),
        sa.Column("rep_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending", index=True),
        sa.Column("rating", sa.Integer()),
        sa.Column("property_rating", sa.Integer()),
        sa.Column("location_rating", sa.Integer()),
        sa.Column("liked", sa.Text()),
        sa.Column("disliked", sa.Text()),
        sa.Column("interest", sa.String(15)),
        sa.Column("concerns", sa.Text()),
        sa.Column("next_action", sa.String(20)),
        sa.Column("answers", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("confirmation_file_id", sa.Uuid(), sa.ForeignKey("files.id", ondelete="SET NULL")),
        sa.Column("confirmation_kind", sa.String(10)),
        sa.Column("follow_up_at", sa.DateTime(timezone=True)),
        sa.Column("follow_up_task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="SET NULL")),
        sa.Column("reminders", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("last_reminder_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("completed_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.execute("ALTER TABLE visit_feedback ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE visit_feedback FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON visit_feedback USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.drop_table("visit_feedback")

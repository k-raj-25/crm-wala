"""Flats can be hidden until approved, and can be given to a team member with a follow-up date. Contacts can hold more numbers and emails.

`units.is_approved` defaults to true, so every flat that exists today stays visible. The spreadsheet import can set it to false.

Revision ID: 0030_unit_approval_assignee
Revises: 0029_lead_phone_key
"""
import sqlalchemy as sa
from alembic import op

revision = "0030_unit_approval_assignee"
down_revision = "0029_lead_phone_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("units", sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("units", sa.Column("assigned_to_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("units", sa.Column("custom_status", sa.String(40)))
    op.add_column("units", sa.Column("follow_up_at", sa.DateTime(timezone=True)))
    op.add_column("contacts", sa.Column("other_phones", sa.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("contacts", sa.Column("other_emails", sa.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{}'")))
    op.create_index("ix_units_assigned_to_id", "units", ["assigned_to_id"])
    op.execute("CREATE INDEX ix_units_hidden ON units (project_id) WHERE is_approved = false AND deleted_at IS NULL")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_units_hidden")
    op.drop_column("contacts", "other_emails")
    op.drop_column("contacts", "other_phones")
    op.drop_index("ix_units_assigned_to_id", table_name="units")
    op.drop_column("units", "follow_up_at")
    op.drop_column("units", "custom_status")
    op.drop_column("units", "assigned_to_id")
    op.drop_column("units", "is_approved")

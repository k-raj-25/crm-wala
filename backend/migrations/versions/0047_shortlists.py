"""Shortlists: flats a rep picks for a client, sent as a no-login link where the client likes or rejects each one.

Revision ID: 0047_shortlists
Revises: 0046_broker_requirements
"""
import sqlalchemy as sa
from alembic import op

revision = "0047_shortlists"
down_revision = "0046_broker_requirements"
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
        "shortlists",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("lead_id", sa.Uuid(), sa.ForeignKey("leads.id", ondelete="CASCADE"), index=True),
        sa.Column("contact_id", sa.Uuid(), sa.ForeignKey("contacts.id", ondelete="CASCADE"), index=True),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="CASCADE"), index=True),
        sa.Column("deal_id", sa.Uuid(), sa.ForeignKey("deals.id", ondelete="CASCADE"), index=True),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("title", sa.String(160)),
        sa.Column("message", sa.Text()),
        sa.Column("hide_prices", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("first_opened_at", sa.DateTime(timezone=True)),
        sa.Column("last_opened_at", sa.DateTime(timezone=True)),
        sa.Column("open_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("visit_requested_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), index=True),
    )
    _rls("shortlists")
    op.create_table(
        "shortlist_items",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("shortlist_id", sa.Uuid(), sa.ForeignKey("shortlists.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("unit_id", sa.Uuid(), sa.ForeignKey("units.id", ondelete="SET NULL")),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="SET NULL")),
        sa.Column("broker_requirement_id", sa.Uuid(), sa.ForeignKey("broker_requirements.id", ondelete="SET NULL")),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("note", sa.String(300)),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("reaction", sa.String(10)),
        sa.Column("reason", sa.String(40)),
        sa.Column("comment", sa.String(500)),
        sa.Column("viewed_at", sa.DateTime(timezone=True)),
        sa.Column("reacted_at", sa.DateTime(timezone=True)),
    )
    _rls("shortlist_items")


def downgrade() -> None:
    op.drop_table("shortlist_items")
    op.drop_table("shortlists")

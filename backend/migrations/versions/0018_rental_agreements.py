"""Rental agreements: who rents which flat until when, so the CRM can remind people before they end.

Revision ID: 0018_rental_agreements
Revises: 0017_training
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0018_rental_agreements"
down_revision = "0017_training"  # PR #69 adds the same 0017_training file, so the two PRs merge in either order
branch_labels = None
depends_on = None

PREDICATE = (
    "(workspace_id = NULLIF(current_setting('app.current_workspace_id', true), '')::uuid "
    "OR current_setting('app.bypass_rls', true) = 'on')"
)


def upgrade() -> None:
    op.create_table(
        "rental_agreements",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", pg.UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("unit_id", pg.UUID(as_uuid=True), sa.ForeignKey("units.id", ondelete="SET NULL"), index=True),
        sa.Column("project_id", pg.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="SET NULL"), index=True),
        sa.Column("property_label", sa.String(200)),
        sa.Column("tenant_name", sa.String(160), nullable=False),
        sa.Column("tenant_contact_id", pg.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL"), index=True),
        sa.Column("tenant_lead_id", pg.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL"), index=True),
        sa.Column("landlord_name", sa.String(160)),
        sa.Column("landlord_contact_id", pg.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL")),
        sa.Column("monthly_rent", sa.Numeric(16, 2)),
        sa.Column("deposit", sa.Numeric(16, 2)),
        sa.Column("start_date", sa.Date()),
        sa.Column("end_date", sa.Date(), nullable=False, index=True),
        sa.Column("owner_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("created_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("renewal_status", sa.String(15), server_default="pending", nullable=False, index=True),
        sa.Column("renewal_note", sa.String(300)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("renewed_from_id", pg.UUID(as_uuid=True)),
        sa.Column("renewed_to_id", pg.UUID(as_uuid=True)),
        sa.Column("task_id", pg.UUID(as_uuid=True)),
        sa.Column("alerts", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("escalated_at", sa.DateTime(timezone=True)),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), index=True),
    )
    op.create_index("ix_rental_agreements_ws_status_end", "rental_agreements", ["workspace_id", "renewal_status", "end_date"])
    op.execute("ALTER TABLE rental_agreements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rental_agreements FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON rental_agreements USING {PREDICATE} WITH CHECK {PREDICATE}")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON rental_agreements")
    op.drop_table("rental_agreements")

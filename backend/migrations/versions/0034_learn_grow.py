"""Learn & Grow: training videos, learning resources and society notes the owner adds, and who has finished each one.

Revision ID: 0034_learn_grow
Revises: 0033_unit_custom_manual
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0034_learn_grow"
down_revision = "0033_unit_custom_manual"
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
        "learn_items",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("section", sa.String(12), nullable=False),
        sa.Column("category", sa.String(80)),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("kind", sa.String(10), nullable=False, server_default="video"),
        sa.Column("url", sa.String(1000)),
        sa.Column("body", sa.Text()),
        sa.Column("file_id", sa.Uuid(), sa.ForeignKey("files.id", ondelete="SET NULL")),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), index=True),
        sa.Column("audience", postgresql.ARRAY(sa.String()), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("minutes", sa.Integer()),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_learn_items_ws_section_pos", "learn_items", ["workspace_id", "section", "position"])
    _rls("learn_items")
    op.create_table(
        "learn_progress",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("learn_items.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("item_id", "user_id", name="uq_learn_progress_item_user"),
    )
    _rls("learn_progress")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON learn_progress")
    op.drop_table("learn_progress")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON learn_items")
    op.drop_index("ix_learn_items_ws_section_pos", table_name="learn_items")
    op.drop_table("learn_items")

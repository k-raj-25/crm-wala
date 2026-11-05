"""Projects get a full place (country, state, region next to city, locality and sector) and owner-defined custom fields.
Leads get `area_keys`, the word runs of their preferred areas, so they can be filtered by place with a GIN index.

Revision ID: 0019_project_places
Revises: 0018_rental_agreements
"""
import re

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0019_project_places"
down_revision = "0018_rental_agreements"
branch_labels = None
depends_on = None


def _keys(areas: list[str]) -> list[str]:
    """Same as app.models.crm.area_keys at the time of writing (copied so this file never changes behaviour)."""
    keys: list[str] = []
    for a in areas:
        t = re.sub(r"(?<=[a-z])(?=\d)", " ", (a or "").lower())
        words = re.findall(r"[a-z0-9]+", t)
        for n in range(1, 6):
            keys.extend(" ".join(words[i:i + n]) for i in range(len(words) - n + 1))
    return list(dict.fromkeys(keys))[:300]


def upgrade() -> None:
    op.execute("SET LOCAL app.bypass_rls = 'on'")  # the backfills below touch every workspace
    op.add_column("projects", sa.Column("country", sa.String(80)))
    op.add_column("projects", sa.Column("state", sa.String(80)))
    op.add_column("projects", sa.Column("region", sa.String(120)))
    op.add_column("projects", sa.Column("custom", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))
    # Every project so far is in India; the owner can change it on the project.
    op.execute("UPDATE projects SET country = 'India' WHERE country IS NULL")
    # Place filters compare without case ("noida" = "Noida") and narrow country → state → city.
    op.execute("CREATE INDEX ix_projects_ws_place ON projects (workspace_id, lower(country), lower(state), lower(city))")
    op.execute("CREATE INDEX ix_projects_custom ON projects USING gin (custom jsonb_path_ops)")
    # Leads are matched to a place by the areas they asked for, as whole words.
    op.add_column("leads", sa.Column("area_keys", pg.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False))
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, locations FROM leads WHERE locations <> '{}'")).fetchall()
    for i in range(0, len(rows), 1000):
        conn.execute(sa.text("UPDATE leads SET area_keys = :k WHERE id = :id"), [{"id": r[0], "k": _keys(r[1])} for r in rows[i:i + 1000]])
    op.execute("CREATE INDEX ix_leads_area_keys ON leads USING gin (area_keys)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_leads_area_keys")
    op.drop_column("leads", "area_keys")
    op.execute("DROP INDEX IF EXISTS ix_projects_custom")
    op.execute("DROP INDEX IF EXISTS ix_projects_ws_place")
    op.drop_column("projects", "custom")
    op.drop_column("projects", "region")
    op.drop_column("projects", "state")
    op.drop_column("projects", "country")

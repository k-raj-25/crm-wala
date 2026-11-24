"""One live lead per phone number: leads get `phone_key` (the last 10 digits of the phone).

The column is filled for every existing lead. The unique guard (one live lead per number per company) is only created when
no company has duplicates yet; otherwise a plain index is created so this migration never fails on live data, and the app
still refuses new duplicates. Existing duplicates are never deleted or merged here: list them with `flask lead-duplicates`,
sort them out, then run `flask lead-phone-guard` to add the unique guard.

Revision ID: 0029_lead_phone_key
Revises: 0028_chat_receipts
"""
import sqlalchemy as sa
from alembic import op

revision = "0029_lead_phone_key"
down_revision = "0028_chat_receipts"
branch_labels = None
depends_on = None

FILL = """
UPDATE leads SET phone_key = right(regexp_replace(phone, '\\D', '', 'g'), 10)
WHERE phone IS NOT NULL AND length(regexp_replace(phone, '\\D', '', 'g')) >= 6
"""
DUPES = """
SELECT 1 FROM leads WHERE deleted_at IS NULL AND phone_key IS NOT NULL
GROUP BY workspace_id, phone_key HAVING count(*) > 1 LIMIT 1
"""


def upgrade() -> None:
    op.add_column("leads", sa.Column("phone_key", sa.String(10)))
    op.execute("SELECT set_config('app.bypass_rls', 'on', true)")
    op.execute(FILL)
    has_dupes = op.get_bind().execute(sa.text(DUPES)).first() is not None
    if has_dupes:
        op.execute("CREATE INDEX ix_leads_ws_phone_key ON leads (workspace_id, phone_key) WHERE deleted_at IS NULL AND phone_key IS NOT NULL")
    else:
        op.execute("CREATE UNIQUE INDEX ix_leads_ws_phone_key ON leads (workspace_id, phone_key) WHERE deleted_at IS NULL AND phone_key IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_leads_ws_phone_key")
    op.drop_column("leads", "phone_key")

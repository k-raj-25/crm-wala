"""Join the two migrations that both follow 0046/0047 (broker follow-up time + payment terms, and project facts)
so `flask db upgrade` has one head again.

Revision ID: 0050_merge_0048_0049
Revises: 0048_broker_followup_pay, 0049_project_facts
"""
revision = "0050_merge_0048_0049"
down_revision = ("0048_broker_followup_pay", "0049_project_facts")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass

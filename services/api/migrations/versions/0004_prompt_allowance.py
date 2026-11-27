"""v2: prompt-count allowance and request payload fingerprint

Revision ID: 0004
Revises: 0003
"""
from alembic import op

from forgeiq.schema_updates import STATEMENTS

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for stmt in STATEMENTS:  # idempotent
        op.execute(stmt)


def downgrade() -> None:
    op.execute("ALTER TABLE assessments DROP COLUMN IF EXISTS prompt_limit")
    op.execute("ALTER TABLE sessions DROP COLUMN IF EXISTS prompt_limit")
    op.execute("ALTER TABLE model_requests DROP COLUMN IF EXISTS payload_hash")

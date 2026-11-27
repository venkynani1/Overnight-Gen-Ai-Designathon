"""candidate language choice, identity capture

Revision ID: 0003
Revises: 0002
"""
from alembic import op

from forgeiq.schema_updates import STATEMENTS

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for stmt in STATEMENTS:  # all statements are idempotent (IF NOT EXISTS)
        op.execute(stmt)


def downgrade() -> None:
    op.execute("ALTER TABLE assessments DROP COLUMN IF EXISTS languages")
    for col in ("language", "identity_name", "identity_photo"):
        op.execute(f"ALTER TABLE sessions DROP COLUMN IF EXISTS {col}")

"""assessment lifecycle, email invitations, proctoring

Revision ID: 0002
Revises: 0001
"""
from alembic import op

from forgeiq.schema_updates import STATEMENTS

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for stmt in STATEMENTS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS invitations")
    op.execute("DROP TABLE IF EXISTS email_templates")
    for col in ("pass_mark", "difficulty", "skill_tags", "proctoring", "deadline_at", "invite_valid_hours", "archived_at"):
        op.execute(f"ALTER TABLE assessments DROP COLUMN IF EXISTS {col}")
    for col in ("proctoring", "consent_at"):
        op.execute(f"ALTER TABLE sessions DROP COLUMN IF EXISTS {col}")

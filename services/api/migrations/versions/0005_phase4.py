"""phase 4: TEST mode, advisory token target, request latency/response mode, org settings

Revision ID: 0005
Revises: 0004
"""
from alembic import op

from forgeiq.schema_updates import STATEMENTS

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for stmt in STATEMENTS:  # idempotent
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_settings")
    for t, c in (("assessments", "token_target"), ("sessions", "token_target"), ("model_requests", "latency_ms"), ("model_requests", "response_mode")):
        op.execute(f"ALTER TABLE {t} DROP COLUMN IF EXISTS {c}")

"""Bring the database schema up to date (self-hosted deployments run this as a Kubernetes Job before each release).

Same as POST /api/setup?step=schema on Vercel: create missing tables, then the idempotent schema statements.
Usage:  python -m forgeiq.migrate
"""
from sqlalchemy import text

from . import models  # noqa: F401  (registers the tables)
from .db import Base, engine
from .schema_updates import STATEMENTS


def main() -> None:
    Base.metadata.create_all(engine())
    with engine().begin() as conn:
        for stmt in STATEMENTS:
            conn.execute(text(stmt))
    print(f"schema up to date: {len(STATEMENTS)} idempotent statements applied")


if __name__ == "__main__":
    main()

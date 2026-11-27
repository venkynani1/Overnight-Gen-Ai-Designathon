# Worker

The worker runs the shared backend job module (`services/api/forgeiq/tasks.py`) under Celery:

    cd services/api && celery -A forgeiq.tasks worker --loglevel=INFO --concurrency=4

Jobs: `execute_run`, `generate`, `prepare_debug`, `finalize`. Redis is only the broker; every job
re-checks its PostgreSQL row state under a lock, so retries and duplicate deliveries are no-ops.

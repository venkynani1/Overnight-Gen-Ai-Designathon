#!/bin/sh
set -e
cd "$(dirname "$0")/../api"
exec celery -A forgeiq.tasks worker --loglevel="${WORKER_LOGLEVEL:-INFO}" --concurrency="${WORKER_CONCURRENCY:-4}"

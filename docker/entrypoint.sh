#!/bin/sh
# =============================================================================
# DrainPilot 5.2 — Point d'entrée conteneur (api | worker)
# SERVICE=api    : alembic upgrade head puis uvicorn
# SERVICE=worker : Celery worker (les migrations sont jouées par le service api)
# =============================================================================
set -e

SERVICE="${1:-api}"

run_migrations() {
    if [ "${SKIP_MIGRATIONS:-0}" = "1" ]; then
        echo "[entrypoint] SKIP_MIGRATIONS=1 — migrations ignorées"
        return 0
    fi
    echo "[entrypoint] alembic upgrade head…"
    alembic upgrade head
}

case "$SERVICE" in
    api)
        run_migrations
        exec uvicorn api.main:app \
            --host "${API_HOST:-0.0.0.0}" \
            --port "${API_PORT:-5002}" \
            --workers "${UVICORN_WORKERS:-2}" \
            --proxy-headers \
            --forwarded-allow-ips='*'
        ;;
    worker)
        exec celery -A workers.celery_app worker \
            --loglevel="${CELERY_LOGLEVEL:-info}" \
            --concurrency="${CELERY_CONCURRENCY:-2}" \
            --max-tasks-per-child=100
        ;;
    migrate)
        run_migrations
        ;;
    *)
        echo "Usage: entrypoint.sh [api|worker|migrate]" >&2
        exit 2
        ;;
esac

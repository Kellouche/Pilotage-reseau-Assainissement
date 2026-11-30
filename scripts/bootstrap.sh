#!/bin/sh
# =============================================================================
# DrainPilot 5.2 — Premier démarrage guidé (P1-30)
# Usage : ./scripts/bootstrap.sh
#   - dans le dépôt avec Docker : exécute dans le conteneur `web`
#   - en local          : exécute avec le Python du venv
# Idempotent : rejouable sans effet de bord.
# =============================================================================
set -e

cd "$(dirname "$0")/.."

if docker compose ps web 2>/dev/null | grep -q "running"; then
    echo "[bootstrap] Exécution dans le conteneur web…"
    docker compose exec -T web python scripts/bootstrap.py
elif [ -x .venv/Scripts/python.exe ]; then
    echo "[bootstrap] Exécution locale (venv Windows)…"
    .venv/Scripts/python.exe scripts/bootstrap.py
elif [ -x .venv/bin/python ]; then
    echo "[bootstrap] Exécution locale (venv)…"
    .venv/bin/python scripts/bootstrap.py
elif command -v python3 >/dev/null 2>&1; then
    echo "[bootstrap] Exécution avec python3 système…"
    python3 scripts/bootstrap.py
else
    echo "[bootstrap] Aucun runtime Python trouvé." >&2
    exit 1
fi

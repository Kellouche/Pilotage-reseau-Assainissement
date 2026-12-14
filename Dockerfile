# syntax=docker/dockerfile:1
# =============================================================================
# DrainPilot 5.2 — Image multi-étapes (API FastAPI + worker Celery)
# Cibles : `api` (uvicorn) et `worker` (celery) partagent la même base.
# =============================================================================
ARG PYTHON_VERSION=3.12

# ------------------------------------------------------------------ builder
FROM python:${PYTHON_VERSION}-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Toutes les dépendances sont distribuées en wheels manylinux (rasterio,
# psycopg2-binary, swmm-toolkit…) : aucune chaîne de compilation requise.
# Installation depuis le verrou requirements/base.txt (pip-compile, hashes
# SHA-256) : les versions déployées sont exactement celles testées en CI.
# --require-hashes : toute version non épinglée ou tout hash invalide fait
# échouer le build. Les extras Linux (uvloop…) y figurent avec leur marqueur
# d'environnement (`; sys_platform != "win32"`), évalué par pip à l'installation.
# --no-compile : pas de .pyc générés par pip (le runtime tourne avec
# PYTHONDONTWRITEBYTECODE=1). Nettoyage avant la copie vers le runtime :
# dossiers de tests des dépendances (nom exactement `tests` ; `testing/`,
# `test/` et `tests.py` sont conservés) et __pycache__ résiduels.
COPY requirements/base.txt /tmp/requirements/base.txt
RUN pip install --prefix=/install --require-hashes --no-compile -r /tmp/requirements/base.txt \
 && find /install -type d -name tests -prune -exec rm -rf {} + \
 && find /install -type d -name __pycache__ -prune -exec rm -rf {} +

# ------------------------------------------------------------------ runtime
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    MPLCONFIGDIR=/tmp/matplotlib

# Libs système requises par les wheels binaires (rasterio/GDAL → libexpat,
# PROJ/GEOS, curl pour boto3/HTTPS) — python:slim n'en fournit aucune.
# apt-get upgrade : applique les correctifs de sécurité Debian déjà
# publiés (openssl, zstd…) — le scan trivy CI exige zéro CVE HIGH/CRITICAL
# corrigible (P1-31).
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
        libexpat1 libcurl4t64 libtiff6 libgeos-c1v5 libproj25 \
        libxml2 libsqlite3-0 \
    && rm -rf /var/lib/apt/lists/*

# Utilisateur non-root
RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid appuser --no-create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app /data /app/uploads/artifacts /app/logs \
    && chown -R appuser:appuser /app /data

COPY --from=builder /install /usr/local
WORKDIR /app
COPY --chown=appuser:appuser . .

USER appuser
EXPOSE 5002

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5002/health',timeout=4).status==200 else 1)" || exit 1

# SERVICE=api (défaut) → migrations Alembic puis uvicorn
# SERVICE=worker        → migrations sautées, Celery worker
ENTRYPOINT ["./docker/entrypoint.sh"]
CMD ["api"]

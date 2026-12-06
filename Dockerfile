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
# Le verrou requirements/*.txt est généré sous Windows : les extras
# propres à Linux (ex. uvloop via uvicorn[standard]) n'y figurent pas.
# On re-verrouille donc ici, sur la plateforme cible, avant l'installation.
COPY requirements/ /tmp/requirements/
RUN python -m venv /tmp/pt \
 && /tmp/pt/bin/pip install -q pip-tools \
 && /tmp/pt/bin/python -m piptools compile --generate-hashes --allow-unsafe \
      --output-file=/tmp/req-runtime.txt /tmp/requirements/base.in \
 && pip install --prefix=/install -r /tmp/req-runtime.txt

# ------------------------------------------------------------------ runtime
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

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

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-13
Objet : Instance et configuration de l'application Celery
================================================================================
"""

import logging

from celery import Celery
from celery.signals import (
    before_task_publish,
    task_prerun,
    worker_process_init,
    worker_ready,
)
from config.settings import env as _env
from config.settings import settings

logger = logging.getLogger("swmm_platform.workers.celery")

# CELERY_TASK_ALWAYS_EAGER est lu à l'import (comme avant) : les tests le
# surchargent avant l'import de ce module.
broker_url = _env("CELERY_BROKER_URL") or _env("REDIS_URL") or settings.celery_broker_url
result_backend = _env("CELERY_RESULT_BACKEND") or settings.celery_result_backend
always_eager = _env("CELERY_TASK_ALWAYS_EAGER", "False").lower() in ("1", "true", "yes")
if settings.est_mode_demo:
    # P6-07 : mode Démo = ni Redis ni worker. Les tâches s'exécutent dans le
    # processus de l'API, quelle que soit la variable d'environnement (un
    # conteneur sans .env l'omet) ; courtier et résultats restent en mémoire.
    always_eager = True
    if not (_env("CELERY_BROKER_URL") or _env("REDIS_URL")):
        broker_url = "memory://"
    if not _env("CELERY_RESULT_BACKEND"):
        result_backend = "cache+memory://"

celery_app = Celery(
    "swmm_platform_worker",
    broker=broker_url,
    backend=result_backend,
    include=[
        "workers.tasks.swmm_tasks",
        "workers.tasks.mnt_tasks",
        "workers.tasks.maintenance_tasks",
    ],
)

celery_app.conf.update(
    task_always_eager=always_eager,
    task_eager_propagates=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=1800,       # 30 minutes max par simulation
    task_soft_time_limit=1500,  # 25 minutes avertissement soft
    worker_prefetch_multiplier=1,
    # LOT P1-40 — robustesse : acquittement APRÈS exécution pour qu'un
    # worker tué voie sa tâche réinjectée (reject_on_worker_lost) plutôt
    # que perdue ; combiné à la réconciliation des jobs orphelins au
    # démarrage (worker_ready), aucune simulation ne reste RUNNING
    # fantôme après un arrêt brutal.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # P1-46 — purge quotidienne des caches locaux reconstituables
    # (data/.gpkg_cache, data/.shared_cache) ; active si un beat est lancé.
    beat_schedule={
        "purge-caches-locaux-quotidien": {
            "task": "workers.tasks.maintenance.purger_caches_locaux",
            "schedule": 86400.0,
            "kwargs": {"age_max_heures": 24 * 7},
        },
        # P1-48 — rétention des artefacts de simulation selon le plan
        "purge-resultats-expires-quotidien": {
            "task": "workers.tasks.maintenance.purger_resultats_expires",
            "schedule": 86400.0,
        },
        # P2-23 — vérification quotidienne des chaînes de hash du journal
        # d'audit (infalsifiabilité) ; alerte si rupture détectée.
        "verifier-chaines-audit-quotidien": {
            "task": "workers.tasks.maintenance.verifier_chaines_audit",
            "schedule": 86400.0,
        },
    },
)


@before_task_publish.connect
def _injecter_request_id_avant_envoi(headers=None, **_kwargs):
    """
    P1-51 — côté API (processus publiant) : propage le X-Request-ID de la
    requête HTTP dans les en-têtes du message Celery pour corrélation.
    No-op hors contexte HTTP (request_id = '-').
    """
    try:
        if headers is None:
            return
        from api.core.request_context import request_id_courant
        rid = request_id_courant()
        if rid and rid != "-":
            headers["X-Request-ID"] = rid
    except Exception:
        pass


@task_prerun.connect
def _lier_request_id_celery(task_id=None, task=None, **_kwargs):
    """
    P1-51 — côté worker : relit X-Request-ID depuis les en-têtes du message
    et l'expose aux logs JSON de la tâche (contexte contextvars).
    """
    try:
        from api.core.request_context import request_id_ctx
        headers = getattr(getattr(task, "request", None), "headers", None) or {}
        rid = headers.get("X-Request-ID") or headers.get("x-request-id")
        if rid:
            request_id_ctx.set(str(rid)[:64])
    except Exception:
        pass


@worker_process_init.connect
def _init_suivi_erreurs_worker(**_kwargs):
    """P1-54 — Sentry dans le processus worker (no-op sans SENTRY_DSN)."""
    try:
        from api.core.error_tracking import initialiser_suivi_erreurs_worker
        initialiser_suivi_erreurs_worker()
    except Exception as exc:
        logger.warning("Suivi d'erreurs worker impossible : %s", exc)


@worker_ready.connect
def _reconcilier_jobs_orphelins_au_demarrage(**_kwargs):
    """
    LOT P1-40 — à chaque démarrage de worker, solde les jobs 'running'
    sans mise à jour depuis plus longtemps qu'une tâche ne peut durer
    (time_limit + marge) : leur worker précédent est mort, le job est
    marqué FAILED avec un message explicite (jamais de RUNNING fantôme).
    Les jobs 'pending' ne sont pas touchés : ils seront consommés.
    """
    try:
        from api.core.jobs import reconcilier_jobs_orphelins
        from api.database import SessionLocal
        db = SessionLocal()
        try:
            n = reconcilier_jobs_orphelins(db)
            if n:
                logger.info(
                    "Réconciliation worker_ready : %d job(s) orphelin(s) soldés", n)
        finally:
            db.close()
    except Exception as exc:  # jamais bloquant pour le worker
        logger.warning("Réconciliation jobs orphelins impossible : %s", exc)


if __name__ == "__main__":
    celery_app.start()

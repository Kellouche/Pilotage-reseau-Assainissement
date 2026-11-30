"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-30
Objet : Instance et configuration de l'application Celery
================================================================================
"""

import logging

from celery import Celery
from celery.signals import worker_ready
from config.settings import env as _env
from config.settings import settings

logger = logging.getLogger("swmm_platform.workers.celery")

# CELERY_TASK_ALWAYS_EAGER est lu à l'import (comme avant) : les tests le
# surchargent avant l'import de ce module.
broker_url = _env("CELERY_BROKER_URL") or _env("REDIS_URL") or settings.celery_broker_url
result_backend = _env("CELERY_RESULT_BACKEND") or settings.celery_result_backend
always_eager = _env("CELERY_TASK_ALWAYS_EAGER", "False").lower() in ("1", "true", "yes")

celery_app = Celery(
    "swmm_platform_worker",
    broker=broker_url,
    backend=result_backend,
    include=[
        "workers.tasks.swmm_tasks",
        "workers.tasks.mnt_tasks",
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
)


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

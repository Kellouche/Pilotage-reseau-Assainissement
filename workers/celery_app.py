"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-08
Objet : Instance et configuration de l'application Celery
================================================================================
"""

from celery import Celery
from config.settings import env as _env
from config.settings import settings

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
)

if __name__ == "__main__":
    celery_app.start()

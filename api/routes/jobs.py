"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-11
Objet : Endpoints de suivi des jobs asynchrones Celery et calculs de fond
================================================================================
"""

import asyncio
import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from api.core.jobs import get_job, list_jobs
from api.core.security import TenantContext, get_tenant_context, require_role
from api.database import SessionLocal, get_db
from api.models import Job

logger = logging.getLogger("swmm_platform.routes.jobs")

router = APIRouter(prefix="/jobs", tags=["Jobs & Tâches Asynchrones"])


@router.get("", response_model=List[dict])
def get_jobs_list(
    network_id: Optional[str] = Query(None, description="Filtrer par projet/réseau"),
    status_filter: Optional[str] = Query(None, alias="status", description="Filtrer par statut (pending, running, completed, failed)"),
    limit: int = Query(50, ge=1, le=100),
    skip: int = Query(0, ge=0),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Liste les tâches asynchrones de l'organisation connectée.
    """
    actual_limit = limit if isinstance(limit, int) else 50
    actual_skip = skip if isinstance(skip, int) else 0
    actual_status = status_filter if isinstance(status_filter, str) else None
    actual_network = network_id if isinstance(network_id, str) else None

    jobs = list_jobs(
        db=db,
        org_id=tenant.org.id,
        network_id=actual_network,
        status=actual_status,
        limit=actual_limit,
        skip=actual_skip,
    )
    return [j.to_dict() for j in jobs]


@router.get("/{job_id}", response_model=dict)
def get_job_status(
    job_id: str,
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Récupère l'état et la progression d'une tâche asynchrone (0 à 100%).
    Cloisonnement strict : renvoie 404 si la tâche appartient à une autre organisation.
    """
    job = get_job(db=db, job_id=job_id, org_id=tenant.org.id)
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tâche introuvable",
        )
    return job.to_dict()


@router.post("/{job_id}/cancel", response_model=dict)
def cancel_job(
    job_id: str,
    tenant: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db),
):
    """
    LOT P1-41 — annulation d'un job en file ou en cours :
    - Job → 'cancelled', Simulation liée (id = job_id) → 'cancelled' ;
    - révocation Celery du worker (task_id = job_id) avec terminate ;
    - le solveur coopératif (controle_interruption) interrompt le
      calcul au prochain pas de temps routé même sans terminate.
    Idempotent : un job déjà soldé renvoie son statut sans erreur.
    Cloisonnement strict par organisation (stealth 404).
    """
    from api.models import Simulation

    job = get_job(db=db, job_id=job_id, org_id=tenant.org.id)
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tâche introuvable",
        )

    if job.status in ("completed", "failed", "cancelled"):
        return {"job_id": job.id, "status": job.status,
                "detail": "Job déjà soldé — aucune action."}

    job.status = "cancelled"
    job.message = "Simulation annulée par l'utilisateur."
    db.commit()

    sim = db.get(Simulation, job_id)
    if sim is not None and sim.status in ("pending", "running"):
        sim.status = "cancelled"
        db.commit()

    # Révocation effective côté broker (task_id = job_id, voir routes
    # de lancement). En mode eager ou broker indisponible, le contrôle
    # coopératif en base suffit à interrompre le solveur.
    try:
        from workers.celery_app import celery_app
        celery_app.control.revoke(job_id, terminate=True, signal="SIGTERM")
    except Exception:
        logger.debug("Revoke Celery impossible pour job %s", job_id, exc_info=True)

    logger.info("Job annulé : id=%s org=%s", job_id, tenant.org.id)
    return {"job_id": job.id, "status": "cancelled"}


@router.websocket("/ws/{job_id}")
async def websocket_job_progress(
    websocket: WebSocket,
    job_id: str,
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Canal WebSocket temps réel diffusant les mises à jour de progression d'un Job.
    Se ferme automatiquement dès que la tâche est soldée (completed, failed ou cancelled).
    Cloisonné strictement par organisation.
    """
    await websocket.accept()

    try:
        last_progress = -1
        last_status = ""

        # Boucle de notification de progression
        for _ in range(300):  # Maximum 150 secondes de streaming continu
            db = SessionLocal()
            try:
                job = db.query(Job).filter(Job.id == job_id, Job.org_id == ctx.org_id).first()
                if not job:
                    await websocket.send_json({"error": "Job introuvable", "status": "not_found"})
                    break

                if job.progress != last_progress or job.status != last_status:
                    last_progress = job.progress
                    last_status = job.status
                    await websocket.send_json({
                        "job_id": job.id,
                        "status": job.status,
                        "progress": job.progress,
                        "message": job.message,
                        "result": job.result_refs or {},
                        "error": job.error_message,
                    })

                if job.status in ("completed", "failed", "cancelled"):
                    break
            finally:
                db.close()

            await asyncio.sleep(0.5)

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass

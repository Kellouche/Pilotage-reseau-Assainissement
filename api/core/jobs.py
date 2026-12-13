"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-12
Objet : Gestionnaire et suivi de la file de tâches asynchrones
================================================================================
"""

import logging
from datetime import UTC, datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from api.models import Job

logger = logging.getLogger("swmm_platform.jobs")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def create_job(
    db: Session,
    org_id: str,
    job_type: str,
    network_id: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> Job:
    """
    Crée et enregistre un nouveau Job dans la base de données.
    """
    job = Job(
        org_id=org_id,
        network_id=network_id,
        job_type=job_type,
        status="pending",
        progress=0,
        message="En attente de prise en charge par un worker...",
        result_refs=payload or {},
        created_at=_utc_now(),
        updated_at=_utc_now(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    logger.info("Job créé : id=%s type=%s network=%s org=%s", job.id, job_type, network_id, org_id)
    return job


def update_job(
    db: Session,
    job_id: str,
    progress: Optional[int] = None,
    message: Optional[str] = None,
    status: Optional[str] = None,
    result_refs: Optional[Dict[str, Any]] = None,
    error_message: Optional[str] = None,
) -> Optional[Job]:
    """
    Met à jour la progression et l'état d'un Job en base de données.
    """
    job = db.execute(select(Job).where(Job.id == job_id)).scalar_one_or_none()
    if not job:
        logger.warning("Tentative de mise à jour d'un job introuvable : %s", job_id)
        return None

    if status is not None:
        job.status = status

    if progress is not None:
        job.progress = max(0, min(100, int(progress)))

    if message is not None:
        job.message = str(message)

    if error_message is not None:
        job.error_message = str(error_message)

    if result_refs is not None:
        merged_results = dict(job.result_refs or {})
        merged_results.update(result_refs)
        job.result_refs = merged_results

    job.updated_at = _utc_now()
    db.commit()
    db.refresh(job)
    return job


def get_job(db: Session, job_id: str, org_id: Optional[str] = None) -> Optional[Job]:
    """
    Récupère un Job par son ID.
    Si org_id est spécifié, applique une isolation stricte (None si autre tenant).
    """
    stmt = select(Job).where(Job.id == job_id)
    if org_id is not None:
        stmt = stmt.where(Job.org_id == org_id)
    return db.execute(stmt).scalar_one_or_none()


def list_jobs(
    db: Session,
    org_id: str,
    network_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    skip: int = 0,
) -> List[Job]:
    """
    Liste les Jobs appartenant à une organisation, triés du plus récent au plus ancien.
    """
    stmt = select(Job).where(Job.org_id == org_id)
    if network_id is not None:
        stmt = stmt.where(Job.network_id == network_id)
    if status is not None:
        stmt = stmt.where(Job.status == status)

    stmt = stmt.order_by(desc(Job.created_at)).offset(skip).limit(limit)
    return list(db.execute(stmt).scalars().all())


def reconcilier_jobs_orphelins(db: Session, stale_seconds: int = 2100) -> int:
    """
    LOT P1-40 — solde les jobs 'running' sans mise à jour depuis plus de
    `stale_seconds` (time_limit Celery 1800 s + marge) : leur worker est
    mort, le job passe FAILED avec un message explicite — jamais de
    RUNNING fantôme. Les Simulation liées (id = job_id) sont soldées
    'failed' dans le même geste. Retourne le nombre de jobs soldés.
    """
    from datetime import timedelta

    seuil = _utc_now() - timedelta(seconds=stale_seconds)
    orphelins = (
        db.query(Job)
        .filter(Job.status == "running", Job.updated_at < seuil)
        .all()
    )
    if not orphelins:
        return 0

    from api.models import Simulation
    ids = [j.id for j in orphelins]
    for job in orphelins:
        job.status = "failed"
        job.error_message = (
            "Worker interrompu : le calcul n'a pas été soldé avant la "
            "coupure (réconciliation automatique au démarrage)."
        )
        job.updated_at = _utc_now()
    db.query(Simulation).filter(
        Simulation.id.in_(ids), Simulation.status == "running"
    ).update({"status": "failed"}, synchronize_session=False)
    db.commit()
    logger.warning(
        "Réconciliation : %d job(s) running orphelin(s) soldés FAILED", len(ids))
    return len(ids)


def rapporteur_etapes_job(job_id: str):
    """
    P3-49 — rapporteur des étapes réelles du moteur (`signaler_etape`) :
    écrit message et progression dans le Job, que l'interface interroge.
    Session dédiée à chaque écriture : jamais de commit de la session de
    calcul. La progression ne recule jamais ; un message identique n'est
    pas réécrit.
    """
    etat: Dict[str, Any] = {"progression": 0, "message": None}

    def _rapporter(message: str, pourcentage: Optional[int] = None) -> None:
        if message == etat["message"] and pourcentage in (None, etat["progression"]):
            return
        progression = None
        if pourcentage is not None and pourcentage >= etat["progression"]:
            progression = int(pourcentage)
            etat["progression"] = progression
        etat["message"] = message
        from api.database import SessionLocal
        db = SessionLocal()
        try:
            update_job(db, job_id, progress=progression, message=message)
        finally:
            db.close()

    return _rapporter


def controler_interruption(job_id: str, timeout_s: Optional[int] = None):
    """
    LOT P1-41 — fabrique le callable de contrôle coopératif passé au
    solveur SWMM : retourne 'cancelled' si le Job a été annulé en base,
    'timeout' si le délai du plan est dépassé, sinon None.
    Les lectures DB sont throttlées (≥ 5 s) : le solveur l'invoque à
    chaque pas de temps routé sans coût significatif.
    """
    import time

    debut = time.monotonic()
    etat = {"dernier_check": 0.0}

    def _check() -> Optional[str]:
        now = time.monotonic()
        if timeout_s is not None and (now - debut) > timeout_s:
            return "timeout"
        if now - etat["dernier_check"] < 5.0:
            return None
        etat["dernier_check"] = now
        from api.database import SessionLocal
        db = SessionLocal()
        try:
            statut = db.execute(
                select(Job.status).where(Job.id == job_id)
            ).scalar_one_or_none()
        finally:
            db.close()
        if statut == "cancelled":
            return "cancelled"
        return None

    return _check

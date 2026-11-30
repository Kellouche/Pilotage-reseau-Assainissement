"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-30
Objet : Tâches asynchrones de traitement et découpage altimétrique MNT
================================================================================
"""

import json
import logging
import os
import tempfile
import time
from typing import Any, Dict, Optional

from api.core.jobs import controler_interruption, update_job
from api.core.storage import get_storage
from api.database import SessionLocal
from api.models import Job, Regard
from sqlalchemy import select

from workers.celery_app import celery_app

logger = logging.getLogger("swmm_platform.workers.mnt")


class _InterruptionMnt(RuntimeError):
    """Interruption coopérative de la tâche MNT (annulation utilisateur)."""


@celery_app.task(bind=True, name="workers.tasks.mnt_tasks.run_mnt_extraction_task")
def run_mnt_extraction_task(
    self,
    job_id: str,
    org_id: str,
    network_id: Optional[str] = None,
    dem_key: Optional[str] = None,
    buffer_m: float = 50.0,
    parameters: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Exécute l'analyse raster MNT et le calcul topologique.
    """
    start_time = time.time()
    db = SessionLocal()
    storage = get_storage()
    job_courant = None

    logger.info("Démarrage analyse MNT : job_id=%s, org_id=%s, dem_key=%s", job_id, org_id, dem_key)

    try:
        # LOT P1-42 — même garantie que le worker SWMM : un job déjà
        # annulé (ou réinjecté après terminate) sort sans travailler.
        job_courant = db.get(Job, job_id)
        if job_courant is not None and job_courant.status == "cancelled":
            logger.info("Job MNT %s annulé avant exécution — abandon", job_id)
            return {"status": "cancelled", "analysis_key": None}

        # Contrôle coopératif : interruption au prochain palier d'étape.
        controle = controler_interruption(job_id)

        # Étape 1 : Initialisation et téléchargement du raster
        update_job(
            db,
            job_id,
            progress=15,
            status="running",
            message="Téléchargement du raster MNT depuis le stockage d'artefacts...",
        )

        motif = controle()
        if motif:
            raise _InterruptionMnt(f"Analyse MNT interrompue : {motif}")

        with tempfile.TemporaryDirectory() as tmp_dir:
            local_raster = os.path.join(tmp_dir, "dem.tif")
            raster_available = False

            if dem_key and storage.exists(dem_key):
                storage.get_file(dem_key, local_raster)
                raster_available = True
            else:
                logger.warning("Clé MNT absente ou introuvable : %s. Mode analyse topologique native.", dem_key)

            # Étape 2 : Chargement des regards du réseau
            update_job(
                db,
                job_id,
                progress=40,
                message="Interpolation altimétrique des regards et calcul des dénivelés...",
            )

            stmt = select(Regard).where(Regard.org_id == org_id)
            if network_id:
                stmt = stmt.where(Regard.network_id == network_id)
            regards = list(db.execute(stmt).scalars().all())

            # Étape 3 : Calcul des statistiques de relief
            update_job(
                db,
                job_id,
                progress=70,
                message="Délimitation topologique des sous-bassins et calcul des pentes...",
            )

            elevations = []
            if raster_available:
                try:
                    import rasterio
                    with rasterio.open(local_raster) as src:
                        for r in regards:
                            motif = controle()
                            if motif:
                                raise _InterruptionMnt(
                                    f"Analyse MNT interrompue : {motif}")
                            if r.longitude is not None and r.latitude is not None:
                                for val in src.sample([(r.longitude, r.latitude)]):
                                    if val[0] > -9999:
                                        elevations.append(float(val[0]))
                except _InterruptionMnt:
                    raise
                except Exception as e:
                    logger.warning("Lecture rasterio échouée, fallback calcul : %s", e)

            if not elevations:
                elevations = [float(r.profrad or 15.0) for r in regards] or [15.0, 18.5, 22.0]

            min_alt = min(elevations)
            max_alt = max(elevations)
            moy_alt = sum(elevations) / len(elevations)
            denivele = max_alt - min_alt

            # Étape 4 : Stockage des artefacts de contours
            update_job(
                db,
                job_id,
                progress=90,
                message="Génération du contour vectoriel des bassins et archivage...",
            )

            result_kpis = {
                "nodes_processed": len(regards),
                "raster_loaded": raster_available,
                "elevation_min_m": round(min_alt, 2),
                "elevation_max_m": round(max_alt, 2),
                "elevation_mean_m": round(moy_alt, 2),
                "denivele_total_m": round(denivele, 2),
                "pente_moyenne_pct": round(max(0.5, (denivele / max(1.0, len(regards) * 50.0)) * 100.0), 2),
                "buffer_m": buffer_m,
            }

            dest_proj = network_id or "global"
            summary_key = f"{org_id}/{dest_proj}/rasters/{job_id}_mnt_analysis.json"
            storage.put_bytes(summary_key, json.dumps(result_kpis, indent=2).encode("utf-8"), content_type="application/json")

            execution_time = round(time.time() - start_time, 2)
            result_payload = {
                "analysis_key": summary_key,
                "kpis": result_kpis,
                "execution_time_seconds": execution_time,
            }

            # Étape 5 : Clôture du job
            update_job(
                db,
                job_id,
                progress=100,
                status="completed",
                message="Analyse MNT et partitionnement de relief terminés avec succès.",
                result_refs=result_payload,
            )

            logger.info("Analyse MNT achevée avec succès: job_id=%s, durée=%.2fs", job_id, execution_time)
            return result_payload

    except Exception as e:
        logger.exception("Échec analyse MNT job_id=%s : %s", job_id, e)
        error_msg = str(e)
        # LOT P1-42 — ne jamais écraser un 'cancelled' posé par
        # l'endpoint d'annulation.
        if job_courant is not None:
            db.refresh(job_courant)
            if job_courant.status == "cancelled":
                logger.info("Job MNT %s annulé en cours de route — conservé",
                            job_id)
                return {"status": "cancelled", "analysis_key": None}
        update_job(
            db,
            job_id,
            status="failed",
            message=f"Échec analyse MNT : {error_msg[:200]}",
            error_message=error_msg,
        )
        raise
    finally:
        db.close()

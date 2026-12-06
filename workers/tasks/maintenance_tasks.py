"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Tâches de maintenance — purge des caches locaux multi-conteneurs (P1-46)
================================================================================
"""

import logging
import time
from pathlib import Path

from workers.celery_app import celery_app

logger = logging.getLogger("swmm_platform.workers.maintenance")


def _purger_repertoire(chemin: Path, age_max_secondes: float) -> int:
    """Supprime les fichiers de `chemin` plus vieux que `age_max_secondes`. Retourne le nombre purgé."""
    if not chemin.exists():
        return 0
    maintenant = time.time()
    purges = 0
    for f in chemin.iterdir():
        try:
            if f.is_file() and (maintenant - f.stat().st_mtime) > age_max_secondes:
                f.unlink()
                purges += 1
        except OSError as e:
            logger.warning("[purge] Impossible de supprimer %s : %s", f, e)
    return purges


@celery_app.task(name="workers.tasks.maintenance.purger_caches_locaux", bind=True, max_retries=0)
def purger_caches_locaux(self, age_max_heures: int = 24 * 7) -> dict:
    """
    P1-46 — purge du cache local de matérialisation GPKG (`data/.gpkg_cache`)
    et du cache de second niveau (`data/.shared_cache`).

    Ces répertoires sont des caches RECONSTITUABLES (GPKG re-téléchargé
    depuis l'ArtifactStore, entrées de cache recalculées) : la purge ne
    provoque aucune perte de données, seulement un re-remplissage à la
    prochaine utilisation. Bornée par défaut à 7 jours glissants.
    """
    from config.settings import env as _env

    age_max_secondes = float(age_max_heures) * 3600.0
    resultats = {}

    gpkg_cache = Path(_env("GPKG_CACHE_DIR", "data/.gpkg_cache"))
    resultats["gpkg_cache"] = _purger_repertoire(gpkg_cache, age_max_secondes)

    shared_cache = Path(_env("SHARED_CACHE_DIR", "data/.shared_cache"))
    resultats["shared_cache"] = _purger_repertoire(shared_cache, age_max_secondes)

    total = sum(resultats.values())
    logger.info("[purge] Caches locaux : %d fichier(s) purgé(s) %s", total, resultats)
    return {"purges": resultats, "total": total}


_STATUTS_SIM_TERMINAUX = ("completed", "failed", "cancelled")


@celery_app.task(name="workers.tasks.maintenance.purger_resultats_expires",
                 bind=True, max_retries=0)
def purger_resultats_expires(self) -> dict:
    """
    P1-48 — rétention des artefacts de simulation selon le plan de l'organisation.

    Pour chaque organisation, `retention_days` du profil (`api/core/quotas.py`)
    fixe l'âge maximal des artefacts `simulations/{id}/` dans l'ArtifactStore.
    Les lignes `simulations` (métadonnées, audit) sont CONSERVÉES : seule la
    charge binaire est purgées. Les versions GPKG (référence immuable) et les
    couches auxiliaires ne sont jamais touchées. Chaque purge est journalisée.
    """
    from datetime import UTC, datetime, timedelta

    from api.core.quotas import get_plan_limits
    from api.database import SessionLocal
    from api.models import Organization, Simulation
    from api.services.result_store import ResultRef, ResultStore, get_result_store
    from sqlalchemy import select

    db = SessionLocal()
    try:
        organisations = db.execute(select(Organization)).scalars().all()
        result_store = get_result_store()
        rapport = {}
        for org in organisations:
            plan = get_plan_limits(org.billing_plan)
            jours = int(plan.get("retention_days") or 30)
            cutoff = datetime.now(UTC) - timedelta(days=jours)
            sims = db.execute(
                select(Simulation).where(
                    Simulation.org_id == org.id,
                    Simulation.project_id.is_not(None),
                    Simulation.created_at < cutoff,
                    Simulation.status.in_(_STATUTS_SIM_TERMINAUX),
                )
            ).scalars().all()
            nb_objets = 0
            for sim in sims:
                try:
                    ref = ResultRef(org_id=str(org.id), project_id=str(sim.project_id),
                                    simulation_id=str(sim.id))
                    nb_objets += int(result_store.store.delete_prefix(
                        ResultStore.prefixe(ref)) or 0)
                except Exception as e:
                    logger.warning(
                        "[rétention] Purge artefacts sim %s impossible : %s", sim.id, e)
            rapport[org.id] = {
                "plan": org.billing_plan,
                "retention_days": jours,
                "simulations_exposees": len(sims),
                "artefacts_purges": nb_objets,
            }
            if sims:
                logger.info(
                    "[rétention] org=%s plan=%s rétention=%dj → %d simulation(s), "
                    "%d artefact(s) purgé(s)", org.id, org.billing_plan, jours,
                    len(sims), nb_objets)
        return {"organisations": rapport}
    finally:
        db.close()


@celery_app.task(name="workers.tasks.maintenance.verifier_chaines_audit",
                 bind=True, max_retries=0)
def verifier_chaines_audit(self) -> dict:
    """
    P2-23 — vérification périodique des chaînes de hash du journal d'audit.

    Recalcule chaque empreinte SHA-256 de chaque organisation et journalise
    une alerte si une rupture est détectée (altération, suppression ou
    insertion d'une entrée). Ne modifie jamais les données.
    """
    from api.database import SessionLocal
    from api.models import Organization
    from api.services.audit_chain import verifier_chaine_audit
    from sqlalchemy import select

    db = SessionLocal()
    try:
        orgs = db.execute(select(Organization.id)).scalars().all()
        rapport = {}
        ruptures = []
        for org_id in orgs:
            res = verifier_chaine_audit(db, org_id)
            rapport[org_id] = {
                "ok": res["ok"],
                "entrees_verifiees": res["entrees_verifiees"],
                "non_chaines": res["non_chaines"],
            }
            if not res["ok"]:
                ruptures.append({"org_id": org_id, **(res["premiere_rupture"] or {})})
        if ruptures:
            logger.error("[audit-chain] %d rupture(s) de chaîne détectée(s) : %s",
                         len(ruptures), ruptures)
        else:
            logger.info("[audit-chain] Chaînes intègres : %d organisation(s) vérifiée(s)",
                        len(orgs))
        return {"organisations": rapport, "ruptures": ruptures}
    finally:
        db.close()

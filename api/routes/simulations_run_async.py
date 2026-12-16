"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-16
Objet : Lanceur asynchrone Celery pour POST /simulations/run (LOT P1-38).

La route /run conserve l'exécution synchrone derrière le drapeau
`SIM_SYNC_FOR_TESTS` ; par défaut elle délègue ici : validations légères
(projet, quotas, bassin, ouvrage isolé) puis publication d'un Job Celery.
Toute la chaîne hydraulique est rejouée par `SimulationService.
executer_en_async` dans le worker — même moteur, même GPKG versionné,
même cache et même ResultStore que le chemin synchrone.
================================================================================
"""

import logging
from typing import Any, Dict

from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from api.core.security import TenantContext
from api.routes.simulations_contexte import (
    _identite_bassin_du_cache,
    _mode_demo_reseau,
    _org_id_requete,
)
from api.services.bassin_reference import resoudre_bassin
from api.services.simulation_service import (
    ContexteProjetIntrouvable,
    ContexteSimulationIntrouvable,
    ProjetAmbigu,
    resoudre_contexte_projet,
)

logger = logging.getLogger(__name__)


def _persister_cluster_pour_resolution(db: Session, org_id: str,
                                       project_id: str,
                                       resolution) -> int:
    """
    Matérialise la ligne Cluster ORM minimale quand la résolution ne trouve
    aucun cluster persisté — cas fréquent : le frontend recalcule la
    sectorisation avec `persist=false` (pas de verrou SQLite) donc aucune
    ligne Cluster n'existe pour le projet.

    Le worker n'exige que l'existence de la ligne (org_id + network_id) ;
    les statistiques seront complétées par le prochain recalcul persisté.
    Retourne l'id ORM ou None si aucun ancrage (exutoire) n'est disponible.
    """
    from sqlalchemy import or_

    from api.models import Cluster

    exutoire = resolution.exutoire_noeud
    bassin_ref = resolution.bassin_ref
    if resolution.statut == "RESOLU_MANUEL":
        # Bassin manuel : ancrage par bassin_ref uniquement (pas
        # d'exutoire de graphe — le moteur résout via M_<id>).
        if not bassin_ref:
            return None
    elif exutoire:
        exutoire = str(exutoire)
        bassin_ref = bassin_ref or f"exutoire:{exutoire}"
    else:
        return None

    conditions = [Cluster.bassin_ref == bassin_ref]
    if exutoire:
        conditions.append(Cluster.exutoire_noeud == exutoire)
    existant = db.query(Cluster).filter(
        Cluster.network_id == project_id,
        or_(*conditions),
    ).first()
    if existant is not None:
        return existant.id

    cluster = Cluster(
        org_id=org_id,
        network_id=project_id,
        nom=resolution.cluster_nom or exutoire or "Bassin",
        exutoire_noeud=exutoire,
        bassin_ref=bassin_ref,
    )
    db.add(cluster)
    db.flush()
    logger.info(
        "Cluster ORM matérialisé pour simulation async : id=%s projet=%s "
        "exutoire=%s bassin_ref=%s",
        cluster.id, project_id, exutoire, bassin_ref,
    )
    return cluster.id


def _resoudre_cluster_orm(db: Session, org_id: str, proj: Any,
                          gpkg_path: Any, payload: Any):
    """
    Résout l'identité cluster pour l'exécution async.

    Retourne (cluster_orm_id, moteur_cluster_id, bassin_ref_resolu,
    exutoire_noeud). `cluster_orm_id` est la PK ORM exigée par le worker
    (validation multi-tenant) ; `moteur_cluster_id` est l'identité
    transmise au moteur SWMM (espace GPKG/exutoire).
    """
    from api.models import Cluster

    if payload.bassin_ref:
        resolution = resoudre_bassin(
            db=db,
            network_id=proj.id,
            ref=payload.bassin_ref,
            gpkg_path=gpkg_path,
        )
        if resolution.statut in ("AMBIGU", "NON_TROUVE"):
            raise HTTPException(
                status_code=422,
                detail=f"Bassin non résolu ({resolution.statut}) : {resolution.detail}"
            )
        cluster_orm_id = resolution.cluster_orm_id
        if cluster_orm_id is None:
            # Sectorisation non persistée (persist=false côté carte) :
            # matérialiser la ligne ORM minimale au lieu de rejeter.
            cluster_orm_id = _persister_cluster_pour_resolution(
                db, org_id, proj.id, resolution)
        if cluster_orm_id is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Bassin résolu hors catalogue persisté : l'exécution "
                    "asynchrone exige un bassin rattaché à un cluster ORM "
                    "du projet (sectorisation enregistrée)."
                ),
            )
        _verifier_cluster_org(db, cluster_orm_id, org_id, proj.id)
        moteur_cluster_id = (
            resolution.cluster_id_moteur
            if resolution.cluster_id_moteur is not None
            else payload.cluster_id
        )
        logger.info(
            "Bassin résolu (async) : ref=%s -> statut=%s source=%s "
            "cluster_orm=%s moteur=%s",
            payload.bassin_ref, resolution.statut, resolution.source,
            cluster_orm_id, moteur_cluster_id,
        )
        return (cluster_orm_id, moteur_cluster_id,
                resolution.bassin_ref or payload.bassin_ref,
                resolution.exutoire_noeud)

    if payload.cluster_id is None:
        raise HTTPException(
            status_code=400,
            detail="Règle hydraulique d'ingénierie : La sectorisation préalable en bassins versants d'exutoires est obligatoire avant la simulation SWMM. Veuillez sélectionner un bassin versant à simuler."
        )

    try:
        cid_int = int(payload.cluster_id)
    except (TypeError, ValueError):
        cid_int = None
    cluster = db.get(Cluster, cid_int) if cid_int is not None else None
    if cluster is not None:
        _verifier_cluster_org(db, cluster.id, org_id, proj.id)
        return (cluster.id, payload.cluster_id, None, None)

    # Identifiant non entier (exutoire_noeud, nom) : résolution contextuelle
    resolution = resoudre_bassin(
        db=db, network_id=proj.id, ref=str(payload.cluster_id),
        gpkg_path=gpkg_path,
    )
    if (resolution.statut in ("AMBIGU", "NON_TROUVE")):
        raise HTTPException(
            status_code=422,
            detail=("Bassin non résolu pour l'exécution asynchrone : "
                    f"{resolution.detail or resolution.statut}")
        )
    cluster_orm_id = resolution.cluster_orm_id
    if cluster_orm_id is None:
        cluster_orm_id = _persister_cluster_pour_resolution(
            db, org_id, proj.id, resolution)
    if cluster_orm_id is None:
        raise HTTPException(
            status_code=422,
            detail=("Bassin non résolu pour l'exécution asynchrone : "
                    f"{resolution.detail or resolution.statut}")
        )
    _verifier_cluster_org(db, cluster_orm_id, org_id, proj.id)
    return (cluster_orm_id,
            resolution.cluster_id_moteur or payload.cluster_id,
            resolution.bassin_ref, resolution.exutoire_noeud)


def _verifier_cluster_org(db: Session, cluster_orm_id: int,
                          org_id: str, project_id: str) -> None:
    """ stealth 404 : un cluster hors org/projet est indistinguable
    d'une ressource inexistante."""
    from api.models import Cluster
    cluster = db.get(Cluster, int(cluster_orm_id))
    if (cluster is None
            or getattr(cluster, "org_id", None) != org_id
            or str(getattr(cluster, "network_id", "")) != str(project_id)):
        raise HTTPException(status_code=404, detail="Ressource introuvable")


def lancer_run_async(payload: Any, db: Session,
                     tenant: TenantContext) -> JSONResponse:
    """
    POST /simulations/run — mode asynchrone (défaut, LOT P1-38).

    Validations synchrones légères puis 202 + job_id ; le moteur SWMM
    s'exécute dans le worker Celery (`run_swmm_simulation_task` →
    `SimulationService.executer_en_async`).
    """
    from api import crud
    from api.core.jobs import create_job, update_job
    from api.core.quotas import (
        check_concurrent_simulations_quota,
        check_simulations_per_month_quota,
    )

    org_id = _org_id_requete(tenant)

    # 1. Projet + GPKG versionné (mêmes erreurs que le chemin synchrone)
    try:
        contexte = resoudre_contexte_projet(
            db, org_id,
            project_id=payload.project_id,
            autoriser_demo=_mode_demo_reseau())
    except ProjetAmbigu as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (ContexteProjetIntrouvable, ContexteSimulationIntrouvable):
        raise HTTPException(
            status_code=404,
            detail="Réseau hydraulique introuvable pour ce projet.")

    proj = contexte.project
    gpkg_path = contexte.gpkg_path
    if proj is None:
        raise HTTPException(
            status_code=422,
            detail=("Exécution asynchrone indisponible en mode démo sans "
                    "projet persisté ; associez la requête à un projet ou "
                    "utilisez SIM_SYNC_FOR_TESTS pour le chemin synchrone."))

    # 2. Quotas plan (P0-09) : calculs simultanés + volume mensuel
    _org_quota = getattr(tenant, "org", None)
    for verif_quota in (
        lambda: check_concurrent_simulations_quota(db, _org_quota),
        lambda: check_simulations_per_month_quota(db, _org_quota),
    ):
        autorise, motif_quota = verif_quota()
        if not autorise:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=motif_quota)

    # 3. Identité cluster : ORM (worker) + moteur (PySWMM) + références
    #    métier pour la persistance et l'empreinte de cache.
    (cluster_orm_id, moteur_cluster_id,
     bassin_ref_resolu, exutoire_noeud) = _resoudre_cluster_orm(
        db, org_id, proj, gpkg_path, payload)

    # 4. Garde-fou ouvrage isolé (identique au synchrone)
    identite_bassin = _identite_bassin_du_cache(gpkg_path, moteur_cluster_id)
    if identite_bassin and identite_bassin.get("est_isole"):
        nom_b = identite_bassin.get("nom") or moteur_cluster_id
        raise HTTPException(
            status_code=422,
            detail=(f"Le bassin demandé ({nom_b}) est un ouvrage isolé "
                    "sans réseau collecteur amont. Les simulations "
                    "dynamiques SWMM 5.2 sont inapplicables."))

    # 4bis. P3-53 : apports DWF validés avant la création du job, avec le
    #    même filtre par bassin que le worker. Un apport non réconcilié
    #    renvoie le même 422 détaillé que le chemin synchrone (liste des
    #    apports en cause), au lieu d'un job en échec au message brut.
    #    Sans effet de bord : dwf_compatibles_seulement=True (exclusions
    #    journalisées) est laissé au worker.
    if not getattr(payload, "dwf_compatibles_seulement", False):
        from api.services.apports_dwf_service import (
            ApportsDwfIncompatiblesError,
            preparer_apports_pour_simulation,
        )
        try:
            preparer_apports_pour_simulation(
                db, proj, dwf_actif=payload.dwf_actif,
                version_meta=contexte.version_meta, gpkg_path=gpkg_path,
                dwf_compatibles_seulement=False,
                cluster_id=cluster_orm_id)
        except ApportsDwfIncompatiblesError as e:
            raise HTTPException(status_code=422, detail={
                "message": str(e),
                "apports_incompatibles": e.details,
            })

    # 5. Paramètres worker : contrat SimulationRunRequest + identités
    #    résolues. `cluster_id_brut` préserve la valeur client pour
    #    l'empreinte de cache (parité exacte avec le synchrone).
    parametres_worker: Dict[str, Any] = payload.model_dump()
    parametres_worker.update({
        "cluster_id": cluster_orm_id,
        "cluster_id_brut": payload.cluster_id,
        "moteur_cluster_id": moteur_cluster_id,
        "project_id": proj.id,
        "scenario_pluie": payload.scenario_key,
        "bassin_ref_resolu": bassin_ref_resolu,
        "exutoire_noeud": exutoire_noeud,
    })
    # `duree_heures=None` est conservé tel quel : le moteur applique son
    # propre défaut (scénario/BMS), comme le chemin synchrone.
    scenario_pluie = payload.scenario_key or "pluie_decennale"
    duree_heures = float(payload.duree_heures) if payload.duree_heures is not None else 24.0

    # 6. Job + ligne Simulation (id = job_id, vérifié par le worker)
    job = create_job(
        db=db,
        org_id=org_id,
        job_type="simulation_swmm",
        network_id=proj.id,
        payload={
            "cluster_id": cluster_orm_id,
            "moteur_cluster_id": moteur_cluster_id,
            "project_id": proj.id,
            "bassin_ref": bassin_ref_resolu,
            "parameters": parametres_worker,
            "scenario_pluie": scenario_pluie,
            "duree_heures": duree_heures,
        },
    )
    sim_obj = crud.create_simulation(
        db=db,
        cluster_id=cluster_orm_id,
        job_id=job.id,
        parameters=parametres_worker,
        created_by=getattr(getattr(tenant, "actor", None), "id", None),
        org_id=org_id,
        project_id=proj.id,
        scenario_pluie=scenario_pluie,
        duree_heures=duree_heures,
    )
    parametres_worker["simulation_id"] = sim_obj.id

    # 7. Publication Celery — JAMAIS d'exécution synchrone de repli
    try:
        from workers.tasks.swmm_tasks import run_swmm_simulation_task
        run_swmm_simulation_task.apply_async(
            kwargs={
                "job_id": job.id,
                "org_id": org_id,
                "network_id": proj.id,
                "scenario_pluie": scenario_pluie,
                "duree_heures": duree_heures,
                "parameters": parametres_worker,
            },
            # LOT P1-41 — task_id = job_id : POST /jobs/{id}/cancel peut
            # révoquer la tâche Celery par revoke(job_id).
            task_id=job.id,
        )
    except Exception as exc:
        # Mode eager (dev, CELERY_TASK_ALWAYS_EAGER) : apply_async exécute
        # la tâche en ligne — l'exception peut venir du MOTEUR (INP
        # invalide, apports DWF incompatibles…), pas du broker. Le worker a
        # alors déjà marqué le job 'failed' avec l'erreur réelle : on
        # renvoie 202 pour que le frontend sonde /jobs/{id} et affiche la
        # vraie cause au lieu d'un 503 « service indisponible » muet.
        try:
            db.expire(job)
            db.refresh(job)
        except Exception:
            pass
        if getattr(job, "status", None) == "failed":
            logger.info(
                "Tâche exécutée en ligne (eager) et échouée : job=%s "
                "org=%s — erreur réelle dans job.error_message",
                job.id, org_id,
            )
            return JSONResponse(
                status_code=status.HTTP_202_ACCEPTED,
                content={
                    "job_id": job.id,
                    "simulation_id": sim_obj.id,
                    "status": "failed",
                    "cluster_id": cluster_orm_id,
                    "project_id": proj.id,
                },
            )
        logger.error(
            "Échec de publication Celery pour /run job %s (org %s) : %s",
            job.id, org_id, exc,
        )
        update_job(
            db,
            job.id,
            status="failed",
            message="Publication de la tâche asynchrone impossible.",
            error_message=f"Broker Celery indisponible : {exc}",
        )
        sim_obj.status = "failed"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=("Service de calcul asynchrone temporairement "
                    "indisponible. Réessayez ultérieurement."),
        )

    logger.info(
        "POST /simulations/run accepté en async : job=%s org=%s projet=%s "
        "cluster_orm=%s moteur=%s",
        job.id, org_id, proj.id, cluster_orm_id, moteur_cluster_id,
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "job_id": job.id,
            "simulation_id": sim_obj.id,
            "status": "queued",
            "cluster_id": cluster_orm_id,
            "project_id": proj.id,
        },
    )

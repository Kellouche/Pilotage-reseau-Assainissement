"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-27
Date de modification : 2026-12-10
Objet : Endpoints scores/statistiques qualite, validation incrementale, export CSV et etat du cache (P2-24 lot 2 : calcul bassins extrait vers services/qualite_bassins_service.py).
================================================================================
"""

import asyncio
import csv
import logging
import os
from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session
from src.analyse_qualite_gpkg import analyser_qualite_gpkg

from api.core.security import TenantContext, require_role
from api.database import get_db
from api.services.qualite_bassins_service import (
    calculer_scores_bassins,
    resoudre_rapport_qualite,
)
from api.services.qualite_cache_service import (
    _appliquer_statuts_anomalies,
    _cache_qualite,
    _empreinte_couches_aux,
    get_active_project_and_gpkg,
    reinitialiser_cache_qualite,
)
from api.services.qualite_config_service import (
    config_effective as config_qualite_effective,
)
from api.services.qualite_config_service import (
    config_pour_contexte,
    empreinte_config,
)

router = APIRouter(prefix="/qualite", tags=["Qualité réseau — Scores & exports"])


logger = logging.getLogger(__name__)

@router.get("/scores", response_model=Dict[str, Any])
async def get_scores_qualite(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Récupère les scores de qualité calculés.
    """
    global _cache_qualite

    gpkg_target, project_name = get_active_project_and_gpkg(db, ctx)
    if (_cache_qualite["rapport"] is None or
        (gpkg_target and _cache_qualite.get("gpkg_path") != str(gpkg_target))):
        if gpkg_target and gpkg_target.exists():
            _proj_q, cfg_q = config_pour_contexte(db, ctx)
            rapport = await asyncio.to_thread(
                analyser_qualite_gpkg, gpkg_target, project_name, None, cfg_q)
            _cache_qualite["rapport"] = rapport
            _cache_qualite["timestamp"] = datetime.now().timestamp()
            _cache_qualite["gpkg_path"] = str(gpkg_target)
        else:
            raise HTTPException(
                status_code=404,
                detail="Aucun score de qualité disponible."
            )

    return _cache_qualite["rapport"]["scores_qualite"]


@router.get("/statistiques", response_model=Dict[str, Any])
async def get_statistiques_reseau(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Récupère les statistiques globales du réseau.
    """
    global _cache_qualite

    gpkg_target, project_name = get_active_project_and_gpkg(db, ctx)
    if (_cache_qualite["rapport"] is None or
        (gpkg_target and _cache_qualite.get("gpkg_path") != str(gpkg_target))):
        if gpkg_target and gpkg_target.exists():
            _proj_q, cfg_q = config_pour_contexte(db, ctx)
            rapport = await asyncio.to_thread(
                analyser_qualite_gpkg, gpkg_target, project_name, None, cfg_q)
            _cache_qualite["rapport"] = rapport
            _cache_qualite["timestamp"] = datetime.now().timestamp()
            _cache_qualite["gpkg_path"] = str(gpkg_target)
        else:
            raise HTTPException(
                status_code=404,
                detail="Aucune statistique disponible."
            )

    return _cache_qualite["rapport"]["statistiques_globales"]


@router.post("/valider-incremental", response_model=Dict[str, Any])
def valider_incremental(
    request: Dict[str, Any],
    ctx: TenantContext = Depends(require_role("engineer"))
):
    """Validation incrémentale sur un sous-ensemble de conduites.

    Corps attendu: {"ids_conduites": [1, 2, 3]}
    """
    ids = request.get("ids_conduites")
    if not ids or not isinstance(ids, list):
        raise HTTPException(status_code=400, detail="ids_conduites requis (liste d'entiers)")

    try:
        from src.qualite_reseau import QualiteReseau
        analyseur = QualiteReseau()
        try:
            result = analyseur.valider_incremental([int(i) for i in ids])
            return result
        finally:
            analyseur.fermer_connexion()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur validation incrémentale: {str(e)}")


@router.get("/scores-bassins", response_model=Dict[str, Any])
def get_scores_qualite_par_bassin(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Scores de qualité par bassin (cluster) : score global + détail par
    dimension (complétude, topologie, géométrie, hydraulique, altimétrie),
    anomalies actives et distribution de sévérité. Lit le cache d'audit
    (mémoire puis disque) — ne déclenche jamais de recalcul.
    """
    rapport = resoudre_rapport_qualite(db, ctx)
    rapport = _appliquer_statuts_anomalies(rapport, db, ctx)
    try:
        return calculer_scores_bassins(db, ctx, rapport)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erreur calcul scores par bassin: {str(e)}"
        )


_DIMENSIONS_VERDICT = ("completude", "topologie", "geometrie",
                       "hydraulique", "altimetrie")


def _resume_global(scores_qualite: Dict[str, Any]) -> Dict[str, Any]:
    """Verdict réseau = plus faible score parmi les dimensions (règle
    d'affichage de la page /qualite), avec le détail par dimension."""
    dimensions = {}
    for dim in _DIMENSIONS_VERDICT:
        d = scores_qualite.get(dim) or {}
        dimensions[dim] = {
            "score_qualite": d.get("score_qualite"),
            "total_anomalies": d.get("total_anomalies", 0),
        }
    scores_valides = [v["score_qualite"] for v in dimensions.values()
                      if v["score_qualite"] is not None]
    return {
        "score_qualite": round(min(scores_valides), 1) if scores_valides else None,
        "dimensions": dimensions,
        "total_anomalies": (scores_qualite.get("global") or {}).get(
            "total_anomalies_hors_informatif"),
    }


@router.get("/resume", response_model=Dict[str, Any])
def resume_qualite_bassin(
    bassin: str = "tous",
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Synthèse qualité légère pour la modale de simulation : verdict global,
    détail par dimension et scores des bassins demandés — sans recalcul
    (lecture du cache d'audit). `bassin` = cluster_id ORM, bassin_ref ou
    « tous » (défaut).
    """
    rapport = resoudre_rapport_qualite(db, ctx)
    rapport = _appliquer_statuts_anomalies(rapport, db, ctx)

    # Fraîcheur : l'audit est « obsolète » si le réseau ou la config a
    # changé depuis sa production (empreintes comparées au cache).
    gpkg_target, _ = get_active_project_and_gpkg(db, ctx)
    try:
        empreinte_aux = _empreinte_couches_aux(db, ctx)
        _proj_q, cfg_q = config_pour_contexte(db, ctx)
        emp_config = empreinte_config(config_qualite_effective(cfg_q))
        obsolete = bool(
            gpkg_target is None
            or rapport.get("_empreinte_aux") != empreinte_aux
            or rapport.get("_empreinte_config") != emp_config
        )
    except Exception:
        obsolete = None

    result = calculer_scores_bassins(db, ctx, rapport)
    bassins = result.get("bassins") or []
    cible = str(bassin or "tous").strip().lower()
    if cible in ("", "tous", "all", "null", "undefined"):
        selection = bassins
    else:
        # Accepte : cluster_id ORM, bassin_ref (« exutoire:X »), nom de
        # bassin, ou exutoire_id nu (« X » / « exutoire:X »).
        cible_exutoire = cible.removeprefix("exutoire:")
        selection = [
            b for b in bassins
            if str(b.get("cluster_id")) == cible
            or str(b.get("bassin_ref") or "").lower() == cible
            or str(b.get("exutoire_noeud") or "").lower() == cible_exutoire
            or str(b.get("nom_bassin") or "").lower() == cible
        ]

    return {
        "date_analyse": rapport.get("date_analyse"),
        "obsolete": obsolete,
        "global": _resume_global(rapport.get("scores_qualite") or {}),
        "bassin_trouve": len(selection) > 0 if cible not in (
            "", "tous", "all", "null", "undefined") else None,
        "bassins": selection,
        "nb_bassins": len(bassins),
    }


@router.post("/export-csv")
def exporter_anomalies_csv(
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Exporte les anomalies détectées au format CSV.
    L'export se fait en arrière-plan.
    """
    try:
        # Créer le répertoire d'export s'il n'existe pas
        export_dir = "exports"
        os.makedirs(export_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        fichier_export = f"{export_dir}/anomalies_qualite_{timestamp}.csv"

        # Lancer l'export en arrière-plan
        background_tasks.add_task(_export_async, fichier_export)

        return {
            "message": "Export CSV lancé en arrière-plan",
            "fichier_destination": fichier_export,
            "status": "en_cours"
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erreur lors du lancement de l'export: {str(e)}"
        )


@router.get("/cache/status")
def get_cache_status(
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Vérifie l'état du cache d'analyse qualité.
    """
    global _cache_qualite

    maintenant = datetime.now().timestamp()

    if _cache_qualite["timestamp"] is None:
        status_cache = "vide"
        age_secondes = None
    else:
        age_secondes = maintenant - _cache_qualite["timestamp"]
        if age_secondes < _cache_qualite["duree_validite"]:
            status_cache = "valide"
        else:
            status_cache = "expire"

    return {
        "status_cache": status_cache,
        "age_cache_secondes": age_secondes,
        "duree_validite_secondes": _cache_qualite["duree_validite"],
        "derniere_mise_a_jour": datetime.fromtimestamp(_cache_qualite["timestamp"]).isoformat() if _cache_qualite["timestamp"] else None,
        "analyse_disponible": _cache_qualite["rapport"] is not None
    }


@router.delete("/cache")
def clear_cache(
    ctx: TenantContext = Depends(require_role("admin"))
):
    """
    Vide le cache d'analyse qualité.
    """
    reinitialiser_cache_qualite()
    return {"message": "Cache d'analyse qualité vidé"}


# ---------------------------------------------------------------------------
# Endpoints de correction directe des anomalies (Lot 4 - Actions directes)
# ---------------------------------------------------------------------------


def _export_async(fichier_destination: str):
    """Fonction d'export asynchrone au format CSV."""
    try:
        global _cache_qualite

        if _cache_qualite["rapport"] is None:
            logger.info("Aucun rapport disponible pour l'export")
            return

        rapport = _cache_qualite["rapport"]
        with open(fichier_destination, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["categorie", "id_conduite", "severite", "description", "latitude", "longitude"])
            for cat, items in rapport.get("anomalies", {}).items():
                for item in items:
                    writer.writerow([
                        cat,
                        item.get("id_conduite", ""),
                        item.get("severite", ""),
                        item.get("description", ""),
                        item.get("latitude", ""),
                        item.get("longitude", "")
                    ])

        logger.info(f"Export CSV termine: {fichier_destination}")

    except Exception as e:
        logger.error(f"Erreur lors de l'export CSV: {e}")

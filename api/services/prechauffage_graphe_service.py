"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-15
Objet : P3-31 — préchauffage du graphe réseau sur les clés réellement
        utilisées par les simulations (GPKG effectif des projets actifs)
================================================================================

Historique : le démarrage préchauffait `_get_graph()` sans argument, donc la
clé « default » (GPKG de démonstration global), qu'aucun appel d'exécution
n'utilise : ≈ 11 s de calcul perdues à chaque démarrage, et la première
simulation d'un projet réel restait à froid.

Ici, les projets non archivés les plus récemment simulés (à défaut les plus
récemment modifiés) sont résolus vers leur GPKG effectif — le même chemin
que celui passé au moteur — puis préchauffés UN PAR UN : la construction
« single-flight » de `_get_graph` fait attendre une requête concurrente sur
la même clé au lieu de recalculer, et le cache disque partagé (pickle) rend
le préchauffage quasi gratuit (≈ 0,3 s) dès qu'un graphe a déjà été bâti.
"""

import logging
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

logger = logging.getLogger("swmm_platform.services.prechauffage_graphe")


def projets_a_prechauffer(db: Session, limite: int) -> List[str]:
    """Identifiants des projets actifs à préchauffer, du plus récent au plus ancien."""
    from api.models import Project, Simulation

    if limite <= 0:
        return []
    derniere_sim = func.max(Simulation.created_at)
    recents = (
        db.query(Simulation.project_id)
        .join(Project, Project.id == Simulation.project_id)
        .filter(Project.is_archived.is_(False))
        .group_by(Simulation.project_id)
        .order_by(derniere_sim.desc())
        .limit(limite)
        .all()
    )
    ids = [pid for (pid,) in recents if pid]
    if len(ids) < limite:
        complement = (
            db.query(Project.id)
            .filter(Project.is_archived.is_(False))
            .order_by(Project.updated_at.desc())
            .limit(limite * 2)
            .all()
        )
        for (pid,) in complement:
            if pid not in ids:
                ids.append(pid)
            if len(ids) >= limite:
                break
    return ids


def prechauffer_graphes(limite: Optional[int] = None) -> List[str]:
    """Préchauffe le graphe des projets actifs ; retourne les chemins traités.

    Tolérant : un projet sans GPKG résoluble ou dont le graphe échoue est
    journalisé puis ignoré — le démarrage de l'API n'en dépend jamais.
    """
    from config.settings import settings

    from api.database import SessionLocal
    from api.models import Project
    from api.routes.clusters import _get_graph
    from api.services.simulation_cache_service import resoudre_gpkg_effectif_pour_projet

    if limite is None:
        limite = settings.graph_prewarm_projects
    db = SessionLocal()
    try:
        chemins: List[str] = []
        couches_par_chemin: dict = {}  # P2-44 : même clé de cache que les routes
        for pid in projets_a_prechauffer(db, limite):
            try:
                projet = db.get(Project, pid)
                chemin = resoudre_gpkg_effectif_pour_projet(db, projet)
                if chemin is not None and str(chemin) not in chemins:
                    from api.services.couches_operation import resolution_pour_operation
                    couches_par_chemin[str(chemin)] = resolution_pour_operation(db, projet, chemin, "graphe")[0]
            except Exception as exc:
                logger.warning("Préchauffage graphe : GPKG du projet %s non résolu (%s)", pid, exc)
                continue
            if chemin is not None and str(chemin) not in chemins:
                chemins.append(str(chemin))
    finally:
        db.close()

    prets: List[str] = []
    for chemin_gpkg in chemins:
        try:
            couches = couches_par_chemin.get(chemin_gpkg)
            _get_graph(chemin_gpkg, **({"couches": couches} if couches is not None else {}))
            prets.append(chemin_gpkg)
        except Exception as exc:
            logger.warning("Préchauffage graphe ignoré pour %s : %s", chemin_gpkg, exc)
    logger.info("Graphe réseau préchauffé pour %d projet(s) actif(s)", len(prets))
    return prets

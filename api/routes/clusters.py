"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-16
Objet : Endpoints de sectorisation, détection de bassins et sous-bassins
================================================================================
"""

import logging
import math
import threading
from pathlib import Path
from typing import Any, Dict, Optional

import networkx as nx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from api import crud, schemas
from api.core.security import TenantContext, require_role
from api.database import get_db
from api.models import Project

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/clusters", tags=["Clusters"])

# Cache du graphe et état

_GRAPH_CACHES: Dict[str, nx.DiGraph] = {}
_GRAPH_STATUS = "pending"  # pending | building | ready | error
# P3-31 — construction « single-flight » : un verrou par clé de graphe.
# Sans lui, le job de simulation et les requêtes concurrentes du cockpit
# (apports, qualité…) reconstruisaient chacun le même graphe de 11 000
# nœuds en parallèle (4 × ≈16 s sous contention GIL ≈ 80 s mesurées).
_GRAPH_BUILD_LOCKS: Dict[str, threading.Lock] = {}
_GRAPH_BUILD_LOCKS_GUARD = threading.Lock()


def _verrou_construction(cache_key: str) -> threading.Lock:
    """Retourne le verrou dédié à une clé de graphe (créé à la demande)."""
    with _GRAPH_BUILD_LOCKS_GUARD:
        verrou = _GRAPH_BUILD_LOCKS.get(cache_key)
        if verrou is None:
            verrou = threading.Lock()
            _GRAPH_BUILD_LOCKS[cache_key] = verrou
        return verrou


def _log_cluster(*args, **kwargs):
    """Affiche les logs d'analyse des clusters sauf si le mode silencieux est actif."""
    from config.settings import env
    kwargs.pop("flush", None)  # print() legacy — logger n'accepte pas ce kwarg
    if env("DRAINPILOT_SILENT").lower() not in ("1", "true", "yes"):
        logger.info(*args, **kwargs)


def _get_current_user_from_request(request: Request, db: Session):
    """Extrait l'utilisateur authentifié depuis le cookie ou l'en-tête Bearer."""
    if not request:
        return None
    token = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1]
    if not token:
        return None
    try:
        from api.core.auth import decode_token
        from api.models import User
        payload = decode_token(token)
        if not payload or not payload.get("sub"):
            return None
        user = db.query(User).filter(User.id == payload["sub"], User.is_active.is_(True)).first()
        if not user or not user.email_verified:
            return None
        return user
    except Exception:
        return None


def _json_safe(value):
    """Convertit les valeurs pandas/NumPy non conformes JSON en valeurs sûres."""
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set):
        return [_json_safe(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value

def _get_graph(chemin_gpkg: Optional[str] = None, couches=None):
    """Graphe en cache, construit une fois par contenu GPKG (SHA-256 + chemin)
    et par mappage de couches (P2-44 : empreinte ; None → historique)."""
    global _GRAPH_CACHES, _GRAPH_STATUS
    if chemin_gpkg:
        # Clé content-adressée : deux versions GPKG distinctes ne partagent
        # jamais le même graphe, même si le chemin source est réutilisé.
        try:
            from api.services.gpkg_versions import sha256_fichier
            empreinte = sha256_fichier(Path(chemin_gpkg))[:16]
            cache_key = f"{empreinte}|{chemin_gpkg}"
        except Exception:
            cache_key = str(chemin_gpkg)
        if couches is not None:
            cache_key = f"{cache_key}|couches:{couches.empreinte[:16]}"
    else:
        cache_key = "default"
    G_memoire = _GRAPH_CACHES.get(cache_key)
    if G_memoire is not None:
        _marquer_recent(cache_key)
        return G_memoire
    with _verrou_construction(cache_key):
        # Double vérification : un autre thread a pu construire le graphe
        # pendant l'attente du verrou — on le sert sans recalcul.
        G_memoire = _GRAPH_CACHES.get(cache_key)
        if G_memoire is not None:
            return G_memoire
        return _charger_ou_construire_graphe(cache_key, chemin_gpkg, **({"couches": couches} if couches is not None else {}))


def _marquer_recent(cache_key: str) -> None:
    """LRU : replace la clé en fin d'ordre d'insertion (dict ordonné)."""
    try:
        _GRAPH_CACHES[cache_key] = _GRAPH_CACHES.pop(cache_key)
    except KeyError:
        pass


def _memoriser_graphe(cache_key: str, G) -> None:
    """Range un graphe en mémoire, borné en LRU (P3-31 piste 3).

    Le vidage global à chaque import ayant disparu, la mémoire est bornée
    par `GRAPH_CACHE_MAX_MEMOIRE` : un graphe évincé reste sur le cache
    disque partagé (relecture ≈ 0,3 s pour 11 000 nœuds).
    """
    from config.settings import settings
    _GRAPH_CACHES.pop(cache_key, None)
    _GRAPH_CACHES[cache_key] = G
    maximum = max(1, int(settings.graph_cache_max_memoire))
    while len(_GRAPH_CACHES) > maximum:
        _GRAPH_CACHES.pop(next(iter(_GRAPH_CACHES)), None)


def _charger_ou_construire_graphe(cache_key: str, chemin_gpkg: Optional[str], couches=None):
    """Sert le graphe depuis le cache disque partagé ou le construit (sous verrou)."""
    global _GRAPH_STATUS
    # LOT P1-45 — second niveau partagé (disque pickle) : un worker
    # ayant déjà construit ce graphe (même sha256|chemin) le sert
    # aux autres sans recalcul ni redémarrage.
    from api.core.shared_cache import get_shared_cache
    _partage = get_shared_cache("graphe_reseau", max_items=16)
    G_partage = _partage.get(cache_key)
    if G_partage is not None:
        _memoriser_graphe(cache_key, G_partage)
        _GRAPH_STATUS = "ready"
        _log_cluster(f"[clusters] Graph served from shared disk cache for {cache_key}.", flush=True)
        return G_partage
    _GRAPH_STATUS = "building"
    try:
        from src.domain.graphe_reseau import construire_graphe
        _log_cluster(f"[clusters] Building graph for {cache_key}...", flush=True)
        G = construire_graphe(chemin_gpkg, **({"couches": couches} if couches is not None else {}))
        _memoriser_graphe(cache_key, G)
        _partage.put(cache_key, G)
        _GRAPH_STATUS = "ready"
        _log_cluster(f"[clusters] Graph built and cached for {cache_key}.", flush=True)
    except Exception as e:
        _GRAPH_STATUS = "error"
        _log_cluster(f"[clusters] ERROR building graph: {e}", flush=True)
        raise
    return G


def executer_audit_qualite(gpkg_path, project_name, contexte_terrain=None,
                           config_qualite=None, couches=None):
    """
    Synchrone (P2-32) : récupère le graphe du domaine (cache partagé ou
    construction) puis lance l'audit qualité avec ce graphe, pour un
    décompte unique des regards isolés.

    À exécuter via `asyncio.to_thread` depuis les routes `async def` : la
    construction du graphe (et l'empreinte SHA-256 du GPKG) est bloquante
    et ne doit jamais s'exécuter dans la boucle d'événements.
    """
    from src.analyse_qualite_gpkg import analyser_qualite_gpkg

    graphe = None
    try:
        graphe = _get_graph(str(gpkg_path), **({"couches": couches} if couches is not None else {}))
    except Exception as exc:
        logger.warning("[qualite] Graphe indisponible, l'audit le "
                       "reconstruira et signalera l'échec : %s", exc)
    rapport = analyser_qualite_gpkg(gpkg_path, project_name, contexte_terrain, config_qualite, graphe,
                                   **({"couches": couches} if couches is not None else {}))
    rapport["_empreinte_couches"] = couches.empreinte if couches is not None else "historique"
    return rapport

_CLUSTERS_CACHE = {}
_CLUSTERS_LOCK = threading.Lock()


def _get_clusters_disk_cache_path(chemin_gpkg: Optional[str]) -> Optional[Path]:
    if not chemin_gpkg:
        return None
    return Path(chemin_gpkg).with_suffix(".clusters_cache.json")


def _set_graph_status(value: str) -> None:
    """Mutateur du statut graphe — nécessaire car _GRAPH_STATUS est une
    chaîne réassignée : les modules consommateurs ne peuvent pas la
    partager par import (liaison figée à l'import)."""
    global _GRAPH_STATUS
    _GRAPH_STATUS = value


def _reset_graph_cache():
    """Vide TOUS les caches graphe/clusters, toutes organisations confondues.

    Réservé aux tests et à la maintenance. Les routes métier utilisent
    l'invalidation ciblée (`api.services.invalidation_graphe_service`).
    """
    global _GRAPH_STATUS
    _GRAPH_CACHES.clear()
    _CLUSTERS_CACHE.clear()
    # LOT P1-45 — le rebuild admin invalide aussi le second niveau disque.
    try:
        from api.core.shared_cache import get_shared_cache
        get_shared_cache("graphe_reseau").invalidate_all()
    except Exception:
        pass
    _set_graph_status("pending")

def get_graph_status():
    """Return current graph cache status."""
    return _GRAPH_STATUS


@router.get("", response_model=schemas.ClusterListResponse)
def list_clusters(
    skip: int = 0,
    limit: int = 100,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Liste tous les clusters de l'organisation active."""
    clusters = crud.get_clusters(db=db, skip=skip, limit=limit, org_id=ctx.org_id)
    total = db.query(crud.Cluster).filter(crud.Cluster.org_id == ctx.org_id).count()
    return {"clusters": clusters, "total": total}


@router.get("/status")
def get_cluster_status(ctx: TenantContext = Depends(require_role("viewer"))):
    """Statut du cache du graphe."""
    return {"graph_cache": get_graph_status()}


@router.post("/graph/rebuild")
def rebuild_graph_cache(
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Reconstruit le graphe des réseaux de l'organisation (et d'elle seule).

    P3-31 piste 3 — l'ancien vidage global faisait perdre leur graphe à
    toutes les organisations ; seuls les GPKG des projets actifs de
    l'organisation appelante sont désormais évincés puis préchauffés.
    """
    from api.services.invalidation_graphe_service import (
        chemins_gpkg_org,
        invalider_caches_gpkg,
    )
    from api.services.simulation_cache_service import resoudre_gpkg_effectif_pour_projet
    invalider_caches_gpkg(chemins_gpkg_org(db, ctx.org_id), force=True)
    # Pré-chauffer en arrière-plan (sans bloquer le client) le seul GPKG
    # effectif de chaque projet — celui qu'utilisent les lecteurs.
    projets = db.query(Project).filter(
        Project.org_id == ctx.org_id, Project.is_archived.is_(False)).all()
    effectifs = {str(p) for p in (resoudre_gpkg_effectif_pour_projet(db, pr) for pr in projets) if p}
    for chemin in sorted(effectifs):
        background_tasks.add_task(_warm_graph_cache, chemin)
    return {"status": "scheduled", "message": "Reconstruction du graphe programmée"}


@router.get("/recalculate-all", include_in_schema=False)
def recalculate_all_clusters_async_precedence(
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_role("admin"))
):
    """Schedule recalculation before the generic cluster-id route can match."""
    background_tasks.add_task(_calculate_clusters_background)
    return {"status": "scheduled"}


# ============================================================
# BASSINS MANUELS (CRÉATION / SUPPRESSION / LECTURE)
# Doit être déclaré avant /{cluster_id} pour éviter le piège de routing FastAPI
# ============================================================

@router.post("/manual-basin")
def save_cluster_manual_basin(
    data: Dict[str, Any],
    ctx: TenantContext = Depends(require_role("admin"))
):
    """Enregistre un bassin versant manuel tracé par l'utilisateur pour son organisation."""
    from src.infrastructure.persistance_manuelle import sauvegarder_bassin_manuel
    return sauvegarder_bassin_manuel(data, org_id=ctx.org_id)


@router.delete("/manual-basin/{bassin_id}")
def delete_cluster_manual_basin(
    bassin_id: str,
    ctx: TenantContext = Depends(require_role("admin"))
):
    """Supprime un bassin versant manuel (isolation stricte par organisation)."""
    from src.infrastructure.persistance_manuelle import supprimer_bassin_manuel
    res = supprimer_bassin_manuel(bassin_id, org_id=ctx.org_id)
    if not res:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return {"status": "ok"}


@router.get("/manual-basin")
def get_cluster_manual_basins(ctx: TenantContext = Depends(require_role("admin"))):
    """Liste tous les bassins versants manuels enregistrés pour l'organisation courante."""
    from src.infrastructure.persistance_manuelle import charger_bassins_manuels
    return charger_bassins_manuels(org_id=ctx.org_id)


# ============================================================
# EXUTOIRES — OVERRIDES MANUELS (P2-21 : ciseau, exclusions,
# exutoires secondaires). Déclaré avant /{cluster_id}.
# ============================================================

def _resoudre_projet_et_gpkg(db: Session, org_id: str):
    """Projet courant + GeoPackage effectif pour les overrides d'exutoires."""
    project = db.query(Project).filter(
        Project.org_id == org_id,
        Project.is_archived.is_(False),
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet
    chemin = resoudre_gpkg_effectif_pour_projet(db, project)
    if not chemin:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return project, str(chemin)


def _graphe_du_projet(chemin_gpkg: str, db=None, project=None):
    from api.services.couches_operation import graphe_org
    G = graphe_org(db, None, chemin_gpkg, project=project)
    if G is None:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return G


@router.get("/exutoires")
def lister_exutoires_reseau(
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    """Inventaire des exutoires détectés annoté des overrides courants (P2-21)."""
    from api.services.exutoire_overrides_service import lister_exutoires
    project, chemin = _resoudre_projet_et_gpkg(db, ctx.org_id)
    return lister_exutoires(_graphe_du_projet(chemin, db, project),
                            getattr(project, "exutoire_overrides", None))


@router.put("/exutoires/overrides")
def enregistrer_overrides_exutoires(
    data: Dict[str, Any],
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db),
):
    """Persiste les exclusions / exutoires secondaires du projet (P2-21).

    Le frontend doit ensuite appeler POST /clusters/recalculate-all pour
    le « recalcul instantané » des bassins.
    """
    from api.services.exutoire_overrides_service import normaliser_overrides
    project, _chemin = _resoudre_projet_et_gpkg(db, ctx.org_id)
    try:
        overrides = normaliser_overrides(data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    # Une exclusion prime toujours sur une déclaration secondaire.
    exclus_set = set(overrides["exclus"])
    overrides["secondaires"] = [s for s in overrides["secondaires"] if s not in exclus_set]
    project.exutoire_overrides = overrides
    db.commit()
    return {"status": "ok", "overrides": overrides}


@router.post("/exutoires/snap")
def snap_noeud_exutoire(
    data: Dict[str, Any],
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db),
):
    """Nœud du graphe le plus proche d'un point WGS84 (outil ciseau P2-21)."""
    from api.services.exutoire_overrides_service import snap_noeud_proche
    project, chemin = _resoudre_projet_et_gpkg(db, ctx.org_id)
    try:
        lng = float(data.get("lng"))
        lat = float(data.get("lat"))
    except Exception:
        raise HTTPException(status_code=422, detail="lng/lat requis")
    noeud = snap_noeud_proche(_graphe_du_projet(chemin, db, project), lng, lat)
    if noeud is None:
        raise HTTPException(status_code=404, detail="Aucun nœud à proximité du point cliqué")
    return noeud


@router.get("/{cluster_id}", response_model=schemas.ClusterResponse)
def get_cluster(
    cluster_id: int,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Détail d'un cluster (stealth 404 si hors organisation)."""
    cluster = crud.get_cluster(db, cluster_id, org_id=ctx.org_id)
    if not cluster:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return cluster


@router.post("/recalculate-all")
def recalculate_all_clusters(
    request: Request,
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
    persist: bool = True,
    snapshot: Optional[str] = None
):
    """Reconstruit tous les clusters en bassins exclusifs (sans chevauchement) pour l'organisation.

    Par défaut: exécution synchrone (POST) - retourne le résultat.
    Pour les appels GET (interface/rafraîchissement), voir /recalculate-all (GET) qui programme un job en arrière-plan.
    Le paramètre persist=false permet à l'interface carte de recalculer sans écrire en base, évitant les verrous SQLite.
    """
    chemin_gpkg = None
    from api.services.gpkg_versions import GpkgSimulationError, resoudre_snapshot_pour_lecture
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet
    project = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    if project:
        try:
            snap_ctx = resoudre_snapshot_pour_lecture(db, project, snapshot)
            chemin = snap_ctx["path"]
            # Snapshot archivé = consultation stricte : jamais de purge ni
            # réécriture des clusters du projet (INV-4 lecture seule).
            if snapshot and not snap_ctx.get("est_version_courante"):
                persist = False
        except GpkgSimulationError:
            if snapshot:
                raise HTTPException(status_code=404, detail="Ressource introuvable")
            chemin = resoudre_gpkg_effectif_pour_projet(db, project)
        if chemin is not None:
            chemin_gpkg = str(chemin)

    if not chemin_gpkg:
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    result = _calculate_clusters_sync(db, persist=persist, chemin_gpkg=chemin_gpkg)

    # Préchauffage : la détection d'ouvrages proches relit ~13 Mo de cache
    # clusters + les couches GPKG à chaque nouveau réseau. On la lance en
    # arrière-plan pour que le premier choix de bassin soit quasi instantané.
    try:
        _premier_cluster = ((result.get("resultats") or [{}])[0]
                            .get("cluster", {}) or {}).get("id")
        if _premier_cluster is not None:
            from api.services.couches_operation import resolution_site  # P2-44 M7
            background_tasks.add_task(
                _prechauffer_ouvrages_proches, chemin_gpkg, str(_premier_cluster),
                resolution_site(db, project, chemin_gpkg))
    except Exception:
        pass
    return result


# Helpers


@router.post("/{cluster_id}/recalculate")
def recalculate_cluster(
    cluster_id: int,
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Recalcule un cluster spécifique de l'organisation."""
    cluster = crud.get_cluster(db, cluster_id, org_id=ctx.org_id)
    if not cluster:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    raise HTTPException(status_code=501, detail="À implémenter")


@router.get("/{cluster_id}/geojson")
def export_cluster_geojson(
    cluster_id: int,
    request: Request = None,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Export d'un cluster au format GeoJSON avec ordre topologique (stealth 404)."""
    from src.domain.detecteur_clusters import construire_geojson_cluster, tracer_cluster_depuis_exutoire
    from src.domain.graphe_reseau import calculer_ordre_topologique

    cluster = crud.get_cluster(db, cluster_id, org_id=ctx.org_id)
    if not cluster:
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    chemin_gpkg = _trouver_chemin_gpkg(db, org_id=ctx.org_id)
    if not chemin_gpkg:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    from api.services.couches_operation import graphe_org
    G = graphe_org(db, ctx.org_id, chemin_gpkg)
    target_node = cluster.exutoire_noeud
    node_tuple = target_node
    if not node_tuple:
        raise HTTPException(status_code=400, detail="Exutoire du bassin absent")

    edges = tracer_cluster_depuis_exutoire(G, node_tuple)['edges']

    geojson = construire_geojson_cluster(G, edges, {})
    ordre_topologique = calculer_ordre_topologique(G, edges)

    return {
        "geojson": geojson,
        "ordre_topologique": ordre_topologique,
        "cluster_id": cluster_id,
        "nb_conduites": len(edges)
    }


def _trouver_chemin_gpkg(db: Session, org_id: Optional[str] = None, request: Optional[Request] = None) -> Optional[str]:
    """
    Résout le chemin du GeoPackage du projet actif de l'organisation :
    snapshot immuable de la version courante si versionné, sinon source_gpkg_key.
    """
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet
    if org_id:
        proj = db.query(Project).filter(
            Project.org_id == org_id,
            Project.is_archived.is_(False)
        ).first()
        if proj:
            chemin = resoudre_gpkg_effectif_pour_projet(db, proj)
            if chemin is not None:
                return str(chemin)
    return None


@router.get("/{cluster_id}/ouvrages-proches")
def get_cluster_ouvrages_proches(
    cluster_id: str,
    rayon_m: float = 45.0,
    request: Request = None,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """
    Retourne la liste des ouvrages spéciaux, stations de relevage, déversoirs d'orage
    et rejets orphelins situés à proximité (< rayon_m) du bassin versant.
    Permet la validation interactive avant simulation hydrodynamique.
    """
    from src.domain.ouvrages_orphelins import detecter_ouvrages_orphelins_proches
    chemin = _trouver_chemin_gpkg(db, org_id=ctx.org_id)
    if not chemin:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    from api.services.couches_operation import resolution_site_org  # P2-44 M7
    return detecter_ouvrages_orphelins_proches(
        chemin, cluster_id, rayon_max_m=rayon_m,
        couches=resolution_site_org(db, ctx.org_id, chemin))


# ---------------------------------------------------------------------------
# Facade de compatibilité — moteur de calcul extrait dans
# api/routes/clusters_calcul.py (règle modularité ≤600 lignes). L'état
# partagé (_GRAPH_CACHES, _CLUSTERS_CACHE, _GRAPH_STATUS…) reste défini
# dans ce module pour préserver les contrats d'import existants.
# ---------------------------------------------------------------------------
from api.routes.clusters_calcul import (  # noqa: F401
    _calculate_clusters,
    _calculate_clusters_background,
    _calculate_clusters_sync,
    _prechauffer_ouvrages_proches,
    _purger_clusters_du_projet,
    _warm_graph_cache,
)

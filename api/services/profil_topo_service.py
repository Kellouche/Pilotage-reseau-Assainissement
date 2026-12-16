"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-24
Date de modification : 2026-12-16
Objet : Chargement topo GPKG mutualisé (graphe + index regards) pour le profil
        en long hydraulique et la recherche d'éléments réseau — cache LRU
        P3-33 — le graphe vient du cache partagé `_get_graph` (mémoire +
        disque, construction unique sous verrou, préchauffé au démarrage)
        au lieu d'une reconstruction propre au profil (≈ 35 s à froid sur
        le réseau Ville) ; index des regards vectorisé et mis en cache
        disque ; plus de copie du graphe à chaque appel.
        Terrain satellite du profil (_terrain_aux_pour_profil, déplacé de
        api/routes/simulations_profil.py — limite de 600 lignes).
        P2-44 M7 : regards et canalisations lus dans les couches affectées
        par la configuration du projet (resolution_site), plus de repli sur
        un nom « regards » en dur ; le mappage entre dans la clé de cache.
================================================================================
"""

import logging
import threading
from pathlib import Path
from typing import Any, Dict, Optional

# ---------------------------------------------------------------------------
# Cache « index regards + canalisations » du profil en long.
# Clé = SHA-256 du CONTENU : le snapshot GPKG d'une simulation et le GPKG
# courant du projet, s'ils sont identiques, partagent la même entrée.
# Deux niveaux : mémoire (LRU) puis disque partagé entre workers
# (api.core.shared_cache, namespace « profil_topo »).
# ---------------------------------------------------------------------------
_PROFIL_TOPO_CACHE: Dict[str, Dict[str, Any]] = {}
_PROFIL_TOPO_CACHE_LOCK = threading.Lock()
_PROFIL_TOPO_CACHE_MAX = 3
_VERROUS_CONSTRUCTION: Dict[str, threading.Lock] = {}


def _col_val_profil(r, name):
    """Extrait une cote numérique > 0 d'une ligne GeoDataFrame (ou None)."""
    import pandas as pd
    if name not in r or r[name] is None or pd.isna(r[name]):
        return None
    try:
        v = float(r[name])
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def _colonne_cotes(regards, name):
    """Colonne de cotes > 0 (None sinon), même règle que _col_val_profil."""
    import pandas as pd
    if name not in regards.columns:
        return [None] * len(regards)
    valeurs = pd.to_numeric(regards[name], errors="coerce")
    return [float(v) if pd.notna(v) and v > 0 else None for v in valeurs]


def _index_regards_profil(regards) -> Dict[str, Dict[str, Any]]:
    """Construit l'index Code → attributs/position des regards (lecture seule).

    P3-33 — parcours par colonnes (≈ 20× plus rapide que iterrows sur les
    10 500 regards du réseau Ville), résultat identique.
    """
    from src.domain.moteur_swmm.constants import _clean_node_id
    n = len(regards)
    codes = regards["Code"].tolist() if "Code" in regards.columns else [None] * n
    colonnes = {nom: _colonne_cotes(regards, nom)
                for nom in ("Profondeur", "COTETN", "COTTN", "COORDZ", "COTRAD")}
    geometries = regards.geometry.tolist() if "geometry" in regards.columns else [None] * n
    node_index: Dict[str, Any] = {}
    for i, (label, code) in enumerate(zip(regards.index, codes, strict=True)):
        nid = _clean_node_id(code, fallback=str(label))
        if not nid:
            continue
        terrain_val, terrain_src = None, "absent"
        for src in ("COTETN", "COTTN", "COORDZ"):
            if colonnes[src][i] is not None:
                terrain_val, terrain_src = colonnes[src][i], src
                break
        geom = geometries[i]
        node_index[nid] = {
            "code": nid,
            "x": geom.x if geom else 0.0,
            "y": geom.y if geom else 0.0,
            "profondeur": colonnes["Profondeur"][i],
            "cotetn": terrain_val,
            "cotrad": colonnes["COTRAD"][i],
            "terrain_reel": terrain_val is not None,
            "terrain_source": terrain_src,
        }
    return node_index


def _cle_contenu(gpkg_path: Path) -> tuple:
    """(clé de cache, sha256) — SHA-256 du contenu, repli chemin+mtime."""
    import hashlib
    try:
        h = hashlib.sha256()
        with open(gpkg_path, "rb") as fh:
            for bloc in iter(lambda: fh.read(1 << 20), b""):
                h.update(bloc)
        sha = h.hexdigest()
        return f"sha256:{sha}", sha
    except OSError:
        try:
            st = gpkg_path.stat()
            return f"path:{gpkg_path}|{st.st_mtime_ns}|{st.st_size}", None
        except OSError:
            return str(gpkg_path), None


def _verrou(cle: str) -> threading.Lock:
    with _PROFIL_TOPO_CACHE_LOCK:
        return _VERROUS_CONSTRUCTION.setdefault(cle, threading.Lock())


def _memoriser(cle: str, entree: Dict[str, Any]) -> None:
    with _PROFIL_TOPO_CACHE_LOCK:
        _PROFIL_TOPO_CACHE.pop(cle, None)
        while len(_PROFIL_TOPO_CACHE) >= _PROFIL_TOPO_CACHE_MAX:
            _PROFIL_TOPO_CACHE.pop(next(iter(_PROFIL_TOPO_CACHE)))
        _PROFIL_TOPO_CACHE[cle] = entree


def _lire_couches(gpkg_path: Path, gpkg_sha: Optional[str], couches) -> Dict[str, Any]:
    """Lit regards + canalisations et construit l'index (sans le graphe)."""
    import geopandas as gpd

    from api.services.couches_operation import CouchesNonConfigurees, message_role_absent
    regard_layer, pipe_layer = couches.nom("regards"), couches.nom("canalisations")
    for role, nom in (("regards", regard_layer), ("canalisations", pipe_layer)):
        if not nom:
            raise CouchesNonConfigurees("profil", None, message_role_absent(role))
    regards = gpd.read_file(str(gpkg_path), layer=regard_layer)
    canalisations = gpd.read_file(str(gpkg_path), layer=pipe_layer)
    return {
        "node_index": _index_regards_profil(regards),
        "canalisations": canalisations,
        "gpkg_sha": gpkg_sha,
        "crs": str(regards.crs) if getattr(regards, "crs", None) else None,
    }


def _entree_index(gpkg_path: Path, couches) -> Dict[str, Any]:
    """Index regards + canalisations : mémoire, puis disque, puis lecture GPKG."""
    from src.domain.couches.resolution import HISTORIQUE

    from api.core.shared_cache import get_shared_cache
    cle, gpkg_sha = _cle_contenu(gpkg_path)
    if couches.provenance != HISTORIQUE:  # clés historiques inchangées
        cle = f"{cle}|couches:{couches.empreinte}"
    with _PROFIL_TOPO_CACHE_LOCK:
        entree = _PROFIL_TOPO_CACHE.get(cle)
    if entree is not None:
        return entree
    with _verrou(cle):
        with _PROFIL_TOPO_CACHE_LOCK:
            entree = _PROFIL_TOPO_CACHE.get(cle)
        if entree is not None:
            return entree
        disque = get_shared_cache("profil_topo", max_items=8)
        entree = disque.get(cle) if gpkg_sha else None
        if entree is None:
            entree = _lire_couches(gpkg_path, gpkg_sha, couches)
            if gpkg_sha:
                disque.put(cle, entree)
        _memoriser(cle, entree)
        return entree


def _charger_topo_pour_profil(gpkg_path: Path, avec_graphe: bool = True, db=None, proj=None) -> Dict[str, Any]:
    """
    Retourne {node_index, G, canalisations, gpkg_sha, crs} pour un GPKG.

    - `G` est le graphe PARTAGÉ du cache `_get_graph` (lecture seule) :
      un appelant qui doit le modifier en fait d'abord une copie.
    - `avec_graphe=False` : index seul (recherche, audit des cotes) —
      le graphe n'est ni construit ni chargé.
    """
    from api.services.couches_operation import resolution_site
    entree = _entree_index(Path(gpkg_path), resolution_site(db, proj, gpkg_path))
    G = None
    if avec_graphe:
        from api.services.couches_operation import graphe_org  # P2-44 : couches du projet
        G = graphe_org(db, None, gpkg_path, project=proj)
    return {
        "node_index": entree["node_index"],
        "G": G,
        "canalisations": entree["canalisations"],
        "gpkg_sha": entree.get("gpkg_sha"),
        "crs": entree.get("crs"),
    }


logger = logging.getLogger(__name__)


def _terrain_aux_pour_profil(db, org_id: str, proj, topo: Dict[str, Any]):
    """
    P3 (docs/SHP.md §7) — localise l'artefact `regards_terrain` de la couche
    altimétrie satellite active pour ce projet.

    Retourne None si : pas de projet, pas de couche altimétrie OK, ou si
    l'artefact est estampillé sur une AUTRE version du GPKG réseau
    (meta.gpkg_sha256 ≠ sha du GPKG du profil) — jamais de terrain
    interpolé servi pour un réseau périmé.
    """
    if proj is None or not (topo or {}).get("gpkg_sha"):
        return None
    try:
        from api.models import ProjectAuxLayer
        from api.services import aux_altimetrie_service as alt

        couches = (
            db.query(ProjectAuxLayer)
            .filter(
                ProjectAuxLayer.project_id == proj.id,
                ProjectAuxLayer.org_id == org_id,
                ProjectAuxLayer.type == "altimetrie_points",
                ProjectAuxLayer.statut == "ok",
            )
            .order_by(ProjectAuxLayer.created_at.desc())
            .limit(3)
            .all()
        )
        for c in couches:
            art = alt.charger_regards_terrain(org_id, proj.id, c.id)
            if not art:
                continue
            meta = art.get("meta") or {}
            if meta.get("gpkg_sha256") != topo["gpkg_sha"]:
                logger.info(
                    "Profil : artefact regards_terrain de la couche %s périmé "
                    "(sha %s ≠ GPKG %s) — ignoré.",
                    c.id, str(meta.get("gpkg_sha256"))[:12], topo["gpkg_sha"][:12],
                )
                continue
            return {"layer": c, "artefact": art, "meta": meta}
    except Exception as e:
        logger.warning("Profil : recherche terrain satellite impossible : %s", e)
    return None

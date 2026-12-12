"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-24
Date de modification : 2026-12-12
Objet : Chargement topo GPKG mutualisé (graphe + index regards) pour le profil
        en long hydraulique et la recherche d'éléments réseau — cache LRU ;
        terrain satellite du profil (_terrain_aux_pour_profil, déplacé de
        api/routes/simulations_profil.py — limite de 600 lignes)
================================================================================
"""

import logging
import threading
from pathlib import Path
from typing import Any, Dict

# ---------------------------------------------------------------------------
# Cache mémoire « graphe + index regards » pour le profil en long.
#
# Sans cache, chaque appel à /profil-en-long reconstruisait le graphe
# topologique complet depuis le GPKG (~10 s pour 10k nœuds) — plus lent que
# la sectorisation des 122 bassins. La clé est le SHA-256 du CONTENU :
# le snapshot GPKG d'une simulation et le GPKG courant du projet, s'ils
# sont identiques, partagent la même topologie (un seul build par version).
# Le graphe retourné est une copie indépendante (G.copy()) : l'endpoint
# peut ajouter des arêtes en repli sans polluer le cache.
# ---------------------------------------------------------------------------
_PROFIL_TOPO_CACHE: Dict[str, Dict[str, Any]] = {}
_PROFIL_TOPO_CACHE_LOCK = threading.Lock()
_PROFIL_TOPO_CACHE_MAX = 3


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


def _index_regards_profil(regards) -> Dict[str, Dict[str, Any]]:
    """Construit l'index Code → attributs/position des regards (lecture seule)."""
    from src.domain.moteur_swmm.constants import _clean_node_id
    node_index: Dict[str, Any] = {}
    for _, r in regards.iterrows():
        nid = _clean_node_id(r.get("Code"), fallback=str(r.name))
        if nid:
            prof = _col_val_profil(r, "Profondeur")
            cotetn = _col_val_profil(r, "COTETN")
            cottn = _col_val_profil(r, "COTTN")
            coordz = _col_val_profil(r, "COORDZ")
            cotrad = _col_val_profil(r, "COTRAD")
            # Cote terrain vérifiée : première source altimétrique réelle.
            terrain_val, terrain_src = None, "absent"
            for cand, src in ((cotetn, "COTETN"), (cottn, "COTTN"), (coordz, "COORDZ")):
                if cand is not None:
                    terrain_val, terrain_src = cand, src
                    break
            node_index[nid] = {
                "code": nid,
                "x": r.geometry.x if r.geometry else 0.0,
                "y": r.geometry.y if r.geometry else 0.0,
                "profondeur": prof,
                "cotetn": terrain_val,
                "cotrad": cotrad,
                "terrain_reel": terrain_val is not None,
                "terrain_source": terrain_src,
            }
    return node_index


def _charger_topo_pour_profil(gpkg_path: Path) -> Dict[str, Any]:
    """
    Retourne {node_index, G (copie), canalisations} pour un GPKG donné.
    Construit une fois par VERSION DE CONTENU puis sert depuis le cache.

    Clé = SHA-256 du contenu : deux chemins vers le même réseau (snapshot
    GPKG de la simulation vs GPKG courant du projet, copies octet-pour-octet)
    partagent la même topologie — sinon chaque requête /profil-en-long
    reconstruisait le graphe deux fois (~20 s × 2). Coût du hash ~10 ms
    sur des GPKG de quelques Mo, négligeable devant les ~20 s de build.
    """
    import hashlib
    gpkg_sha = None
    try:
        _h = hashlib.sha256()
        with open(gpkg_path, "rb") as _fh:
            for _bloc in iter(lambda: _fh.read(1 << 20), b""):
                _h.update(_bloc)
        gpkg_sha = _h.hexdigest()
        cle = f"sha256:{gpkg_sha}"
    except OSError:
        try:
            st = gpkg_path.stat()
            cle = f"path:{gpkg_path}|{st.st_mtime_ns}|{st.st_size}"
        except OSError:
            cle = str(gpkg_path)

    with _PROFIL_TOPO_CACHE_LOCK:
        entree = _PROFIL_TOPO_CACHE.get(cle)
    if entree is not None:
        return {
            "node_index": entree["node_index"],
            "G": entree["G"].copy(),
            "canalisations": entree["canalisations"],
            "gpkg_sha": entree.get("gpkg_sha"),
            "crs": entree.get("crs"),
        }

    import geopandas as gpd
    from src.domain.graphe_reseau import construire_graphe

    layers = gpd.list_layers(str(gpkg_path))["name"].tolist()
    regard_layer = next((l for l in layers if "regard" in l.lower()), "regards")
    pipe_layer = next((l for l in layers if any(k in l.lower() for k in ["canalisat", "conduit", "pipe", "troncon"]) and "désaffect" not in l.lower() and "desaffect" not in l.lower()), "canalisations")

    regards = gpd.read_file(str(gpkg_path), layer=regard_layer)
    canalisations = gpd.read_file(str(gpkg_path), layer=pipe_layer)
    node_index = _index_regards_profil(regards)
    G = construire_graphe(str(gpkg_path))

    with _PROFIL_TOPO_CACHE_LOCK:
        if len(_PROFIL_TOPO_CACHE) >= _PROFIL_TOPO_CACHE_MAX:
            _PROFIL_TOPO_CACHE.pop(next(iter(_PROFIL_TOPO_CACHE)))
        _PROFIL_TOPO_CACHE[cle] = {
            "node_index": node_index,
            "G": G,
            "canalisations": canalisations,
            "gpkg_sha": gpkg_sha,
            "crs": str(regards.crs) if getattr(regards, "crs", None) else None,
        }

    return {
        "node_index": node_index,
        "G": G.copy(),
        "canalisations": canalisations,
        "gpkg_sha": gpkg_sha,
        "crs": str(regards.crs) if getattr(regards, "crs", None) else None,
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

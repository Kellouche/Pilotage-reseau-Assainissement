"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : Overrides manuels d'exutoires (P2-21) — exclusions et exutoires
        secondaires persistés par projet, inventaire API et snap spatial.
================================================================================
"""

from typing import Any, Dict, List, Optional

import networkx as nx
from src.domain.detecteur_exutoires import trouver_exutoires_physiques

# Marge de snapping du « ciseau » : un clic dans ce rayon (mètres, CRS du
# graphe) sélectionne le nœud le plus proche.
TOLERANCE_SNAP_M = 25.0

# Bornes de sécurité sur les overrides persistés.
MAX_OVERRIDES = 200


def normaliser_overrides(payload: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Valide et nettoie le payload {exclus, secondaires} → listes de str."""
    payload = payload or {}
    out: Dict[str, List[str]] = {"exclus": [], "secondaires": []}
    for cle in ("exclus", "secondaires"):
        valeurs = payload.get(cle) or []
        if not isinstance(valeurs, list):
            raise ValueError(f"'{cle}' doit être une liste d'identifiants")
        vus = []
        for v in valeurs:
            s = str(v).strip()
            if s and s not in vus:
                vus.append(s)
        out[cle] = vus[:MAX_OVERRIDES]
    return out


def _index_noeuds(G: nx.DiGraph) -> Dict[str, Any]:
    return {str(k): k for k in G.nodes()}


def lister_exutoires(G: nx.DiGraph,
                     overrides: Optional[Dict[str, Any]] = None
                     ) -> Dict[str, Any]:
    """Inventaire des exutoires détectés (hors overrides) annoté des overrides
    courants : exclu / secondaire / déclaré secondairement."""
    overrides = normaliser_overrides(overrides)
    exclus_str = set(overrides["exclus"])
    secondaires_str = set(overrides["secondaires"])

    detectes = trouver_exutoires_physiques(G, inclure_exutoires_implicites=True)
    index = _index_noeuds(G)

    def _propre(v):
        try:
            f = float(v)
            return v if f == f and abs(f) != float("inf") else None
        except Exception:
            return v

    def _txt(v):
        v = _propre(v)
        if v is None:
            return None
        s = str(v).strip()
        return s if s and s.lower() not in {"nan", "none", "null"} else None

    exutoires: List[Dict[str, Any]] = []
    for noeud, info in detectes.items():
        cle = str(noeud)
        exutoires.append({
            "id": cle,
            "nom": _txt(info.get("nom")) or cle,
            "type": _txt(info.get("type")),
            "libelle_type": _txt(info.get("libelle_type")) or _txt(info.get("type")),
            "priorite": _propre(info.get("priorite")),
            "x": _propre(info.get("x")),
            "y": _propre(info.get("y")),
            "exclu": cle in exclus_str,
            "secondaire": cle in secondaires_str,
            "implicite": info.get("type") == "exutoire_implicite",
        })

    # Exutoires secondaires déclarés mais non détectés automatiquement
    # (nœuds génériques promus exutoires par l'override).
    detectes_str = {str(k) for k in detectes}
    for cle in sorted(secondaires_str - detectes_str):
        if cle not in index:
            continue
        data = dict(G.nodes[index[cle]])
        exutoires.append({
            "id": cle,
            "nom": _txt(data.get("nom")) or _txt(data.get("nom_voie")) or cle,
            "type": "exutoire_secondaire",
            "libelle_type": "Exutoire secondaire (déclaré manuellement)",
            "priorite": 2,
            "x": _propre(data.get("x")),
            "y": _propre(data.get("y")),
            "exclu": cle in exclus_str,
            "secondaire": True,
            "implicite": False,
        })

    # Overrides orphelins (nœuds inconnus du graphe courant) — signalés pour
    # permettre le nettoyage sans casser la persistance.
    orphelins = sorted((exclus_str | secondaires_str) - set(index))
    return {
        "exutoires": exutoires,
        "overrides": overrides,
        "orphelins": orphelins,
    }


def snap_noeud_proche(G: nx.DiGraph, lng: float, lat: float,
                      tolerance_m: float = TOLERANCE_SNAP_M
                      ) -> Optional[Dict[str, Any]]:
    """Nœud du graphe le plus proche d'un point WGS84 (clic « ciseau »).

    Les coordonnées du graphe sont projetées (CRS du GPKG) : transformation
    EPSG:4326 → G.graph['crs'] via pyproj.
    """
    if not G or G.number_of_nodes() == 0:
        return None
    try:
        from pyproj import Transformer
        crs = G.graph.get("crs")
        if crs is None:
            return None
        transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        x, y = transformer.transform(float(lng), float(lat))
    except Exception:
        return None

    meilleur = None
    dist_min = float("inf")
    for noeud, data in G.nodes(data=True):
        try:
            dx = float(data.get("x", 0.0)) - x
            dy = float(data.get("y", 0.0)) - y
        except Exception:
            continue
        d = (dx * dx + dy * dy) ** 0.5
        if d < dist_min:
            dist_min = d
            meilleur = (noeud, data)
    if meilleur is None or dist_min > tolerance_m:
        return None
    noeud, data = meilleur

    def _propre(v):
        try:
            f = float(v)
            return v if f == f and abs(f) != float("inf") else None
        except Exception:
            return v

    def _txt(v):
        v = _propre(v)
        if v is None:
            return None
        s = str(v).strip()
        return s if s and s.lower() not in {"nan", "none", "null"} else None

    return {
        "id": str(noeud),
        "nom": _txt(data.get("nom")) or _txt(data.get("nom_voie")) or str(noeud),
        "type": _txt(data.get("type")),
        "type_ouvrage": _txt(data.get("type_ouvrage")),
        "x": _propre(data.get("x")),
        "y": _propre(data.get("y")),
        "distance_m": round(dist_min, 1),
    }


def resoudre_projet_courant(db, org_id: str):
    """Projet non archivé de l'organisation (même règle que la sectorisation)."""
    from api.models import Project
    return db.query(Project).filter(
        Project.org_id == org_id,
        Project.is_archived.is_(False),
    ).first()


def resoudre_contexte_exutoires(db, chemin_gpkg: Optional[str],
                                logger_fn=None):
    """Projet porteur du GeoPackage + overrides d'exutoires + empreinte.

    Retourne (projet_cible, exclus_exutoires, exutoires_secondaires,
    emp_overrides). L'empreinte entre dans la clé de cache de
    sectorisation : changer les overrides invalide le cache.
    """
    import hashlib
    import json as _json
    from pathlib import Path

    projet_cible = None
    if chemin_gpkg:
        try:
            from api.models import Project
            from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet
            gpkg_resolu = str(Path(chemin_gpkg).resolve())
            for cand in db.query(Project).filter(Project.is_archived.is_(False)).all():
                eff = resoudre_gpkg_effectif_pour_projet(db, cand)
                if eff is not None and str(Path(eff).resolve()) == gpkg_resolu:
                    projet_cible = cand
                    break
                if cand.source_gpkg_key and Path(cand.source_gpkg_key).exists() \
                        and str(Path(cand.source_gpkg_key).resolve()) == gpkg_resolu:
                    projet_cible = cand
                    break
        except Exception as e_proj:
            if logger_fn:
                logger_fn(f"[cluster] Résolution projet impossible: {e_proj}")

    overrides = (getattr(projet_cible, "exutoire_overrides", None) or {}) \
        if projet_cible else {}
    exclus = [str(e) for e in (overrides.get("exclus") or [])]
    secondaires = [str(s) for s in (overrides.get("secondaires") or [])]
    # Listes vides = aucun override actif : empreinte vide pour réutiliser
    # le cache de sectorisation d'avant le premier override (sinon le
    # « reset » créerait une clé de cache distincte pour rien).
    actif = bool(exclus or secondaires)
    # md5 non cryptographique : simple empreinte de cache (clés de
    # sectorisation), jamais exposée ni utilisée pour l'authentification.
    emp = hashlib.md5(  # nosec B324
        _json.dumps(overrides, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:10] if actif else ""
    return projet_cible, exclus, secondaires, emp

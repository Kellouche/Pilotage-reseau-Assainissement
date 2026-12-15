"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : Sous-bassins servis à la carte — couche GPKG 'sous_bassins' prioritaire,
        mêmes contrôles et même source que la simulation SWMM
================================================================================
"""

import json
import logging
from pathlib import Path
from typing import Optional

import geopandas as gpd

logger = logging.getLogger(__name__)

# Format du cache .subcatchments_cache.json servi par la carte. Tout cache
# d'un autre format (Voronoï ou couche 'sous_bassins_voronoi' d'avant
# P2-43) est ignoré.
VERSION_CACHE_SOUS_BASSINS = 2


def trace_voronoi(couche: Optional[str]) -> dict:
    """Champs de traçabilité d'une réponse issue de Voronoï (cas B)."""
    from src.domain.moteur_swmm.sous_bassins_gpkg import SOURCE_VORONOI, decrire_methode_delimitation
    return {
        "subcatchments_source": SOURCE_VORONOI,
        "subcatchments_layer": couche,
        "subcatchments_methode": decrire_methode_delimitation(SOURCE_VORONOI),
    }


def sous_bassins_couche_gpkg(gpkg_path: Path, layers: list, cache_sub_path: Path) -> dict:
    """Sert la couche 'sous_bassins' validée (cas A) ou ses anomalies (cas C).

    En cas C, aucun polygone n'est servi (ni Voronoï de remplacement) et la
    réponse n'est pas mise en cache : la carte reflète la simulation bloquée.
    """
    from src.domain.moteur_swmm.sous_bassins_gpkg import (
        COUCHE_SOUS_BASSINS,
        SOURCE_GPKG,
        SousBassinsInvalidesError,
        charger_sous_bassins_valides,
        decrire_methode_delimitation,
        ids_noeuds_reseau,
    )

    def _lire(mots: tuple) -> gpd.GeoDataFrame:
        nom = next((n for n in layers if any(k in n.lower() for k in mots)), None)
        return gpd.read_file(str(gpkg_path), layer=nom) if nom else gpd.GeoDataFrame()

    regards = _lire(("regard",))
    noeuds = ids_noeuds_reseau(
        regards, _lire(("rejet", "exutoire", "outfall")), _lire(("station", "pompe", "relevage")))
    trace = {
        "subcatchments_source": SOURCE_GPKG,
        "subcatchments_layer": COUCHE_SOUS_BASSINS,
        "subcatchments_methode": decrire_methode_delimitation(SOURCE_GPKG, COUCHE_SOUS_BASSINS),
    }
    try:
        sb, avertissements = charger_sous_bassins_valides(gpkg_path, regards, noeuds)
    except SousBassinsInvalidesError as e:
        logger.warning("[subcatchments] %s", e)
        return {"type": "FeatureCollection", "features": [], "total_area_ha": 0.0,
                "subcatchments_count": 0, **trace, "valide": False,
                "anomalies": e.anomalies, "message": str(e)}
    sub_wgs84 = sb.to_crs("EPSG:4326") if sb.crs is not None and str(sb.crs) != "EPSG:4326" else sb
    res = {
        **json.loads(sub_wgs84.to_json(na="drop")),
        "total_area_ha": round(float(sb["area_ha"].sum()), 4),
        "subcatchments_count": len(sb),
        **trace,
        "valide": True,
        "subcatchments_warnings": avertissements,
        "cache_version": VERSION_CACHE_SOUS_BASSINS,
    }
    try:
        with open(cache_sub_path, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
    except Exception as e:
        logger.warning("[subcatchments] Écriture du cache impossible : %s", e)
    return res


def lire_cache_sous_bassins(gpkg_path: Path, cache_sub_path: Path) -> Optional[dict]:
    """Cache servi seulement s'il est au format courant et plus récent que le GPKG."""
    if not cache_sub_path.exists():
        return None
    try:
        if cache_sub_path.stat().st_mtime < gpkg_path.stat().st_mtime:
            return None
        with open(cache_sub_path, encoding="utf-8") as f:
            cache = json.load(f)
        return cache if cache.get("cache_version") == VERSION_CACHE_SOUS_BASSINS else None
    except Exception as e:
        logger.error("[subcatchments] Erreur lecture cache : %s", e)
        return None


def sous_bassins_voronoi_carte(gpkg_path: Path, layers: list) -> dict:
    """Cas B : Voronoï générés par le même mécanisme que la simulation.

    `generer_sous_bassins_voronoi` avec le tampon par défaut du moteur et
    l'emprise pochoir, sur les mêmes couches regards / conduites que
    l'assemblage. La couche persistée 'sous_bassins_voronoi' (produit du
    partitionnement) n'est jamais servie. Pas de cache : génération
    déterministe, recalculée à la demande.
    """
    from src.domain.hydrologie import GenerateurHydrologie
    from src.domain.moteur_swmm.sous_bassins_gpkg import generer_sous_bassins_voronoi

    vide = {"type": "FeatureCollection", "features": [], "total_area_ha": 0.0,
            "subcatchments_count": 0, **trace_voronoi(None)}
    regard_layer = next((n for n in layers if "regard" in n.lower()), None)
    pipe_layer = next((n for n in layers
                       if any(k in n.lower() for k in ("canalisat", "conduit", "pipe", "troncon"))
                       and "désaffect" not in n.lower() and "desaffect" not in n.lower()), None)
    if not regard_layer:
        return vide
    regards = gpd.read_file(str(gpkg_path), layer=regard_layer)
    canalisations = gpd.read_file(str(gpkg_path), layer=pipe_layer) if pipe_layer else gpd.GeoDataFrame()
    sb = generer_sous_bassins_voronoi(gpkg_path, regards, canalisations, GenerateurHydrologie())
    if sb.empty:
        return vide
    sub_wgs84 = sb.to_crs("EPSG:4326") if sb.crs is not None and str(sb.crs) != "EPSG:4326" else sb
    return {
        **json.loads(sub_wgs84.to_json(na="drop")),
        "total_area_ha": round(float(sb["area_ha"].sum()), 4),
        "subcatchments_count": len(sb),
        **trace_voronoi(None),
    }

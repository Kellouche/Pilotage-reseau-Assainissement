"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-14
Date de modification : 2026-12-14
Objet : Conversion des géométries vers le repère d'affichage de la carte —
        WGS84 si le réseau déclare une projection, coordonnées brutes sinon
        (mode local, grille X/Y). Aucune projection n'est jamais supposée.
================================================================================
"""

from typing import Any, Callable, Optional

AFFICHAGE_WGS84 = "EPSG:4326"


def _identite(x: Any, y: Any, z: Any = None):
    return (x, y) if z is None else (x, y, z)


def transformateur_vers_affichage(crs_source: Optional[Any]) -> Callable:
    """Fonction (x, y) → (x, y) d'affichage, utilisable avec shapely.ops.transform.

    Sans CRS source (réseau sans projection, P6-10) : identité — la carte
    affiche les coordonnées du fichier sur la grille X/Y.
    """
    if not crs_source:
        return _identite
    import pyproj
    crs = pyproj.CRS.from_user_input(crs_source)
    if crs.to_epsg() == 4326:
        return _identite
    return pyproj.Transformer.from_crs(crs, AFFICHAGE_WGS84, always_xy=True).transform


def transformateur_depuis_affichage(crs_cible: Optional[Any]) -> Callable:
    """Inverse de `transformateur_vers_affichage` (clic carte → repère du réseau)."""
    if not crs_cible:
        return _identite
    import pyproj
    crs = pyproj.CRS.from_user_input(crs_cible)
    if crs.to_epsg() == 4326:
        return _identite
    return pyproj.Transformer.from_crs(AFFICHAGE_WGS84, crs, always_xy=True).transform


def gdf_vers_affichage(gdf):
    """GeoDataFrame/GeoSeries vers l'affichage ; inchangé s'il n'a pas de CRS."""
    if gdf is None or len(gdf) == 0 or gdf.crs is None:
        return gdf
    return gdf.to_crs(AFFICHAGE_WGS84)

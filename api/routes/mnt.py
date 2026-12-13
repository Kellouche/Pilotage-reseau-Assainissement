"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-13
Objet : Endpoints d'analyse altimétrique et découpage topographique MNT
================================================================================
"""

import logging
import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from src.domain.extracteur_contours import clipper_contours, extract_contours_from_dem

from api.core.modules_souscrits import require_module
from api.core.security import TenantContext, require_role

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mnt", tags=["MNT / DEM"])

# Cache des résultats MNT, cloisonné par organisation (P2-42 g : un cache
# global servait les contours d'une organisation à une autre). Une entrée est
# {"contours", "aire_etude", "timestamp", "dem_path", "contour_interval"} ;
# elle n'est servie que pour la même organisation, le même MNT et le même
# intervalle de courbes.
_cache_mnt: dict = {}
_DUREE_VALIDITE_CACHE_S = 3600  # 1 heure


def _entree_cache_valide(org_id, dem_path=None, contour_interval=None, maintenant=None):
    """Entrée de cache de l'organisation, si elle existe, est fraîche et (quand
    fournis) correspond au MNT et à l'intervalle demandés ; sinon None."""
    entree = _cache_mnt.get(org_id)
    if not entree or entree.get("contours") is None or entree.get("timestamp") is None:
        return None
    maintenant = maintenant if maintenant is not None else datetime.now().timestamp()
    if maintenant - entree["timestamp"] >= _DUREE_VALIDITE_CACHE_S:
        return None
    if dem_path is not None and entree.get("dem_path") != dem_path:
        return None
    if contour_interval is not None and entree.get("contour_interval") != contour_interval:
        return None
    return entree


@router.post("/analyser-bassins", dependencies=[Depends(require_module("C"))])
def analyser_bassins_mnt(
    dem_path: str,
    contour_interval: float = 10.0,
    force_refresh: bool = False,
    ctx: TenantContext = Depends(require_role("engineer"))
):
    """
    Analyse les bassins versants à partir d'un fichier DEM (MNT).

    - **dem_path**: Chemin vers le fichier DEM TIFF
    - **contour_interval**: Intervalle des courbes de niveau en mètres (défaut 10.0)
    - **force_refresh**: Force un recalcul même si le cache est valide
    """
    maintenant = datetime.now().timestamp()

    # Vérifier le cache (propre à l'organisation, au MNT et à l'intervalle)
    entree = None if force_refresh else _entree_cache_valide(
        ctx.org_id, dem_path, contour_interval, maintenant)
    if entree is not None:
        logger.info("Utilisation du cache MNT")
        return {
            "source": "cache",
            "contours": entree["contours"],
            "aire_etude": entree["aire_etude"],
            "date_analyse": datetime.fromtimestamp(entree["timestamp"]).isoformat()
        }

    # Vérifier que le fichier DEM existe
    if not os.path.exists(dem_path):
        raise HTTPException(
            status_code=404,
            detail=f"Fichier DEM introuvable: {dem_path}"
        )

    try:
        logger.info(f"Analyse MNT/DEM: {dem_path}")

        # Règle CRS : un raster sans projection déclarée rendrait toutes les
        # surfaces/surfaciques des contours fausses — on bloque explicitement.
        import rasterio  # noqa: F401
        with rasterio.open(dem_path) as src_check:
            if src_check.crs is None:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Le MNT ne déclare aucune projection (CRS absent du raster). "
                        "Reprojetez le fichier (ex. vers EPSG:32631) avant l'analyse — "
                        "sans projection fiable, les mesures de surface sont invalides."
                    ),
                )

        # Étape 1: Extraire les contours directement depuis le DEM
        contours_gdf = extract_contours_from_dem(
            dem_path=dem_path,
            contour_interval=contour_interval,
            output_format='gdf'
        )

        # Étape 2: Déterminer l'aire d'étude (pour l'instant, utiliser les bounds du DEM)
        # Dans une version future, on croisera avec les couches réseau
        import geopandas as gpd
        import rasterio  # noqa: F401
        from shapely.geometry import box

        with rasterio.open(dem_path) as src:
            bounds = src.bounds
            aire_etude = gpd.GeoDataFrame(
                {'id': [1], 'geometry': [box(bounds.left, bounds.bottom, bounds.right, bounds.top)]},
                crs=str(src.crs)
            )

        # Étape 3: Clipper les contours à l'aire d'étude
        contours_clipped = clipper_contours(contours_gdf, aire_etude)

        # Convertir en GeoJSON pour la réponse API
        contours_geojson = contours_clipped.__geo_interface__

        resultat = {
            "source": "nouvelle_analyse",
            "date_analyse": datetime.now().isoformat(),
            "dem_path": dem_path,
            "contour_interval": contour_interval,
            "aire_etude": {
                "crs": str(aire_etude.crs),
                "bounds": aire_etude.total_bounds.tolist(),
                "surface_m2": float(
                    (aire_etude.total_bounds[2] - aire_etude.total_bounds[0]) *
                    (aire_etude.total_bounds[3] - aire_etude.total_bounds[1])
                )
            },
            "contours": contours_geojson,
            "statistiques": {
                "nb_contours": len(contours_clipped),
                "niveaux_uniques": sorted(contours_clipped['level'].unique().tolist()) if 'level' in contours_clipped.columns else [],
                "altitude_min": float(contours_clipped['level'].min()) if len(contours_clipped) > 0 else None,
                "altitude_max": float(contours_clipped['level'].max()) if len(contours_clipped) > 0 else None
            }
        }

        # Mettre en cache
        _cache_mnt[ctx.org_id] = {
            "contours": contours_geojson,
            "aire_etude": resultat["aire_etude"],
            "timestamp": maintenant,
            "dem_path": dem_path,
            "contour_interval": contour_interval,
        }

        logger.info(f"Analyse MNT terminée: {len(contours_clipped)} contours générés")
        return resultat

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erreur analyse MNT: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Erreur lors de l'analyse MNT: {str(e)}"
        )


@router.get("/cache/status")
def get_cache_mnt_status(
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Vérifie l'état du cache d'analyse MNT.
    """
    entree = _cache_mnt.get(ctx.org_id)
    timestamp = entree["timestamp"] if entree else None

    if timestamp is None:
        status_cache = "vide"
        age_secondes = None
    else:
        age_secondes = datetime.now().timestamp() - timestamp
        status_cache = "valide" if age_secondes < _DUREE_VALIDITE_CACHE_S else "expire"

    return {
        "status_cache": status_cache,
        "age_cache_secondes": age_secondes,
        "duree_validite_secondes": _DUREE_VALIDITE_CACHE_S,
        "derniere_mise_a_jour": datetime.fromtimestamp(timestamp).isoformat() if timestamp else None,
        "analyse_disponible": bool(entree and entree.get("contours") is not None)
    }


@router.delete("/cache")
def clear_cache_mnt(
    ctx: TenantContext = Depends(require_role("admin"))
):
    """
    Vide le cache d'analyse MNT.
    """
    _cache_mnt.pop(ctx.org_id, None)

    return {"message": "Cache MNT vidé"}


@router.get("/statut")
def get_mnt_statut(
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Vérifie la disponibilité des outils MNT/DEM.
    """
    dependances = {
        "rasterio": False,
        "geopandas": False,
        "numpy": False,
        "skimage": False
    }

    try:
        import rasterio  # noqa: F401
        dependances["rasterio"] = True
    except ImportError:
        pass

    try:
        import geopandas  # noqa: F401
        dependances["geopandas"] = True
    except ImportError:
        pass

    try:
        import numpy  # noqa: F401
        dependances["numpy"] = True
    except ImportError:
        pass

    try:
        import skimage  # noqa: F401
        dependances["skimage"] = True
    except ImportError:
        pass

    return {
        "dependances": dependances,
        "pret": all(dependances.values()),
        "message": "Tous les outils MNT sont disponibles" if all(dependances.values()) else "Certains outils MNT sont manquants"
    }

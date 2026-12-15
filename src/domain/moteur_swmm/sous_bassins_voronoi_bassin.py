"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : Sous-bassins Voronoï d'un bassin (cas B, P2-43 option 2) — cellules du
        réseau complet sélectionnées puis découpées par l'enveloppe urbaine
        propre au bassin ; source unique de la simulation et de la carte
================================================================================

Règle (décision du propriétaire, P2-43 option 2) :
  1. Voronoï calculé sur le réseau complet (forme indépendante du périmètre).
  2. Sélection des cellules dont l'exutoire est un regard du bassin.
  3. Découpe par l'enveloppe urbaine du bassin (tampon, union, comblement des
     vides — `enveloppe_urbaine`) ou par le pochoir s'il existe : les vides
     entre bassins, comblés par l'enveloppe du réseau complet, ne sont plus
     comptés deux fois.
  4. Surfaces et largeurs recalculées après découpe (INP, meta, rapport, carte).
"""

import logging
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import geopandas as gpd
import pandas as pd
from shapely.geometry import GeometryCollection, MultiPoint, MultiPolygon, Point, Polygon
from src.domain.hydrologie import enveloppe_urbaine
from src.domain.moteur_swmm.sous_bassins_gpkg import (
    cle_regard_voronoi,
    emprise_pochoir,
    generer_sous_bassins_voronoi,
    selectionner_voronoi_bassin,
)

logger = logging.getLogger("swmm_platform.moteur_swmm.sous_bassins_voronoi_bassin")

# Repli du générateur pour une cellule vide après découpe.
_RAYON_CELLULE_VIDE_M = 5.0


def lire_couches_reseau(gpkg_path: Path, couches: Optional[Any] = None) -> Dict[str, gpd.GeoDataFrame]:
    """Couches réseau du GPKG, détectées comme à l'assemblage du modèle.

    Clés : regards, canalisations, rejets, stations_relevage, ouvrages_speciaux.
    Lève ValueError si les couches regards ou canalisations manquent.
    `couches` (P2-44, ResolutionCouches) : configuration qui fait foi, lue
    rôle par rôle ; None → recherche historique par fragments, inchangée.
    """
    if couches is not None:
        if not couches.nom("regards") or not couches.nom("canalisations"):
            raise ValueError("Le fichier GeoPackage doit contenir les couches regards et canalisations.")
        roles = ("regards", "canalisations", "rejets", "stations_relevage", "ouvrages_speciaux")
        return {r: couches.lire(r) for r in roles}
    layers = gpd.list_layers(str(gpkg_path))["name"].tolist()

    def _premiere(mots, exclure=()) -> Optional[str]:
        return next((n for n in layers if any(k in n.lower() for k in mots)
                     and not any(x in n.lower() for x in exclure)), None)

    regard_layer = _premiere(("regard",))
    pipe_layer = _premiere(("canalisat", "conduit", "pipe", "troncon"), ("désaffect", "desaffect"))
    if not regard_layer or not pipe_layer:
        raise ValueError("Le fichier GeoPackage doit contenir les couches regards et canalisations.")

    def _lire(nom: Optional[str]) -> gpd.GeoDataFrame:
        return gpd.read_file(str(gpkg_path), layer=nom) if nom else gpd.GeoDataFrame()

    return {
        "regards": _lire(regard_layer),
        "canalisations": _lire(pipe_layer),
        "rejets": _lire(_premiere(("rejet", "exutoire", "outfall"))),
        "stations_relevage": _lire(_premiere(("station", "pompe", "relevage"))),
        "ouvrages_speciaux": _lire(_premiere(("ouvrage", "special", "speciaux"))),
    }


def _points_regards(regards: gpd.GeoDataFrame) -> Dict[str, Point]:
    """Point de chaque regard, indexé par l'exutoire que Voronoï lui donne."""
    points: Dict[str, Point] = {}
    for i, row in regards.iterrows():
        pt = row.geometry
        if isinstance(pt, Point) and not pt.is_empty:
            points.setdefault(cle_regard_voronoi(i, row), pt)
    return points


def enveloppe_du_bassin(
    gpkg_path: Path,
    regards_bassin: gpd.GeoDataFrame,
    canalisations_bassin: gpd.GeoDataFrame,
    tampon_m: float,
    couches: Optional[Any] = None,
) -> Optional[Any]:
    """Pochoir s'il existe, sinon enveloppe urbaine propre au bassin."""
    poch = emprise_pochoir(gpkg_path, regards_bassin.crs, couches)
    if poch is not None and not poch.is_empty:
        return poch
    return enveloppe_urbaine(
        list(_points_regards(regards_bassin).values()), canalisations_bassin, tampon_m)


def _polygones(geom: Any) -> List[Polygon]:
    """Parties surfaciques d'un résultat d'intersection."""
    if isinstance(geom, Polygon):
        return [] if geom.is_empty else [geom]
    if isinstance(geom, MultiPolygon | GeometryCollection):
        return [p for g in geom.geoms for p in _polygones(g)]
    return []


def decouper_par_enveloppe(
    sb: gpd.GeoDataFrame,
    enveloppe: Any,
    points: Dict[str, Point],
    gh: Any,
) -> Tuple[gpd.GeoDataFrame, Dict[str, Any]]:
    """Découpe chaque cellule par l'enveloppe du bassin.

    Cellule couverte → inchangée ; sinon intersection. Plusieurs parties →
    partie contenant le regard (la plus grande à défaut), le reste est écarté
    et compté. Résultat vide → disque de 5 m autour du regard (règle du
    générateur). Surfaces et largeur recalculées pour les cellules découpées.
    """
    stats = {"cellules": int(len(sb)), "decoupees": 0, "multi_parties": 0,
             "vides": 0, "surface_ecartee_m2": 0.0}
    if sb.empty or enveloppe is None or enveloppe.is_empty:
        return sb, stats
    sb = sb.copy()
    geometries, aires_m2, aires_ha, largeurs = [], [], [], []
    for _, row in sb.iterrows():
        cell = row.geometry
        if cell is None or cell.is_empty or enveloppe.covers(cell):
            geometries.append(cell)
            aires_m2.append(row["area_m2"])
            aires_ha.append(row["area_ha"])
            largeurs.append(row["width_m"])
            continue
        stats["decoupees"] += 1
        pt = points.get(str(row["outlet"]))
        parts = _polygones(cell.intersection(enveloppe))
        if len(parts) > 1:
            stats["multi_parties"] += 1
            retenue = next((p for p in parts if pt is not None and p.contains(pt)),
                           max(parts, key=lambda p: p.area))
            stats["surface_ecartee_m2"] += sum(p.area for p in parts) - retenue.area
            parts = [retenue]
        if parts:
            geom = parts[0]
        else:
            stats["vides"] += 1
            centre = pt if pt is not None else cell.representative_point()
            geom = centre.buffer(_RAYON_CELLULE_VIDE_M)
        aire_m2 = round(float(geom.area), 2)
        geometries.append(geom)
        aires_m2.append(aire_m2)
        aires_ha.append(max(round(aire_m2 / 10000.0, 4), 0.0001))
        largeurs.append(float(gh.largeur_m) if gh.largeur_m
                        else max(round(math.sqrt(aire_m2), 2), 5.0))
    sb["area_m2"] = aires_m2
    sb["area_ha"] = aires_ha
    sb["width_m"] = largeurs
    sb = sb.set_geometry(gpd.GeoSeries(geometries, index=sb.index, crs=sb.crs))
    return sb, stats


def _indicateurs_emprise(sb: gpd.GeoDataFrame, points: Dict[str, Point]) -> None:
    """Indicateurs d'emprise du bassin, mesurés comme le générateur."""
    total_ha = round(float(sb["area_ha"].sum()), 2) if not sb.empty else 0.0
    convexe_ha = round(float(MultiPoint(list(points.values())).convex_hull.area) / 10000.0, 2) \
        if points else 0.0
    sb.attrs["total_urbaine_ha"] = total_ha
    sb.attrs["convexe_globale_ha"] = convexe_ha
    sb.attrs["ratio_drainage_pct"] = round(total_ha / convexe_ha * 100.0, 1) if convexe_ha > 0 else 100.0


def voronoi_du_bassin(
    gpkg_path: Path,
    regards_complets: gpd.GeoDataFrame,
    canalisations_completes: gpd.GeoDataFrame,
    regards_bassin: gpd.GeoDataFrame,
    canalisations_bassin: gpd.GeoDataFrame,
    gh: Any,
    decouper: bool,
    couches: Optional[Any] = None,
) -> Tuple[gpd.GeoDataFrame, List[str]]:
    """Sous-bassins Voronoï du périmètre simulé et avertissements.

    `decouper=False` (réseau entier, sans bassin) : cellules du réseau
    complet telles quelles (comportement historique, Golden Master).
    """
    # En mode bassin, seules les cellules de ses regards sont découpées par
    # l'enveloppe du réseau complet (formes identiques, calcul allégé).
    cles = {cle_regard_voronoi(i, r) for i, r in regards_bassin.iterrows()} if decouper else None
    sb, sans_cellule = selectionner_voronoi_bassin(generer_sous_bassins_voronoi(
        gpkg_path, regards_complets, canalisations_completes, gh, cles, couches), regards_bassin)
    avertissements: List[str] = []
    if sans_cellule:
        # Regards absents du réseau complet (exutoire isolé reconstitué) :
        # cellules générées sur le seul bassin pour ces regards, signalées.
        avertissements.append(
            f"{len(sans_cellule)} regard(s) du bassin absent(s) du réseau complet : "
            "cellules Voronoï générées sur le seul bassin pour ces regards.")
        complement, _ = selectionner_voronoi_bassin(generer_sous_bassins_voronoi(
            gpkg_path, regards_bassin, canalisations_bassin, gh, couches=couches),
            regards_bassin[[cle_regard_voronoi(i, r) in sans_cellule
                            for i, r in regards_bassin.iterrows()]])
        attrs = dict(sb.attrs)
        sb = pd.concat([sb, complement], ignore_index=True)
        sb.attrs = attrs
    if not decouper or sb.empty:
        return sb, avertissements

    points = _points_regards(regards_bassin)
    enveloppe = enveloppe_du_bassin(gpkg_path, regards_bassin, canalisations_bassin,
                                    float(gh.tampon_buffer_m), couches)
    sb, stats = decouper_par_enveloppe(sb, enveloppe, points, gh)
    _indicateurs_emprise(sb, points)
    ecartee_ha = stats["surface_ecartee_m2"] / 10000.0
    if stats["multi_parties"]:
        avertissements.append(
            f"{stats['multi_parties']} cellule(s) Voronoï coupée(s) en plusieurs parties par "
            f"l'enveloppe du bassin : {ecartee_ha:.2f} ha détachés du regard écartés.")
    if stats["vides"]:
        avertissements.append(
            f"{stats['vides']} cellule(s) Voronoï hors de l'enveloppe du bassin : "
            f"remplacée(s) par un disque de {_RAYON_CELLULE_VIDE_M:.0f} m autour du regard.")
    logger.info("[sous_bassins] découpe bassin : %s", stats)
    return sb, avertissements

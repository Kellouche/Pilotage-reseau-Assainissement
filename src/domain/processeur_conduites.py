#!/usr/bin/env python3
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-14
Objet : Traitement géométrique et hydraulique des tronçons et canalisations
================================================================================
"""

import logging
from typing import Dict, List, Optional

import geopandas as gpd
from shapely.geometry import Point
from src.domain.aides import trouver_noeud_plus_proche
from src.infrastructure.config import SHAPE_MAP, TARGET_CRS

logger = logging.getLogger(__name__)


class ProcesseurConduites:
    """Traite les conduites du réseau."""

    def __init__(self):
        """Initialise le processeur de conduites."""
        self.toutes_conduites = []

    def traiter(
        self,
        canalisations_gdf: Optional[gpd.GeoDataFrame],
        noeuds_gdf: gpd.GeoDataFrame
    ) -> List[Dict]:
        """Traite les canalisations."""
        self.toutes_conduites = []

        if canalisations_gdf is None or canalisations_gdf.empty:
            return self.toutes_conduites

        try:
            # P6-10 — sans projection : coordonnées du fichier, aucun UTM supposé.
            gdf_proj = canalisations_gdf if canalisations_gdf.crs is None else canalisations_gdf.to_crs(TARGET_CRS)
            compteur_id = 0
            nb_ignores = 0

            for _idx, ligne in gdf_proj.iterrows():
                geoms_a_traiter = []

                if ligne.geometry:
                    if ligne.geometry.geom_type == 'LineString':
                        geoms_a_traiter = [ligne.geometry]
                    elif ligne.geometry.geom_type == 'MultiLineString':
                        geoms_a_traiter = list(ligne.geometry.geoms)

                for geom in geoms_a_traiter:
                    if geom.geom_type != 'LineString':
                        continue

                    # Utiliser l'ID d'origine pour cohérence avec le graphe
                    id_conduite = str(ligne.get('id', ligne.get('id_troncon', ligne.name)))
                    if ligne.geometry.geom_type == 'MultiLineString':
                         # Ajouter un suffixe si c'est une composante d'une multiline
                         id_conduite = f"{id_conduite}_{compteur_id}"
                    compteur_id += 1

                    point_depart = geom.coords[0]
                    id_noeud_dep = trouver_noeud_plus_proche(
                        Point(point_depart), noeuds_gdf
                    )

                    point_arrivee = geom.coords[-1]
                    id_noeud_arr = trouver_noeud_plus_proche(
                        Point(point_arrivee), noeuds_gdf
                    )

                    if not id_noeud_dep or not id_noeud_arr:
                        nb_ignores += 1
                        continue

                    longueur = max(
                        float(ligne.get('LINEAIRE', geom.length))
                        or geom.length,
                        0.1
                    )

                    forme = str(
                        ligne.get('FORMESECT', 'CIRCULAIRE')
                    ).upper()
                    forme_swmm = SHAPE_MAP.get(forme, 'CIRCULAR')

                    geom1 = float(ligne.get('DIAMETRE', 0.5)) or 0.5
                    geom2 = float(ligne.get('GDEBASE', 0.0)) or 0.0
                    geom3 = float(ligne.get('HAUTEUR', 0.0)) or 0.0

                    self.toutes_conduites.append({
                        'conduit_id': id_conduite,
                        'from_node': id_noeud_dep,
                        'to_node': id_noeud_arr,
                        'length': longueur,
                        'roughness': 0.013,
                        'in_offset': 0.0,
                        'out_offset': 0.0,
                        'init_flow': 0.0,
                        'max_flow': 0.0,
                        'shape': forme_swmm,
                        'geom1': geom1,
                        'geom2': geom2,
                        'geom3': geom3,
                        'geom4': 0.0,
                        'barrels': 1
                    })

            logger.info(
                f"{len(self.toutes_conduites)} conduites créées, "
                f"{nb_ignores} ignorées"
            )
        except Exception as e:
            logger.error(f"Erreur traitement conduites: {e}")

        return self.toutes_conduites

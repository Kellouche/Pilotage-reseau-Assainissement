"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : P2-15 — Imperméabilisation par occupation du sol. Recoupe les
        sous-bassins SWMM (polygones Voronoï) avec une couche auxiliaire
        d'occupation du sol pour calculer un % imperv par sous-bassin
        (moyenne pondérée par les surfaces d'intersection). Classes non
        répertoriées et sous-bassins sans couverture → repli explicite
        sur la valeur par défaut, tracé dans les statistiques.
================================================================================
"""

import logging
import re
from typing import Any, Dict, Optional

import geopandas as gpd

logger = logging.getLogger("swmm_platform.domaine.occupation_sol")

# Correspondance classe d'occupation -> % imperméabilisation.
# Clés = motifs normalisés (minuscules, sans accents) reconnus dans la
# valeur de la colonne d'occupation ; le premier motif trouvé gagne.
IMPERV_PAR_OCCUPATION: Dict[str, float] = {
    # Plans d'eau / milieux aquatiques
    "eau": 0.0, "hydro": 0.0, "water": 0.0, "mare": 0.0, "bassin": 0.0,
    # Espaces verts et milieux naturels
    "vegetation": 10.0, "vegetal": 10.0, "espace_vert": 10.0,
    "espace vert": 10.0, "jardin": 10.0, "parc": 12.0, "forest": 10.0,
    "bois": 10.0, "nature": 12.0, "friche": 20.0, "landes": 15.0,
    # Agricole / semi-naturel
    "agricol": 20.0, "champ": 20.0, "culture": 20.0, "verger": 20.0,
    "vigne": 30.0, "prairie": 15.0, "zone_agricole": 20.0,
    # Voirie et stationnement (fortement imperméabilisé)
    "voirie": 95.0, "route": 95.0, "routier": 95.0, "autoroute": 98.0,
    "parking": 95.0, "stationnement": 95.0, "aire": 90.0,
    "piste": 80.0, "chemin": 70.0,
    # Bâti
    "batiment": 90.0, "batiment_individuel": 85.0, "immeuble": 92.0,
    "residentiel": 80.0, "habitat": 75.0, "toit": 95.0, "toiture": 95.0,
    "industri": 85.0, "commerc": 88.0, "equipement": 85.0,
    "equipement_public": 85.0, "equipement_prive": 85.0,
    "equipement_sportif": 60.0, "equipement_loisirs": 50.0,
    # Divers urbain
    "carrieres": 60.0, "dechet": 70.0, "reseau_techn": 90.0,
    "autre_urbanise": 70.0, "non_bati": 30.0,
}

# Seuil minimal de couverture spatiale pour qu'un sous-bassin soit
# considéré « qualifié » par la couche d'occupation ; en dessous, la
# valeur par défaut s'applique à tout le sous-bassin (repli tracé).
COUVERTURE_MIN_PCT = 30.0


def _normaliser(valeur: Any) -> str:
    """Normalise une valeur de classe d'occupation pour la correspondance."""
    import unicodedata
    s = str(valeur or "").strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s)
                if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def imperv_pour_classe(valeur: Any,
                       mapping: Optional[Dict[str, float]] = None) -> Optional[float]:
    """
    Retourne le % imperméabilisation d'une classe d'occupation, ou None si
    la classe n'est pas répertoriée (→ repli sur la valeur par défaut).
    `mapping` : surcharge éventuelle {motif: pct} fusionnée aux défauts.
    """
    cle = _normaliser(valeur)
    if not cle:
        return None
    table = dict(IMPERV_PAR_OCCUPATION)
    if mapping:
        for k, v in mapping.items():
            table[_normaliser(k)] = float(v)
    # Correspondance exacte puis par sous-chaîne (ex. « batiment_individuel »
    # matche le motif « batiment » si aucune clé exacte n'existe).
    if cle in table:
        return table[cle]
    for motif, pct in table.items():
        if motif and (motif in cle or cle in motif):
            return pct
    return None


def calculer_imperv_sous_bassins(
    sb_gdf: gpd.GeoDataFrame,
    occupation_gdf: gpd.GeoDataFrame,
    colonne_occupation: str,
    defaut_pct: float,
    mapping: Optional[Dict[str, float]] = None,
    couverture_min_pct: float = COUVERTURE_MIN_PCT,
) -> tuple:
    """
    Calcule le % imperméabilisation de chaque sous-bassin par intersection
    surfacique avec la couche d'occupation du sol.

    Retourne (imperv_par_sb_id: dict, stats: dict) où stats documente la
    couverture et les replis (traçabilité « repli explicite sur la valeur
    par défaut » — P2-15).
    """
    stats = {
        "couche": "occupation_sol",
        "colonne": colonne_occupation,
        "couverture_moyenne_pct": 0.0,
        "nb_sous_bassins": int(len(sb_gdf)),
        "nb_qualifies": 0,
        "nb_repli_defaut": 0,
        "nb_partiels": 0,
        "imperv_moyen_pct": 0.0,
        "classes_reconnues": {},
        "classes_inconnues": {},
    }
    if sb_gdf.empty or occupation_gdf.empty:
        stats["statut"] = "indisponible"
        return {}, stats

    # Alignement CRS : les sous-bassins sont en CRS projeté, la couche
    # auxiliaire est stockée en EPSG:4326.
    try:
        occ = occupation_gdf.to_crs(sb_gdf.crs) if sb_gdf.crs else occupation_gdf
    except Exception:
        stats["statut"] = "crs_incompatible"
        return {}, stats

    occ_col = colonne_occupation
    if occ_col not in occ.columns:
        # Repli : première colonne textuelle disponible (dtype objet ou
        # chaîne selon la version de pandas)
        texte = [c for c in occ.columns
                 if c != "geometry"
                 and str(occ[c].dtype) in ("object", "string", "str",
                                          "large_string", "category")]
        if not texte:
            stats["statut"] = "colonne_absente"
            return {}, stats
        occ_col = texte[0]
        stats["colonne_repli"] = occ_col

    # Pré-calcul du % imperv par polygone d'occupation (une fois)
    occ = occ.copy()
    occ["_imperv"] = occ[occ_col].map(
        lambda v: imperv_pour_classe(v, mapping))

    # Index spatial : ne intersecter que les polygones candidats.
    from shapely.strtree import STRtree
    occ_geoms = list(occ.geometry)
    tree = STRtree(occ_geoms) if occ_geoms else None

    imperv_par_id: Dict[str, float] = {}
    aires = []
    for sb_id, geom in zip(sb_gdf["subcatchment_id"], sb_gdf.geometry, strict=False):
        if geom is None or geom.is_empty:
            imperv_par_id[sb_id] = float(defaut_pct)
            stats["nb_repli_defaut"] += 1
            continue
        if tree is not None:
            candidats = tree.query(geom, predicate="intersects")
            sous_ensemble = occ.iloc[list(candidats)]
        else:
            sous_ensemble = occ.iloc[0:0]
        inter = sous_ensemble.geometry.intersection(geom)
        aires_inter = inter.area
        masque = aires_inter > 0
        if not masque.any():
            imperv_par_id[sb_id] = float(defaut_pct)
            stats["nb_repli_defaut"] += 1
            continue
        aire_sb = float(geom.area)
        aire_couverte = float(aires_inter[masque].sum())
        couverture = (aire_couverte / aire_sb * 100.0) if aire_sb > 0 else 0.0
        stats["couverture_moyenne_pct"] += couverture

        # Pondération : zone couverte → % de sa classe ; zone non couverte
        # → valeur par défaut (repli explicite et tracé).
        numerateur = 0.0
        # `masque` est aligné sur `sous_ensemble` (sous-ensemble spatial),
        # pas sur `occ` — itérer sur SON index pour rester cohérent.
        for idx in sous_ensemble.index[masque]:
            pct = occ.at[idx, "_imperv"]
            if pct is None:
                pct = float(defaut_pct)
                stats["classes_inconnues"][
                    str(occ.at[idx, occ_col])] = (
                    stats["classes_inconnues"].get(
                        str(occ.at[idx, occ_col]), 0) + 1)
            else:
                stats["classes_reconnues"][
                    str(occ.at[idx, occ_col])] = (
                    stats["classes_reconnues"].get(
                        str(occ.at[idx, occ_col]), 0) + 1)
            numerateur += float(aires_inter[idx]) * pct
        zone_non_couverte = max(aire_sb - aire_couverte, 0.0)
        numerateur += zone_non_couverte * float(defaut_pct)
        imperv = numerateur / aire_sb if aire_sb > 0 else float(defaut_pct)
        imperv = max(0.0, min(100.0, imperv))
        imperv_par_id[sb_id] = round(imperv, 2)

        if couverture < couverture_min_pct:
            # Couverture insuffisante : le calcul est trop incertain,
            # on retombe intégralement sur le défaut (repli tracé).
            imperv_par_id[sb_id] = float(defaut_pct)
            stats["nb_repli_defaut"] += 1
        else:
            stats["nb_qualifies"] += 1
            if couverture < 99.0:
                stats["nb_partiels"] += 1
        aires.append(imperv)

    n = max(len(sb_gdf), 1)
    stats["couverture_moyenne_pct"] = round(
        stats["couverture_moyenne_pct"] / n, 1)
    stats["imperv_moyen_pct"] = round(
        sum(imperv_par_id.values()) / n, 2) if imperv_par_id else 0.0
    stats["statut"] = "ok"
    return imperv_par_id, stats

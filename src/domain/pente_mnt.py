"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : P2-16 — Pente des sous-bassins SWMM dérivée du MNT (grille IDW
        des points cotés, derive/grid.npz des couches `altimetrie_points`).
        Pour chaque sous-bassin : ajustement d'un plan z = a·x + b·y + c
        par moindres carrés sur les centres de cellules DANS le polygone
        → pente = hypot(a, b) × 100 (%). Trop peu de cellules couvertes,
        plan quasi horizontal bruité ou pente hors bornes → repli explicite
        sur la valeur par défaut (pente_sous_bassin_pct, 0,5 %), tracé dans
        les statistiques. La pente lue est bornée [PENTE_MIN_PCT,
        PENTE_MAX_PCT] pour rester dans le domaine physique plausible
        d'un bassin versant urbain.
================================================================================
"""

import logging
from typing import Any, Dict, Tuple

import numpy as np

logger = logging.getLogger("swmm_platform.domain.pente_mnt")

# Bornes physiques plausibles pour la pente moyenne d'un sous-bassin
# urbain (au-delà : artefact d'interpolation, pas un relief réel).
PENTE_MIN_PCT = 0.05
PENTE_MAX_PCT = 30.0
# Nombre minimal de cellules de grille à l'intérieur du polygone pour
# qu'un ajustement de plan soit significatif.
MIN_CELLULES_PLAN = 5
# Écart-type minimal du plan pour distinguer une pente réelle d'un
# bruit d'interpolation (IDW lisse les reliefs).
MIN_R2_PLAN = 0.05


def _charger_grille_npz(chemin: str) -> Dict[str, Any]:
    """Charge le npz de grille IDW (mêmes champs que construire_grille_altimetrie)."""
    data = np.load(chemin)
    return {
        "x0": float(data["x0"]), "y0": float(data["y0"]),
        "dx": float(data["dx"]), "dy": float(data["dy"]),
        "nx": int(data["nx"]), "ny": int(data["ny"]),
        "utm_epsg": int(data["utm_epsg"]),
        "z": np.asarray(data["z"], dtype="float64"),
    }


def _cellules_dans_polygone(
    grille: Dict[str, Any], geom,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Centres de cellules (x, y, z) dont le centre tombe dans `geom`
    (CRS = EPSG de la grille). Retourne trois tableaux alignés.
    """
    x0, y0, dx, dy = grille["x0"], grille["y0"], grille["dx"], grille["dy"]
    nx, ny, z = grille["nx"], grille["ny"], grille["z"]

    minx, miny, maxx, maxy = geom.bounds
    # Plage de cellules candidate (indices i = colonne, j = ligne)
    i0 = max(0, int(np.floor((minx - x0) / dx - 0.5)))
    i1 = min(nx - 1, int(np.ceil((maxx - x0) / dx - 0.5)))
    j0 = max(0, int(np.floor((miny - y0) / dy - 0.5)))
    j1 = min(ny - 1, int(np.ceil((maxy - y0) / dy - 0.5)))
    if i1 < i0 or j1 < j0:
        return np.empty(0), np.empty(0), np.empty(0)

    # Centres de cellules : x = x0 + (i + 0.5) * dx ; y = y0 + (j + 0.5) * dy
    # (convention identique à construire_grille_altimetrie : ligne j ↔ y)
    js, is_ = np.meshgrid(np.arange(j0, j1 + 1), np.arange(i0, i1 + 1),
                          indexing="ij")
    xs = x0 + (is_.ravel() + 0.5) * dx
    ys = y0 + (js.ravel() + 0.5) * dy
    zs = z[js.ravel(), is_.ravel()]

    # Test d'appartenance vectorisé (shapely >= 2 : contains accepte des
    # tableaux de points sans boucle Python).
    from shapely import contains_xy
    masque = contains_xy(geom, xs, ys)
    return xs[masque], ys[masque], zs[masque]


def _pente_depuis_plan(xs: np.ndarray, ys: np.ndarray,
                       zs: np.ndarray) -> Tuple[float, float]:
    """
    Ajustement z = a·x + b·y + c par moindres carrés. Retourne
    (pente_pct, r2) — r2 = part de variance expliquée (garde-fou bruit).
    """
    n = len(xs)
    if n < MIN_CELLULES_PLAN:
        return 0.0, 0.0
    A = np.column_stack([xs - xs.mean(), ys - ys.mean(),
                         np.ones(n)])
    try:
        coef, *_ = np.linalg.lstsq(A, zs, rcond=None)
    except np.linalg.LinAlgError:
        return 0.0, 0.0
    a, b = float(coef[0]), float(coef[1])
    pente = float(np.hypot(a, b)) * 100.0
    # R² sur la composante plane (variance expliquée par a·x+b·y)
    z_pred = A @ coef
    ss_res = float(((zs - z_pred) ** 2).sum())
    ss_tot = float(((zs - zs.mean()) ** 2).sum())
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return pente, r2


def calculer_pentes_sous_bassins(
    sb_gdf,
    chemin_npz: str,
    defaut_pct: float = 0.5,
    pente_min_pct: float = PENTE_MIN_PCT,
    pente_max_pct: float = PENTE_MAX_PCT,
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """
    Calcule la pente moyenne de chaque sous-bassin depuis la grille MNT.

    Entrées :
      - sb_gdf : GeoDataFrame des sous-bassins (colonnes
        `subcatchment_id`, `geometry` ; tout CRS — reprojeté sur l'UTM
        de la grille) ;
      - chemin_npz : chemin local du derive/grid.npz ;
      - defaut_pct : valeur de repli (pente_sous_bassin_pct effective,
        hydro-configurable — priorité requête > projet > défaut).

    Retourne (dict subcatchment_id → pente_pct, stats tracées) :
    statut ok / indisponible / erreur ; nb_qualifies, nb_repli_defaut,
    couverture stats, bornes appliquées.
    """
    stats: Dict[str, Any] = {
        "statut": "ok",
        "nb_sous_bassins": 0,
        "nb_qualifies": 0,
        "nb_repli_defaut": 0,
        "nb_hors_emprise": 0,
        "nb_trop_peu_cellules": 0,
        "nb_bruitee": 0,
        "nb_bornee": 0,
        "pente_moyenne_pct": 0.0,
        "pente_min_pct": None,
        "pente_max_pct": None,
    }

    try:
        grille = _charger_grille_npz(chemin_npz)
    except Exception as e:
        logger.warning("[pente_mnt] grille illisible %s : %s", chemin_npz, e)
        stats["statut"] = "grille_illisible"
        stats["raison"] = str(e)
        return {}, stats

    if sb_gdf is None or len(sb_gdf) == 0 or "subcatchment_id" not in sb_gdf.columns:
        stats["statut"] = "indisponible"
        stats["raison"] = "Aucun sous-bassin à évaluer."
        return {}, stats

    import geopandas as gpd
    epsg = int(grille["utm_epsg"])
    try:
        sb = sb_gdf.to_crs(epsg) if sb_gdf.crs != f"EPSG:{epsg}" else sb_gdf
    except Exception:
        try:
            sb = sb_gdf.to_crs(f"EPSG:{epsg}")
        except Exception as e:
            stats["statut"] = "crs_incompatible"
            stats["raison"] = str(e)
            return {}, stats

    stats["nb_sous_bassins"] = int(len(sb))
    pentes: Dict[str, float] = {}
    pentes_valeurs = []

    for sb_id, geom in zip(sb["subcatchment_id"], sb.geometry):
        if geom is None or geom.is_empty:
            pentes[sb_id] = float(defaut_pct)
            stats["nb_repli_defaut"] += 1
            continue
        xs, ys, zs = _cellules_dans_polygone(grille, geom)
        if len(xs) == 0:
            stats["nb_hors_emprise"] += 1
            pentes[sb_id] = float(defaut_pct)
            stats["nb_repli_defaut"] += 1
            continue
        if len(xs) < MIN_CELLULES_PLAN:
            stats["nb_trop_peu_cellules"] += 1
            pentes[sb_id] = float(defaut_pct)
            stats["nb_repli_defaut"] += 1
            continue

        pente, r2 = _pente_depuis_plan(xs, ys, zs)
        if r2 < MIN_R2_PLAN:
            # Plan non significatif : le relief sous le polygone est trop
            # bruité pour une pente fiable → repli tracé.
            stats["nb_bruitee"] += 1
            pentes[sb_id] = float(defaut_pct)
            stats["nb_repli_defaut"] += 1
            continue

        if pente < pente_min_pct or pente > pente_max_pct:
            stats["nb_bornee"] += 1
            pente = min(max(pente, pente_min_pct), pente_max_pct)

        pentes[sb_id] = round(pente, 3)
        pentes_valeurs.append(pentes[sb_id])
        stats["nb_qualifies"] += 1

    if pentes_valeurs:
        arr = np.asarray(pentes_valeurs)
        stats["pente_moyenne_pct"] = round(float(arr.mean()), 3)
        stats["pente_min_pct"] = round(float(arr.min()), 3)
        stats["pente_max_pct"] = round(float(arr.max()), 3)
    stats["resolution_m"] = round(float(grille["dx"]), 2)
    return pentes, stats

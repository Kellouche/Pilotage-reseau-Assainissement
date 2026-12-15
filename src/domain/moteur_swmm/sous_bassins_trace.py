"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : Traçabilité des surfaces contributives d'une simulation (source GPKG ou
        Voronoï, couche, effectif, surface, provenance des paramètres, alertes)
================================================================================
"""

from typing import Any, Dict, List, Optional, Set, Tuple

import geopandas as gpd
from src.domain.moteur_swmm.sous_bassins_gpkg import (
    COUCHE_SOUS_BASSINS,
    SOURCE_GPKG,
    SOURCE_VORONOI,
    SousBassinsInvalidesError,
    _defauts_generateur,
    completer_parametres_hydrologiques,
    decrire_methode_delimitation,
    origine_complement,
)

# Paramètres dont la valeur par défaut provient de la configuration
# hydrologique (clé hydro_provenance correspondante).
_CLES_PROVENANCE_HYDRO = {
    "width_m": "largeur_m",
    "slope_pct": "pente_sous_bassin_pct",
    "f0": "horton_f0",
    "fc": "horton_fc",
    "decay_k": "horton_k",
}


def completer_et_tracer_gpkg(
    sb_gdf: gpd.GeoDataFrame,
    gh: Any,
    imperv_defaut: float,
    source_imperv: str,
    hydro_provenance: Optional[Dict[str, Any]],
    avertissements: List[str],
    comptes: Dict[str, int],
) -> Tuple[gpd.GeoDataFrame, Dict[str, Any]]:
    """Cas A : complète les paramètres manquants et prépare la trace."""
    sb_gdf, provenance, avert_param = completer_parametres_hydrologiques(
        sb_gdf, gh, imperv_defaut, source_imperv, hydro_provenance)
    # Indicateurs d'emprise mesurés sur les polygones importés (les
    # notions de tampon et d'enveloppe Voronoï ne s'appliquent pas ici).
    total_ha = round(float(sb_gdf["area_ha"].sum()), 2)
    try:
        convexe_ha = round(float(sb_gdf.geometry.union_all().convex_hull.area) / 10000.0, 2)
    except Exception:
        convexe_ha = 0.0
    sb_gdf.attrs["total_urbaine_ha"] = total_ha
    sb_gdf.attrs["convexe_globale_ha"] = convexe_ha
    sb_gdf.attrs["ratio_drainage_pct"] = round(total_ha / convexe_ha * 100.0, 1) if convexe_ha > 0 else 100.0
    return sb_gdf, {
        "source": SOURCE_GPKG,
        "couche": COUCHE_SOUS_BASSINS,
        "provenance": provenance,
        "avertissements": list(avertissements) + avert_param,
        "comptes": comptes,
    }


def provenance_voronoi(
    gh: Any,
    source_imperv: str,
    hydro_provenance: Optional[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Cas B : tous les paramètres viennent du générateur (aucune donnée importée)."""
    prov_hydro = hydro_provenance or {}
    provenance: Dict[str, Dict[str, Any]] = {}
    for col, val in _defauts_generateur(gh, 0.0).items():
        if col == "imperv_pct":
            val, src = float(gh.imperv_defaut), source_imperv
        else:
            src = str(prov_hydro.get(_CLES_PROVENANCE_HYDRO.get(col, "")) or "defaut")
        provenance[col] = {
            "origine": origine_complement(src),
            "valeur_defaut": "√(surface), plancher 5 m" if (col == "width_m" and val is None) else val,
            "source_defaut": src,
        }
    provenance["area_ha"] = {"origine": "VORONOI", "valeur_defaut": None,
                             "source_defaut": "géométrie des cellules de Voronoï"}
    return provenance


def tracer_sous_bassins(
    meta: Optional[Dict[str, Any]],
    sb_gdf: gpd.GeoDataFrame,
    trace: Dict[str, Any],
    occupation_meta: Optional[Dict[str, Any]] = None,
    pente_mnt_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Écrit dans meta les champs de traçabilité exigés pour chaque simulation."""
    meta = dict(meta or {})
    provenance = {k: dict(v) for k, v in (trace.get("provenance") or {}).items()}
    # Les ajustements P2-15 / P2-16 réécrivent imperv / pente : la trace
    # doit refléter la valeur réellement injectée.
    if (occupation_meta or {}).get("statut") == "ok" and "imperv_pct" in provenance:
        provenance["imperv_pct"]["origine"] = "OCCUPATION_SOL"
    if (pente_mnt_meta or {}).get("statut") == "ok" and "slope_pct" in provenance:
        provenance["slope_pct"]["origine"] = "MNT"
    vide = sb_gdf is None or sb_gdf.empty
    meta["subcatchments_source"] = trace.get("source")
    meta["subcatchments_layer"] = trace.get("couche")
    meta["subcatchments_count"] = 0 if vide else int(len(sb_gdf))
    meta["total_area_ha"] = 0.0 if vide else round(float(sb_gdf["area_ha"].sum()), 2)
    meta["subcatchments_parameters_provenance"] = provenance
    meta["subcatchments_warnings"] = list(trace.get("avertissements") or [])
    meta["subcatchments_methode"] = decrire_methode_delimitation(trace.get("source"), trace.get("couche"))
    if trace.get("comptes"):
        meta["subcatchments_comptes"] = dict(trace["comptes"])
    return meta


_SECTIONS_NOEUDS = {"[JUNCTIONS]", "[OUTFALLS]", "[STORAGE]", "[DIVIDERS]"}


def verifier_exutoires_dans_inp(contenu_inp: str) -> None:
    """Contrôle final : chaque exutoire de sous-bassin existe dans le modèle SWMM.

    Un nœud du bassin peut être écarté à l'assemblage (orphelin) : le
    sous-bassin importé qui s'y rattache serait alors invalide pour SWMM.
    On bloque avec un message explicite plutôt que de l'écarter en silence.
    """
    noeuds: Set[str] = set()
    sous_bassins: Dict[str, str] = {}
    section = ""
    for ligne in contenu_inp.splitlines():
        s = ligne.strip()
        if not s or s.startswith(";"):
            continue
        if s.startswith("["):
            section = s.upper()
            continue
        parts = s.split()
        if section in _SECTIONS_NOEUDS:
            noeuds.add(parts[0])
        elif section == "[SUBCATCHMENTS]" and len(parts) >= 3:
            sous_bassins[parts[0]] = parts[2]
    manquants = [f"{sb} → {exu}" for sb, exu in sous_bassins.items()
                 if exu not in noeuds and exu not in sous_bassins]
    if manquants:
        raise SousBassinsInvalidesError([
            f"{len(manquants)} exutoire(s) de sous-bassin absent(s) du modèle SWMM assemblé "
            f"(nœud écarté à l'assemblage) : {', '.join(manquants[:10])}"
            + (" …" if len(manquants) > 10 else "")])


__all__ = [
    "SOURCE_GPKG", "SOURCE_VORONOI", "completer_et_tracer_gpkg", "provenance_voronoi",
    "tracer_sous_bassins", "verifier_exutoires_dans_inp",
]

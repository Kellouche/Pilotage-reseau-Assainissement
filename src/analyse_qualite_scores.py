"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : Scores qualité V2.2, criticité par tronçon et détection des identifiants
        dupliqués (extrait de src/analyse_qualite_gpkg.py — P2-24).
================================================================================
"""

from typing import Any, Dict, List, Optional, Tuple

import geopandas as gpd
from src.analyse_qualite_helpers import _clean_id, _resoudre_colonne


def signaler_identifiants_dupliques(
    regards: Any,
    rejets: Any,
    map_regards: Dict[str, str],
    map_rejets: Dict[str, str],
    anomalies: Dict[str, List[Dict[str, Any]]],
) -> None:
    """
    Polluants d'identité (spec §4.2 étape 5) : doublons de `Code` dans une
    même couche et IDs partagés entre couches (regards ∩ rejets). Le graphe
    renomme déjà ces collisions (anti-collision) : on les signale au lieu de
    les taire. Les anomalies sont ajoutées dans `anomalies` (in place).
    """

    def _index_codes(gdf: Any, map_: Dict[str, str], noms_code: tuple
                     ) -> Dict[str, List[int]]:
        """{code_normalise: [positions]} pour une couche de nœuds."""
        out: Dict[str, List[int]] = {}
        if gdf is None or gdf.empty:
            return out
        cn = _resoudre_colonne(map_, gdf.columns, *noms_code)
        if cn is None:
            return out
        for i, v in enumerate(gdf[cn].tolist()):
            c = _clean_id(v)
            if c:
                out.setdefault(c, []).append(i)
        return out

    def _geo_noeud(gdf: Any, pos: int) -> Tuple[Optional[float], Optional[float]]:
        """(lat, lon) WGS84 du centroïde du nœud `pos`, sinon (None, None)."""
        try:
            g = gdf.geometry.iloc[pos]
            if g is not None and not g.is_empty:
                p = g.representative_point()
                if getattr(gdf, "crs", None) and gdf.crs != "EPSG:4326":
                    p = gpd.GeoSeries([p], crs=gdf.crs).to_crs("EPSG:4326").iloc[0]
                return float(p.y), float(p.x)
        except Exception:
            pass
        return None, None

    codes_regards = _index_codes(
        regards, map_regards,
        ("Code", "CODE", "id", "ID", "swmm_id", "SWMM_ID", "NOM", "nom"))
    codes_rejets = _index_codes(
        rejets, map_rejets,
        ("Code", "CODE", "id", "ID", "NOM", "nom"))

    for src_nom, codes in (("regards", codes_regards),
                           ("rejets", codes_rejets)):
        gdf = regards if src_nom == "regards" else rejets
        for code, positions in codes.items():
            if len(positions) > 1:
                lat, lon = _geo_noeud(gdf, positions[0])
                anomalies["identifiants_dupliques"].append({
                    "id_regard": code,
                    "type": "code_duplique",
                    "severite": "mineure",
                    "description": (f"Code « {code} » présent {len(positions)} fois "
                                    f"dans la couche {src_nom} — identité ambiguë"),
                    "latitude": lat,
                    "longitude": lon,
                })

    for code in sorted(set(codes_regards) & set(codes_rejets)):
        lat, lon = _geo_noeud(regards, codes_regards[code][0])
        anomalies["identifiants_dupliques"].append({
            "id_regard": code,
            "type": "id_duplique_inter_couches",
            "severite": "majeure",
            "description": (f"Identifiant « {code} » présent à la fois dans "
                            "les couches regards et rejets — collision "
                            "d'identité entre couches"),
            "latitude": lat,
            "longitude": lon,
        })


def calculer_scores_qualite(
    anomalies: Dict[str, List[Dict[str, Any]]],
    regards: Any,
    total_elements: int,
    nb_pipes: int,
    nb_regards: int,
    project_name: str,
    poids_severite: Dict[str, int],
    dimensions_scores: Dict[str, List[str]],
    contexte_terrain: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, Any], int]:
    """
    Construit `scores_qualite` (score global, sous-scores V2.2 par dimension,
    altimétrie, par commune, criticité par tronçon) et le nombre de communes.

    Formules inchangées par rapport à l'implémentation historique de
    `analyser_qualite_gpkg` (aucune modification de comportement, P2-24).
    """
    # Calcul des scores
    total_anomalies_brutes = sum(len(v) for v in anomalies.values())
    elements_touches = set()
    for _cat, items in anomalies.items():
        for item in items:
            elements_touches.add(
                item.get("id_conduite") or item.get("id_regard") or "unknown")

    nb_touches = len(elements_touches)
    if total_elements > 0:
        score_base = max(0.0, min(100.0, ((total_elements - nb_touches) / total_elements) * 100.0))
    else:
        score_base = 100.0

    score_global = round(score_base, 1)

    commune_col = next((c for c in regards.columns if "commune" in c.lower()), None)
    par_commune = []
    nb_communes = 1
    if commune_col:
        uniques = regards[commune_col].dropna().unique()
        for comm in uniques:
            c_str = str(comm).strip()
            if not c_str or c_str.lower() in ("nan", "none", "null"):
                continue
            count_c = int((regards[commune_col] == comm).sum())
            par_commune.append({
                "commune": c_str,
                "score_qualite": score_global,
                "regards_complets": count_c,
                "total_regards": count_c
            })
        if par_commune:
            nb_communes = len(par_commune)

    if not par_commune:
        par_commune = [
            {
                "commune": project_name,
                "score_qualite": score_global,
                "regards_complets": max(0, nb_regards - len(anomalies["conduites_sans_regards"])),
                "total_regards": nb_regards
            }
        ]

    # ------------------------------------------------------------------
    # Scores V2.2 — sous-scores dédupliqués par tronçon et pondérés par
    # sévérité (grille ci-dessous ; informatif = 0 : bruit de complétude,
    # jamais pénalisant). Chaque dimension agrège ses catégories ; la
    # pénalité d'un tronçon = poids max de ses anomalies dans la dimension.
    # ------------------------------------------------------------------
    _POIDS_SEV = poids_severite
    _POIDS_MAX = max(1, max(poids_severite.values()))
    _nb_elements_score = max(1, nb_pipes)

    # Catégories rattachées à chaque dimension (V2.1 n'en couvrait que 5 ;
    # les 4 orphelines sont désormais intégrées — discontinuites_pose est
    # classée en hydraulique : rupture de continuité de pose = doute
    # d'écoulement, pas un simple manque de mesure altimétrique).
    _DIMENSIONS_SCORES = dimensions_scores

    def _cle_element_anomalie(a: Dict[str, Any]) -> str:
        return str(a.get("id_conduite") or a.get("id_regard")
                   or a.get("id") or "")

    def _score_dimension(cats: List[str]):
        """Score = 100 × (1 − Σ pénalités / nb_conduites), pénalité par
        tronçon = poids_sévérité_max / POIDS_MAX (dédupliqué)."""
        penalties: Dict[str, int] = {}
        nb_brutes = 0
        for cat in cats:
            for a in anomalies.get(cat, []):
                if a.get("statut", "a_traiter") != "a_traiter":
                    continue
                eid = _cle_element_anomalie(a)
                if not eid:
                    continue
                p = _POIDS_SEV.get(a.get("severite", "mineure"), 1)
                penalties[eid] = max(penalties.get(eid, 0), p)
                nb_brutes += 1
        total_pen = sum(p / _POIDS_MAX for p in penalties.values())
        score = round(max(0.0, 100.0 * (1.0 - total_pen / _nb_elements_score)), 1)
        return {"score_qualite": score, "total_anomalies": nb_brutes,
                "elements_penalises": len(penalties),
                # P2-10 : dénominateur toujours visible (spec §5.3)
                "elements_evalues": _nb_elements_score}

    # Criticité par tronçon : somme des poids des anomalies non
    # informatives + bonus de la pire sévérité — pilote le tri de la
    # file d'anomalies (priorisation chantier).
    criticite_troncons: Dict[str, Dict[str, Any]] = {}
    for _cat, items in anomalies.items():
        for a in items:
            if a.get("severite") == "informatif":
                continue
            if a.get("statut", "a_traiter") != "a_traiter":
                continue
            eid = _cle_element_anomalie(a)
            if not eid:
                continue
            p = _POIDS_SEV.get(a.get("severite", "mineure"), 1)
            slot = criticite_troncons.setdefault(
                eid, {"score": 0.0, "nb_anomalies": 0, "severite_max": 0})
            slot["score"] += p
            slot["nb_anomalies"] += 1
            slot["severite_max"] = max(slot["severite_max"], p)
    for slot in criticite_troncons.values():
        slot["score"] = round(slot["score"] + slot["severite_max"], 1)

    scores_qualite = {
        "global": {
            "score_qualite": score_global,
            "total_elements": total_elements,
            "total_anomalies": total_anomalies_brutes,
            "total_anomalies_brutes": total_anomalies_brutes,
            "total_anomalies_hors_informatif": sum(
                1 for items in anomalies.values() for a in items
                if a.get("severite") != "informatif"),
            "total_elements_uniques_affectes": nb_touches,
            "elements_evalues": total_elements
        },
        **{dim: _score_dimension(cats)
           for dim, cats in _DIMENSIONS_SCORES.items()},
        "altimetrie": {
            # V2.2 : complétude déclarée, jamais un score flatteur —
            # le dénominateur est le % de conduites évaluables.
            "score_qualite": round(100.0 * (
                1.0 - len(anomalies["donnees_manquantes"]) / max(1, nb_pipes)
            ), 1) if contexte_terrain is not None else None,
            "total_anomalies": len(anomalies["donnees_manquantes"]),
            "elements_penalises": len(anomalies["donnees_manquantes"]),
            "elements_evalues": max(1, nb_pipes),
            "couverture_pct": contexte_terrain.get("couverture_pct") if contexte_terrain else None,
        },
        "par_commune": par_commune,
        "criticite_troncons": criticite_troncons,
        "grille_poids_appliquee": _POIDS_SEV,
    }

    return scores_qualite, nb_communes

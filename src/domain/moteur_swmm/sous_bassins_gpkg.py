"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : Priorité à la couche GPKG 'sous_bassins' sur la génération Voronoï —
        lecture, validation, filtrage par bassin et traçabilité des surfaces
        contributives (source unique partagée par la simulation et la carte)
================================================================================

Règle fonctionnelle (décision validée) :
  - Cas A : couche 'sous_bassins' présente et exploitable → ses polygones,
    identifiants et exutoires sont injectés tels quels ; Voronoï n'est pas appelé.
  - Cas B : couche absente → génération Voronoï inchangée (VORONOI_GENERE).
  - Cas C : couche présente mais invalide → simulation bloquée, anomalies
    détaillées ; aucune bascule silencieuse vers Voronoï.
"""

import logging
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import geopandas as gpd
import pandas as pd
from src.domain.moteur_swmm.constants import _clean_node_id

logger = logging.getLogger("swmm_platform.moteur_swmm.sous_bassins_gpkg")

SOURCE_GPKG = "GPKG_EXISTANT"
SOURCE_VORONOI = "VORONOI_GENERE"
COUCHE_SOUS_BASSINS = "sous_bassins"

# Colonnes acceptées (premier alias présent retenu).
_ALIAS_ID = ("subcatchment_id", "name", "nom", "id")
_ALIAS_EXUTOIRE = ("outlet_node", "outlet", "exutoire")
_ALIAS_SURFACE = ("area_ha", "surface_ha")

# Tolérance d'écart entre la surface attributaire et la surface géométrique
# au-delà de laquelle un avertissement est émis (non bloquant).
TOLERANCE_ECART_SURFACE_PCT = 5.0

# Colonnes propres à d'autres modèles d'infiltration que Horton (modèle
# écrit par DrainPilot dans [OPTIONS]) : signalées comme ignorées.
_COLONNES_AUTRES_INFILTRATIONS = (
    "suction", "ksat", "imd", "conductivity", "initial_deficit",
    "curve_number", "cn",
)

MESSAGES_METHODE = {
    SOURCE_GPKG: "Surfaces contributives issues de la couche GPKG « {couche} ».",
    SOURCE_VORONOI: (
        "Surfaces contributives générées automatiquement par la méthode des polygones "
        "de Voronoï. Ces surfaces constituent une approximation géométrique et non une "
        "délimitation topographique des bassins versants."
    ),
}


class SousBassinsInvalidesError(ValueError):
    """Couche 'sous_bassins' présente mais inexploitable (cas C) : bloque la simulation."""

    def __init__(self, anomalies: List[str], couche: str = COUCHE_SOUS_BASSINS):
        self.anomalies = list(anomalies)
        self.couche = couche
        super().__init__(
            f"La couche GPKG « {couche} » est présente mais inexploitable : "
            + " ; ".join(self.anomalies)
            + ". Simulation bloquée : corrigez la couche ou retirez-la explicitement "
            "du GeoPackage pour revenir à la génération automatique par Voronoï."
        )


def decrire_methode_delimitation(source: Optional[str], couche: Optional[str] = None) -> str:
    """Phrase destinée à l'hydraulicien décrivant l'origine des surfaces contributives."""
    gabarit = MESSAGES_METHODE.get(source or "")
    if not gabarit:
        return "Méthode de délimitation des surfaces contributives non renseignée."
    return gabarit.format(couche=couche or COUCHE_SOUS_BASSINS)


def couche_sous_bassins_presente(gpkg_path: Path, couches: Any = None) -> bool:
    """Indique si le GeoPackage contient la couche 'sous_bassins' (P2-44 :
    avec une configuration, le rôle `sous_bassins` affecté fait foi)."""
    if couches is not None:
        return bool(couches.nom("sous_bassins"))
    try:
        return COUCHE_SOUS_BASSINS in gpd.list_layers(str(gpkg_path))["name"].tolist()
    except Exception as e:
        logger.warning("[sous_bassins] Liste des couches illisible (%s) : %s", gpkg_path, e)
        return False


def _premiere_colonne(gdf: pd.DataFrame, alias: Iterable[str]) -> Optional[str]:
    return next((c for c in alias if c in gdf.columns), None)


def _vide(val: Any) -> bool:
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (TypeError, ValueError):
        pass
    return str(val).strip() == ""


def _extrait(ids: Iterable[Any], n: int = 10) -> str:
    liste = [str(i) for i in ids]
    suite = f" … (+{len(liste) - n})" if len(liste) > n else ""
    return ", ".join(liste[:n]) + suite


def _surfaces_geometriques_ha(sb: gpd.GeoDataFrame) -> pd.Series:
    """Surface géométrique en hectares (projection métrique si CRS géographique)."""
    geo = sb.geometry
    if sb.crs is not None and sb.crs.is_geographic:
        try:
            geo = sb.to_crs(sb.estimate_utm_crs()).geometry
        except Exception:
            pass
    return geo.area / 10000.0


def _harmoniser_crs(
    sb: gpd.GeoDataFrame,
    noeuds_reseau: gpd.GeoDataFrame,
    anomalies: List[str],
    avertissements: List[str],
) -> gpd.GeoDataFrame:
    """Aligne le référentiel des sous-bassins sur celui du réseau.

    CRS=None n'est pas une erreur : un modèle importé d'un .inp en
    coordonnées locales n'a pas de CRS déclaré. La cohérence est ensuite
    contrôlée spatialement (recouvrement des emprises).
    """
    crs_sb = sb.crs
    crs_res = noeuds_reseau.crs if noeuds_reseau is not None else None
    if crs_sb is not None and crs_res is not None and crs_sb != crs_res:
        try:
            sb = sb.to_crs(crs_res)
            avertissements.append(
                f"Référentiel différent ({crs_sb.to_string()} → {crs_res.to_string()}) : "
                "sous-bassins reprojetés dans le référentiel du réseau.")
        except Exception as e:
            anomalies.append(f"reprojection impossible vers le référentiel du réseau : {e}")
    elif crs_sb is None and crs_res is not None:
        avertissements.append(
            "Référentiel non déclaré sur 'sous_bassins' : coordonnées supposées dans le "
            f"référentiel du réseau ({crs_res.to_string()}).")
        sb = sb.set_crs(crs_res, allow_override=True)
    elif crs_sb is not None and crs_res is None:
        avertissements.append(
            "Référentiel non déclaré sur le réseau : coordonnées des regards supposées dans "
            f"le référentiel de 'sous_bassins' ({crs_sb.to_string()}).")

    # Contrôle spatial : les emprises doivent se recouvrir (détecte deux
    # référentiels locaux différents que la comparaison des CRS ne voit pas).
    if noeuds_reseau is not None and not noeuds_reseau.empty and not sb.empty:
        try:
            ax0, ay0, ax1, ay1 = sb.total_bounds
            bx0, by0, bx1, by1 = noeuds_reseau.total_bounds
            if not all(math.isfinite(v) for v in (ax0, ay0, ax1, ay1, bx0, by0, bx1, by1)):
                raise ValueError("emprise non finie")
            if ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0:
                anomalies.append(
                    "emprise des sous-bassins disjointe de celle du réseau : référentiels de "
                    "coordonnées incohérents entre 'sous_bassins' et les regards")
        except Exception as e:
            anomalies.append(f"emprise des sous-bassins non calculable : {e}")
    return sb


def _normaliser_contours(
    sb: gpd.GeoDataFrame,
    presentes: pd.Series,
    ids_txt: pd.Series,
    anomalies: List[str],
) -> None:
    """La section [POLYGONS] de SWMM ne porte qu'un contour par sous-bassin.

    Multipolygone à une seule partie → converti sans perte en polygone.
    Multipolygone à plusieurs parties → anomalie bloquante : aucune partie
    ne doit être transmise seule à SWMM. Polygone à trous → anomalie
    bloquante : ses contours intérieurs ne sont pas représentables.
    """
    geom = sb.geometry
    multi = presentes & (geom.geom_type == "MultiPolygon")
    if multi.any():
        nb_parties = geom[multi].apply(lambda g: len(g.geoms))
        plusieurs = nb_parties[nb_parties > 1].index.tolist()
        if plusieurs:
            anomalies.append(
                f"{len(plusieurs)} multipolygone(s) à plusieurs parties, non représentable(s) dans "
                "la section [POLYGONS] de SWMM (un seul contour par sous-bassin) — scinder en "
                f"sous-bassins distincts ou fusionner les parties : {_extrait(ids_txt[plusieurs])}")
        une = nb_parties[nb_parties == 1].index
        if len(une):
            sb.loc[une, sb.geometry.name] = gpd.GeoSeries(
                [g.geoms[0] for g in geom[une]], index=une, crs=sb.crs)
    geom = sb.geometry
    a_trous = sb.index[presentes & (geom.geom_type == "Polygon")
                       & geom.apply(lambda g: g is not None and g.geom_type == "Polygon"
                                    and len(g.interiors) > 0)].tolist()
    if a_trous:
        anomalies.append(
            f"{len(a_trous)} polygone(s) à trous (contours intérieurs), non représentable(s) dans "
            "la section [POLYGONS] de SWMM (un seul contour extérieur par sous-bassin) — "
            f"combler ou découper les trous : {_extrait(ids_txt[a_trous])}")


def valider_sous_bassins(
    sb_brut: gpd.GeoDataFrame,
    noeuds_reseau: gpd.GeoDataFrame,
    ids_reseau: Set[str],
) -> Tuple[gpd.GeoDataFrame, List[str], List[str]]:
    """Valide la couche 'sous_bassins' contre le réseau complet.

    Retourne (sous_bassins normalisés, anomalies bloquantes, avertissements).
    Les colonnes normalisées ajoutées sont `subcatchment_id` (identifiant SWMM),
    `outlet` (nœud exutoire SWMM), `area_ha` et `area_m2`. Plusieurs
    sous-bassins peuvent partager un même exutoire (aucune règle « un
    polygone par regard »).
    """
    anomalies: List[str] = []
    avertissements: List[str] = []

    if sb_brut is None or len(sb_brut) == 0:
        return gpd.GeoDataFrame(), ["la couche ne contient aucune entité"], avertissements

    sb = sb_brut.copy()
    col_id = _premiere_colonne(sb, _ALIAS_ID)
    col_exu = _premiere_colonne(sb, _ALIAS_EXUTOIRE)
    if col_id is None:
        anomalies.append("colonne d'identifiant absente (attendue : 'subcatchment_id')")
    if col_exu is None:
        anomalies.append("colonne d'exutoire absente (attendue : 'outlet_node')")
    if anomalies:
        return gpd.GeoDataFrame(), anomalies, avertissements

    # Identifiants : renseignés, uniques, sans collision après normalisation SWMM.
    ids_bruts = sb[col_id]
    vides = sb.index[ids_bruts.apply(_vide)].tolist()
    if vides:
        anomalies.append(f"{len(vides)} sous-bassin(s) sans identifiant (lignes {_extrait(vides)})")
    ids_txt = ids_bruts.astype(str).str.strip()
    doublons = sorted(set(ids_txt[ids_txt.duplicated(keep=False) & ~ids_bruts.apply(_vide)]))
    if doublons:
        anomalies.append(f"identifiants dupliqués : {_extrait(doublons)}")
    ids_swmm = ids_bruts.apply(lambda v: _clean_node_id(v))
    collisions = sorted(set(ids_swmm[ids_swmm.duplicated(keep=False) & (ids_swmm != "")])
                        - set(doublons))
    if collisions:
        anomalies.append(
            f"identifiants distincts devenant identiques dans le modèle SWMM : {_extrait(collisions)}")
    renommes = [(a, b) for a, b in zip(ids_txt, ids_swmm, strict=False) if b and a != b]
    if renommes:
        avertissements.append(
            f"{len(renommes)} identifiant(s) normalisé(s) pour SWMM (espaces/séparateurs) : "
            + _extrait(f"{a} → {b}" for a, b in renommes))
    sb["subcatchment_id"] = ids_swmm

    # Géométries : polygonales, non vides, valides.
    geom = sb.geometry
    nulles = sb.index[geom.isna() | geom.is_empty].tolist()
    if nulles:
        anomalies.append(f"{len(nulles)} géométrie(s) absente(s) ou vide(s) : {_extrait(ids_txt[nulles])}")
    presentes = ~(geom.isna() | geom.is_empty)
    non_poly = sb.index[presentes & ~geom.geom_type.isin(["Polygon", "MultiPolygon"])].tolist()
    if non_poly:
        anomalies.append(f"{len(non_poly)} géométrie(s) non polygonale(s) : {_extrait(ids_txt[non_poly])}")
    invalides = sb.index[presentes & ~geom.is_valid].tolist()
    if invalides:
        anomalies.append(f"{len(invalides)} géométrie(s) invalide(s) : {_extrait(ids_txt[invalides])}")
    _normaliser_contours(sb, presentes, ids_txt, anomalies)

    # Exutoires : renseignés et présents dans le réseau.
    exu_bruts = sb[col_exu]
    sans_exu = sb.index[exu_bruts.apply(_vide)].tolist()
    if sans_exu:
        anomalies.append(f"{len(sans_exu)} sous-bassin(s) sans exutoire renseigné : {_extrait(ids_txt[sans_exu])}")
    sb["outlet"] = exu_bruts.apply(lambda v: _clean_node_id(v))
    inconnus = sb[(sb["outlet"] != "") & ~sb["outlet"].isin(ids_reseau)]
    if len(inconnus):
        anomalies.append(
            f"{len(inconnus)} exutoire(s) absent(s) du réseau : "
            + _extrait(f"{r.subcatchment_id} → {r.outlet}" for r in inconnus.itertuples()))

    if anomalies:
        return sb, anomalies, avertissements

    sb = _harmoniser_crs(sb, noeuds_reseau, anomalies, avertissements)
    if anomalies:
        return sb, anomalies, avertissements

    # Surfaces : attribut positif, cohérent avec la géométrie.
    surf_geo_ha = _surfaces_geometriques_ha(sb)
    nulles_geo = sb.index[surf_geo_ha <= 0].tolist()
    if nulles_geo:
        anomalies.append(f"{len(nulles_geo)} polygone(s) de surface nulle : {_extrait(ids_txt[nulles_geo])}")
    col_surf = _premiere_colonne(sb, _ALIAS_SURFACE)
    surf_attr = pd.to_numeric(sb[col_surf], errors="coerce") if col_surf else pd.Series(float("nan"), index=sb.index)
    negatives = sb.index[surf_attr <= 0].tolist()
    if negatives:
        anomalies.append(f"{len(negatives)} surface(s) attributaire(s) nulle(s) ou négative(s) : "
                         f"{_extrait(ids_txt[negatives])}")
    manquantes = surf_attr.isna()
    if manquantes.any():
        avertissements.append(
            f"Surface attributaire absente pour {int(manquantes.sum())} sous-bassin(s) : "
            "surface calculée depuis la géométrie.")
    sb["area_ha"] = surf_attr.where(~manquantes, surf_geo_ha.round(4))
    sb.attrs["surface_depuis_geometrie"] = int(manquantes.sum())
    ecarts = []
    for i, attr in surf_attr.items():
        g = float(surf_geo_ha[i])
        if not pd.isna(attr) and attr > 0 and g > 0:
            pct = abs(g - attr) / attr * 100.0
            if pct > TOLERANCE_ECART_SURFACE_PCT:
                ecarts.append(f"{sb.at[i, 'subcatchment_id']} ({attr:.4f} ha / {g:.4f} ha)")
    if ecarts:
        avertissements.append(
            f"Écart > {TOLERANCE_ECART_SURFACE_PCT:.0f} % entre surface attributaire et surface "
            f"géométrique pour {len(ecarts)} sous-bassin(s) — la surface attributaire est "
            f"injectée : {_extrait(ecarts, 5)}")
    sb["area_m2"] = (sb["area_ha"].astype(float) * 10000.0).round(2)
    return sb, anomalies, avertissements


def filtrer_sur_bassin(
    sb: gpd.GeoDataFrame,
    ids_bassin: Set[str],
    ids_regards: Optional[Set[str]] = None,
) -> Tuple[gpd.GeoDataFrame, List[str], Dict[str, int]]:
    """Retient les sous-bassins dont l'exutoire appartient au bassin simulé.

    `ids_bassin` : tous les nœuds du bassin (regards et exutoire) ;
    `ids_regards` : regards seuls, pour signaler ceux sans sous-bassin.

    Retourne (sous-bassins retenus, avertissements, comptes). Lève
    SousBassinsInvalidesError si aucun sous-bassin ne s'y rattache.
    """
    avertissements: List[str] = []
    masque = sb["outlet"].isin(ids_bassin)
    retenus = sb[masque].copy()
    retenus.attrs = dict(sb.attrs)
    comptes = {"couche": int(len(sb)), "retenus": int(len(retenus)),
               "hors_bassin": int((~masque).sum())}
    if retenus.empty:
        raise SousBassinsInvalidesError([
            f"aucun des {len(sb)} sous-bassins n'a son exutoire dans le bassin simulé "
            f"({len(ids_bassin)} nœuds)"])
    if comptes["hors_bassin"]:
        avertissements.append(
            f"{comptes['hors_bassin']} sous-bassin(s) de la couche rattaché(s) à des nœuds hors "
            "du bassin simulé : non injectés dans ce modèle.")
    sans_sb = sorted(set(ids_regards if ids_regards is not None else ids_bassin)
                     - set(retenus["outlet"]))
    if sans_sb:
        avertissements.append(
            f"{len(sans_sb)} regard(s) du bassin sans sous-bassin rattaché (aucun apport de "
            f"ruissellement direct) : {_extrait(sans_sb)}")
    return retenus, avertissements, comptes


# (colonne SWMM, alias acceptés, clé hydro_provenance, libellé, rôle)
_PARAMETRES = (
    ("imperv_pct", ("imperv_pct", "imperv", "pct_imperv"), "imperv_pct", "Imperméabilisation (%)", "ruissellement"),
    ("width_m", ("width_m", "width", "largeur_m"), "largeur_m", "Largeur caractéristique (m)", "ruissellement"),
    ("slope_pct", ("slope_pct", "slope", "pente_pct"), "pente_sous_bassin_pct", "Pente (%)", "ruissellement"),
    ("n_imperv", ("n_imperv",), None, "Manning surfaces imperméables", "ruissellement"),
    ("n_perv", ("n_perv",), None, "Manning surfaces perméables", "ruissellement"),
    ("d_store_imperv", ("d_store_imperv", "s_imperv"), None, "Stockage dépressions imperméables (mm)", "ruissellement"),
    ("d_store_perv", ("d_store_perv", "s_perv"), None, "Stockage dépressions perméables (mm)", "ruissellement"),
    ("pct_zero_imperv", ("pct_zero_imperv", "pct_zero"), None, "Imperméable sans stockage (%)", "ruissellement"),
    ("subarea_route", ("subarea_route", "route_to"), None, "Routage interne des sous-surfaces", "ruissellement"),
    ("f0", ("f0", "max_rate"), "horton_f0", "Horton f0 (mm/h)", "infiltration HORTON"),
    ("fc", ("fc", "min_rate"), "horton_fc", "Horton fc (mm/h)", "infiltration HORTON"),
    ("decay_k", ("decay_k", "k", "decay"), "horton_k", "Horton k (1/h)", "infiltration HORTON"),
    ("dry_time", ("dry_time", "dry_time_d"), None, "Horton temps de ressuyage (j)", "infiltration HORTON"),
    ("max_infil", ("max_infil", "max_vol", "max_vol_mm"), None, "Horton volume infiltrable max (mm)", "infiltration HORTON"),
)


def _defauts_generateur(gh: Any, imperv_defaut: float) -> Dict[str, Any]:
    """Valeurs par défaut existantes de DrainPilot (GenerateurHydrologie) — aucune nouvelle valeur."""
    return {
        "imperv_pct": float(imperv_defaut),
        "width_m": float(gh.largeur_m) if gh.largeur_m else None,  # None → sqrt(surface), plancher 5 m
        "slope_pct": float(gh.pente_sous_bassin_pct),
        "n_imperv": float(gh.n_imperv),
        "n_perv": float(gh.n_perv),
        "d_store_imperv": float(gh.d_store_imperv),
        "d_store_perv": float(gh.d_store_perv),
        "pct_zero_imperv": float(gh.pct_zero_imperv),
        "subarea_route": "OUTLET",
        "f0": float(gh.f0_horton),
        "fc": float(gh.fc_horton),
        "decay_k": float(gh.k_horton),
        # Mêmes constantes que GenerateurHydrologie.generer_sous_bassins.
        "dry_time": 7.0,
        "max_infil": 0.0,
    }


def origine_complement(source_defaut: Optional[str]) -> str:
    """Origine d'une valeur de complément : défaut moteur ou configuration du projet."""
    return "DEFAUT" if (source_defaut or "defaut") == "defaut" else "CONFIG_PROJET"


def completer_parametres_hydrologiques(
    sb: gpd.GeoDataFrame,
    gh: Any,
    imperv_defaut: float,
    source_imperv: str = "defaut",
    hydro_provenance: Optional[Dict[str, Any]] = None,
) -> Tuple[gpd.GeoDataFrame, Dict[str, Dict[str, Any]], List[str]]:
    """Complète cellule par cellule les paramètres SWMM absents de la couche.

    Une valeur présente dans le GPKG n'est jamais écrasée. Retourne
    (sous-bassins complétés, provenance par paramètre, avertissements).
    Provenance : origine « GPKG » (donnée de la couche), « DEFAUT » (valeur
    par défaut du moteur), « CONFIG_PROJET » (paramètre hydrologique du
    projet ou de la requête, y compris importé d'un .inp) ou « MIXTE »
    (couche partiellement renseignée), avec effectifs, valeur de
    complément et sa source.
    """
    sb = sb.copy()
    defauts = _defauts_generateur(gh, imperv_defaut)
    prov_hydro = hydro_provenance or {}
    provenance: Dict[str, Dict[str, Any]] = {}
    avertissements: List[str] = []
    n = len(sb)

    for col, alias, cle_prov, libelle, role in _PARAMETRES:
        src = _premiere_colonne(sb, alias)
        if col == "subarea_route":
            serie = sb[src].where(~sb[src].apply(_vide)) if src else pd.Series([None] * n, index=sb.index, dtype=object)
        else:
            serie = pd.to_numeric(sb[src], errors="coerce") if src else pd.Series(float("nan"), index=sb.index)
        manquant = serie.isna()
        nb_def = int(manquant.sum())
        defaut = defauts[col]
        if col == "width_m" and defaut is None:
            remplacement = sb["area_m2"].astype(float).apply(lambda a: max(round(math.sqrt(a), 2), 5.0))
            valeur_defaut: Any = "√(surface), plancher 5 m"
        else:
            remplacement = pd.Series([defaut] * n, index=sb.index)
            valeur_defaut = defaut
        sb[col] = serie.where(~manquant, remplacement)
        if col == "imperv_pct":
            source_defaut = source_imperv
        else:
            source_defaut = str(prov_hydro.get(cle_prov) or "defaut") if cle_prov else "defaut"
        provenance[col] = {
            "libelle": libelle,
            "role": role,
            "requis": True,
            "colonne_gpkg": src,
            "origine": "GPKG" if nb_def == 0 else (
                origine_complement(source_defaut) if nb_def == n else "MIXTE"),
            "nb_gpkg": n - nb_def,
            "nb_defaut": nb_def,
            "valeur_defaut": valeur_defaut if nb_def else None,
            "source_defaut": source_defaut if nb_def else None,
        }
        if 0 < nb_def < n:
            avertissements.append(
                f"Paramètre « {libelle} » complété par défaut pour {nb_def}/{n} sous-bassin(s).")

    provenance["area_ha"] = {
        "libelle": "Surface (ha)", "role": "ruissellement", "requis": True,
        "colonne_gpkg": _premiere_colonne(sb, _ALIAS_SURFACE),
        "origine": "GPKG" if not sb.attrs.get("surface_depuis_geometrie") else "MIXTE",
        "nb_gpkg": n - int(sb.attrs.get("surface_depuis_geometrie") or 0),
        "nb_defaut": 0,
        "nb_geometrie": int(sb.attrs.get("surface_depuis_geometrie") or 0),
        "valeur_defaut": None, "source_defaut": None,
    }
    ignorees = [c for c in sb.columns if str(c).lower() in _COLONNES_AUTRES_INFILTRATIONS]
    if ignorees:
        avertissements.append(
            f"Colonne(s) d'un autre modèle d'infiltration ignorée(s) (modèle simulé : HORTON) : "
            f"{', '.join(map(str, ignorees))}.")
    config = [f"{p['libelle']} ({p['source_defaut']})" for p in provenance.values()
              if p["origine"] == "CONFIG_PROJET"]
    if config:
        avertissements.append(
            "Paramètres absents de la couche GPKG, repris de la configuration hydrologique du "
            f"projet (source entre parenthèses) : {', '.join(config)}.")
    defauts_complets = [p["libelle"] for p in provenance.values() if p["origine"] == "DEFAUT"]
    if defauts_complets:
        avertissements.append(
            "Paramètres absents de la couche GPKG, valeurs par défaut DrainPilot appliquées "
            f"(non mesurées) : {', '.join(defauts_complets)}.")
    return sb, provenance, avertissements


def ids_noeuds_reseau(*couches: Optional[gpd.GeoDataFrame]) -> Set[str]:
    """Identifiants SWMM normalisés des nœuds (regards, rejets, stations…)."""
    ids: Set[str] = set()
    for gdf in couches:
        if gdf is None or len(gdf) == 0:
            continue
        for col in ("Code", "CODE", "code", "id_noeud", "swmm_id", "id", "NOM", "CODEPRR"):
            if col in gdf.columns:
                ids.update(i for i in gdf[col].apply(lambda v: _clean_node_id(v)) if i)
    return ids


def emprise_pochoir(gpkg_path: Path, crs_ref: Any, couches: Any = None) -> Optional[Any]:
    """Emprise de la couche 'pochoir' (rôle `pochoir` si configuration), ou None."""
    try:
        noms = gpd.list_layers(str(gpkg_path))["name"].tolist() if couches is None else []
        nom = couches.nom("pochoir") if couches is not None else next((c for c in noms if "pochoir" in c.lower()), None)
        if not nom:
            return None
        pg = gpd.read_file(str(gpkg_path), layer=nom)
        if not isinstance(pg, gpd.GeoDataFrame) or pg.empty:
            return None
        if pg.crs is None and crs_ref is not None:
            pg = pg.set_crs(crs_ref)
        elif pg.crs is not None and crs_ref is not None and str(pg.crs) != str(crs_ref):
            pg = pg.to_crs(crs_ref)
        return pg.union_all()
    except Exception as e:
        logger.warning("[sous_bassins] Emprise pochoir illisible : %s", e)
        return None


def generer_sous_bassins_voronoi(
    gpkg_path: Path,
    regards: gpd.GeoDataFrame,
    canalisations: gpd.GeoDataFrame,
    gh: Any,
    exutoires_retenus: Optional[Set[str]] = None, couches: Any = None,
) -> gpd.GeoDataFrame:
    """Mécanisme Voronoï unique, partagé par la carte et la simulation (cas B).

    Les projets issus d'une extraction par pochoir sont clipés à la couche
    'pochoir' (bassin étudié) plutôt qu'à l'enveloppe de tampons.
    """
    return gh.generer_sous_bassins(regards, canalisations, exutoires_retenus=exutoires_retenus,
                                   emprise_bassin=emprise_pochoir(gpkg_path, regards.crs, couches))


def cle_regard_voronoi(idx: Any, row: pd.Series) -> str:
    """Identifiant d'exutoire que le générateur Voronoï donne à un regard."""
    from src.domain.hydrologie import _identifiant_propre
    code = next((row[k] for k in ("Code", "code", "id_noeud", "swmm_id", "id")
                 if k in row and row[k] is not None
                 and not (isinstance(row[k], float) and pd.isna(row[k]))), None)
    return _identifiant_propre(code, fallback=f"REG_{idx + 1}")


def selectionner_voronoi_bassin(
    sb_complet: gpd.GeoDataFrame, regards_bassin: gpd.GeoDataFrame,
) -> Tuple[gpd.GeoDataFrame, Set[str]]:
    """Cellules du réseau complet dont l'exutoire est un regard du bassin.

    Les cellules sont générées une fois sur le réseau entier (comme la
    carte) puis sélectionnées : une cellule ne change pas de forme selon
    le périmètre simulé. Retourne aussi les regards du bassin sans cellule.
    """
    cles = {cle_regard_voronoi(i, r) for i, r in regards_bassin.iterrows()}
    retenus = sb_complet[sb_complet["outlet"].astype(str).isin(cles)].copy() \
        if not sb_complet.empty else sb_complet
    presentes = set(retenus["outlet"].astype(str)) if not retenus.empty else set()
    return retenus, cles - presentes


def charger_sous_bassins_valides(
    gpkg_path: Path,
    noeuds_reseau: gpd.GeoDataFrame,
    ids_reseau: Set[str], couches: Any = None,
) -> Optional[Tuple[gpd.GeoDataFrame, List[str]]]:
    """Point d'entrée commun carte / simulation.

    None si la couche est absente (cas B). Lève SousBassinsInvalidesError
    si elle est présente mais inexploitable (cas C). Sinon (cas A)
    retourne (sous-bassins validés du réseau complet, avertissements).
    """
    if not couche_sous_bassins_presente(gpkg_path, couches):
        return None
    couche = couches.nom("sous_bassins") if couches is not None else COUCHE_SOUS_BASSINS
    try:
        sb_brut = gpd.read_file(str(gpkg_path), layer=couche)
    except Exception as e:
        raise SousBassinsInvalidesError([f"lecture impossible : {e}"], couche) from e
    sb, anomalies, avertissements = valider_sous_bassins(sb_brut, noeuds_reseau, ids_reseau)
    if anomalies:
        raise SousBassinsInvalidesError(anomalies, couche)
    return sb, avertissements

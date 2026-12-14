"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-14
Objet : Parseur et lecteur de fichiers de modélisation SWMM au format .INP
================================================================================
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import geopandas as gpd
from shapely.geometry import LineString, Point, Polygon

logger = logging.getLogger(__name__)


def detecter_crs_coordonnees_avec_source(min_x: float, min_y: float, max_x: float, max_y: float):
    """
    Retourne (crs, source) où source ∈ {"wgs84", "utm", "lambert", "defaut"}.
    "defaut" signifie qu'aucune signature n'a été reconnue et que le repli
    EPSG:32631 a été appliqué — le CRS est alors INCERTAIN et doit être
    confirmé par l'utilisateur.
    """
    if -180.0 <= min_x <= 180.0 and -90.0 <= min_y <= 90.0 and max_x <= 180.0 and max_y <= 90.0:
        return "EPSG:4326", "wgs84"
    if 100_000 <= min_x <= 900_000 and 3_000_000 <= min_y <= 4_500_000:
        return "EPSG:32631", "utm"
    if 100_000 <= min_x <= 1_200_000 and 100_000 <= min_y <= 600_000:
        return "EPSG:30731", "lambert"
    return "EPSG:32631", "defaut"


def detecter_crs_coordonnees(min_x: float, min_y: float, max_x: float, max_y: float) -> str:
    """
    Détecte automatiquement le système de coordonnées de référence (CRS)
    à partir de l'emprise numérique des coordonnées du fichier .inp.
    """
    # Cas 1 : Coordonnées géographiques WGS84 (Degrés décimaux)
    if -180.0 <= min_x <= 180.0 and -90.0 <= min_y <= 90.0 and max_x <= 180.0 and max_y <= 90.0:
        return "EPSG:4326"

    # Cas 2 : Coordonnées UTM Zone 31N (Nord Algérie Centre/Ouest - Chlef, Alger, Oran)
    # X UTM typique : 200 000 à 800 000 m | Y UTM typique : 3 500 000 à 4 200 000 m
    if 100_000 <= min_x <= 900_000 and 3_000_000 <= min_y <= 4_500_000:
        return "EPSG:32631"

    # Cas 3 : Coordonnées UTM Zone 32N (Est Algérie - Constantine, Annaba)
    if 100_000 <= min_x <= 900_000 and 3_000_000 <= min_y <= 4_500_000:
        return "EPSG:32631"  # Défaut Algérie

    # Cas 4 : Coordonnées Lambert Nord Algérie (Anciennes minutes / mètres)
    if 100_000 <= min_x <= 1_200_000 and 100_000 <= min_y <= 600_000:
        return "EPSG:30731"

    # Par défaut pour l'Algérie : UTM Zone 31N
    return "EPSG:32631"


def parser_fichier_inp(inp_path: Union[str, Path]) -> Dict[str, Any]:
    """
    Lit et parse un fichier .inp EPA SWMM standard en extrayant chaque section structurée.
    Ignore les commentaires (lignes débutant par ;) et lignes vides.
    """
    inp_path = Path(inp_path)
    if not inp_path.exists():
        raise FileNotFoundError(f"Fichier .inp introuvable : {inp_path}")

    sections: Dict[str, List[str]] = {}
    current_sec = None

    with open(inp_path, encoding="utf-8", errors="ignore") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue

            # Détection d'un en-tête de section [SECTION]
            if line.startswith("[") and line.endswith("]"):
                current_sec = line[1:-1].strip().upper()
                if current_sec not in sections:
                    sections[current_sec] = []
                continue

            # Ignorer les lignes de commentaires
            if line.startswith(";"):
                continue

            if current_sec:
                sections[current_sec].append(line)

    return sections


def _parser_options(lignes: Optional[List[str]]) -> Dict[str, str]:
    """
    Parse la section [OPTIONS] d'un .inp SWMM : `KEYWORD value...`.
    Retourne {KEYWORD: valeur brute} — ex. {"UNIT_SYSTEM": "US",
    "INFILTRATION": "HORTON", "FLOW_UNITS": "CFS"}.
    """
    opts: Dict[str, str] = {}
    for line in lignes or []:
        parts = line.split(None, 1)
        if len(parts) >= 2:
            opts[parts[0].strip().upper()] = parts[1].strip()
    return opts


def _systeme_unites(opts: Dict[str, str]) -> str:
    """
    Détecte le système d'unités SWMM : « US » ou « SI ».
    Priorité à UNIT_SYSTEM ; repli sur FLOW_UNITS (CFS→US, CMS→SI).
    Défaut SI (convention SWMM 5).
    """
    unite = (opts.get("UNIT_SYSTEM") or "").upper()
    if unite in ("US", "U.S.", "ENGLISH", "UNIT"):
        return "US"
    if unite in ("SI", "METRIC"):
        return "SI"
    flow = (opts.get("FLOW_UNITS") or "").upper()
    if flow.startswith("CFS"):
        return "US"
    if flow.startswith("CMS"):
        return "SI"
    return "SI"


def _facteurs_unites(systeme: str) -> Dict[str, float]:
    """
    Facteurs de conversion vers les unités internes DrainPilot
    (mètres, hectares, mm/h, mm) pour un système SWMM donné.
    US : pieds, acres, in/h, pieds.  SI : m, ha, mm/h, m.
    """
    if systeme == "US":
        return {
            "longueur": 0.3048,        # ft → m
            "surface": 0.4046856,      # acre → ha
            "debit_pluie": 25.4,       # in/h → mm/h
            "diametre": 304.8,         # ft → mm
            "debit": 0.0283168466,     # cfs → m³/s
        }
    return {
        "longueur": 1.0,
        "surface": 1.0,
        "debit_pluie": 1.0,
        "diametre": 1000.0,            # m → mm
        "debit": 1.0,                  # m³/s → m³/s
    }


def _parser_inflows(
    lignes: Optional[List[str]],
    facteur_debit: float,
) -> Dict[str, Dict[str, float]]:
    """
    Parse la section [INFLOWS] SWMM : apports de temps sec constants.
    Format : `Node, Constituent, TimeSeries, BaseFlow, Pattern, ...`.
    Seuls les apports à débit de base constant sont importés (les séries
    temporelles variables [TIMESERIES] restent hors scope phase 2).
    Retourne {node_id: {"debit_m3s": …, "contributor": …}}.
    """
    apports: Dict[str, Dict[str, float]] = {}
    for line in lignes or []:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            parts = line.split()
        if len(parts) < 4 or parts[0].startswith(";"):
            continue
        node_id = parts[0]
        timeseries = parts[2].strip().upper() if len(parts) > 2 else ""
        # Time series nommé ≠ NONE → débit variable, non importé ici
        if timeseries and timeseries not in ("NONE", "BASE", "CONSTANT"):
            continue
        try:
            q = float(parts[3]) * facteur_debit
        except (ValueError, IndexError):
            continue
        if q <= 0:
            continue
        apports[node_id] = {
            "debit_m3s": round(q, 6),
            "contributor": parts[1] if len(parts) > 1 else "DWF",
        }
    return apports


def _parser_infiltration_horton(
    lignes: Optional[List[str]],
    facteur_debit: float,
) -> Dict[str, Dict[str, float]]:
    """
    Parse la section [INFILTRATION] (modèle Horton par sous-bassin).
    Format SWMM : `Subcatchment, MaxRate, MinRate, Decay, DryTime, MaxVol`.
    Les débits sont convertis en mm/h ; k reste en 1/h (identique SI/US).
    Retourne {subcatchment_id: {f0, fc, k, dry_time_h, max_vol_mm}}.
    """
    result: Dict[str, Dict[str, float]] = {}
    for line in lignes or []:
        # [INFILTRATION] est normalement en CSV ; repli whitespace tolérant
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4 or parts[0].startswith(";"):
            parts = line.split()
        if len(parts) < 4:
            continue
        sb_id = parts[0]
        try:
            f0 = float(parts[1]) * facteur_debit
            fc = float(parts[2]) * facteur_debit
            k = float(parts[3])
        except ValueError:
            continue
        entry = {"f0": round(f0, 3), "fc": round(fc, 3), "k": round(k, 4)}
        if len(parts) > 4:
            try:
                entry["dry_time_h"] = round(float(parts[4]), 3)
            except ValueError:
                pass
        if len(parts) > 5:
            try:
                # MaxVolume : mm (SI) ou in (US) → mm
                entry["max_vol_mm"] = round(float(parts[5]) * facteur_debit, 3)
            except ValueError:
                pass
        result[sb_id] = entry
    return result


def _aggregat_horton(
    infiltration: Dict[str, Dict[str, float]],
) -> Tuple[Optional[Dict[str, float]], bool]:
    """
    Agrège les paramètres Horton par sous-bassin en valeurs globales
    projet (hydro_config) — uniquement si TOUS les sous-bassins
    partagent les mêmes valeurs (sinon hétérogène → pas d'agrégat,
    les valeurs brutes restent dans source_inp pour la phase 2).
    Retourne (hydro_ou_None, heterogene).
    """
    if not infiltration:
        return None, False
    valeurs = {(v["f0"], v["fc"], v["k"]) for v in infiltration.values()}
    if len(valeurs) > 1:
        return None, True
    v = next(iter(infiltration.values()))
    return {
        "horton_f0": v["f0"],
        "horton_fc": v["fc"],
        "horton_k": v["k"],
    }, False


def convertir_inp_vers_gpkg(
    inp_path: Union[str, Path],
    gpkg_output_path: Union[str, Path],
    force_crs: Optional[str] = None,
    sans_crs: bool = False,
) -> Dict[str, Any]:
    """
    Convertit un fichier SWMM .inp en GeoPackage standardisé (.gpkg) pour DrainPilot.
    Couches créées :
      - canalisations (LineString)
      - regards (Point)
      - rejets (Point)
      - sous_bassins (Polygon, si présents dans l'INP)
    """
    inp_path = Path(inp_path)
    gpkg_output_path = Path(gpkg_output_path)
    gpkg_output_path.parent.mkdir(parents=True, exist_ok=True)

    sec = parser_fichier_inp(inp_path)

    # P2-36 : éléments VIRTUELS (hypothèses de simulation) à ne PAS
    # matérialiser dans le GeoPackage : marquage [TAGS] explicite, sinon
    # repli sur les préfixes historiques OUT_orph_ / C_RACC_.
    noeuds_virtuels: set = set()
    liens_virtuels: set = set()
    if sec.get("TAGS") is not None:
        for line in sec["TAGS"]:
            p = line.split()
            if len(p) >= 3 and p[2].strip().upper() == "VIRTUEL":
                type_tag = p[0].strip().lower()
                if type_tag == "node":
                    noeuds_virtuels.add(p[1].strip().lower())
                elif type_tag == "link":
                    liens_virtuels.add(p[1].strip().lower())
    else:
        noeuds_virtuels = {l.split()[0].strip().lower()
                           for l in sec.get("OUTFALLS", [])
                           if l.split() and l.split()[0].startswith("OUT_orph_")}
        liens_virtuels = {l.split()[0].strip().lower()
                          for l in sec.get("CONDUITS", [])
                          if l.split() and l.split()[0].startswith("C_RACC_")}

    # [OPTIONS] : système d'unités SWMM (SI/US) — les fichiers US
    # (pieds, acres, in/h) étaient auparavant lus comme du SI, ce qui
    # produisait des cotes/longueurs silencieusement fausses.
    opts_inp = _parser_options(sec.get("OPTIONS"))
    systeme_unites = _systeme_unites(opts_inp)
    fac = _facteurs_unites(systeme_unites)

    # 1. Extraction des coordonnées géographiques des nœuds [COORDINATES]
    coords: Dict[str, Tuple[float, float]] = {}
    all_x, all_y = [], []
    for line in sec.get("COORDINATES", []):
        parts = line.split()
        if len(parts) >= 3:
            nid = parts[0].strip()
            try:
                x = float(parts[1])
                y = float(parts[2])
                coords[nid] = (x, y)
                all_x.append(x)
                all_y.append(y)
            except ValueError:
                continue

    # Détection automatique du CRS — `sans_crs` impose le mode local :
    # le GPKG est écrit SANS srs déclaré (coordonnées d'ingénierie
    # brutes, affichage grille X/Y sans fond de carte).
    crs_source = "absent"
    if sans_crs:
        crs_code = None
        crs_source = "local"
    elif force_crs:
        crs_code = force_crs
        crs_source = "utilisateur"
    else:
        # P6-10 — Un .inp ne déclare JAMAIS de projection : aucune n'est
        # devinée d'après la plage des coordonnées (ni UTM 31, ni WGS84).
        # Le GPKG est écrit sans CRS ; la route d'import applique le mode
        # local (grille X/Y) si le repère est manifestement local, sinon
        # demande la projection à l'utilisateur.
        crs_code = None
        crs_source = "absent"

    # Unités US : [COORDINATES]/[VERTICES]/[POLYGONS] sont en pieds comme
    # les cotes — conversion en mètres pour la cohérence des mesures
    # spatiales (la détection CRS ci-dessus a utilisé les valeurs brutes).
    # Facteur 1.0 en SI → no-op.
    _fu = fac["longueur"]
    if _fu != 1.0:
        coords = {k: (x * _fu, y * _fu) for k, (x, y) in coords.items()}

    # 2. Sommets intermédiaires des conduites [VERTICES]
    vertices: Dict[str, List[Tuple[float, float]]] = {}
    for line in sec.get("VERTICES", []):
        parts = line.split()
        if len(parts) >= 3:
            cid = parts[0].strip()
            if cid.lower() in liens_virtuels:
                continue
            try:
                x = float(parts[1]) * _fu
                y = float(parts[2]) * _fu
                if cid not in vertices:
                    vertices[cid] = []
                vertices[cid].append((x, y))
            except ValueError:
                continue

    # 3. Sections transversales [XSECTIONS] pour les diamètres
    diametres_mm: Dict[str, float] = {}
    formes: Dict[str, str] = {}
    for line in sec.get("XSECTIONS", []):
        parts = line.split()
        if len(parts) >= 3:
            cid = parts[0].strip()
            if cid.lower() in liens_virtuels:
                continue
            shape_str = parts[1].strip().upper()
            try:
                geom1 = float(parts[2])
                # SI : geom1 en mètres → mm (heuristique <50 = pas déjà en mm).
                # US : geom1 en pieds → mm (×304,8).
                if systeme_unites == "US":
                    diametres_mm[cid] = round(geom1 * fac["diametre"], 1)
                else:
                    diametres_mm[cid] = round(geom1 * 1000.0, 1) if geom1 < 50.0 else round(geom1, 1)
                formes[cid] = shape_str
            except ValueError:
                formes[cid] = shape_str

    # 4. Junctions [JUNCTIONS] -> regards
    regards_data = []
    regards_geoms = []
    for line in sec.get("JUNCTIONS", []):
        parts = line.split()
        if len(parts) >= 2:
            nid = parts[0].strip()
            if nid.lower() in noeuds_virtuels:
                continue  # P2-36 : raccordement virtuel, jamais matérialisé
            z_radier = float(parts[1]) * fac["longueur"] if len(parts) > 1 else 100.0
            max_depth = float(parts[2]) * fac["longueur"] if len(parts) > 2 else 2.0
            z_tn = z_radier + max_depth

            pt = None
            if nid in coords:
                pt = Point(coords[nid][0], coords[nid][1])
            else:
                pt = Point(0.0, 0.0)

            regards_geoms.append(pt)
            regards_data.append({
                "Code": nid,
                "ID": nid,
                "COTETN": round(z_tn, 3),
                "COTRAD": round(z_radier, 3),
                "Profondeur": round(max_depth, 3),
                "ACCESFERM": "Tampon Fonte",
                "FORMFERM": "Circulaire"
            })

    # Storage [STORAGE] -> Ajoutés aux regards avec type spécifique
    for line in sec.get("STORAGE", []):
        parts = line.split()
        if len(parts) >= 2:
            nid = parts[0].strip()
            z_radier = float(parts[1]) * fac["longueur"] if len(parts) > 1 else 100.0
            max_depth = float(parts[2]) * fac["longueur"] if len(parts) > 2 else 3.0
            z_tn = z_radier + max_depth

            pt = Point(coords[nid][0], coords[nid][1]) if nid in coords else Point(0.0, 0.0)
            regards_geoms.append(pt)
            regards_data.append({
                "Code": nid,
                "ID": nid,
                "COTETN": round(z_tn, 3),
                "COTRAD": round(z_radier, 3),
                "Profondeur": round(max_depth, 3),
                "ACCESFERM": "Bassin de stockage / Rétention",
                "FORMFERM": "Spécial"
            })

    # 5. Outfalls [OUTFALLS] -> rejets
    rejets_data = []
    rejets_geoms = []
    for line in sec.get("OUTFALLS", []):
        parts = line.split()
        if len(parts) >= 2:
            nid = parts[0].strip()
            if nid.lower() in noeuds_virtuels:
                continue  # P2-36 : exutoire de raccordement virtuel
            z_out = float(parts[1]) * fac["longueur"] if len(parts) > 1 else 100.0
            type_out = parts[2].strip() if len(parts) > 2 else "FREE"

            pt = Point(coords[nid][0], coords[nid][1]) if nid in coords else Point(0.0, 0.0)
            rejets_geoms.append(pt)
            rejets_data.append({
                "CODE": nid,
                "id": nid,
                "NOM": f"Exutoire {nid}",
                "COTETN": round(z_out, 3),
                "TYPE_EXUTOIRE": type_out
            })

    # 6. Conduits [CONDUITS] -> canalisations
    conduits_data = []
    conduits_geoms = []
    for line in sec.get("CONDUITS", []):
        parts = line.split()
        if len(parts) >= 4:
            cid = parts[0].strip()
            if cid.lower() in liens_virtuels:
                continue  # P2-36 : conduite de raccordement virtuel
            u_node = parts[1].strip()
            d_node = parts[2].strip()
            try:
                length_m = float(parts[3]) * fac["longueur"]
            except ValueError:
                length_m = 50.0
            roughness = float(parts[4]) if len(parts) > 4 else 0.013

            # Construction de la géométrie LineString
            pts_line = []
            if u_node in coords:
                pts_line.append(coords[u_node])
            if cid in vertices:
                pts_line.extend(vertices[cid])
            if d_node in coords:
                pts_line.append(coords[d_node])

            if len(pts_line) >= 2:
                line_geom = LineString(pts_line)
            else:
                line_geom = LineString([(0.0, 0.0), (1.0, 1.0)])

            dn_mm = diametres_mm.get(cid, 600.0)
            forme = formes.get(cid, "CIRCULAR")

            conduits_geoms.append(line_geom)
            conduits_data.append({
                "ID": cid,
                "ID_AMONT": u_node,
                "ID_AVAL": d_node,
                "DIAMETRE": dn_mm,
                "HAUTEUR": dn_mm,
                "FORMESECT": forme,
                "LONGUEUR": round(length_m, 2),
                "RUGOSITE": roughness,
                "MATERIAU": "Béton" if roughness >= 0.012 else "PVC/PEHD"
            })

    # 7. Sous-bassins versants [SUBCATCHMENTS] & [POLYGONS]
    polygons_coords: Dict[str, List[Tuple[float, float]]] = {}
    for line in sec.get("POLYGONS", []):
        parts = line.split()
        if len(parts) >= 3:
            s_id = parts[0].strip()
            try:
                px = float(parts[1]) * _fu
                py = float(parts[2]) * _fu
                if s_id not in polygons_coords:
                    polygons_coords[s_id] = []
                polygons_coords[s_id].append((px, py))
            except ValueError:
                continue

    sb_data = []
    sb_geoms = []
    for line in sec.get("SUBCATCHMENTS", []):
        parts = line.split()
        if len(parts) >= 4:
            s_id = parts[0].strip()
            parts[1].strip()
            out_node = parts[2].strip()
            try:
                area_ha = float(parts[3]) * fac["surface"]
            except ValueError:
                area_ha = 0.5
            imperv = float(parts[4]) if len(parts) > 4 else 50.0

            poly_geom = None
            if s_id in polygons_coords and len(polygons_coords[s_id]) >= 3:
                try:
                    poly_geom = Polygon(polygons_coords[s_id])
                except Exception:
                    poly_geom = None

            if poly_geom and poly_geom.is_valid:
                sb_geoms.append(poly_geom)
                sb_data.append({
                    "subcatchment_id": s_id,
                    "outlet_node": out_node,
                    "area_ha": round(area_ha, 3),
                    "imperv_pct": round(imperv, 1)
                })

    # 8. Assemblage et écriture dans le GeoPackage (.gpkg)
    # Suppression de l'ancien fichier s'il existait
    if gpkg_output_path.exists():
        try:
            gpkg_output_path.unlink()
        except Exception:
            pass

    # Écriture des couches
    gdf_conduites = gpd.GeoDataFrame(conduits_data, geometry=conduits_geoms, crs=crs_code)
    gdf_regards = gpd.GeoDataFrame(regards_data, geometry=regards_geoms, crs=crs_code)
    gdf_rejets = gpd.GeoDataFrame(rejets_data, geometry=rejets_geoms, crs=crs_code)

    gdf_conduites.to_file(str(gpkg_output_path), layer="canalisations", driver="GPKG")
    gdf_regards.to_file(str(gpkg_output_path), layer="regards", driver="GPKG")
    gdf_rejets.to_file(str(gpkg_output_path), layer="rejets", driver="GPKG")

    if sb_data and sb_geoms:
        gdf_sb = gpd.GeoDataFrame(sb_data, geometry=sb_geoms, crs=crs_code)
        gdf_sb.to_file(str(gpkg_output_path), layer="sous_bassins", driver="GPKG")

    # 8. Paramètres d'infiltration [INFILTRATION] (Horton par sous-bassin)
    #    — conservés pour alimenter hydro_config du projet (phase 1).
    infiltration = _parser_infiltration_horton(
        sec.get("INFILTRATION"), fac["debit_pluie"])
    hydro_agg, hetero = _aggregat_horton(infiltration)
    apports_dwf = _parser_inflows(sec.get("INFLOWS"), fac["debit"])
    parametres_inp = {
        "unite_systeme": systeme_unites,
        "methode_infiltration": (opts_inp.get("INFILTRATION") or "").upper() or None,
        "infiltration": infiltration,
        "hydro": hydro_agg,
        "heterogene": hetero,
        "apports_dwf": apports_dwf,
    }

    summary = {
        "status": "success",
        "inp_path": str(inp_path.resolve()),
        "gpkg_path": str(gpkg_output_path.resolve()),
        "crs": crs_code,
        "crs_source": crs_source,
        "conduits_count": len(gdf_conduites),
        "junctions_count": len(gdf_regards),
        "outfalls_count": len(gdf_rejets),
        "subcatchments_count": len(sb_data),
        "has_subcatchments": len(sb_data) > 0,
        "parametres_inp": parametres_inp,
        "message": f"Conversion réussie : {len(gdf_conduites)} conduites, {len(gdf_regards)} regards, {len(gdf_rejets)} exutoires importés."
    }
    logger.info(f"[INP Converter] {summary['message']}")
    return summary


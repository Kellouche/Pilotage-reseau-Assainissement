"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-27
Date de modification : 2026-12-14
Objet : Sous-bassins, detection des orphelins et export INP du reseau (extrait de routes/network.py)
================================================================================
"""

import json
import logging
import re
from pathlib import Path
from typing import Optional

import geopandas as gpd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from api.core.security import (
    TenantContext,
    require_role,
)
from api.database import get_db
from api.models import Project

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/network", tags=["Réseau"])


@router.get("/subcatchments")
def get_network_subcatchments(
    snapshot: Optional[str] = None,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """
    Génère et retourne les sous-bassins versants élémentaires (Subcatchments)
    au format GeoJSON pour le réseau actif du projet de l'organisation.
    """
    from src.domain.hydrologie import GenerateurHydrologie

    from api.services.gpkg_versions import GpkgSimulationError, resoudre_snapshot_pour_lecture
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet

    project = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    gpkg_path = None
    if project is not None:
        try:
            snap_ctx = resoudre_snapshot_pour_lecture(db, project, snapshot)
            gpkg_path = snap_ctx["path"]
        except GpkgSimulationError:
            if snapshot:
                raise HTTPException(status_code=404, detail="Ressource introuvable")
            gpkg_path = resoudre_gpkg_effectif_pour_projet(db, project)

    if gpkg_path is None or not gpkg_path.exists():
        return {
            "type": "FeatureCollection",
            "features": [],
            "total_area_ha": 0.0,
            "subcatchments_count": 0,
            "message": "Aucun réseau chargé pour ce projet."
        }

    # Vérification cache rapide sur disque
    cache_sub_path = gpkg_path.with_suffix(".subcatchments_cache.json")
    if cache_sub_path.exists():
        try:
            if cache_sub_path.stat().st_mtime >= gpkg_path.stat().st_mtime:
                with open(cache_sub_path, encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            logger.error(f"[subcatchments] Erreur lecture cache: {e}")

    try:
        layers = gpd.list_layers(str(gpkg_path))['name'].tolist()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lecture couches GPKG: {e}")

    # Si la couche sous_bassins_voronoi existe déjà dans le GPKG, l'utiliser directement
    if "sous_bassins_voronoi" in layers:
        try:
            subcatchments = gpd.read_file(str(gpkg_path), layer="sous_bassins_voronoi")
            sub_wgs84 = subcatchments.to_crs("EPSG:4326") if subcatchments.crs is not None and str(subcatchments.crs) != "EPSG:4326" else subcatchments
            geojson = json.loads(sub_wgs84.to_json(na="drop"))
            total_area_ha = round(float(subcatchments['area_ha'].sum()), 4) if 'area_ha' in subcatchments else 0.0
            res = {
                **geojson,
                "total_area_ha": total_area_ha,
                "subcatchments_count": len(subcatchments)
            }
            with open(cache_sub_path, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False)
            return res
        except Exception as e:
            logger.error(f"[subcatchments] Erreur lecture couche sous_bassins_voronoi: {e}")

    regard_layer = next((l for l in layers if 'regard' in l.lower()), None)
    pipe_layer = next((l for l in layers if any(k in l.lower() for k in ['canalisat', 'conduit', 'pipe', 'troncon']) and 'désaffect' not in l.lower() and 'desaffect' not in l.lower()), None)

    if not regard_layer:
        return {
            "type": "FeatureCollection",
            "features": [],
            "total_area_ha": 0.0,
            "subcatchments_count": 0
        }

    regards_gdf = gpd.read_file(str(gpkg_path), layer=regard_layer)
    canalisations_gdf = gpd.read_file(str(gpkg_path), layer=pipe_layer) if pipe_layer else gpd.GeoDataFrame()

    # Projets issus d'une extraction par pochoir : la couche 'pochoir'
    # délimite le bassin versant étudié — les sous-bassins Voronoï sont
    # alors clipés à cette emprise (et non à l'enveloppe de buffers,
    # qui déborde du bassin puisque les objets sont exportés entiers).
    emprise_bassin = None
    pochoir_layer = next(
        (l for l in layers if 'pochoir' in l.lower()), None)
    if pochoir_layer:
        try:
            pg = gpd.read_file(str(gpkg_path), layer=pochoir_layer)
            if isinstance(pg, gpd.GeoDataFrame) and not pg.empty:
                if pg.crs is None and regards_gdf.crs is not None:
                    pg = pg.set_crs(regards_gdf.crs)
                elif pg.crs is not None and regards_gdf.crs is not None \
                        and str(pg.crs) != str(regards_gdf.crs):
                    pg = pg.to_crs(regards_gdf.crs)
                emprise_bassin = pg.union_all()
        except Exception as e:
            logger.info(f"[subcatchments] Emprise pochoir illisible: {e}")
            emprise_bassin = None

    gh = GenerateurHydrologie()
    subcatchments = gh.generer_sous_bassins(
        regards_gdf, canalisations_gdf, emprise_bassin=emprise_bassin)

    if subcatchments.empty:
        return {
            "type": "FeatureCollection",
            "features": [],
            "total_area_ha": 0.0,
            "subcatchments_count": 0
        }

    sub_wgs84 = subcatchments.to_crs("EPSG:4326") if subcatchments.crs is not None and str(subcatchments.crs) != "EPSG:4326" else subcatchments
    geojson = json.loads(sub_wgs84.to_json(na="drop"))
    total_area_ha = round(float(subcatchments['area_ha'].sum()), 4)

    return {
        **geojson,
        "total_area_ha": total_area_ha,
        "subcatchments_count": len(subcatchments)
    }


@router.get("/orphelins/geojson")
def get_network_orphelins_geojson(
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """
    Retourne la liste des éléments orphelins (regards déconnectés du réseau amont-aval)
    au format GeoJSON pour audit et correction.
    """
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet

    project = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    gpkg_path = resoudre_gpkg_effectif_pour_projet(db, project) if project else None

    if not gpkg_path or not gpkg_path.exists():
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    # 1. Vérifier si elements_orphelins.geojson existe
    orph_json_p = gpkg_path.parent / "elements_orphelins.geojson"
    if orph_json_p.exists():
        with open(orph_json_p, encoding="utf-8") as f:
            return json.load(f)

    # 2. Sinon lire depuis la couche GPKG elements_orphelins_regards
    try:
        layers = gpd.list_layers(str(gpkg_path))['name'].tolist()
        if "elements_orphelins_regards" in layers:
            gdf = gpd.read_file(str(gpkg_path), layer="elements_orphelins_regards")
            gdf_wgs84 = gdf.to_crs("EPSG:4326") if gdf.crs is not None and str(gdf.crs) != "EPSG:4326" else gdf
            return json.loads(gdf_wgs84.to_json(na="drop"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur lecture orphelins: {e}")

    return {"type": "FeatureCollection", "features": [], "message": "Aucun orphelin trouvé"}


@router.get("/orphelins")
def get_network_orphelins(
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """
    Inventaire des éléments orphelins du réseau actif, pour le listing
    cliquable du cockpit qualité (/qualite, ex-/carte) :

    - noeuds_orphelins : nœuds déclarés (regards, rejets, ouvrages…) sans
      aucune conduite connectée (degré 0 dans le graphe) ;
    - troncons_orphelins : conduites exclues du graphe (extrémité non
      résolue par la chaîne canonique) et conduites des composantes
      connexes sans exutoire (sous-réseaux qui ne drainent nulle part).

    Coordonnées retournées en WGS84 (EPSG:4326) pour affichage cartographique.
    """
    import math

    import networkx as nx
    from src.domain.detecteur_clusters import trouver_exutoires_physiques
    from src.domain.qualite_regards_isoles import (
        analyser_regards_isoles,
        convertisseur_wgs84,
        noeuds_regards_depuis_graphe,
    )
    from src.qualite_seuils import config_effective as config_qualite_effective

    from api.routes.clusters import _get_graph
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet

    project = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    gpkg_path = resoudre_gpkg_effectif_pour_projet(db, project) if project else None

    if not gpkg_path or not gpkg_path.exists():
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    G = _get_graph(str(gpkg_path))
    if G is None or len(G.nodes) == 0:
        return {"noeuds_orphelins": [], "troncons_orphelins": [],
                "stats": {"noeuds_total": 0, "aretes_total": 0}}

    # --- Projection graphe (métrique) -> WGS84 ---
    # Conversion unique du domaine (même que l'audit) ; sans CRS sur le
    # graphe, coordonnées None (jamais de CRS de repli).
    _conv = convertisseur_wgs84(G.graph.get('crs'))

    def _vers_wgs(x, y):
        return _conv(x, y) if _conv is not None else (None, None)

    def _txt(v):
        """Chaîne sûre JSON : None pour NaN/None/vide."""
        if v is None:
            return None
        try:
            if isinstance(v, float) and not math.isfinite(v):
                return None
            s = str(v).strip()
        except Exception:
            return None
        if not s or s.lower() in ('nan', 'none', 'null'):
            return None
        return s

    def _num(v):
        try:
            f = float(v)
            return f if math.isfinite(f) else None
        except (TypeError, ValueError):
            return None

    # --- 1. Nœuds orphelins : déclarés mais aucun tronçon ne s'y rattache ---
    noeuds_orphelins = []
    nb_sans_geometrie = 0
    for noeud, data in G.nodes(data=True):
        if G.degree(noeud) != 0:
            continue
        x, y = data.get('x'), data.get('y')
        lat, lon = _vers_wgs(x, y)
        if lat is None:
            nb_sans_geometrie += 1
            continue
        noeuds_orphelins.append({
            "id": str(noeud),
            "type_noeud": _txt(data.get('type')) or 'noeud',
            "nom": _txt(data.get('nom')),
            "nom_voie": _txt(data.get('nom_voie')),
            "commune": _txt(data.get('commune')),
            "type_ouvrage": _txt(data.get('type_ouvrage')),
            "lat": lat,
            "lng": lon,
        })
    noeuds_orphelins.sort(key=lambda n: (n["type_noeud"], n["id"]))

    # --- 2. Tronçons orphelins ---
    troncons_orphelins = []

    # 2a. Conduites exclues du graphe (extrémités non résolues)
    for c in G.graph.get('conduits_non_graphes', []) or []:
        lat, lon = _vers_wgs(c.get('x'), c.get('y'))
        manquantes = c.get('extremites_manquantes') or []
        detail = "Extrémité(s) non résolue(s) : " + ", ".join(manquantes) if manquantes else "Extrémités non résolues"
        cid = str(c.get('cle') or '')
        if cid.lower() in ('', 'none', 'nan'):
            cid = f"ligne_{c.get('index_ligne')}"
        troncons_orphelins.append({
            "id": cid,
            "amont": _txt(c.get('amont_brut')) or _txt(c.get('amont_resolu')),
            "aval": _txt(c.get('aval_brut')) or _txt(c.get('aval_resolu')),
            "type_conduite": _txt(c.get('type_conduite')),
            "longueur_m": _num(c.get('longueur_m')),
            "diametre_mm": _num(c.get('diametre_mm')),
            "motif": "hors_graphe",
            "detail": detail,
            "lat": lat,
            "lng": lon,
        })

    # 2b. Arêtes des composantes connexes sans exutoire (exutoires implicites
    #     inclus : un fragment qui se termine sur un nœud mort est un bassin
    #     valide à vérifier, pas un orphelin).
    try:
        # P2-21 — les overrides d'exutoires du projet s'appliquent aussi à
        # la détection des composantes orphelines (cohérence avec la
        # partition et la simulation).
        _ovr = getattr(project, "exutoire_overrides", None) or {}
        exutoires_map = trouver_exutoires_physiques(
            G, inclure_exutoires_implicites=True,
            exclus=[str(e) for e in (_ovr.get("exclus") or [])],
            secondaires=[str(s) for s in (_ovr.get("secondaires") or [])])
        ids_exutoire = set(exutoires_map.keys())
        composantes_orphelines = set()
        for comp in nx.weakly_connected_components(G):
            if not any(n in ids_exutoire for n in comp):
                composantes_orphelines.update(comp)
        nb_composantes = len([c for c in nx.weakly_connected_components(G)
                              if not any(n in ids_exutoire for n in c)])
    except Exception:
        composantes_orphelines = set()
        nb_composantes = 0

    nb_aretes_orphelines = 0
    for u, v, d in G.edges(data=True):
        if u not in composantes_orphelines or v not in composantes_orphelines:
            continue
        nb_aretes_orphelines += 1
        geom = d.get('geometry')
        cx = cy = None
        try:
            if geom is not None and not geom.is_empty:
                c = geom.centroid
                cx, cy = float(c.x), float(c.y)
        except Exception:
            pass
        lat, lon = _vers_wgs(cx, cy)
        if lat is None:
            continue
        eid = d.get('id') or d.get('key')
        eid = str(eid) if eid is not None else ''
        if eid.lower() in ('', 'none', 'nan'):
            eid = f"{u}->{v}"
        troncons_orphelins.append({
            "id": eid,
            "amont": str(u),
            "aval": str(v),
            "type_conduite": _txt(d.get('type')),
            "longueur_m": _num(d.get('length')),
            "diametre_mm": _num(d.get('diametre_mm')),
            "motif": "composante_sans_exutoire",
            "detail": "Sous-réseau isolé : aucune issue vers un exutoire",
            "lat": lat,
            "lng": lon,
        })

    troncons_orphelins.sort(key=lambda t: (t["motif"], str(t["id"])))

    # --- 3. Regards isolés & verdict (source unique P2-32) --------------
    # Même fonction que le moteur d'audit et les synthèses : un regard est
    # isolé s'il n'a aucune conduite raccordée (degré 0), le taux se calcule
    # sur le nombre de regards et le verdict est plafonné au-delà du seuil.
    _seuils_q = (config_qualite_effective(
        getattr(project, "qualite_config", None)).get("seuils") or {})
    _analyse_isoles = analyser_regards_isoles(
        noeuds_regards_depuis_graphe(G, _vers_wgs), _seuils_q)
    _eval_isoles = _analyse_isoles["evaluation"]

    return {
        "noeuds_orphelins": noeuds_orphelins,
        "troncons_orphelins": troncons_orphelins,
        "regards_isoles": _analyse_isoles["anomalies"],
        "verdict_regards_isoles": _eval_isoles,
        "stats": {
            "noeuds_total": int(G.number_of_nodes()),
            "aretes_total": int(G.number_of_edges()),
            "noeuds_orphelins": len(noeuds_orphelins),
            "noeuds_orphelins_sans_geometrie": nb_sans_geometrie,
            "troncons_orphelins": len(troncons_orphelins),
            "aretes_orphelines_composante": nb_aretes_orphelines,
            "composantes_sans_exutoire": nb_composantes,
            "regards_total": _eval_isoles["nb_regards"],
            "regards_isoles": _eval_isoles["nb_isoles"],
            "regards_isoles_pct": _eval_isoles["pct"],
        },
    }


@router.get("/orphelins/noeud/{noeud_id}/contexte")
def contexte_noeud_orphelin(
    noeud_id: str,
    rayon_m: float = Query(30.0, ge=5.0, le=200.0,
                           description="Rayon du périmètre local autour du nœud isolé (m)"),
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """
    « Fine réseau » pour un nœud isolé : retourne en GeoJSON (EPSG:4326)
    le nœud orphelin, les conduites situées à moins de `rayon_m` de lui,
    le nœud connecté le plus proche (avec distance) et le périmètre de
    recherche. Permet de distinguer une quasi-connexion (< rayon) d'une
    isolation réelle. Lecture seule.
    """
    import numpy as np
    import pyproj
    from shapely.geometry import Point, mapping
    from src.analyse_qualite_gpkg import _col_val

    from api.routes.clusters import _get_graph
    from api.routes.qualite_conduites import _obtenir_couches_metriques

    project = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet_avec_meta
    gpkg_path, meta_v = (resoudre_gpkg_effectif_pour_projet_avec_meta(db, project)
                         if project else (None, None))

    if not gpkg_path or not gpkg_path.exists():
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    G = _get_graph(str(gpkg_path))
    if G is None or len(G.nodes) == 0:
        raise HTTPException(status_code=404, detail="Réseau introuvable")

    data = G.nodes.get(noeud_id)
    if data is None:
        for n, d in G.nodes(data=True):
            if str(n) == noeud_id:
                data = d
                break
    if data is None:
        raise HTTPException(status_code=404, detail="Nœud introuvable")

    x, y = data.get('x'), data.get('y')
    if x is None or y is None:
        raise HTTPException(status_code=404, detail="Nœud sans géométrie")

    # P6-10 — Réseau sans projection : aucune reprojection (identité),
    # jamais d'UTM 31 supposé.
    _sans_projection = not G.graph.get('crs')
    crs_src = str(G.graph.get('crs') or "EPSG:32631")

    # --- Conduites dans le rayon (couches métriques mutualisées) ---
    pipes_m, _regards_m, _rejets_m = _obtenir_couches_metriques(Path(gpkg_path))

    # Le point du graphe est en crs_src ; les conduites métriques sont en
    # TARGET_CRS (32631). On aligne explicitement pour les distances.
    crs_pipes = str(getattr(pipes_m, "crs", None) or crs_src) if pipes_m is not None else crs_src
    point_dist = Point(float(x), float(y))
    if crs_pipes != crs_src:
        try:
            t_align = pyproj.Transformer.from_crs(crs_src, crs_pipes, always_xy=True)
            from shapely.ops import transform as _shp_t
            point_dist = _shp_t(t_align.transform, point_dist)
        except Exception:
            point_dist = Point(float(x), float(y))

    transformer = None
    try:
        transformer = pyproj.Transformer.from_crs(crs_pipes, "EPSG:4326", always_xy=True)
    except Exception:
        pass
    transformer_node = None
    try:
        transformer_node = pyproj.Transformer.from_crs(crs_src, "EPSG:4326", always_xy=True)
    except Exception:
        pass

    if _sans_projection:
        transformer = transformer_node = None

    def _wgs(geom, trans=None):
        trans = trans or transformer
        if trans is None:
            return geom
        try:
            from shapely.ops import transform as shp_transform
            return shp_transform(trans.transform, geom)
        except Exception:
            return geom

    point = Point(float(x), float(y))
    point_wgs = _wgs(point, transformer_node or transformer)

    # --- Arêtes du graphe indexées par géométrie (STRtree) ---
    # Les arêtes n'ont pas d'id exploitable (colonne 'id' vide côté GPKG
    # → id='None') ; on apparie donc par géométrie.
    import math

    from shapely.strtree import STRtree
    aretes = [(u, v, d.get('geometry')) for u, v, d in G.edges(data=True)
              if d.get('geometry') is not None and not d['geometry'].is_empty]
    tree_aretes = STRtree([g for _, _, g in aretes]) if aretes else None

    def _z_noeud(nd):
        if nd is None:
            return None
        for k in ('z_radier', 'cote_radier', 'z'):
            try:
                f = float(nd.get(k))
                if math.isfinite(f):
                    return f
            except (TypeError, ValueError):
                continue
        return None

    # --- Cotes terrain (artefact regards_terrain) en repli des cotes radier ---
    # Le GPKG ne porte souvent aucune cote de regard (z_radier absent) ;
    # la couche altimétrie fournit alors la cote de surface IDW, utilisée
    # comme proxy pour évaluer la compatibilité de pente.
    z_terrain = {}
    try:
        from api.models import ProjectAuxLayer
        from api.services.aux_altimetrie_regards import charger_regards_terrain
        sha_courant = (meta_v or {}).get("sha256")
        if project is not None and sha_courant:
            couche_alti = db.query(ProjectAuxLayer).filter(
                ProjectAuxLayer.project_id == project.id,
                ProjectAuxLayer.org_id == ctx.org_id,
                ProjectAuxLayer.type == "altimetrie_points",
                ProjectAuxLayer.statut == "ok",
            ).first()
            if couche_alti is not None:
                art = charger_regards_terrain(ctx.org_id, project.id, str(couche_alti.id))
                sha_art = ((art or {}).get("meta") or {}).get("gpkg_sha256")
                if art and sha_art in (None, sha_courant):
                    for code, info in (art.get("regards") or {}).items():
                        zt = (info or {}).get("z_terrain_m")
                        if zt is not None:
                            try:
                                z_terrain[str(code)] = float(zt)
                            except (TypeError, ValueError):
                                continue
    except Exception:
        z_terrain = {}

    def _z_effectif(nid, nd):
        """(cote, source) — radier prioritaire, terrain en repli."""
        z = _z_noeud(nd)
        if z is not None:
            return z, "radier"
        zt = z_terrain.get(str(nid))
        return (zt, "terrain") if zt is not None else (None, None)

    z_orphelin, src_orphelin = _z_effectif(noeud_id, data)
    TOL_PENTE = {"radier": 1.0, "terrain": 3.0}  # m — terrain = proxy surface

    def _apparier_arete(geom):
        if tree_aretes is None or geom is None or geom.is_empty:
            return None
        try:
            for ci in tree_aretes.query(geom):
                eg = aretes[int(ci)][2]
                if eg is not None and (geom.equals(eg) or geom.distance(eg) < 0.05):
                    return (aretes[int(ci)][0], aretes[int(ci)][1])
        except Exception:
            return None
        return None

    def _evaluer_pente(uv):
        """La pente du tronçon peut-elle recevoir le nœud isolé ?

        Le nœud peut jouer trois rôles : amont (il alimente le tronçon par
        le haut), aval (il reçoit le tronçon par le bas) ou insertion au
        milieu. On retient le rôle compatible le plus proche : le regard
        doit pouvoir se raccorder SANS écoulement montant.
        Retourne (compatible: True/False/None, role, z_u, z_v).
        None = non vérifiable (cotes manquantes ou pente du tronçon inversée).
        """
        if uv is None:
            return None, None, None, None, None
        nd_u = G.nodes.get(uv[0])
        nd_v = G.nodes.get(uv[1])
        z_u, src_u = _z_effectif(uv[0], nd_u)
        z_v, src_v = _z_effectif(uv[1], nd_v)
        src = src_orphelin
        # Comparaison cohérente uniquement : même source de cote partout.
        if (z_orphelin is None or z_u is None or z_v is None
                or src_u != src or src_v != src):
            return None, None, z_u, z_v, src if (src_u == src == src_v) else None
        tol = TOL_PENTE.get(src, 2.0)
        if z_u < z_v - tol:
            return None, 'pente_inversee', z_u, z_v, src
        try:
            d_u = math.hypot(float(nd_u.get('x')) - float(x),
                             float(nd_u.get('y')) - float(y))
            d_v = math.hypot(float(nd_v.get('x')) - float(x),
                             float(nd_v.get('y')) - float(y))
        except (TypeError, ValueError):
            d_u = d_v = None
        role = 'aval' if (d_u is not None and d_v is not None and d_v < d_u) else 'amont'
        # Bande d'insertion : la cote du nœud entre radier aval et radier amont
        bande = (z_v - tol) <= z_orphelin <= (z_u + tol)
        if role == 'amont':
            compat = bande or (z_orphelin >= z_u - tol)
        else:
            compat = bande or (z_orphelin <= z_v + tol)
        if compat and bande and role == 'amont' and z_orphelin < z_u - tol:
            role = 'insertion'
        elif compat and bande and role == 'aval' and z_orphelin > z_v + tol:
            role = 'insertion'
        return compat, role, z_u, z_v, src

    features = []
    nb_conduites = 0
    nb_ecartees_pente = 0
    _lignes_proches = []  # (uv,) des tronçons retenus, pour les nœuds riverains
    pos_of_label = {label: i for i, label in enumerate(pipes_m.index)}
    if pipes_m is not None and not pipes_m.empty:
        dists = pipes_m.geometry.distance(point_dist)
        labels = dists[dists <= rayon_m].index.tolist()
        labels = sorted(labels, key=lambda i: float(dists.loc[i]))[:200]
        for lab in labels:
            row = pipes_m.loc[lab]
            geom = getattr(row, "geometry", None)
            if geom is None or geom.is_empty:
                continue
            dist_m = round(float(dists.loc[lab]), 1)
            uv = _apparier_arete(geom)
            compat, role_pente, zu, zv, src_pente = _evaluer_pente(uv)
            # On n'affiche QUE les tronçons dont la pente peut recevoir
            # le nœud — les incompatibles avérés sont écartés.
            if compat is False:
                nb_ecartees_pente += 1
                continue
            _lignes_proches.append(uv)
            geom_w = _wgs(geom)
            # Identifiant canonique C_{pos+1} — requis par les endpoints
            # de correction (PATCH /qualite/conduites, raccordement orphelin).
            _pos = pos_of_label.get(lab, -1)
            features.append({
                "type": "Feature",
                "geometry": mapping(geom_w),
                "properties": {
                    "type_feature": "conduite",
                    "id_conduite": f"C_{_pos + 1}" if _pos >= 0 else str(_col_val(row, "id", "ID", "Code", "CODE", "fid", "FID") or lab),
                    "id_amont": str(_col_val(row, "ID_AMONT", "id_amont", "amont", "AMONT") or ""),
                    "id_aval": str(_col_val(row, "ID_AVAL", "id_aval", "aval", "AVAL") or ""),
                    "longueur_m": round(float(geom.length), 1) if geom.length else None,
                    "distance_m": dist_m,
                    "pente_compatible": compat,
                    "pente_role": role_pente,
                    "pente_source": src_pente,
                    "z_noeud": z_orphelin,
                    "z_amont": zu,
                    "z_aval": zv,
                },
            })
            nb_conduites += 1

    # --- Nœuds riverains des tronçons proches (amont/aval) ---
    # Donne la topologie locale : on voit quels regards les conduites
    # proches raccordent réellement, et lequel manque pour l'orphelin.
    nb_noeuds = 0
    try:
        noeuds_riverains = {}  # id -> {x, y, type, roles:set}
        for uv in _lignes_proches:
            if uv is None:
                continue
            for role, nid in (("amont", uv[0]), ("aval", uv[1])):
                nd = G.nodes.get(nid)
                if nd is None:
                    continue
                nx_, ny_ = nd.get('x'), nd.get('y')
                if nx_ is None or ny_ is None:
                    continue
                cle = str(nid)
                entree = noeuds_riverains.setdefault(cle, {
                    "x": float(nx_), "y": float(ny_),
                    "type": str(nd.get('type') or 'noeud'),
                    "roles": set(),
                })
                entree["roles"].add(role)

        for cle, nd in list(noeuds_riverains.items())[:150]:
            t = nd["type"].lower()
            kind = "rejet" if ("rejet" in t or "exutoire" in t or "outfall" in t) else "regard"
            roles = "+".join(sorted(nd["roles"]))
            features.append({
                "type": "Feature",
                "geometry": mapping(_wgs(Point(nd["x"], nd["y"]), transformer_node or transformer)),
                "properties": {
                    "type_feature": "noeud",
                    "kind_noeud": kind,
                    "id_noeud": cle,
                    "role": roles,
                },
            })
            nb_noeuds += 1
    except Exception:
        pass

    # --- Nœud connecté le plus proche (degré > 0) ---
    noeud_proche = None
    try:
        ids_conn, coords_conn = [], []
        for n, d in G.nodes(data=True):
            if G.degree(n) == 0:
                continue
            nx_, ny_ = d.get('x'), d.get('y')
            if nx_ is None or ny_ is None:
                continue
            ids_conn.append(n)
            coords_conn.append((float(nx_), float(ny_)))
        if coords_conn:
            arr = np.asarray(coords_conn)
            d2 = (arr[:, 0] - float(x)) ** 2 + (arr[:, 1] - float(y)) ** 2
            idx = int(np.argmin(d2))
            dist_m = round(float(np.sqrt(d2[idx])), 1)
            dn = G.nodes[ids_conn[idx]]
            noeud_proche = {
                "id": str(ids_conn[idx]),
                "type_noeud": str(dn.get('type') or 'noeud'),
                "distance_m": dist_m,
            }
            gp = Point(coords_conn[idx])
            features.append({
                "type": "Feature",
                "geometry": mapping(_wgs(gp, transformer_node or transformer)),
                "properties": {
                    "type_feature": "noeud_proche",
                    "id_noeud": noeud_proche["id"],
                    "type_noeud": noeud_proche["type_noeud"],
                    "distance_m": dist_m,
                },
            })
    except Exception:
        pass

    # --- Le nœud isolé lui-même (mis en évidence côté client) ---
    features.append({
        "type": "Feature",
        "geometry": mapping(point_wgs),
        "properties": {
            "type_feature": "noeud_isole",
            "id_noeud": str(noeud_id),
            "type_noeud": str(data.get('type') or 'noeud'),
            "nom": str(data.get('nom') or '') or None,
        },
    })

    # --- Périmètre de recherche (buffer métrique dans le CRS des conduites) ---
    try:
        zone = point_dist.buffer(rayon_m)
        zone_wgs = _wgs(zone)
        features.append({
            "type": "Feature",
            "geometry": mapping(zone_wgs),
            "properties": {"type_feature": "zone_recherche", "rayon_m": rayon_m},
        })
    except Exception:
        pass

    return {
        "type": "FeatureCollection",
        "rayon_m": rayon_m,
        "noeud_id": str(noeud_id),
        "noeud_proche": noeud_proche,
        "nb_conduites_voisines": nb_conduites,
        "nb_conduites_ecartees_pente": nb_ecartees_pente,
        "nb_noeuds_riverains": nb_noeuds,
        "features": features,
    }


@router.get("/export/inp")
def export_network_inp(
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Exporte l'intégralité du réseau actif au format standard EPA SWMM 5.2 (.inp) avec le nom du réseau."""
    import unicodedata

    from fastapi.responses import PlainTextResponse
    from src.domain.moteur_swmm import MoteurSWMM

    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet

    project = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    if not project:
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    gpkg_path = resoudre_gpkg_effectif_pour_projet(db, project)
    if not gpkg_path or not gpkg_path.exists():
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    project_name = project.name

    # 1. Si le fichier .inp original existe à côté du GPKG, le renvoyer directement (100% fidèle et instantané)
    original_inp = gpkg_path.with_suffix(".inp")
    if original_inp.exists():
        with open(original_inp, encoding="utf-8", errors="ignore") as f:
            inp_content = f.read()
    else:
        # 3D.2 — plus de lecture de _DERNIERE_SIMULATION (état global non
        # cloisonné) : le modèle est assemblé depuis le GPKG du projet.
        moteur = MoteurSWMM()
        inp_content, _ = moteur.assembler_modele_inp(
            gpkg_path=gpkg_path,
            cluster_id=None,
            pente_moyenne_pct=1.0
        )
        try:
            with open(original_inp, "w", encoding="utf-8") as f:
                f.write(inp_content)
        except Exception:
            pass

    nom_reseau = project_name or gpkg_path.stem
    r = re.sub(r'\.(gpkg|inp)$', '', str(nom_reseau).strip(), flags=re.I)
    sans_accent = unicodedata.normalize('NFKD', r).encode('ASCII', 'ignore').decode('utf-8')
    clean = re.sub(r'[^\w\-_.]+', '_', sans_accent)
    clean = re.sub(r'_+', '_', clean).strip('_') or "reseau_swmm"
    filename = f"{clean}.inp"

    # Promesse Démo « Export .inp : limité » : filigrane d'évaluation.
    from api.core.watermark import apply_inp_watermark

    inp_content = apply_inp_watermark(inp_content, ctx.org)

    return PlainTextResponse(
        inp_content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )

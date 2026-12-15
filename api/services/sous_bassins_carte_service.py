"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : Sous-bassins servis à la carte — couche GPKG 'sous_bassins' prioritaire,
        mêmes contrôles et même source que la simulation SWMM
================================================================================
"""

import json
import logging
from pathlib import Path
from typing import Optional

import geopandas as gpd

logger = logging.getLogger(__name__)

# Format du cache .subcatchments_cache.json servi par la carte. Tout cache
# d'un autre format (Voronoï ou couche 'sous_bassins_voronoi' d'avant
# P2-43) est ignoré.
VERSION_CACHE_SOUS_BASSINS = 2


def trace_voronoi(couche: Optional[str]) -> dict:
    """Champs de traçabilité d'une réponse issue de Voronoï (cas B)."""
    from src.domain.moteur_swmm.sous_bassins_gpkg import SOURCE_VORONOI, decrire_methode_delimitation
    return {
        "subcatchments_source": SOURCE_VORONOI,
        "subcatchments_layer": couche,
        "subcatchments_methode": decrire_methode_delimitation(SOURCE_VORONOI),
    }


def sous_bassins_couche_gpkg(gpkg_path: Path, layers: list, cache_sub_path: Path, couches=None) -> dict:
    """Sert la couche 'sous_bassins' validée (cas A) ou ses anomalies (cas C).

    En cas C, aucun polygone n'est servi (ni Voronoï de remplacement) et la
    réponse n'est pas mise en cache : la carte reflète la simulation bloquée.
    """
    from src.domain.moteur_swmm.sous_bassins_gpkg import (
        COUCHE_SOUS_BASSINS,
        SOURCE_GPKG,
        SousBassinsInvalidesError,
        charger_sous_bassins_valides,
        decrire_methode_delimitation,
        ids_noeuds_reseau,
    )

    def _lire(mots: tuple, role: str) -> gpd.GeoDataFrame:
        if couches is not None:  # P2-44 : configuration qui fait foi
            return couches.lire(role)
        nom = next((n for n in layers if any(k in n.lower() for k in mots)), None)
        return gpd.read_file(str(gpkg_path), layer=nom) if nom else gpd.GeoDataFrame()

    regards = _lire(("regard",), "regards")
    noeuds = ids_noeuds_reseau(regards, _lire(("rejet", "exutoire", "outfall"), "rejets"),
                               _lire(("station", "pompe", "relevage"), "stations_relevage"))
    couche = couches.nom("sous_bassins") if couches is not None else COUCHE_SOUS_BASSINS
    trace = {
        "subcatchments_source": SOURCE_GPKG,
        "subcatchments_layer": couche,
        "subcatchments_methode": decrire_methode_delimitation(SOURCE_GPKG, couche),
    }
    try:
        sb, avertissements = charger_sous_bassins_valides(gpkg_path, regards, noeuds, couches)
    except SousBassinsInvalidesError as e:
        logger.warning("[subcatchments] %s", e)
        return {"type": "FeatureCollection", "features": [], "total_area_ha": 0.0,
                "subcatchments_count": 0, **trace, "valide": False,
                "anomalies": e.anomalies, "message": str(e)}
    sub_wgs84 = sb.to_crs("EPSG:4326") if sb.crs is not None and str(sb.crs) != "EPSG:4326" else sb
    res = {
        **json.loads(sub_wgs84.to_json(na="drop")),
        "total_area_ha": round(float(sb["area_ha"].sum()), 4),
        "subcatchments_count": len(sb),
        **trace,
        "valide": True,
        "subcatchments_warnings": avertissements,
        "cache_version": VERSION_CACHE_SOUS_BASSINS,
    }
    if couches is not None:  # cache fichier partagé : comportement historique seulement
        return res
    try:
        with open(cache_sub_path, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
    except Exception as e:
        logger.warning("[subcatchments] Écriture du cache impossible : %s", e)
    return res


def lire_cache_sous_bassins(gpkg_path: Path, cache_sub_path: Path) -> Optional[dict]:
    """Cache servi seulement s'il est au format courant et plus récent que le GPKG."""
    if not cache_sub_path.exists():
        return None
    try:
        if cache_sub_path.stat().st_mtime < gpkg_path.stat().st_mtime:
            return None
        with open(cache_sub_path, encoding="utf-8") as f:
            cache = json.load(f)
        return cache if cache.get("cache_version") == VERSION_CACHE_SOUS_BASSINS else None
    except Exception as e:
        logger.error("[subcatchments] Erreur lecture cache : %s", e)
        return None


def sous_bassins_voronoi_carte(gpkg_path: Path, layers: list, couches=None) -> dict:
    """Cas B : Voronoï générés par le même mécanisme que la simulation.

    `generer_sous_bassins_voronoi` avec le tampon par défaut du moteur et
    l'emprise pochoir, sur les mêmes couches regards / conduites que
    l'assemblage. La couche persistée 'sous_bassins_voronoi' (produit du
    partitionnement) n'est jamais servie. Pas de cache : génération
    déterministe, recalculée à la demande.
    """
    from src.domain.hydrologie import GenerateurHydrologie
    from src.domain.moteur_swmm.sous_bassins_gpkg import generer_sous_bassins_voronoi

    vide = {"type": "FeatureCollection", "features": [], "total_area_ha": 0.0,
            "subcatchments_count": 0, **trace_voronoi(None)}
    if couches is not None:  # P2-44 : configuration qui fait foi
        regard_layer, pipe_layer = couches.nom("regards"), couches.nom("canalisations")
    else:
        regard_layer = next((n for n in layers if "regard" in n.lower()), None)
        pipe_layer = next((n for n in layers
                           if any(k in n.lower() for k in ("canalisat", "conduit", "pipe", "troncon"))
                           and "désaffect" not in n.lower() and "desaffect" not in n.lower()), None)
    if not regard_layer:
        return vide
    regards = gpd.read_file(str(gpkg_path), layer=regard_layer)
    canalisations = gpd.read_file(str(gpkg_path), layer=pipe_layer) if pipe_layer else gpd.GeoDataFrame()
    sb = generer_sous_bassins_voronoi(gpkg_path, regards, canalisations, GenerateurHydrologie(), couches=couches)
    if sb.empty:
        return vide
    sub_wgs84 = sb.to_crs("EPSG:4326") if sb.crs is not None and str(sb.crs) != "EPSG:4326" else sb
    return {
        **json.loads(sub_wgs84.to_json(na="drop")),
        "total_area_ha": round(float(sb["area_ha"].sum()), 4),
        "subcatchments_count": len(sb),
        **trace_voronoi(None),
    }


def _anomalies_couche(trace: dict, e: Exception) -> dict:
    """Réponse cas C : aucun polygone servi, anomalies détaillées."""
    return {"type": "FeatureCollection", "features": [], "total_area_ha": 0.0,
            "subcatchments_count": 0, **trace, "valide": False,
            "anomalies": getattr(e, "anomalies", [str(e)]), "message": str(e)}


def sous_bassins_bassin_carte(
    gpkg_path: Path,
    cluster_id: str,
    tampon_m: float,
    largeur_m: Optional[float] = None,
    valider_raccordement: bool = True,
    couches=None,
) -> dict:
    """Sous-bassins d'un bassin sélectionné : exactement ceux de sa simulation.

    Même lecture des couches, même extraction du bassin (graphe et exutoires
    résolus comme la simulation), même source (couche 'sous_bassins' filtrée
    au cas A ; Voronoï du réseau complet découpé par l'enveloppe du bassin
    au cas B, P2-43 option 2). Pas de cache : dépend du bassin et du tampon.
    """
    from src.domain.hydrologie import GenerateurHydrologie
    from src.domain.moteur_swmm.filtrage_bassin import extraire_sous_reseau_bassin
    from src.domain.moteur_swmm.sous_bassins_gpkg import (
        COUCHE_SOUS_BASSINS,
        SOURCE_GPKG,
        SousBassinsInvalidesError,
        charger_sous_bassins_valides,
        decrire_methode_delimitation,
        filtrer_sur_bassin,
        ids_noeuds_reseau,
    )
    from src.domain.moteur_swmm.sous_bassins_voronoi_bassin import (
        lire_couches_reseau,
        voronoi_du_bassin,
    )

    lues = lire_couches_reseau(gpkg_path, couches)  # P2-44 : None → historique
    regards, canalisations = lues["regards"], lues["canalisations"]
    couche_sb = couches.nom("sous_bassins") if couches is not None else COUCHE_SOUS_BASSINS
    trace = trace_voronoi(None)
    try:
        sb_couche = charger_sous_bassins_valides(gpkg_path, regards, ids_noeuds_reseau(
            regards, lues["rejets"], lues["stations_relevage"]), couches)
        if sb_couche is not None:
            trace = {"subcatchments_source": SOURCE_GPKG, "subcatchments_layer": couche_sb,
                     "subcatchments_methode": decrire_methode_delimitation(SOURCE_GPKG, couche_sb)}
        regards_b, canal_b, outfall_code, target_ex_id, bassin_nom, _, _ = extraire_sous_reseau_bassin(
            gpkg_path=gpkg_path, cluster_id=cluster_id, regards=regards, canalisations=canalisations,
            rejets=lues["rejets"], G_topo=None, exutoires_map=None,
            valider_raccordement_deporte=valider_raccordement, pente_moyenne_pct=None, couches=couches)
        if sb_couche is not None:
            ids_regards = ids_noeuds_reseau(regards_b)
            sb, avertissements, _ = filtrer_sur_bassin(
                sb_couche[0], ids_regards | {str(n) for n in (outfall_code, target_ex_id) if n},
                ids_regards)
            avertissements = list(sb_couche[1]) + avertissements
        else:
            gh = GenerateurHydrologie(tampon_buffer_m=tampon_m, largeur_m=largeur_m)
            sb, avertissements = voronoi_du_bassin(
                gpkg_path, regards, canalisations, regards_b, canal_b, gh, decouper=True, couches=couches)
    except SousBassinsInvalidesError as e:
        logger.warning("[subcatchments] bassin %s : %s", cluster_id, e)
        return _anomalies_couche(trace, e)
    base = {"cluster_id": str(cluster_id), "bassin_nom": bassin_nom, "tampon_m": tampon_m,
            "subcatchments_warnings": avertissements, **trace}
    if sb.empty:
        return {"type": "FeatureCollection", "features": [], "total_area_ha": 0.0,
                "subcatchments_count": 0, **base}
    sub_wgs84 = sb.to_crs("EPSG:4326") if sb.crs is not None and str(sb.crs) != "EPSG:4326" else sb
    return {
        **json.loads(sub_wgs84.to_json(na="drop")),
        "total_area_ha": round(float(sb["area_ha"].sum()), 4),
        "subcatchments_count": len(sb),
        **base,
    }


def sous_bassins_du_bassin_projet(db, project, gpkg_path: Path, cluster_id: Optional[str],
                                  bassin_ref: Optional[str], buffer_m: Optional[float],
                                  valider_raccordement: bool) -> dict:
    """Bassin résolu et tampon effectif comme la simulation (/simulations/run).

    `bassin_ref` prioritaire (même résolution que /simulations/run) ; tampon
    = `buffer_m` sinon défaut moteur (la simulation reçoit toujours un tampon
    explicite) ; largeur selon la config hydrologique du projet.
    Bassin introuvable → 404 (stealth).
    """
    from fastapi import HTTPException
    from src.domain.moteur_swmm import MoteurSWMM

    from api.services.bassin_reference import resoudre_bassin
    from api.services.hydro_config_service import resoudre_hydro_params

    cid = cluster_id
    if bassin_ref:
        res = resoudre_bassin(db=db, network_id=project.id if project else None,
                              ref=bassin_ref, gpkg_path=gpkg_path)
        if res.statut in ("AMBIGU", "NON_TROUVE"):
            raise HTTPException(status_code=404, detail="Ressource introuvable")
        if res.cluster_id_moteur is not None:
            cid = res.cluster_id_moteur
    if cid is None or str(cid).strip() == "":
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    tampon = float(buffer_m) if buffer_m else float(MoteurSWMM().tampon_buffer_m)
    largeur = None
    try:
        hp, _prov = resoudre_hydro_params(project)
        largeur = float(hp["largeur_m"]) if hp.get("largeur_m") else None
    except Exception as e:
        logger.warning("[subcatchments] config hydrologique illisible : %s", e)
    from api.services.couches_operation import couches_du_chemin_projet  # P2-44
    couches = couches_du_chemin_projet(db, project, gpkg_path, "carte") if project is not None else None
    try:
        return sous_bassins_bassin_carte(gpkg_path, cid, tampon, largeur, valider_raccordement,
                                         **({"couches": couches} if couches is not None else {}))
    except ValueError as e:
        raise HTTPException(status_code=500, detail=f"Erreur lecture couches GPKG: {e}") from e

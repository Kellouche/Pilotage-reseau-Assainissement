"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-15
Objet : Compilation et assemblage du modèle hydrodynamique au format standard EPA SWMM 5.2 (.INP)
================================================================================
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import geopandas as gpd
import pandas as pd
from src.domain.hydrologie import GenerateurHydrologie
from src.domain.moteur_swmm.assainissement_topologique import _assainir_topologie_swmm
from src.domain.moteur_swmm.constants import (
    TYPOLOGIES_OCCUPATION_SOL,
)
from src.domain.moteur_swmm.filtrage_bassin import extraire_sous_reseau_bassin
from src.domain.moteur_swmm.progression import nombre_fr, signaler_etape
from src.domain.moteur_swmm.sections_inp import generer_lignes_sections_inp
from src.domain.moteur_swmm.sous_bassins_gpkg import (
    SOURCE_GPKG,
    SOURCE_VORONOI,
    charger_sous_bassins_valides,
    cle_regard_voronoi,
    filtrer_sur_bassin,
    generer_sous_bassins_voronoi,
    ids_noeuds_reseau,
    selectionner_voronoi_bassin,
)
from src.domain.moteur_swmm.sous_bassins_trace import (
    completer_et_tracer_gpkg,
    provenance_voronoi,
    tracer_sous_bassins,
    verifier_exutoires_dans_inp,
)

logger = logging.getLogger("swmm_platform.moteur_swmm.assemblage_inp")


def assembler_modele_inp_impl(
    tampon_buffer_m_defaut: float,
    gpkg_path: Path,
    scenario_key: str = "pluie_decennale",
    duree_heures: Optional[float] = None,
    pas_routage_sec: int = 5,
    pente_moyenne_pct: Optional[float] = None,
    cluster_id: Optional[Union[int, str]] = None,
    tampon_buffer_m: Optional[float] = None,
    G_topo: Optional[Any] = None,
    exutoires_map: Optional[Dict[Any, Any]] = None,
    regards_gdf: Optional[gpd.GeoDataFrame] = None,
    canalisations_gdf: Optional[gpd.GeoDataFrame] = None,
    valider_raccordement_deporte: bool = True,
    typologie_sol: Optional[str] = None,
    imperv_pct: Optional[float] = None,
    intensite_max_mmh: Optional[float] = None,
    station_id: Optional[str] = "chlef_anrh_siege",
    raccordements_orphelins: Optional[List[Dict[str, Any]]] = None,
    scenario_personnalise: Optional[Dict[str, Any]] = None,
    apports_dwf: Optional[List[Dict[str, Any]]] = None,
    elevations_terrain: Optional[Dict[str, float]] = None,
    altimetrie_meta: Optional[Dict[str, Any]] = None,
    cotes_validations: Optional[Dict[str, float]] = None,
    etat_reseau: Optional[Dict[str, Any]] = None,
    hydro_params: Optional[Dict[str, Any]] = None,
    hydro_provenance: Optional[Dict[str, Any]] = None,
    occupation_sol: Optional[Dict[str, Any]] = None,
    pente_mnt: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict[str, Any], gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """
    Génère l'intégralité du contenu textuel conforme au standard EPA SWMM 5.2 .inp.
    Retourne (contenu_inp, meta, regards_filtrés, canalisations_filtrées).
    """
    buf_actuel = tampon_buffer_m if (tampon_buffer_m and tampon_buffer_m > 0) else tampon_buffer_m_defaut

    # P2-14 — paramètres hydrologiques résolus (requête > projet > défauts).
    # hydro_params utilise les clés API du service hydro_config_service.
    hp = hydro_params or {}

    # Résolution typologie de sol & imperméabilisation
    active_imperv = imperv_pct
    n_imp, n_perv = 0.015, 0.25
    d_store_imp, d_store_perv = 2.0, 5.0
    typ_nom = "Habitat mixte / Tissu intermédiaire (65%)"
    source_imperv = "defaut"

    if typologie_sol and typologie_sol in TYPOLOGIES_OCCUPATION_SOL:
        typ_cfg = TYPOLOGIES_OCCUPATION_SOL[typologie_sol]
        typ_nom = typ_cfg["nom"]
        source_imperv = "requete" if (active_imperv is not None and active_imperv > 0) else "typologie_sol"
        if active_imperv is None or active_imperv <= 0:
            active_imperv = typ_cfg["imperv_pct"]
        n_imp = typ_cfg.get("n_imperv", 0.015)
        n_perv = typ_cfg.get("n_perv", 0.25)
        d_store_imp = typ_cfg.get("d_store_imperv", 2.0)
        d_store_perv = typ_cfg.get("d_store_perv", 5.0)
    elif active_imperv is not None and active_imperv > 0:
        typ_nom = f"Personnalisé ({active_imperv:.1f}%)"
        source_imperv = "requete"
    elif (hp.get("imperv_pct") is not None
          and (hydro_provenance or {}).get("imperv_pct") in ("projet", "requete")):
        # P2-14 — imperméabilisation issue de la config projet / surcharge
        # requête ; typologie_sol et imperv_pct explicites restent
        # prioritaires, le défaut moteur (65 %) garde son libellé historique.
        active_imperv = float(hp["imperv_pct"])
        typ_nom = f"Config projet ({active_imperv:.1f}%)"
        source_imperv = str(hydro_provenance["imperv_pct"])
    else:
        active_imperv = 65.0

    # Buffer hydro : la config projet/surcharge requête ne remplace le
    # buffer que si la provenance est réelle et qu'aucun buffer explicite
    # de requête n'est fourni.
    _buf_hp = hp.get("buffer_m")
    if (_buf_hp is not None and float(_buf_hp) > 0
            and (hydro_provenance or {}).get("buffer_m") in ("projet", "requete")
            and not (tampon_buffer_m and tampon_buffer_m > 0)):
        buf_actuel = float(_buf_hp)

    # P2-14 — surcharges hydrologiques : seules les clés présentes dans
    # hydro_params (résolues en amont : requête > projet > défauts) sont
    # transmises ; les absentes gardent les défauts du générateur.
    gh_kwargs: Dict[str, Any] = {}
    for _cle_hp, _kw in (
        ("horton_f0", "f0_horton"), ("horton_fc", "fc_horton"),
        ("horton_k", "k_horton"),
        ("pente_sous_bassin_pct", "pente_sous_bassin_pct"),
    ):
        if hp.get(_cle_hp) is not None:
            gh_kwargs[_kw] = float(hp[_cle_hp])
    if hp.get("largeur_m"):
        gh_kwargs["largeur_m"] = float(hp["largeur_m"])

    gh_local = GenerateurHydrologie(
        tampon_buffer_m=buf_actuel,
        imperv_defaut=active_imperv,
        n_imperv=n_imp,
        n_perv=n_perv,
        d_store_imperv=d_store_imp,
        d_store_perv=d_store_perv,
        **gh_kwargs,
    )
    st_id = station_id or "chlef_anrh_siege"
    from src.domain.referentiel_pluvio import generer_scenarios_swmm_pour_station
    scenarios_actifs = generer_scenarios_swmm_pour_station(st_id)

    if scenario_personnalise and isinstance(scenario_personnalise, dict):
        scenarios_actifs[scenario_key] = scenario_personnalise

    if scenario_key == "decennale_chlef_orage":
        scenario_key = "pluie_decennale"

    if scenario_key not in scenarios_actifs:
        raise ValueError(
            f"Scénario {scenario_key} indisponible pour la station {st_id}"
        )

    scen = scenarios_actifs[scenario_key]
    duree_sim = duree_heures if (duree_heures and duree_heures > 0) else scen["duree_heures"]

    stations_relevage = gpd.GeoDataFrame()
    ouvrages_speciaux = gpd.GeoDataFrame()

    if regards_gdf is not None and canalisations_gdf is not None:
        regards = regards_gdf.copy()
        canalisations = canalisations_gdf.copy()
        rejets = gpd.GeoDataFrame()
    else:
        layers = gpd.list_layers(str(gpkg_path))["name"].tolist()
        regard_layer = next((l for l in layers if "regard" in l.lower()), None)
        pipe_layer = next((l for l in layers if any(k in l.lower() for k in ["canalisat", "conduit", "pipe", "troncon"]) and "désaffect" not in l.lower() and "desaffect" not in l.lower()), None)
        rejet_layer = next((l for l in layers if any(k in l.lower() for k in ["rejet", "exutoire", "outfall"])), None)
        station_layer = next((l for l in layers if any(k in l.lower() for k in ["station", "pompe", "relevage"])), None)
        ouvrages_layer = next((l for l in layers if any(k in l.lower() for k in ["ouvrage", "special", "speciaux"])), None)

        if not regard_layer or not pipe_layer:
            raise ValueError("Le fichier GeoPackage doit contenir les couches regards et canalisations.")

        regards = gpd.read_file(str(gpkg_path), layer=regard_layer)
        canalisations = gpd.read_file(str(gpkg_path), layer=pipe_layer)
        rejets = gpd.read_file(str(gpkg_path), layer=rejet_layer) if rejet_layer else gpd.GeoDataFrame()
        stations_relevage = gpd.read_file(str(gpkg_path), layer=station_layer) if station_layer else gpd.GeoDataFrame()
        ouvrages_speciaux = gpd.read_file(str(gpkg_path), layer=ouvrages_layer) if ouvrages_layer else gpd.GeoDataFrame()

    # Inventaire initial SIG pour le bilan de réconciliation 1:1 (Chantier 2)
    repart_mat = canalisations["MATERIAU"].value_counts().to_dict() if "MATERIAU" in canalisations.columns else {}
    repart_formes = canalisations["FORMESECT"].value_counts().to_dict() if "FORMESECT" in canalisations.columns else {}
    repart_diam = canalisations["DIAMETRE"].value_counts().head(10).to_dict() if "DIAMETRE" in canalisations.columns else {}
    nb_refoul_sig = int((canalisations["FONCTIONMT"].astype(str).str.lower() == "refoulement").sum()) if "FONCTIONMT" in canalisations.columns else 0
    nb_grav_sig = len(canalisations) - nb_refoul_sig

    gpkg_counts = {
        "canalisations_total": len(canalisations),
        "canalisations_gravitaires": nb_grav_sig,
        "canalisations_refoulement": nb_refoul_sig,
        "regards": len(regards),
        "rejets": len(rejets),
        "stations_relevage": len(stations_relevage),
        "deversoirs_orage": len(ouvrages_speciaux[ouvrages_speciaux["TYPEOUVR"].astype(str).str.lower().str.contains("deversoir|dvo")]) if ("TYPEOUVR" in ouvrages_speciaux.columns and not ouvrages_speciaux.empty) else 0,
        "repartition_materiaux": {str(k): int(v) for k, v in repart_mat.items()},
        "repartition_formes": {str(k): int(v) for k, v in repart_formes.items()},
        "repartition_diametres": {str(k): int(v) for k, v in repart_diam.items()},
    }

    # Couche GPKG 'sous_bassins' prioritaire sur Voronoï : validée sur le
    # réseau complet avant filtrage (cas C → SousBassinsInvalidesError,
    # jamais de bascule silencieuse vers Voronoï).
    sb_couche = charger_sous_bassins_valides(
        gpkg_path, regards, ids_noeuds_reseau(regards, rejets, stations_relevage))
    regards_complets, canalisations_completes = regards, canalisations

    # Filtrage du sous-réseau par bassin
    signaler_etape(
        f"Extraction du bassin dans le réseau ({nombre_fr(len(canalisations))} conduites, "
        f"{nombre_fr(len(regards))} regards) et raccordement à son exutoire…", 70)
    (
        regards,
        canalisations,
        outfall_code,
        target_ex_id,
        bassin_nom,
        clean_target_nodes,
        exutoires_map
    ) = extraire_sous_reseau_bassin(
        gpkg_path=gpkg_path,
        cluster_id=cluster_id,
        regards=regards,
        canalisations=canalisations,
        rejets=rejets,
        G_topo=G_topo,
        exutoires_map=exutoires_map,
        valider_raccordement_deporte=valider_raccordement_deporte,
        pente_moyenne_pct=pente_moyenne_pct
    )

    # Découpage hydrologique — cas A : couche GPKG 'sous_bassins' ;
    # cas B : génération Voronoï (comportement historique inchangé).
    sb_trace: Dict[str, Any]
    if sb_couche is not None:
        sb_gdf, _avert_couche = sb_couche
        _ids_regards = ids_noeuds_reseau(regards)
        sb_gdf, _avert_bassin, _comptes = filtrer_sur_bassin(
            sb_gdf, _ids_regards | {str(n) for n in (outfall_code, target_ex_id) if n},
            _ids_regards)
        signaler_etape(
            f"Sous-bassins versants (couche GPKG) : {nombre_fr(len(sb_gdf))} polygones importés "
            f"retenus pour {nombre_fr(len(regards))} regards…", 73)
        sb_gdf, sb_trace = completer_et_tracer_gpkg(
            sb_gdf, gh_local, active_imperv, source_imperv, hydro_provenance,
            _avert_couche + _avert_bassin, _comptes)
    else:
        signaler_etape(
            f"Sous-bassins versants (Voronoï) : {nombre_fr(len(regards))} regards et "
            f"{nombre_fr(len(canalisations))} conduites retenus pour le modèle (bassin et zone tampon)…", 73)
        # Même mécanisme que la carte (/network/subcatchments) : Voronoï
        # générés sur le réseau complet puis sélectionnés pour le bassin,
        # pour que les cellules ne changent pas de forme selon le périmètre.
        sb_gdf, _sans_cellule = selectionner_voronoi_bassin(generer_sous_bassins_voronoi(
            gpkg_path, regards_complets, canalisations_completes, gh_local), regards)
        _avert_voronoi = []
        if _sans_cellule:
            # Regards absents du réseau complet (exutoire isolé reconstitué) :
            # cellules générées sur le seul bassin, signalées.
            _avert_voronoi.append(
                f"{len(_sans_cellule)} regard(s) du bassin absent(s) du réseau complet : "
                "cellules Voronoï générées sur le seul bassin pour ces regards.")
            _complement, _ = selectionner_voronoi_bassin(generer_sous_bassins_voronoi(
                gpkg_path, regards, canalisations, gh_local),
                regards[[cle_regard_voronoi(i, r) in _sans_cellule for i, r in regards.iterrows()]])
            sb_gdf = pd.concat([sb_gdf, _complement], ignore_index=True)

        sb_trace = {"source": SOURCE_VORONOI, "couche": None,
                    "provenance": provenance_voronoi(gh_local, source_imperv, hydro_provenance),
                    "avertissements": _avert_voronoi}

    # P2-15 — imperméabilisation par occupation du sol : recouvrement
    # surfacique des sous-bassins avec la couche auxiliaire. Le % imperv
    # est réécrit par sous-bassin ; les replis sur la valeur par défaut
    # sont tracés dans meta["occupation_sol"].
    occupation_meta = None
    if occupation_sol and not sb_gdf.empty:
        try:
            from src.domain.occupation_sol import calculer_imperv_sous_bassins
            _chemin = occupation_sol.get("chemin")
            if _chemin:
                _occ_gdf = gpd.read_file(_chemin, layer="data")
                _col = occupation_sol.get("colonne_occupation")
                _defaut = float(occupation_sol.get("defaut_pct") or active_imperv)
                _imperv_map, occupation_meta = calculer_imperv_sous_bassins(
                    sb_gdf, _occ_gdf, _col or "", _defaut)
                if _imperv_map:
                    sb_gdf = sb_gdf.copy()
                    sb_gdf["imperv_pct"] = sb_gdf["subcatchment_id"].map(
                        _imperv_map).fillna(_defaut)
                    occupation_meta.update({
                        "layer_id": occupation_sol.get("layer_id"),
                        "layer_nom": occupation_sol.get("nom"),
                        "colonne": _col,
                        "defaut_pct": _defaut,
                    })
        except Exception as e_occ:
            logger.warning("[assemblage_inp] occupation_sol impossible : %s", e_occ)
            occupation_meta = {"statut": "erreur", "raison": str(e_occ)}

    # P2-16 — pente des sous-bassins depuis le MNT : ajustement de plan
    # par polygone sur la grille IDW des points cotés. Repli sur
    # `pente_sous_bassin_pct` (déjà injectée par sous-bassin à la
    # génération) tracé dans meta["pente_mnt"].
    pente_mnt_meta = None
    if pente_mnt and not sb_gdf.empty:
        try:
            from src.domain.pente_mnt import calculer_pentes_sous_bassins
            _grille = pente_mnt.get("grid_path")
            if _grille:
                _defaut_pente = float(
                    pente_mnt.get("defaut_pct")
                    or hp.get("pente_sous_bassin_pct") or 0.5)
                _pentes, pente_mnt_meta = calculer_pentes_sous_bassins(
                    sb_gdf, _grille, _defaut_pente)
                if _pentes:
                    sb_gdf = sb_gdf.copy()
                    sb_gdf["slope_pct"] = sb_gdf["subcatchment_id"].map(
                        _pentes).fillna(_defaut_pente)
                    pente_mnt_meta.update({
                        "layer_id": pente_mnt.get("layer_id"),
                        "layer_nom": pente_mnt.get("nom"),
                        "defaut_pct": _defaut_pente,
                    })
        except Exception as e_pente:
            logger.warning("[assemblage_inp] pente_mnt impossible : %s", e_pente)
            pente_mnt_meta = {"statut": "erreur", "raison": str(e_pente)}

    swmm_sec = gh_local.formater_sections_swmm(sb_gdf, rain_gage_name="RG1")

    # Conventions auto-découvertes du GPKG (alias par noyau + snap ajusté),
    # partagées avec le graphe de bassins et l'audit qualité.
    conventions_inp = None
    try:
        from src.domain.topologie.decouverte_conventions import obtenir_conventions
        conventions_inp = obtenir_conventions(gpkg_path)
    except Exception:
        conventions_inp = None

    # Génération des sections
    signaler_etape("Écriture du modèle SWMM (.inp) : cotes, sections, pluie de projet…", 76)
    lines, meta = generer_lignes_sections_inp(
        regards=regards,
        canalisations=canalisations,
        rejets=rejets,
        sb_gdf=sb_gdf,
        swmm_sec=swmm_sec,
        scen=scen,
        duree_sim=duree_sim,
        pas_routage_sec=pas_routage_sec,
        pente_moyenne_pct=pente_moyenne_pct,
        outfall_code=outfall_code,
        target_ex_id=target_ex_id,
        exutoires_map=exutoires_map,
        clean_target_nodes=clean_target_nodes,
        raccordements_orphelins=raccordements_orphelins,
        intensite_max_mmh=intensite_max_mmh,
        active_imperv=active_imperv,
        typ_nom=typ_nom,
        typologie_sol=typologie_sol,
        st_id=st_id,
        scenario_key=scenario_key,
        cluster_id=cluster_id,
        bassin_nom=bassin_nom,
        buf_actuel=buf_actuel,
        apports_dwf=apports_dwf,
        elevations_terrain=elevations_terrain,
        altimetrie_meta=altimetrie_meta,
        cotes_validations=cotes_validations,
        stations_relevage=stations_relevage,
        ouvrages_speciaux=ouvrages_speciaux,
        gpkg_counts=gpkg_counts,
        conventions=conventions_inp,
        etat_reseau=etat_reseau,
    )

    # P2-14 — traçabilité hydrologique : paramètres effectifs + provenance
    # (« requete » | « projet » | « defaut ») pour le rapport et l'UI.
    if hp or hydro_provenance or occupation_meta or pente_mnt_meta:
        meta = dict(meta or {})
        meta["hydro_params"] = dict(hp)
        if hydro_provenance:
            meta["hydro_provenance"] = dict(hydro_provenance)
        if occupation_meta:
            meta["occupation_sol"] = occupation_meta
        if pente_mnt_meta:
            meta["pente_mnt"] = pente_mnt_meta

    meta = tracer_sous_bassins(meta, sb_gdf, sb_trace, occupation_meta, pente_mnt_meta)

    contenu_inp = "\n".join(lines)
    contenu_inp = _assainir_topologie_swmm(contenu_inp)
    if sb_trace["source"] == SOURCE_GPKG:
        verifier_exutoires_dans_inp(contenu_inp)
    return contenu_inp, meta, regards, canalisations

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-27
Date de modification : 2026-12-15
Objet : Execution native SWMM (/simulations/run) et dernier resultat (/latest) (extrait de api/routes/simulations.py)
================================================================================
"""

import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


from api.core.modules_souscrits import require_module
from api.core.security import TenantContext, get_tenant_context, require_role
from api.database import get_db

router = APIRouter(prefix="/simulations")

from api.routes.simulations_contexte import (
    _gpkg_demo_autorise,
    _identite_bassin_du_cache,
    _mode_demo_reseau,
    _org_id_requete,
    _signaler_mismatch_version_gpkg,
)

# P2-24 — le schéma de requête vit dans api/schemas_simulation.py
# (limite 600 lignes) ; ré-exporté ici pour compatibilité des imports.
from api.schemas_simulation import SimulationRunRequest  # noqa: F401
from api.services.bassin_reference import resoudre_bassin
from api.services.garde_fou_restauration import synchroniser_verdict_restaure as _maj_verdict_restaure
from api.services.simulation_cache_service import get_cache_simulation_file as _fichier_cache_sim
from api.services.simulation_service import (
    ContexteProjetIntrouvable,
    ContexteSimulationIntrouvable,
    ProjetAmbigu,
    _resoudre_projet_pour_simulation,
    resoudre_simulation_courante,
)
from api.services.simulation_service import (
    charger_cache_simulation as _charger_cache_simulation,
)
from api.services.simulation_service import (
    charger_derniere_simulation_disque_ou_db as _charger_derniere_simulation_disque_ou_db,
)
from api.services.simulation_service import (
    charger_resultat_simulation as _charger_resultat_simulation,
)
from api.services.simulation_service import (
    construire_reponse_simulation as _construire_reponse_simulation,
)
from api.services.simulation_service import (
    est_simulation_valide as _est_simulation_valide,
)
from api.services.simulation_service import (
    executer_moteur_swmm as _executer_moteur_swmm,
)
from api.services.simulation_service import (
    generer_cle_cache_simulation as _generer_cle_cache_simulation,
)
from api.services.simulation_service import (
    resoudre_contexte_projet as _resoudre_contexte_projet,
)
from api.services.simulation_service import (
    resoudre_gpkg_effectif_pour_projet as _resoudre_gpkg_effectif_pour_projet,
)
from api.services.simulation_service import (
    sauvegarder_simulation as _sauvegarder_simulation,
)


@router.post("/run", dependencies=[Depends(require_module("C"))])
def run_native_swmm_simulation(
    payload: SimulationRunRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_role("engineer")),
):
    """
    Exécute la simulation hydrodynamique EPA SWMM 5.2 native pour le réseau actif.
    Sauvegarde systématiquement les résultats sur disque et en base de données.
    Implémente un cache intelligent : si aucun paramètre de simulation n'a changé
    et que le recalcul n'est pas forcé, restaure instantanément la simulation sauvegardée.

    LOT P0.1 — authentification stricte, organisation et projet résolus
    explicitement dans le périmètre du tenant (jamais de repli global).

    LOT P1-38 — par défaut la route est ASYNCHRONE : 202 + job_id, le
    moteur SWMM tourne dans le worker Celery. Le chemin synchrone
    historique reste disponible derrière `SIM_SYNC_FOR_TESTS` (tests).
    """
    from config.settings import env as _env
    if _env("SIM_SYNC_FOR_TESTS").lower() not in ("1", "true", "yes"):
        from api.routes.simulations_run_async import lancer_run_async
        return lancer_run_async(payload, db, tenant)

    # 1. Résolution du projet et du GeoPackage via le service métier unique
    org_id = _org_id_requete(tenant)
    try:
        contexte = _resoudre_contexte_projet(
            db, org_id,
            project_id=payload.project_id,
            autoriser_demo=_mode_demo_reseau())
    except ProjetAmbigu as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (ContexteProjetIntrouvable, ContexteSimulationIntrouvable):
        raise HTTPException(status_code=404, detail="Réseau hydraulique introuvable pour ce projet.")

    gpkg_path = contexte.gpkg_path
    proj = contexte.project
    project_name = contexte.project_name

    # Quota mensuel plan (P0-09) : /run exécute le moteur en synchrone sans
    # créer de Job — sans ce contrôle, le quota serait contournable.
    from api.core.quotas import check_simulations_per_month_quota
    autorise, motif_quota = check_simulations_per_month_quota(db, getattr(tenant, "org", None))
    if not autorise:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=motif_quota)

    # Règle d'ingénierie hydraulique : la sectorisation préalable est obligatoire avant simulation
    # Étape 3A : `bassin_ref` est la référence métier prioritaire ; `cluster_id`
    # reste accepté en compatibilité legacy (résolution contextuelle du projet).
    cluster_id_effectif = payload.cluster_id
    bassin_ref_persiste = None
    exutoire_persiste = None
    if payload.bassin_ref:
        resolution = resoudre_bassin(
            db=db,
            network_id=proj.id if proj else None,
            ref=payload.bassin_ref,
            gpkg_path=gpkg_path,
        )
        if resolution.statut in ("AMBIGU", "NON_TROUVE"):
            raise HTTPException(
                status_code=422,
                detail=f"Bassin non résolu ({resolution.statut}) : {resolution.detail}"
            )
        if resolution.cluster_id_moteur is not None:
            cluster_id_effectif = resolution.cluster_id_moteur
        bassin_ref_persiste = resolution.bassin_ref or payload.bassin_ref
        exutoire_persiste = resolution.exutoire_noeud
        logger.info(
            "Bassin résolu : ref=%s -> statut=%s source=%s cluster_id=%s",
            payload.bassin_ref, resolution.statut, resolution.source, cluster_id_effectif,
        )
    elif payload.cluster_id is None:
        raise HTTPException(
            status_code=400,
            detail="Règle hydraulique d'ingénierie : La sectorisation préalable en bassins versants d'exutoires est obligatoire avant la simulation SWMM. Veuillez sélectionner un bassin versant à simuler."
        )

    # Garde-fou d'ingénierie hydraulique : un ouvrage isolé sans réseau collecteur ne peut pas être simulé
    identite_bassin = _identite_bassin_du_cache(gpkg_path, cluster_id_effectif)
    if identite_bassin and identite_bassin.get("est_isole"):
        nom_b = identite_bassin.get("nom") or cluster_id_effectif
        raise HTTPException(
            status_code=422,
            detail=f"Le bassin demandé ({nom_b}) est un ouvrage isolé sans réseau collecteur amont. Les simulations dynamiques SWMM 5.2 sont inapplicables."
        )

    # 1bis. LOT P1.3/P1.4 — résolution des apports DWF actifs du projet dans
    #    le périmètre org/projet (proj=None en mode démo → aucun apport),
    #    puis VALIDATION STRICTE contre la version exacte du GPKG résolue
    #    ci-dessus : tout apport non réconcilié → 422 avant cache et moteur.
    #    Leur empreinte entre dans la clé de cache.
    from api.services.apports_dwf_service import (
        ApportsDwfIncompatiblesError,
        preparer_apports_pour_simulation,
    )
    try:
        apports_dwf, info_cache_dwf = preparer_apports_pour_simulation(
            db, proj, dwf_actif=payload.dwf_actif,
            version_meta=contexte.version_meta, gpkg_path=gpkg_path,
            dwf_compatibles_seulement=bool(payload.dwf_compatibles_seulement),
            user_id=getattr(getattr(tenant, "actor", None), "id", None),
            cluster_id=payload.cluster_id)
    except ApportsDwfIncompatiblesError as e:
        raise HTTPException(status_code=422, detail={
            "message": str(e),
            "apports_incompatibles": e.details,
        })

    # 1ter. Option C (docs/SHP.md §7bis) — altimétrie terrain IDW : opt-in
    #    explicite. Résolution des cotes radier AVANT le hash (la couche
    #    entre dans l'empreinte) ; refus 422 explicite si artefact absent,
    #    périmé ou couverture < 95 % — jamais de repli silencieux sur le
    #    datum synthétique quand l'utilisateur a demandé le mode terrain.
    altimetrie_elevations = None
    altimetrie_meta = None
    if payload.altimetrie_terrain:
        if proj is None:
            raise HTTPException(
                status_code=422,
                detail="Mode altimétrie terrain indisponible : aucun projet résolu.")
        from api.services import aux_altimetrie_service as _alt
        _alt_res = _alt.resoudre_elevations_terrain_pour_simulation(
            db, org_id, proj.id, layer_id=payload.altimetrie_layer_id)
        if _alt_res.get("statut") != "ok":
            raise HTTPException(status_code=422, detail={
                "message": f"Altimétrie terrain refusée : {_alt_res.get('raison')}",
                "statut_altimetrie": _alt_res.get("statut"),
            })
        altimetrie_elevations = _alt_res["elevations"]
        altimetrie_meta = _alt_res["meta"]
        logger.info(
            "Altimétrie terrain activée : couche=%s cotes=%s estimées=%s",
            altimetrie_meta.get("layer_nom"), altimetrie_meta.get("nb_cotes"),
            altimetrie_meta.get("nb_profondeurs_estimees"))

    # 1quinquies→1septies. P2-14/15/16 — options avancées : paramètres
    #    hydrologiques (requête > projet > défauts), imperméabilisation
    #    par occupation du sol, pente des sous-bassins depuis le MNT.
    #    Résolution AVANT l'empreinte de cache : chaque option entre
    #    dans le hash ; une option demandée sans source → 422.
    from api.services.simulation_options_service import (
        OptionsSimulationRefusees,
        resoudre_options_avancees,
    )
    try:
        _options = resoudre_options_avancees(db, org_id, proj, payload)
    except OptionsSimulationRefusees as _e:
        raise HTTPException(status_code=_e.status_code, detail=_e.detail)
    hydro_params_eff = _options["hydro_params"]
    hydro_provenance = _options["hydro_provenance"]
    occupation_sol_params = _options["occupation_sol"]
    pente_mnt_params = _options["pente_mnt"]

    # 2. Empreinte canonique (hash) des paramètres de simulation.
    #    LOT P1.4.1 — le sha256 de la version résolue (déjà calculé à
    #    l'étape 1, frais et vérifié) sert d'identité de contenu pour le
    #    cache : un seul hash par requête, valeur strictement identique.
    _sha_gpkg_connu = (contexte.version_meta or {}).get("sha256")
    _extra_cache = dict(info_cache_dwf or {})
    if hydro_params_eff is not None:
        _extra_cache["hydro_params"] = hydro_params_eff
    if occupation_sol_params is not None:
        _extra_cache["occupation_sol"] = {
            "layer_id": occupation_sol_params.get("layer_id"),
            "colonne": occupation_sol_params.get("colonne_occupation"),
        }
    if pente_mnt_params is not None:
        _extra_cache["pente_mnt"] = {
            "layer_id": pente_mnt_params.get("layer_id"),
            "grid": pente_mnt_params.get("grid_path"),
        }
    # P2-44 — couches de la simulation (configuration qui fait foi, sinon
    # historique ; 409 si inutilisable) ; un mappage = une clé de cache.
    from api.services.couches_operation import couches_transmises, resolution_ou_409
    _couches, _couches_info = resolution_ou_409(db, proj, gpkg_path, "simulation") if proj else (None, {})
    if _couches is not None:
        _extra_cache["couches"] = _couches.empreinte
    param_hash, params_dict = _generer_cle_cache_simulation(
        gpkg_path, payload, extra_params=_extra_cache,
        gpkg_sha256=_sha_gpkg_connu)

    # 3. Vérification du cache intelligent (Idempotence & Restauration)
    if not payload.force_recalculate:
        cached_resultat = _charger_cache_simulation(
            gpkg_path, cluster_id_effectif, param_hash,
            gpkg_sha256=_sha_gpkg_connu)
        # 3D.6 — un fichier de cache estampillé pour un AUTRE projet/org
        # n'est jamais servi : traité comme un miss (recalcul propre).
        if cached_resultat and proj is not None:
            from api.services.simulation_service import _resultatdeclare_projet
            if not _resultatdeclare_projet(cached_resultat, proj):
                logger.warning(
                    "Cache simulation ignoré : propriété différente (cluster %s)",
                    cluster_id_effectif)
                cached_resultat = None
        if cached_resultat and proj is not None:
            _maj_verdict_restaure(db, proj, cached_resultat, cache_file=_fichier_cache_sim(
                gpkg_path, cluster_id_effectif, param_hash, _sha_gpkg_connu))
        if cached_resultat:
            cached_resultat["source_gpkg"] = str(gpkg_path.resolve())
            cached_resultat["project_name"] = project_name or gpkg_path.stem
            logger.info("Simulation SWMM restaurée depuis la sauvegarde (cluster %s, hash %s)", cluster_id_effectif, param_hash)
            return _construire_reponse_simulation(cached_resultat, cached=True)

    # 3bis. Déduplication métier : le fichier cache peut avoir été purgé
    # alors qu'une simulation 'completed' identique existe en base
    # (result.json / ResultStore). La même empreinte param_hash pour le
    # même cluster effectif = mêmes entrures → restituer le résultat
    # persisté au lieu de recalculer et de créer un doublon d'historique.
    # Le param_hash inclut payload.cluster_id (souvent None) et non le
    # cluster résolu : le match exige donc AUSSI summary_kpis.cluster_id
    # (= cluster_id_effectif) et respecte bassin_ref/exutoire_noeud pour
    # les bassins réattribués après une nouvelle sectorisation.
    if proj is not None and not payload.force_recalculate and cluster_id_effectif is not None:
        try:
            from api.models import Simulation as _SimDedup
            _cands = (db.query(_SimDedup)
                      .filter(_SimDedup.project_id == proj.id,
                              _SimDedup.status == "completed")
                      .order_by(_SimDedup.created_at.desc(), _SimDedup.id.desc())
                      .limit(80).all())
            for _s in _cands:
                _k = _s.summary_kpis or {}
                if _k.get("param_hash") != param_hash:
                    continue
                if str(_k.get("cluster_id")) != str(cluster_id_effectif):
                    continue
                if (bassin_ref_persiste and _s.bassin_ref
                        and str(_s.bassin_ref) != str(bassin_ref_persiste)):
                    continue
                if (exutoire_persiste and _s.exutoire_noeud
                        and str(_s.exutoire_noeud) != str(exutoire_persiste)):
                    continue
                _data = _charger_resultat_simulation(_s)
                if _data and _est_simulation_valide(_data):
                    _maj_verdict_restaure(db, proj, _data, sim=_s)
                    _data["source_gpkg"] = str(gpkg_path.resolve())
                    _data["project_name"] = project_name or gpkg_path.stem
                    logger.info(
                        "Simulation existante réutilisée (hash %s, sim %s) — aucun recalcul",
                        param_hash, _s.id)
                    try:
                        _ident_nom = (_identite_bassin_du_cache(gpkg_path, str(payload.bassin_ref or payload.cluster_id or cluster_id_effectif)) or {}).get("nom")
                        if _ident_nom and not str(_ident_nom).strip().isdigit():
                            _meta_c = _data.setdefault("meta", {})
                            _cur_c = str(_meta_c.get("bassin_nom") or _meta_c.get("cluster_nom") or "").strip()
                            if not _cur_c or _cur_c.isdigit() or _cur_c == str(exutoire_persiste or "").strip():
                                _meta_c["bassin_nom"] = _ident_nom
                                _meta_c["cluster_nom"] = _ident_nom
                    except Exception:
                        pass
                    return _construire_reponse_simulation(
                        _data, cached=True, simulation_id=_s.id)
        except Exception as _dedup_err:
            logger.warning("Déduplication param_hash impossible : %s", _dedup_err)

    # 4. Exécution via le service métier : scénario BMS + MoteurSWMM (PySWMM) + correction pic
    try:
        params_exec = payload.model_dump()
        params_exec["cluster_id"] = cluster_id_effectif
        params_exec["apports_dwf"] = apports_dwf
        if hydro_params_eff is not None:
            params_exec["hydro_params"] = hydro_params_eff
            params_exec["hydro_provenance"] = hydro_provenance
        if occupation_sol_params is not None:
            params_exec["occupation_sol"] = occupation_sol_params
        if pente_mnt_params is not None:
            params_exec["pente_mnt"] = pente_mnt_params
        if altimetrie_elevations is not None:
            params_exec["altimetrie_elevations"] = altimetrie_elevations
            params_exec["altimetrie_meta"] = altimetrie_meta
        # Cotes nodales certifiées par l'hydraulicien
        try:
            from api.services.cotes_suspectes_service import obtenir_map_validations_projet
            vmap = obtenir_map_validations_projet(db, proj.id, org_id)
            cotes_validees_dict = {
                nid: ent["profondeur"]["valeur_validee"]
                for nid, ent in vmap.items()
                if "profondeur" in ent and ent["profondeur"].get("statut") == "valide"
                and ent["profondeur"].get("valeur_validee") is not None
            }
            if cotes_validees_dict:
                params_exec["cotes_validations"] = cotes_validees_dict
        except Exception as e_vmap:
            logger.warning("Erreur chargement cotes validées pour simulation: %s", e_vmap)
        params_exec["couches"] = couches_transmises(_couches)
        resultat = _executer_moteur_swmm(
            gpkg_path, params_exec, execution_mode="sync",
            garde_fou_config=getattr(proj, "garde_fou_config", None))
        resultat["source_gpkg"] = str(gpkg_path.resolve())
        resultat["project_name"] = project_name or gpkg_path.stem
        resultat["param_hash"] = param_hash
        resultat.setdefault("meta", {})["couches"] = {**_couches_info, "empreinte": _couches.empreinte if _couches else None}
        try:
            _ident_nom = (_identite_bassin_du_cache(gpkg_path, str(payload.bassin_ref or payload.cluster_id or cluster_id_effectif)) or {}).get("nom")
            if _ident_nom and not str(_ident_nom).strip().isdigit():
                _meta_res = resultat.setdefault("meta", {})
                _cur_nom_res = str(_meta_res.get("bassin_nom") or _meta_res.get("cluster_nom") or "").strip()
                if not _cur_nom_res or _cur_nom_res.isdigit() or _cur_nom_res == str(exutoire_persiste or "").strip():
                    _meta_res["bassin_nom"] = _ident_nom
                    _meta_res["cluster_nom"] = _ident_nom
        except Exception:
            pass

        # Étape 3B : traçabilité de la version GPKG capturée + cohérence bassin
        vmeta = contexte.version_meta or {}
        if vmeta:
            prov = resultat.setdefault("provenance", {})
            prov["gpkg_version_id"] = vmeta.get("version_id")
            prov["gpkg_sha256"] = vmeta.get("sha256")
            prov["gpkg_storage_kind"] = vmeta.get("storage_kind")
        if info_cache_dwf.get("apports_dwf_ignores"):
            prov = resultat.setdefault("provenance", {})
            prov_dwf = prov.setdefault("apports_dwf", {})
            existing_ignores = prov_dwf.get("ignores", [])
            prov_dwf["ignores"] = existing_ignores + [
                ig for ig in info_cache_dwf["apports_dwf_ignores"]
                if ig.get("id") not in {e.get("id") for e in existing_ignores}
            ]
        if altimetrie_meta is not None:
            prov = resultat.setdefault("provenance", {})
            prov["altimetrie"] = {
                "mode": "terrain_idw",
                **altimetrie_meta,
                # La provenance doit rester visible : ces cotes sont des
                # estimations IDW − profondeur, pas des mesures radier.
                "nature": "estimee_interpolation_idw",
            }
            if exutoire_persiste:
                from api.services.gpkg_versions import exutoire_present_dans_gpkg
                prov["coherence"] = {
                    "exutoire_noeud": exutoire_persiste,
                    "exutoire_present_dans_version": exutoire_present_dans_gpkg(
                        gpkg_path, exutoire_persiste),
                    "bassin_ref": bassin_ref_persiste,
                }

        # 5. Persistance sur disque et en base de données SQLite
        _sauvegarder_simulation(
            db=db,
            gpkg_path=gpkg_path,
            cluster_id=cluster_id_effectif,
            param_hash=param_hash,
            params_dict=params_dict,
            resultat=resultat,
            proj=proj,
            tenant=tenant,
            version_meta=contexte.version_meta,
            bassin_ref=bassin_ref_persiste,
            exutoire_noeud=exutoire_persiste,
        )

        return _construire_reponse_simulation(resultat, cached=False)
    except ValueError as ve:
        logger.warning("Arrêt de la simulation SWMM (altimétrie requise) : %s", ve)
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.exception("Erreur lors de l'exécution de la simulation SWMM : %s", e)
        raise HTTPException(status_code=500, detail=f"Erreur d'exécution SWMM 5.2 : {str(e)}")

@router.get("/latest")
def get_latest_simulation(
    snapshot: Optional[str] = None,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context)
):
    """
    Retourne les résultats et cartographies thématiques de la dernière simulation exécutée
    pour le réseau actif. Si la mémoire est vide (ex: redémarrage serveur), charge automatiquement
    la dernière simulation sauvegardée sur disque ou en base de données.

    Étape 3D.3/3D.5 — la simulation est résolue par contexte
    organisation/projet via `resoudre_simulation_courante` (DB d'abord).
    La globale `_DERNIERE_SIMULATION` a été supprimée (3D.5).
    """
    from api.services.gpkg_versions import (
        GpkgSimulationError,
        resoudre_gpkg_pour_simulation,
    )

    org_id = _org_id_requete(tenant)

    # Vue archive : `snapshot` = gpkg_version_id ou sha256 d'une version
    # archivée du projet. On sert la dernière simulation DE CE snapshot —
    # jamais la « dernière » globale qui appartient à une autre version
    # réseau (ce serait réintroduire le mélange carte/résultats).
    if snapshot and str(snapshot).strip():
        from sqlalchemy import or_

        from api.models import Simulation
        from api.services.gpkg_versions import GpkgSimulationError, resoudre_snapshot_pour_lecture
        from api.services.simulation_service import (
            ContexteSimulation,
            charger_resultat_simulation,
            est_simulation_valide,
        )
        try:
            proj_snap = _resoudre_projet_pour_simulation(db, org_id, None)
        except ProjetAmbigu as _e:
            raise HTTPException(status_code=409, detail=str(_e))
        except ContexteSimulationIntrouvable:
            raise HTTPException(status_code=404, detail="Ressource introuvable")
        try:
            snap_ctx = resoudre_snapshot_pour_lecture(db, proj_snap, snapshot)
        except GpkgSimulationError:
            raise HTTPException(status_code=404, detail="Ressource introuvable")

        q = db.query(Simulation).filter(
            Simulation.project_id == proj_snap.id,
            Simulation.status == "completed",
        )
        if org_id:
            q = q.filter(Simulation.org_id == org_id)
        vid_snap = snap_ctx.get("version_id")
        sha_snap = snap_ctx.get("sha256")
        clauses = []
        if vid_snap:
            clauses.append(Simulation.gpkg_version_id == vid_snap)
        if sha_snap:
            clauses.append(Simulation.gpkg_sha256 == sha_snap)
        if clauses:
            q = q.filter(or_(*clauses))
        sim_snap = q.order_by(
            Simulation.created_at.desc(), Simulation.id.desc()).first()
        if sim_snap is None:
            return {"status": "none",
                    "message": "Aucune simulation enregistrée pour ce snapshot réseau."}
        data_snap = charger_resultat_simulation(sim_snap)
        if not data_snap or not est_simulation_valide(data_snap):
            return {"status": "none",
                    "message": "Résultat de simulation indisponible pour ce snapshot."}
        ctx_snap = ContexteSimulation(
            simulation=sim_snap, project=proj_snap, data=data_snap,
            resolution="snapshot")
        try:
            gpkg_snap, vmeta_snap = resoudre_gpkg_pour_simulation(
                db, proj_snap, data_snap)
        except GpkgSimulationError as e:
            raise HTTPException(status_code=409, detail=str(e))
        ctx_snap.gpkg_path = gpkg_snap
        ctx_snap.meta_version = vmeta_snap
        if gpkg_snap is not None:
            data_snap["source_gpkg"] = str(gpkg_snap.resolve())
            data_snap["project_name"] = (
                proj_snap.name or data_snap.get("project_name")
                or gpkg_snap.stem)
        else:
            data_snap["project_name"] = (
                proj_snap.name or data_snap.get("project_name"))
        _signaler_mismatch_version_gpkg(data_snap, ctx_snap, proj_snap)
        return _construire_reponse_simulation(
            data_snap, cached=True, simulation_id=sim_snap.id)

    ctx = None
    try:
        ctx = resoudre_simulation_courante(db, org_id=org_id, resoudre_gpkg=True)
    except ProjetAmbigu as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ContexteSimulationIntrouvable:
        ctx = None
    except GpkgSimulationError as e:
        raise HTTPException(status_code=409, detail=str(e))

    data = ctx.data if ctx else None
    proj = ctx.project if ctx else None
    gpkg_sim = ctx.gpkg_path if ctx else None
    project_name = proj.name if proj else None

    # Repli legacy : simulation sans ligne DB (ancien cache disque), borné
    # au projet résolu de façon non ambiguë.
    if data is None:
        if proj is None:
            try:
                proj = _resoudre_projet_pour_simulation(db, org_id, None)
            except (ContexteSimulationIntrouvable, ProjetAmbigu):
                proj = None
        gpkg_eff = _resoudre_gpkg_effectif_pour_projet(db, proj)
        if gpkg_eff is None:
            gpkg_eff = _gpkg_demo_autorise()
        # 3D.6 — sans projet vérifiable, aucun résultat legacy n'est servi.
        if proj is not None and gpkg_eff and gpkg_eff.exists():
            restored = _charger_derniere_simulation_disque_ou_db(gpkg_eff, db, proj)
            if restored and _est_simulation_valide(restored):
                try:
                    gpkg_rest, _vmeta = resoudre_gpkg_pour_simulation(db, proj, restored)
                except GpkgSimulationError as e:
                    raise HTTPException(status_code=409, detail=str(e))
                data = restored
                gpkg_sim = gpkg_rest if gpkg_rest is not None else gpkg_eff
                if project_name is None and proj is not None:
                    project_name = proj.name

    if data is None:
        return {"status": "none", "message": "Aucune simulation enregistrée pour ce réseau."}

    if gpkg_sim is None:
        gpkg_sim = _resoudre_gpkg_effectif_pour_projet(db, proj)
    if gpkg_sim is None:
        src = data.get("source_gpkg")
        if src and Path(src).exists():
            gpkg_sim = Path(src)
    if gpkg_sim is None:
        gpkg_sim = _gpkg_demo_autorise()

    if gpkg_sim is not None:
        data["source_gpkg"] = str(gpkg_sim.resolve())
        data["project_name"] = project_name or data.get("project_name") or gpkg_sim.stem
    else:
        data["project_name"] = project_name or data.get("project_name")

    _signaler_mismatch_version_gpkg(data, ctx, proj)
    return _construire_reponse_simulation(
        data, cached=True,
        simulation_id=(ctx.simulation.id if ctx is not None and ctx.simulation is not None else None))

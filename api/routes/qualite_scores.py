"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-27
Date de modification : 2026-12-15
Objet : Endpoints scores/statistiques qualite, validation incrementale, export CSV et etat du cache (extraits de routes/qualite.py ; P2-32 : verdict partage avec regards isolés).
================================================================================
"""

import asyncio
import csv
import json
import logging
import os
from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session
from src.domain.qualite_regards_isoles import (
    DIMENSIONS_VERDICT,
    calculer_verdict_qualite,
    pire_score_dimensions,
)

from api.core.security import TenantContext, require_role
from api.database import get_db
from api.services.couches_operation import couches_qualite
from api.services.qualite_cache_service import (
    _appliquer_statuts_anomalies,
    _cache_qualite,
    _charger_cache_disque,
    _empreinte_couches_aux,
    _projet_et_version,
    get_active_project_and_gpkg,
    rapport_en_cache_pour,
    reinitialiser_cache_qualite,
)
from api.services.qualite_config_service import config_effective as config_qualite_effective
from api.services.qualite_config_service import config_pour_contexte, empreinte_config

router = APIRouter(prefix="/qualite", tags=["Qualité réseau — Scores & exports"])

logger = logging.getLogger(__name__)

# Cache résultat /scores-bassins et /resume : le calcul parcourt les
# ancêtres de ~150 exutoires sur le graphe (~1 s sur 10 000 arêtes) —
# on le sert tel quel tant que ni le réseau, ni les bassins, ni les
# statuts d'anomalies n'ont changé.
_CACHE_SCORES_BASSINS = {"cle": None, "data": None}


@router.get("/scores", response_model=Dict[str, Any])
async def get_scores_qualite(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Récupère les scores de qualité calculés.
    """
    global _cache_qualite

    gpkg_target, project_name = get_active_project_and_gpkg(db, ctx)
    # P0-19 : sans réseau actif pour CETTE organisation, 404 — jamais le
    # rapport en cache d'une autre organisation.
    if not gpkg_target or not gpkg_target.exists():
        raise HTTPException(
            status_code=404,
            detail="Aucun score de qualité disponible."
        )
    couches, emp_couches = couches_qualite(db, ctx.org_id, gpkg_target)  # P2-44 M5b
    rapport = rapport_en_cache_pour(gpkg_target, emp_couches)
    if rapport is None:
        _proj_q, cfg_q = config_pour_contexte(db, ctx)
        from api.routes.clusters import executer_audit_qualite
        rapport = await asyncio.to_thread(
            executer_audit_qualite, gpkg_target, project_name, None, cfg_q, couches)
        _cache_qualite["rapport"] = rapport
        _cache_qualite["timestamp"] = datetime.now().timestamp()
        _cache_qualite["gpkg_path"] = str(gpkg_target)

    return rapport["scores_qualite"]


@router.get("/statistiques", response_model=Dict[str, Any])
async def get_statistiques_reseau(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Récupère les statistiques globales du réseau.
    """
    global _cache_qualite

    gpkg_target, project_name = get_active_project_and_gpkg(db, ctx)
    # P0-19 : sans réseau actif pour CETTE organisation, 404 — jamais le
    # rapport en cache d'une autre organisation.
    if not gpkg_target or not gpkg_target.exists():
        raise HTTPException(
            status_code=404,
            detail="Aucune statistique disponible."
        )
    couches, emp_couches = couches_qualite(db, ctx.org_id, gpkg_target)  # P2-44 M5b
    rapport = rapport_en_cache_pour(gpkg_target, emp_couches)
    if rapport is None:
        _proj_q, cfg_q = config_pour_contexte(db, ctx)
        from api.routes.clusters import executer_audit_qualite
        rapport = await asyncio.to_thread(
            executer_audit_qualite, gpkg_target, project_name, None, cfg_q, couches)
        _cache_qualite["rapport"] = rapport
        _cache_qualite["timestamp"] = datetime.now().timestamp()
        _cache_qualite["gpkg_path"] = str(gpkg_target)

    return rapport["statistiques_globales"]


@router.post("/valider-incremental", response_model=Dict[str, Any])
def valider_incremental(
    request: Dict[str, Any],
    ctx: TenantContext = Depends(require_role("engineer"))
):
    """Validation incrémentale sur un sous-ensemble de conduites.

    Corps attendu: {"ids_conduites": [1, 2, 3]}
    """
    ids = request.get("ids_conduites")
    if not ids or not isinstance(ids, list):
        raise HTTPException(status_code=400, detail="ids_conduites requis (liste d'entiers)")

    try:
        from src.qualite_reseau import QualiteReseau
        analyseur = QualiteReseau()
        try:
            result = analyseur.valider_incremental([int(i) for i in ids])
            return result
        finally:
            analyseur.fermer_connexion()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur validation incrémentale: {str(e)}")


def _resoudre_rapport_qualite(db: Session, ctx: TenantContext) -> Dict[str, Any]:
    """Retourne le rapport d'audit qualité sans jamais le recalculer :
    cache mémoire puis cache disque (empreintes auxiliaires + config).
    404 si aucun audit n'a jamais été produit pour le réseau courant."""
    global _cache_qualite

    gpkg_target, _project_name = get_active_project_and_gpkg(db, ctx)
    # P0-19 : le cache n'est servi que s'il porte sur le réseau de
    # l'organisation appelante (plus de repli quand gpkg_target est nul).
    rapport_cache = rapport_en_cache_pour(gpkg_target)
    if rapport_cache is not None:
        return rapport_cache

    if gpkg_target is None or not gpkg_target.exists():
        raise HTTPException(
            status_code=404,
            detail="Aucun réseau actif pour lequel un audit qualité existe."
        )

    empreinte_aux = _empreinte_couches_aux(db, ctx)
    _proj_q, cfg_qualite = config_pour_contexte(db, ctx)
    emp_config = empreinte_config(config_qualite_effective(cfg_qualite))
    rapport_disque = _charger_cache_disque(gpkg_target, empreinte_aux, emp_config)
    if rapport_disque is None:
        raise HTTPException(
            status_code=404,
            detail="Aucun audit qualité disponible pour ce réseau. "
                   "Lancez d'abord /qualite/analyse."
        )
    return rapport_disque


def _ids_anomalies_bassin(G, edges) -> set:
    """Identifiants d'anomalies des conduites d'un bassin (format `C_N`).

    Les anomalies du moteur référencent les conduites par `C_<index_gpkg+1>`.
    Le graphe topologique expose `index_gpkg` sur chaque arête (repli sur
    `id` = index pour les graphes en cache antérieurs à l'attribut).
    """
    ids_conduites = set()
    multigraph = G.is_multigraph()
    for edge in edges or ():
        u, v = edge[0], edge[1]
        k = edge[2] if len(edge) > 2 else None
        try:
            data = G.edges[u, v, k] if (multigraph and k is not None) else G.edges[u, v]
        except Exception:
            continue
        idx = data.get("index_gpkg")
        if idx is None:
            idx = data.get("id")
        try:
            ids_conduites.add(f"C_{int(idx) + 1}")
        except (TypeError, ValueError):
            continue
    return ids_conduites


def _exutoire_depuis_geojson_cluster(resultat: Dict[str, Any]):
    """Extrait (exutoire_id, nom, bassin_ref) de la feature bassin_urbain
    du GeoJSON d'un résultat de partitionnement."""
    Features = ((resultat.get("geojson") or {}).get("features") or [])
    for f in Features:
        p = (f.get("properties") or {})
        if p.get("type") == "bassin_urbain":
            return (p.get("exutoire_id"), p.get("nom"),
                    p.get("bassin_ref"))
    return None, None, None


def _sources_bassins(db: Session, ctx: TenantContext, project, gpkg_path,
                     clusters_orm, G) -> list:
    """Construit la liste des bassins à scorer.

    Priorité : cache de partitionnement du GPKG courant
    (`.clusters_cache.json`, content-adressé — toujours aligné sur la
    version active). Repli : lignes ORM `Cluster` du projet (peuvent être
    périmées après un nouvel import → signalées `non_evaluable`).
    """
    from pathlib import Path

    sources = []
    if gpkg_path:
        cache_path = Path(str(gpkg_path)).with_suffix(".clusters_cache.json")
        if cache_path.exists():
            try:
                data = json.loads(cache_path.read_text(encoding="utf-8"))
                resultats = data.get("resultats") or []
                orm_par_exutoire = {}
                for c in clusters_orm:
                    for cle in {str(c.exutoire_noeud or ""),
                                str(c.bassin_ref or "")
                                .removeprefix("exutoire:")}:
                        if cle:
                            orm_par_exutoire.setdefault(cle, c)
                for res in resultats:
                    exutoire_id, nom, bassin_ref = \
                        _exutoire_depuis_geojson_cluster(res)
                    stats = res.get("stats") or {}
                    orm = (orm_par_exutoire.get(str(exutoire_id))
                           if exutoire_id else None)
                    sources.append({
                        "cluster_id": orm.id if orm else None,
                        "bassin_ref": (orm.bassin_ref if orm else bassin_ref),
                        "nom": orm.nom if orm else nom,
                        "exutoire_noeud": exutoire_id,
                        "nb_conduites": (stats.get("nb_conduites")
                                         or (orm.nb_conduites if orm else 0)),
                    })
            except Exception as exc:
                logger.warning("[scores-bassins] cache clusters illisible : %s",
                               exc)

    if not sources:
        for c in clusters_orm:
            sources.append({
                "cluster_id": c.id,
                "bassin_ref": getattr(c, "bassin_ref", None),
                "nom": c.nom,
                "exutoire_noeud": c.exutoire_noeud,
                "nb_conduites": c.nb_conduites or 0,
            })
    return sources


def _calculer_scores_bassins(db: Session, ctx: TenantContext,
                             rapport: Dict[str, Any]) -> Dict[str, Any]:
    """Agrège les anomalies du rapport par bassin (cluster) et calcule les
    scores par dimension avec la même grille de poids que le moteur."""
    from pathlib import Path

    from src.analyse_qualite_gpkg import DIMENSIONS_SCORES
    from src.domain.detecteur_bassins import elements_bassin_depuis_exutoire

    stats = rapport.get("statistiques_globales") or {}
    gpkg_path = stats.get("gpkg_path")
    anomalies = rapport.get("anomalies") or {}
    scores_global = rapport.get("scores_qualite") or {}
    cfg_q = rapport.get("config_qualite") or {}
    poids_sev = cfg_q.get("poids_severite") or {"critique": 4, "majeure": 3,
                                              "mineure": 1, "informatif": 0}
    poids_max = max(1, max(poids_sev.values()))
    altimetrie_dispo = (scores_global.get("altimetrie") or {}).get(
        "score_qualite") is not None

    # Uniquement les bassins du projet actif (jamais ceux d'un autre projet
    # de la même organisation).
    project, version_id = _projet_et_version(db, ctx)
    if project is None:
        return {"date_analyse": rapport.get("date_analyse"),
                "nb_bassins": 0, "score_moyen": 0, "bassins": []}

    # Empreinte d'invalidation : réseau (chemin+mtime), version GPKG,
    # config qualité, définition des bassins (cache clusters) et
    # cycle de vie des anomalies (compteur + dernière mise à jour).
    try:
        gpkg_mtime = Path(gpkg_path).stat().st_mtime if gpkg_path else 0
    except OSError:
        gpkg_mtime = 0
    try:
        clusters_mtime = Path(str(gpkg_path)).with_suffix(
            ".clusters_cache.json").stat().st_mtime if gpkg_path else 0
    except OSError:
        clusters_mtime = 0
    try:
        from sqlalchemy import func as _f

        from api.models_domaine import QualiteAnomalieStatut
        st = db.query(_f.count(QualiteAnomalieStatut.id),
                      _f.max(QualiteAnomalieStatut.updated_at)).filter(
            QualiteAnomalieStatut.project_id == project.id,
            QualiteAnomalieStatut.org_id == ctx.org_id,
        ).one()
        empreinte_statuts = (st[0], str(st[1]))
    except Exception:
        empreinte_statuts = None
    cle_cache = (
        ctx.org_id, str(gpkg_path), gpkg_mtime, version_id,
        rapport.get("_empreinte_config"), clusters_mtime,
        empreinte_statuts,
    )
    if _CACHE_SCORES_BASSINS["cle"] == cle_cache:
        return _CACHE_SCORES_BASSINS["data"]

    from api import crud
    clusters_orm = db.query(crud.Cluster).filter(
        crud.Cluster.org_id == ctx.org_id,
        crud.Cluster.network_id == project.id,
    ).all()

    # Graphe topologique unique (cache content-adressé) — mapping arêtes →
    # indices de conduites pour rattacher chaque anomalie à son bassin.
    G = None
    if gpkg_path:
        try:
            from api.services.couches_operation import graphe_org
            G = graphe_org(db, ctx.org_id, gpkg_path, project=project)
        except Exception as exc:
            logger.warning("[scores-bassins] graphe indisponible : %s", exc)

    # Sources de bassins : EN PRIORITÉ le cache de partitionnement du GPKG
    # courant (content-adressé — toujours aligné sur la version active) ;
    # REPLI sur les lignes ORM Cluster (qui survivent aux versions et peuvent
    # être périmées → signalées `non_evaluable` si l'exutoire ne résout pas).
    sources = _sources_bassins(db, ctx, project, gpkg_path, clusters_orm, G)

    # Aplatir les anomalies actives une seule fois.
    anomalies_actives = []
    for categorie, items in anomalies.items():
        for a in items or []:
            if a.get("statut", "a_traiter") != "a_traiter":
                continue
            anomalies_actives.append((categorie, a))

    def _cle_element(a):
        return str(a.get("id_conduite") or a.get("id_regard")
                   or a.get("id") or a.get("fid") or "")

    # Index par clé d'élément : sans lui, chaque bassin reparcourait les
    # ~10 000 anomalies (157 bassins × 9 500 ≈ 1,5 M comparaisons →
    # ~12 s par appel). On ne consulte plus que les clés du bassin.
    par_cle = {}
    for categorie, a in anomalies_actives:
        cle = _cle_element(a)
        if cle:
            par_cle.setdefault(cle, []).append((categorie, a))

    bassins = []
    for src in sources:
        ids_conduites: set = set()
        noeuds_bassin: set = set()
        nb_elements = 0
        non_evaluable = True

        if G is not None and src.get("exutoire_noeud"):
            noeud = str(src["exutoire_noeud"])
            try:
                import ast
                _eval = ast.literal_eval(noeud)
                if _eval is not None and str(_eval) in G.nodes:
                    noeud = str(_eval)
            except Exception:
                pass
            if noeud in G.nodes:
                # Variante allégée : seules edges/noeuds sont utiles ici
                # (find_cycle + statistiques ≈ 19 s pour 157 exutoires).
                edges, noeuds_trace = elements_bassin_depuis_exutoire(G, noeud)
                noeuds_bassin = {str(n) for n in noeuds_trace}
                ids_conduites = _ids_anomalies_bassin(G, edges)
                nb_elements = len(edges)
                non_evaluable = False

        if not nb_elements:
            nb_elements = int(src.get("nb_conduites") or 0)
        denom = max(1, nb_elements)

        # Rattacher les anomalies via l'index par clé : seules les
        # anomalies des conduites (C_N) ou nœuds du bassin sont
        # candidates — sémantique identique à l'ancien parcours complet.
        bassins_anomalies = []
        for cle in ids_conduites | noeuds_bassin:
            for categorie, a in par_cle.get(cle, ()):
                if cle in ids_conduites or (
                        cle in noeuds_bassin and a.get("id_regard")):
                    bassins_anomalies.append((categorie, a))

        # Scores par dimension : pénalité par élément = poids max de ses
        # anomalies dans la dimension (même règle que le moteur global).
        dimensions = {}
        for dim, cats in DIMENSIONS_SCORES.items():
            penalties = {}
            nb_brutes = 0
            cats_set = set(cats)
            for categorie, a in bassins_anomalies:
                if categorie not in cats_set:
                    continue
                eid = _cle_element(a)
                if not eid:
                    continue
                p = poids_sev.get(a.get("severite", "mineure"), 1)
                penalties[eid] = max(penalties.get(eid, 0), p)
                nb_brutes += 1
            total_pen = sum(p / poids_max for p in penalties.values())
            score = round(max(0.0, 100.0 * (1.0 - total_pen / denom)), 1)
            dimensions[dim] = {
                "score_qualite": score,
                "total_anomalies": nb_brutes,
                "elements_penalises": len(penalties),
            }

        # Altimétrie : complétude des données manquantes du bassin.
        nb_donnees_manq = sum(
            1 for categorie, _a in bassins_anomalies
            if categorie == "donnees_manquantes")
        if altimetrie_dispo:
            dimensions["altimetrie"] = {
                "score_qualite": round(
                    max(0.0, 100.0 * (1.0 - nb_donnees_manq / denom)), 1),
                "total_anomalies": nb_donnees_manq,
                "elements_penalises": nb_donnees_manq,
            }
        else:
            dimensions["altimetrie"] = {"score_qualite": None,
                                       "total_anomalies": nb_donnees_manq,
                                       "elements_penalises": nb_donnees_manq}

        scores_dims = [d["score_qualite"] for d in dimensions.values()
                       if d["score_qualite"] is not None]
        score_bassin = round(min(scores_dims), 1) if scores_dims else None

        nb_anomalies_par_categorie = {}
        severite_counts = {"mineure": 0, "majeure": 0, "critique": 0,
                           "informatif": 0}
        cles_anomalies = []
        for categorie, a in bassins_anomalies:
            nb_anomalies_par_categorie[categorie] = (
                nb_anomalies_par_categorie.get(categorie, 0) + 1)
            sev = a.get("severite", "mineure")
            if sev in severite_counts:
                severite_counts[sev] += 1
            cle = a.get("cle_anomalie")
            if cle:
                cles_anomalies.append(cle)

        bassins.append({
            "cluster_id": src.get("cluster_id"),
            "bassin_ref": src.get("bassin_ref"),
            "nom_bassin": src.get("nom"),
            "score_qualite": score_bassin,
            "dimensions": dimensions,
            "nb_conduites": nb_elements or (src.get("nb_conduites") or 0),
            # « donnees_manquantes » (N3) est un signal de complétude
            # altimétrique — informatif, JAMAIS anomalie (spec 05) :
            # exclu du compteur pour ne pas polluer la vue, il reste
            # visible dans anomalies_par_categorie et dimensions.altimetrie.
            "nb_anomalies": sum(
                1 for categorie, _a in bassins_anomalies
                if categorie != "donnees_manquantes"),
            "anomalies_par_categorie": nb_anomalies_par_categorie,
            "distribution_severite": severite_counts,
            "cles_anomalies": cles_anomalies,
            "non_evaluable": non_evaluable,
            "exutoire_noeud": src.get("exutoire_noeud"),
        })

    bassins.sort(key=lambda x: (x["score_qualite"] is None,
                                x["score_qualite"] if x["score_qualite"] is not None else 0))
    scores_valides = [b["score_qualite"] for b in bassins
                      if b["score_qualite"] is not None]
    resultat = {
        "date_analyse": rapport.get("date_analyse"),
        "nb_bassins": len(bassins),
        "score_moyen": round(sum(scores_valides) / len(scores_valides), 1)
        if scores_valides else None,
        "bassins": bassins,
    }
    _CACHE_SCORES_BASSINS["cle"] = cle_cache
    _CACHE_SCORES_BASSINS["data"] = resultat
    return resultat


@router.get("/scores-bassins", response_model=Dict[str, Any])
def get_scores_qualite_par_bassin(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Scores de qualité par bassin (cluster) : score global + détail par
    dimension (complétude, topologie, géométrie, hydraulique, altimétrie),
    anomalies actives et distribution de sévérité. Lit le cache d'audit
    (mémoire puis disque) — ne déclenche jamais de recalcul.
    """
    rapport = _resoudre_rapport_qualite(db, ctx)
    rapport = _appliquer_statuts_anomalies(rapport, db, ctx)
    try:
        return _calculer_scores_bassins(db, ctx, rapport)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erreur calcul scores par bassin: {str(e)}"
        )


def _resume_global(scores_qualite: Dict[str, Any]) -> Dict[str, Any]:
    """Verdict réseau = plus faible score parmi les dimensions (règle
    d'affichage de la page /qualite), avec le détail par dimension."""
    dimensions = {}
    for dim in DIMENSIONS_VERDICT:
        d = scores_qualite.get(dim) or {}
        dimensions[dim] = {
            "score_qualite": d.get("score_qualite"),
            "total_anomalies": d.get("total_anomalies", 0),
        }
    pire = pire_score_dimensions(scores_qualite)
    return {
        # Arrondi d'affichage au dixième ; la valeur brute reste utilisée
        # telle quelle par calculer_verdict_qualite.
        "score_qualite": round(pire, 1) if pire is not None else None,
        "dimensions": dimensions,
        "total_anomalies": (scores_qualite.get("global") or {}).get(
            "total_anomalies_hors_informatif"),
    }


@router.get("/resume", response_model=Dict[str, Any])
def resume_qualite_bassin(
    bassin: str = "tous",
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Synthèse qualité légère pour la modale de simulation : verdict global,
    détail par dimension et scores des bassins demandés — sans recalcul
    (lecture du cache d'audit). `bassin` = cluster_id ORM, bassin_ref ou
    « tous » (défaut).
    """
    rapport = _resoudre_rapport_qualite(db, ctx)
    rapport = _appliquer_statuts_anomalies(rapport, db, ctx)

    # Fraîcheur : l'audit est « obsolète » si le réseau ou la config a
    # changé depuis sa production (empreintes comparées au cache).
    gpkg_target, _ = get_active_project_and_gpkg(db, ctx)
    seuils_q: Dict[str, Any] = {}
    try:
        empreinte_aux = _empreinte_couches_aux(db, ctx)
        _proj_q, cfg_q = config_pour_contexte(db, ctx)
        config_q = config_qualite_effective(cfg_q)
        seuils_q = config_q.get("seuils") or {}
        emp_config = empreinte_config(config_q)
        obsolete = bool(
            gpkg_target is None
            or rapport.get("_empreinte_aux") != empreinte_aux
            or rapport.get("_empreinte_config") != emp_config
        )
    except Exception:
        obsolete = None

    result = _calculer_scores_bassins(db, ctx, rapport)
    bassins = result.get("bassins") or []
    cible = str(bassin or "tous").strip().lower()
    if cible in ("", "tous", "all", "null", "undefined"):
        selection = bassins
    else:
        # Accepte : cluster_id ORM, bassin_ref (« exutoire:X »), nom de
        # bassin, ou exutoire_id nu (« X » / « exutoire:X »).
        cible_exutoire = cible.removeprefix("exutoire:")
        selection = [
            b for b in bassins
            if str(b.get("cluster_id")) == cible
            or str(b.get("bassin_ref") or "").lower() == cible
            or str(b.get("exutoire_noeud") or "").lower() == cible_exutoire
            or str(b.get("nom_bassin") or "").lower() == cible
        ]

    _verdict_reseau = calculer_verdict_qualite(
        rapport.get("scores_qualite") or {},
        rapport.get("anomalies") or {},
        (rapport.get("statistiques_globales") or {}).get("nb_regards") or 0,
        seuils_q,
        rapport.get("controles"),
    )
    return {
        "date_analyse": rapport.get("date_analyse"),
        "obsolete": obsolete,
        "verdict": _verdict_reseau["verdict"],
        "regards_isoles": _verdict_reseau["regards_isoles"],
        "controle_regards_isoles": _verdict_reseau["controle"],
        "global": _resume_global(rapport.get("scores_qualite") or {}),
        "bassin_trouve": len(selection) > 0 if cible not in (
            "", "tous", "all", "null", "undefined") else None,
        "bassins": selection,
        "nb_bassins": len(bassins),
    }


@router.post("/export-csv")
def exporter_anomalies_csv(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Exporte les anomalies détectées au format CSV.
    L'export se fait en arrière-plan.
    """
    # P0-19 : rapport de l'organisation appelante, résolu dans la requête
    # (404 si elle n'a pas d'audit) — la tâche ne lit plus le cache global.
    rapport = _resoudre_rapport_qualite(db, ctx)
    try:
        # Créer le répertoire d'export s'il n'existe pas
        export_dir = "exports"
        os.makedirs(export_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        fichier_export = f"{export_dir}/anomalies_qualite_{timestamp}.csv"

        # Lancer l'export en arrière-plan
        background_tasks.add_task(_export_async, fichier_export, rapport)

        return {
            "message": "Export CSV lancé en arrière-plan",
            "fichier_destination": fichier_export,
            "status": "en_cours"
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Erreur lors du lancement de l'export: {str(e)}"
        )


@router.get("/cache/status")
def get_cache_status(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Vérifie l'état du cache d'analyse qualité.
    """
    global _cache_qualite

    maintenant = datetime.now().timestamp()
    # P0-19 : le cache est global ; on ne décrit que celui du réseau de
    # l'organisation appelante (sinon « vide », sans date ni existence).
    gpkg_target, _nom = get_active_project_and_gpkg(db, ctx)
    cache_du_tenant = rapport_en_cache_pour(gpkg_target) is not None

    if not cache_du_tenant or _cache_qualite["timestamp"] is None:
        status_cache = "vide"
        age_secondes = None
    else:
        age_secondes = maintenant - _cache_qualite["timestamp"]
        if age_secondes < _cache_qualite["duree_validite"]:
            status_cache = "valide"
        else:
            status_cache = "expire"

    return {
        "status_cache": status_cache,
        "age_cache_secondes": age_secondes,
        "duree_validite_secondes": _cache_qualite["duree_validite"],
        "derniere_mise_a_jour": (
            datetime.fromtimestamp(_cache_qualite["timestamp"]).isoformat()
            if cache_du_tenant and _cache_qualite["timestamp"] else None),
        "analyse_disponible": cache_du_tenant
    }


@router.delete("/cache")
def clear_cache(
    ctx: TenantContext = Depends(require_role("admin"))
):
    """
    Vide le cache d'analyse qualité.
    """
    reinitialiser_cache_qualite()
    return {"message": "Cache d'analyse qualité vidé"}


# ---------------------------------------------------------------------------
# Endpoints de correction directe des anomalies (Lot 4 - Actions directes)
# ---------------------------------------------------------------------------


def _export_async(fichier_destination: str, rapport: Dict[str, Any]):
    """Fonction d'export asynchrone au format CSV (rapport de l'organisation
    appelante, transmis par l'endpoint — P0-19)."""
    try:
        with open(fichier_destination, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["categorie", "id_conduite", "severite", "description", "latitude", "longitude"])
            for cat, items in rapport.get("anomalies", {}).items():
                for item in items:
                    writer.writerow([
                        cat,
                        item.get("id_conduite", ""),
                        item.get("severite", ""),
                        item.get("description", ""),
                        item.get("latitude", ""),
                        item.get("longitude", "")
                    ])

        logger.info(f"Export CSV termine: {fichier_destination}")

    except Exception as e:
        logger.error(f"Erreur lors de l'export CSV: {e}")

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : Calcul des scores qualité par bassin (extrait de api/routes/qualite_scores.py, P2-24 lot 2).
        Logique identique à l'implémentation historique — aucun calcul hydraulique.
================================================================================
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from api.core.security import TenantContext
from api.services.qualite_cache_service import (
    _cache_qualite,
    _charger_cache_disque,
    _empreinte_couches_aux,
    _projet_et_version,
    get_active_project_and_gpkg,
)
from api.services.qualite_config_service import config_effective as config_qualite_effective
from api.services.qualite_config_service import config_pour_contexte, empreinte_config

logger = logging.getLogger(__name__)

# Cache résultat /scores-bassins et /resume : le calcul parcourt les
# ancêtres de ~150 exutoires sur le graphe (~1 s sur 10 000 arêtes) —
# on le sert tel quel tant que ni le réseau, ni les bassins, ni les
# statuts d'anomalies n'ont changé.
_CACHE_SCORES_BASSINS = {"cle": None, "data": None}


def resoudre_rapport_qualite(db: Session, ctx: TenantContext) -> Dict[str, Any]:
    """Retourne le rapport d'audit qualité sans jamais le recalculer :
    cache mémoire puis cache disque (empreintes auxiliaires + config).
    404 si aucun audit n'a jamais été produit pour le réseau courant."""
    gpkg_target, _project_name = get_active_project_and_gpkg(db, ctx)
    if _cache_qualite["rapport"] is not None:
        if gpkg_target is None or _cache_qualite.get("gpkg_path") == str(gpkg_target):
            return _cache_qualite["rapport"]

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
    """Identifiants d'anomalies des conduites d'un bassin (format C_N).

    Les anomalies du moteur référencent les conduites par C_<index_gpkg+1>.
    Le graphe topologique expose index_gpkg sur chaque arête (repli sur
    id = index pour les graphes en cache antérieurs à l'attribut).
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

    Priorit? : cache de partitionnement du GPKG courant
    (`.clusters_cache.json`, content-adress? ? toujours align? sur la
    version active). Repli : lignes ORM `Cluster` du projet (peuvent ?tre
    p?rim?es apr?s un nouvel import ? signal?es `non_evaluable`).
    """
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


def calculer_scores_bassins(db: Session, ctx: TenantContext,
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
        str(gpkg_path), gpkg_mtime, version_id,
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
            from api.routes.clusters import _get_graph
            G = _get_graph(str(gpkg_path))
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

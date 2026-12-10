"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : Construction de la synthèse qualité (verdict, top actions, couverture)
        — extrait de api/routes/qualite.py (P2-24 lot 3).
        Aucun calcul hydraulique : agrégation de scores/compteurs uniquement.
================================================================================
"""

from typing import Any, Dict

from sqlalchemy.orm import Session

from api.core.security import TenantContext
from api.services.qualite_cache_service import (
    _empreinte_couches_aux,
    get_active_project_and_gpkg,
)
from api.services.qualite_config_service import config_effective as config_qualite_effective
from api.services.qualite_config_service import config_pour_contexte, empreinte_config


def construire_synthese_qualite(
    rapport: Dict[str, Any],
    db: Session,
    ctx: TenantContext,
) -> Dict[str, Any]:
    """Construit le payload de synthèse qualité (verdict, scores, top actions)."""
    anomalies = rapport.get("anomalies", {})
    scores = rapport.get("scores_qualite", {})
    stats = rapport.get("statistiques_globales", {})
    cfg_qualite = rapport.get("config_qualite") or config_qualite_effective(None)
    seuils_q = cfg_qualite.get("seuils", {})

    stats.get("nb_conduites") or 1
    par_severite = {"critique": 0, "majeure": 0, "mineure": 0, "informatif": 0}
    par_categorie = {}
    nb_a_traiter = 0
    nb_informatif = 0
    for categorie, items in anomalies.items():
        par_categorie[categorie] = len(items)
        for a in items:
            sev = a.get("severite", "mineure")
            par_severite[sev] = par_severite.get(sev, 0) + 1
            if sev == "informatif":
                nb_informatif += 1
            elif a.get("statut", "a_traiter") == "a_traiter":
                nb_a_traiter += 1

    topologie = (scores.get("topologie") or {}).get("score_qualite")
    hydraulique = (scores.get("hydraulique") or {}).get("score_qualite")
    completude = (scores.get("completude") or {}).get("score_qualite")
    geometrie = (scores.get("geometrie") or {}).get("score_qualite")
    altimetrie = scores.get("altimetrie") or {}
    score_alti = altimetrie.get("score_qualite")
    couverture_pct = altimetrie.get("couverture_pct")

    # Verdict : le pire score déterministe de TOUTES les dimensions
    # disponibles pilote le verdict (altimétrie incluse quand le contexte
    # terrain existe — score_qualite est alors un vrai pourcentage).
    scores_durs = [s for s in (topologie, hydraulique, completude, geometrie, score_alti)
                   if s is not None]
    score_pire = min(scores_durs) if scores_durs else None
    seuil_conforme = seuils_q.get("verdict_conforme_min", 95.0)
    seuil_surveillance = seuils_q.get("verdict_surveillance_min", 80.0)
    if score_pire is None:
        verdict = "indetermine"
    elif score_pire >= seuil_conforme:
        verdict = "conforme"
    elif score_pire >= seuil_surveillance:
        verdict = "a_surveiller"
    else:
        verdict = "action_requise"

    # Fraîcheur : l'audit est « obsolète » si le réseau ou la config a
    # changé depuis sa production (empreintes comparées au cache) —
    # même règle que /qualite/resume.
    try:
        gpkg_target, _ = get_active_project_and_gpkg(db, ctx)
        empreinte_aux = _empreinte_couches_aux(db, ctx)
        _proj_q, cfg_q = config_pour_contexte(db, ctx)
        emp_config = empreinte_config(config_qualite_effective(cfg_q))
        obsolete = bool(
            gpkg_target is None
            or rapport.get("_empreinte_aux") != empreinte_aux
            or rapport.get("_empreinte_config") != emp_config
        )
    except Exception:
        obsolete = None

    # Verrou « conforme » : anomalies critiques ou déconnexions spatiales
    # (identifiants d'extrémités suspects → modèle non fiable) interdisent
    # le verdict favorable même si les scores agrégés restent bons.
    if verdict == "conforme" and (
        par_severite.get("critique", 0) > 0
        or par_categorie.get("deconnexions_spatiales", 0) > 0
    ):
        verdict = "a_surveiller"

    # Top 3 actions : catégories actives triées par impact (sévérité pondérée)
    poids_sev = cfg_qualite.get("poids_severite") or {"critique": 4, "majeure": 3, "mineure": 1, "informatif": 0}
    actions_cats = []
    for categorie, items in anomalies.items():
        if not items:
            continue
        impact = sum(poids_sev.get(a.get("severite", "mineure"), 1) for a in items)
        nb_ouvertes = sum(1 for a in items if a.get("statut", "a_traiter") == "a_traiter")
        if nb_ouvertes == 0:
            continue
        actions_cats.append((categorie, impact, nb_ouvertes))
    actions_cats.sort(key=lambda x: (-x[1], -x[2]))
    LIBELLES = {
        "conduites_sans_regards": "Raccorder les conduites orphelines à un nœud",
        "troncons_orphelins": "Vérifier l'isolement des tronçons orphelins",
        "champs_manquants": "Compléter les attributs manquants (diamètre, matériau, longueur)",
        "geometries_invalides": "Réparer les géométries corrompues",
        "pentes_suspectes": "Valider les pentes certifiées NGF sur le terrain",
        "incoherences_amont_aval": "Corriger les inversions de radier NGF",
        "inversions_sens_ecoulement": "Recouper le sens d'écoulement avec le sens de la pente du terrain",
        "deconnexions_spatiales": "Contrôler les identifiants d'extrémités suspects",
        "discontinuites_pose": "Vérifier la continuité de pose (profondeurs PROF_FE)",
        "capacite_debit": "Contrôler la capacité de débit des tronçons",
        "donnees_manquantes": "Compléter l'altimétrie (campagne topo / récolement)",
        "identifiants_dupliques": "Dédupliquer les codes d'identification des nœuds",
    }
    top_actions = [
        {
            "categorie": cat,
            "libelle": LIBELLES.get(cat, cat),
            "nb_anomalies": n,
            "nb_ouvertes": ouvertes,
        }
        for cat, _impact, ouvertes in actions_cats[:3]
        for n in [par_categorie.get(cat, 0)]
    ]

    return {
        "verdict": verdict,
        "date_analyse": rapport.get("date_analyse"),
        "obsolete": obsolete,
        "moteur": rapport.get("moteur"),
        "nom_projet": rapport.get("nom_projet") or rapport.get("project_name"),
        "reseau": {
            "nb_regards": stats.get("nb_regards"),
            "nb_conduites": stats.get("nb_conduites"),
            "nb_rejets": stats.get("nb_rejets"),
            "longueur_totale_m": stats.get("longueur_totale_m"),
        },
        "scores": {
            "global": (scores.get("global") or {}).get("score_qualite"),
            "topologie": topologie,
            "hydraulique": hydraulique,
            "completude": completude,
            "geometrie": geometrie,
        },
        # P2-10 / spec §5.3 : dénominateur visible pour chaque dimension —
        # « éléments pénalisés / éléments évalués ».
        "scores_detail": {
            dim: {
                "elements_penalises": (scores.get(dim) or {}).get("elements_penalises"),
                "elements_evalues": (scores.get(dim) or {}).get("elements_evalues"),
                "total_anomalies": (scores.get(dim) or {}).get("total_anomalies"),
            }
            for dim in ("topologie", "hydraulique", "completude", "geometrie", "altimetrie")
        },
        "criticite_troncons": scores.get("criticite_troncons") or {},
        "altimetrie": {
            "score_qualite": score_alti,
            "couverture_pct": couverture_pct,
            "nb_donnees_manquantes": (altimetrie.get("total_anomalies") or 0),
        },
        "anomalies": {
            "total": sum(par_categorie.values()),
            "nb_a_traiter": nb_a_traiter,
            "nb_informatif": nb_informatif,
            "par_severite": par_severite,
            "par_categorie": par_categorie,
        },
        "connectivite": stats.get("connectivite"),
        "top_actions": top_actions,
        # Traçabilité : seuils et grille de poids effectivement appliqués
        # (défauts ou surcharges du projet — voir GET /qualite/config).
        "config_qualite": cfg_qualite,
    }

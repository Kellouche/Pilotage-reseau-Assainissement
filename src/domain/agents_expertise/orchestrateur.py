"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-11
Objet : Orchestrateur multi-agents d'expertise post-simulation SWMM.
        P3-39 — le moteur transmet un résultat « à plat » (indicateurs au
        niveau racine) : les agents lisaient un dictionnaire vide (débit de
        pointe 0, volume 0, rétention dimensionnée sur un repli de 1 000 m³).
        P3-40 — l'agent 5 reçoit le diagnostic (volume débordé simulé).
================================================================================
"""

from typing import Any, Dict, Optional

import geopandas as gpd

from .agent1_diagnostic import AgentDiagnosticCausal
from .agent2_geniecivil import AgentGenieCivil
from .agent3_gdo import AgentHydrologieDurable
from .agent4_risques import AgentGestionRisques
from .agent5_finance import AgentFinancierEtVariantes
from .agent6_synthese import AgentSyntheseExecutive
from .agent_hydraulicien_garde_fou import AgentHydraulicienGardeFou


def orchestrer_equipe_agents(
    sim_result: Dict[str, Any],
    canalisations_gdf: Optional[gpd.GeoDataFrame] = None
) -> Dict[str, Any]:
    """
    Exécute la chaîne complète des agents d'expertise et retourne le diagnostic
    interconnecté et structuré. L'agent garde-fou hydraulicien s'exécute en
    premier : il contrôle la qualité du modèle .inp avant toute interprétation.
    """
    # Résultat à plat (moteur SWMM) ou imbriqué sous « kpis » (anciens appels)
    kpis = sim_result.get("kpis") or sim_result
    conduit_results = sim_result.get("conduit_results", {})
    node_results = sim_result.get("node_results", {})
    meta = sim_result.get("meta", {})

    # 0. Agent Garde-fou hydraulicien : contrôle qualité du modèle
    agent_gf = AgentHydraulicienGardeFou()
    garde_fou = agent_gf.analyser(
        sim_result=sim_result,
        node_results=node_results,
        conduit_results=conduit_results,
        meta=meta,
    )

    # 1. Agent Diagnosticien
    agent_diag = AgentDiagnosticCausal()
    diag = agent_diag.analyser(kpis, conduit_results, node_results, meta, canalisations_gdf)

    # 2. Agent Génie Civil
    pente_calage = meta.get("pente_moyenne_pct") or 1.0
    agent_gc = AgentGenieCivil()
    gc = agent_gc.prescrire(diag, pente_moyenne_pct=pente_calage)

    # 3. Agent Hydrologie Durable (LID / GDO)
    agent_lid = AgentHydrologieDurable()
    lid = agent_lid.proposer_solutions(diag, kpis, meta)

    # 4. Agent Gestion des Risques
    agent_risk = AgentGestionRisques()
    risk = agent_risk.prioriser(diag, gc, lid)

    # 5. Agent Ingénierie Financière & Variantes
    agent_finance = AgentFinancierEtVariantes()
    finance = agent_finance.analyser_variantes(kpis, gc, lid, meta, diag)

    # 6. Agent Synthèse Exécutive
    agent_exec = AgentSyntheseExecutive()
    synthese = agent_exec.generer_note(kpis, meta, diag, gc, lid, risk, finance)

    _injecter_alertes_modelisation(synthese, garde_fou)

    return {
        "status": "success",
        "controle_modele_hydraulique": garde_fou,
        "diagnostic_causal": diag,
        "prescriptions_genie_civil": gc,
        "solutions_hydrologie_durable": lid,
        "matrice_risques": risk,
        "analyse_variantes_financiere": finance,
        "synthese_executive": synthese
    }


def _injecter_alertes_modelisation(synthese: Dict[str, Any], garde_fou: Dict[str, Any]) -> None:
    """Injecte les alertes du garde-fou dans la synthèse : un diagnostic bâti
    sur un modèle dégradé ne doit jamais être présenté comme fiable."""
    _anomalies_crit = [a for a in (garde_fou or {}).get("anomalies", [])
                       if a.get("severite") in ("critique", "majeure")]
    if _anomalies_crit:
        _codes = ", ".join(sorted({a.get("code", "?") for a in _anomalies_crit}))
        synthese["alertes_modelisation"] = {
            "fiabilite_modele": garde_fou.get("fiabilite_modele"),
            "anomalies": _anomalies_crit,
        }
        synthese["note_technique"] = (
            f"⚠ ALERTE MODÉLISATION ({garde_fou.get('fiabilite_modele')}) — "
            f"anomalies détectées par le garde-fou hydraulicien : {_codes}. "
            "Les résultats ci-dessous sont à interpréter avec prudence.\n\n"
            + synthese.get("note_technique", "")
        )
        if garde_fou.get("fiabilite_modele") == "DEGRADE":
            synthese["verdict"] = "MODÈLE DÉGRADÉ — RÉSULTATS NON FIABLES"


def recalculer_volet_decisionnel(agents: Dict[str, Any], kpis: Dict[str, Any],
                                 meta: Dict[str, Any]) -> Dict[str, Any]:
    """Recalcule les agents 5 (finance) et 6 (synthèse) depuis les sorties
    stockées des agents 1 à 4 — fonctions pures, sans relancer SWMM.

    P3-32 — utilisé par le rapport PDF : une simulation enregistrée avant
    la correction de l'agent financier ne réimprime plus ses chiffres figés.
    Retourne `agents` inchangé si une sortie amont manque.
    """
    diag = agents.get("diagnostic_causal")
    gc = agents.get("prescriptions_genie_civil")
    lid = agents.get("solutions_hydrologie_durable")
    risk = agents.get("matrice_risques")
    if not (diag and gc and lid and risk and risk.get("synthese")):
        return agents
    finance = AgentFinancierEtVariantes().analyser_variantes(kpis, gc, lid, meta, diag)
    synthese = AgentSyntheseExecutive().generer_note(kpis, meta, diag, gc, lid, risk, finance)
    _injecter_alertes_modelisation(synthese, agents.get("controle_modele_hydraulique") or {})
    # Les clés ajoutées en aval de l'orchestrateur sont conservées.
    synthese = {**(agents.get("synthese_executive") or {}), **synthese}
    return {**agents, "analyse_variantes_financiere": finance, "synthese_executive": synthese}

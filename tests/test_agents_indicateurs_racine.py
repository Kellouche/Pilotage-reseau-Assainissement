"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-39 — l'équipe d'agents lit les indicateurs du résultat
        « à plat » transmis par le moteur (débit de pointe, volume écoulé,
        débordements) au lieu d'un dictionnaire « kpis » absent, donc vide.
================================================================================
"""
from src.domain.agents_expertise.orchestrateur import orchestrer_equipe_agents


def _resultat_a_plat():
    return {
        "peak_outflow_m3s": 2.5,
        "total_outflow_m3": 20_000.0,
        "flooded_nodes_count": 1,
        "routing_continuity_error_pct": 0.1,
        "meta": {"surface_totale_ha": 12.0, "pente_moyenne_pct": 1.0},
        "node_results": {"N1": {"status": "flooded", "max_depth_m": 2.0, "hours_flooded": 0.5,
                                "flood_volume_m3": 10.0, "peak_flow_cms": 0.2}},
        "conduit_results": {"C_1": {"link_id": "C_1", "u_node": "N1", "d_node": "N2", "flow_ratio": 1.4,
                                    "depth_ratio": 1.0, "max_flow_cms": 0.8, "max_velocity_ms": 1.2,
                                    "diam_mm": 400.0, "length": 50.0}},
    }


def test_synthese_lit_les_indicateurs_racine():
    agents = orchestrer_equipe_agents(_resultat_a_plat())
    ind = agents["synthese_executive"]["indicateurs_marquants"]
    assert ind["debit_pointe_m3s"] == 2.5
    assert ind["volume_total_m3"] == 20_000.0


def test_retention_dimensionnee_sur_le_volume_simule():
    agents = orchestrer_equipe_agents(_resultat_a_plat())
    # 12 % du volume écoulé simulé (20 000 m³), et non du repli de 1 000 m³
    assert agents["solutions_hydrologie_durable"]["volume_tampon_requis_m3"] == 2400.0


def test_format_imbrique_toujours_accepte():
    res = _resultat_a_plat()
    imbrique = {"kpis": {"peak_outflow_m3s": 2.5, "total_outflow_m3": 20_000.0, "flooded_nodes_count": 1},
                "meta": res["meta"], "node_results": res["node_results"], "conduit_results": res["conduit_results"]}
    agents = orchestrer_equipe_agents(imbrique)
    assert agents["synthese_executive"]["indicateurs_marquants"]["debit_pointe_m3s"] == 2.5

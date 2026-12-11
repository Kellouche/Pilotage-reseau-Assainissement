"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-40 — scores et textes des agents 5 et 6 dérivés de la
        simulation : résilience du réseau (regards, tronçons, volume),
        efficacité et score de couverture des variantes. Plus de valeurs
        figées (92/100, ~62 %, 9,2/10…).
================================================================================
"""
import re

from src.domain.agents_expertise.indicateurs_performance import score_resilience_reseau, score_variante
from src.domain.agents_expertise.orchestrateur import orchestrer_equipe_agents


def _noeud(deborde: bool, volume: float = 0.0):
    if deborde:
        return {"status": "flooded", "max_depth_m": 2.0, "hours_flooded": 0.5,
                "flood_volume_m3": volume, "peak_flood_flow_cms": 0.2}
    return {"status": "ok", "max_depth_m": 0.5}


def _conduite(cid: str, u: str, d: str, ratio: float):
    return {"link_id": cid, "u_node": u, "d_node": d, "flow_ratio": ratio, "depth_ratio": min(ratio, 1.0),
            "max_flow_cms": 0.5, "max_velocity_ms": 1.2, "diam_mm": 400.0, "length": 50.0}


def _resultat(nb_debordants: int, ratios):
    """Réseau linéaire N0 → N1 → … : nb_debordants regards débordent (100 m³)."""
    n = len(ratios) + 1
    return {
        "peak_outflow_m3s": 2.0,
        "total_outflow_m3": 10_000.0,
        "total_runoff_volume_m3": 12_000.0,
        "flooded_nodes_count": nb_debordants,
        "meta": {"surface_totale_ha": 10.0, "pente_moyenne_pct": 1.0},
        "node_results": {f"N{i}": _noeud(i < nb_debordants, 100.0) for i in range(n)},
        "conduit_results": {f"C_{i}": _conduite(f"C_{i}", f"N{i}", f"N{i + 1}", r) for i, r in enumerate(ratios)},
    }


def test_resilience_reseau_mesuree_sur_la_simulation():
    sain = orchestrer_equipe_agents(_resultat(0, [0.5, 0.5, 0.5, 0.5]))["synthese_executive"]
    degrade = orchestrer_equipe_agents(_resultat(4, [1.5, 1.5, 1.5, 0.5]))["synthese_executive"]
    assert sain["score_resilience_reseau"] == 100
    # 4/5 regards débordants, 3/4 tronçons en charge, 400 m³ débordés sur 12 000 m³ ruisselés
    d = degrade["detail_resilience"]
    assert (d["regards_sans_debordement_pct"], d["troncons_hors_charge_pct"]) == (20.0, 25.0)
    assert d["volume_contenu_pct"] == round(100 * (1 - 400 / 12_000), 1)
    attendu = round(0.4 * 20 + 0.3 * 25 + 0.3 * (100 * (1 - 400 / 12_000)))
    assert degrade["score_resilience_reseau"] == attendu
    assert degrade["indicateurs_marquants"]["score_resilience_reseau"] == attendu
    # L'ancienne règle donnait 92 dès qu'une action P1 existait
    assert degrade["score_resilience_reseau"] < 50


def test_resilience_inconnue_sans_effectifs():
    score, detail = score_resilience_reseau({}, {}, {})
    assert score is None and detail["regards_sans_debordement_pct"] is None


def test_score_variante_capacite_et_ecretement():
    assert score_variante(10, 10, 0.0, 500.0)[0] == 6.0      # tout-réseau
    assert score_variante(0, 10, 1000.0, 500.0)[0] == 4.0    # rétention seule (plafonnée)
    assert score_variante(10, 10, 250.0, 500.0)[0] == 8.0    # mixte, moitié du volume
    assert score_variante(0, 0, 0.0, 0.0) == (None, {"capacite_pct": None, "ecretement_pct": None,
                                                    "ponderation": "60 % capacité rétablie, 40 % volume débordé stocké"})


def test_variantes_chiffrees_sans_valeur_figee():
    fin = orchestrer_equipe_agents(_resultat(4, [1.5, 1.5, 1.5, 0.5]))["analyse_variantes_financiere"]
    par_id = {v["id"]: v for v in fin["variantes"]}
    assert fin["volume_deborde_m3"] == 400.0
    for vid in ("V1", "V2", "V3"):
        v = par_id[vid]
        assert v["score_resilience"] is not None and v["criteres_score"]["capacite_pct"] is not None
        assert "~62" not in v["gain_hydraulique"] and "35 à 45" not in v["risque_aval"]
    assert par_id["V1"]["score_resilience"] == 6.0
    assert par_id["V3"]["score_resilience"] >= par_id["V2"]["score_resilience"]
    assert "400 m³" in par_id["V2"]["gain_hydraulique"]
    assert re.search(r"\d+ tronçon\(s\) en charge", par_id["V1"]["gain_hydraulique"])
    assert "10 000 m³" in par_id["V3"]["risque_aval"]


def test_plan_action_complet_et_textes_au_format_francais():
    # 20 tronçons en charge, 20 regards débordants : plus que les anciennes troncatures (15 P1, 10 P2)
    agents = orchestrer_equipe_agents(_resultat(20, [1.6] * 20))
    risk = agents["matrice_risques"]
    s = risk["synthese"]
    total = s["nb_p1_critique"] + s["nb_p2_majeur"] + s["nb_p3_maintenance"]
    assert total > 15
    assert len(risk["actions_liste"]) == total
    assert sum(len(v) for v in risk["actions_priorisees"].values()) == total
    # Nombres des notes au format français (pas de « 1613.8 ml » ni « 7912.9 m³ »)
    textes = " ".join([agents["synthese_executive"]["recommandation_cle"],
                       agents["analyse_variantes_financiere"]["note_technique"],
                       agents["solutions_hydrologie_durable"]["note_technique"],
                       agents["prescriptions_genie_civil"]["note_technique"]])
    assert not re.search(r"\d\.\d+ (m³|ml|m |mètres|ha|ans)", textes), textes
    # Agent 1 : pas de « amplifié par 0 goulot(s) »
    assert "0 goulot" not in agents["diagnostic_causal"]["note_technique"]


def test_avis_v2_sans_goulots_inventes():
    # Réseau sans réduction de diamètre : aucun goulot ne doit être cité
    fin = orchestrer_equipe_agents(_resultat(4, [1.5, 1.5, 1.5, 0.5]))["analyse_variantes_financiere"]
    v2 = next(v for v in fin["variantes"] if v["id"] == "V2")
    assert "goulot" not in v2["avis_expert"]
    assert not re.search(r"\d\.\d+ ha", v2["emprise_fonciere"])

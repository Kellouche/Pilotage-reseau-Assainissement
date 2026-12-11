"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-42 — agents d'expertise fondés sur les seuls volumes mesurés
        par SWMM : plus de volume reconstitué (0,5 × Qmax × durée), actions
        P1 et avaloirs réservés aux déversements mesurés, regards mis en
        pression sans déversement placés sous surveillance, variante
        recommandée calculée (meilleur score, puis moindre coût).
================================================================================
"""
from src.domain.agents_expertise.agent4_risques import AgentGestionRisques
from src.domain.agents_expertise.agent5_finance import _decider
from src.domain.agents_expertise.orchestrateur import orchestrer_equipe_agents


def _noeud(volume=None):
    """volume=None : regard sain ; 0 : en pression jusqu'au tampon ; > 0 : déversant."""
    if volume is None:
        return {"status": "ok", "max_depth_m": 0.5}
    return {"status": "flooded", "max_depth_m": 2.0, "hours_flooded": 0.3,
            "flood_volume_m3": volume, "peak_flood_flow_cms": 0.35}


def _conduite(cid, u, d, ratio):
    return {"link_id": cid, "u_node": u, "d_node": d, "flow_ratio": ratio, "depth_ratio": min(ratio, 1.0),
            "max_flow_cms": 0.5, "max_velocity_ms": 1.2, "diam_mm": 400.0, "length": 50.0}


def _resultat(volumes, ratios):
    """Réseau linéaire N0 → N1 → … ; volumes[i] décrit le regard Ni."""
    return {
        "peak_outflow_m3s": 2.0, "total_outflow_m3": 10_000.0, "total_runoff_volume_m3": 12_000.0,
        "flooded_nodes_count": sum(v is not None for v in volumes),
        "meta": {"surface_totale_ha": 10.0, "pente_moyenne_pct": 1.0},
        "node_results": {f"N{i}": _noeud(v) for i, v in enumerate(volumes)},
        "conduit_results": {f"C_{i}": _conduite(f"C_{i}", f"N{i}", f"N{i + 1}", r) for i, r in enumerate(ratios)},
    }


def test_volume_nul_reste_nul_et_n_est_pas_reconstitue():
    diag = orchestrer_equipe_agents(_resultat([0.0, 250.0, None], [1.2, 1.2]))["diagnostic_causal"]
    par_id = {f["node_id"]: f for f in diag["flooded_nodes"]}
    # L'ancienne règle prêtait 0,5 × 0,35 m³/s × 0,3 h = 189 m³ au regard N0
    assert par_id["N0"]["flood_volume_m3"] == 0.0 and par_id["N0"]["deversement_mesure"] is False
    assert par_id["N1"]["flood_volume_m3"] == 250.0 and par_id["N1"]["deversement_mesure"] is True
    assert diag["nb_debordements"] == 2 and diag["nb_debordements_mesures"] == 1


def _prescription(cid, amont, aval, ratio=1.2):
    return {"cid": cid, "conduit": f"{cid} ({amont}→{aval})", "upstream": amont, "downstream": aval,
            "flow_ratio": ratio, "cout_estime_dzd": 1000.0, "materiau": "PEHD", "diam_prescrit_mm": 500,
            "diam_actuel_mm": 400, "longueur_m": 30.0}


def test_p1_reserve_aux_deversements_mesures():
    diag = {"flooded_nodes": [
        {"node_id": "R0", "flood_volume_m3": 0.0, "hours_flooded": 0.01},   # en pression, rien mesuré
        {"node_id": "R3", "flood_volume_m3": 80.0, "hours_flooded": 0.4},   # déversant
    ]}
    gc = {"prescriptions": [_prescription("C_0", "R0", "R1"), _prescription("C_2", "R2", "R3"),
                            _prescription("C_9", "R8", "R9", ratio=1.6)]}
    res = AgentGestionRisques().prioriser(diag, gc, {})
    prio = {a["cible"].split(" ")[0]: a for a in res["actions_liste"]}
    assert prio["C_2"]["priorite"] == "P1" and "(80 m³)" in prio["C_2"]["type_risque"]
    assert prio["C_0"]["priorite"] == "P2"      # l'ancienne règle le classait P1 (0,05 m³ estimés)
    assert prio["C_9"]["priorite"] == "P1"      # surcharge extrême : règle inchangée
    assert res["regards_sous_surveillance"] == ["R0"]


def test_regard_sans_deversement_sous_surveillance_sans_avaloir():
    # Aucun tronçon à recalibrer : seuls les regards résiduels comptent
    res = orchestrer_equipe_agents(_resultat([0.0, 12.0, None], [0.5, 0.5]))["matrice_risques"]
    avaloirs = [a for a in res["actions_liste"] if a["type_element"] == "Regard"]
    assert [a["cible"] for a in avaloirs] == ["Regard N1"]
    assert res["regards_sous_surveillance"] == ["N0"]
    assert "sous surveillance" in res["note_technique"]


def _variante(vid, score, cout, capacite=100.0):
    return {"id": vid, "nom": f"Variante {vid}", "score_resilience": score, "cout_total_dzd": cout,
            "criteres_score": {"capacite_pct": capacite}, "statut": "?"}


def test_decision_meilleur_score_puis_moindre_cout():
    variantes = [_variante("V1", 6.0, 100.0), _variante("V2", 4.0, 130.0, capacite=0.0),
                 _variante("V3", 10.0, 140.0)]
    assert _decider(variantes, nb_troncons_gc=5)["id"] == "V3"
    assert [v["statut"] for v in variantes] == ["NON RETENU", "INSUFFISANT", "RECOMMANDÉ"]
    # À score égal, la moins chère l'emporte
    egalite = [_variante("V2", 10.0, 90.0), _variante("V3", 10.0, 140.0)]
    assert _decider(egalite, nb_troncons_gc=0)["id"] == "V2"


def test_recommandation_et_statuts_issus_du_calcul():
    fin = orchestrer_equipe_agents(_resultat([None, 300.0, 200.0, None], [1.6, 1.6, 1.6]))["analyse_variantes_financiere"]
    statuts = {v["id"]: v["statut"] for v in fin["variantes"]}
    assert list(statuts.values()).count("RECOMMANDÉ") == 1
    assert statuts[fin["variante_recommandee"]] == "RECOMMANDÉ"
    assert all("OFFICIELLEMENT" not in v["statut"] and "scénario recommandé" not in v["nom"]
               for v in fin["variantes"])
    assert "règle de décision" in fin["note_technique"]


def test_reseau_suffisant_aucune_variante_recommandee():
    """Relecture hydraulique : sans tronçon en charge ni débordement, aucun investissement."""
    fin = orchestrer_equipe_agents(_resultat([None, None, None, None], [0.5, 0.6, 0.4]))["analyse_variantes_financiere"]
    assert fin["variante_recommandee"] is None
    assert {v["statut"] for v in fin["variantes"] if v["id"] != "V0"} == {"NON REQUIS"}
    assert "aucun investissement n'est requis" in fin["note_technique"]
    assert fin["ratios_directeurs"]["payback_annees"] is None


def test_ratios_calcules_sur_la_variante_retenue():
    fin = orchestrer_equipe_agents(_resultat([None, 300.0, 200.0, None], [1.6, 1.6, 1.6]))["analyse_variantes_financiere"]
    rec = next(v for v in fin["variantes"] if v["id"] == fin["variante_recommandee"])
    r = fin["ratios_directeurs"]
    if r["population_protegee_hab"]:
        assert r["cout_par_habitant_protege_dzd"] == round(rec["cout_total_dzd"] / r["population_protegee_hab"], 0)


def test_pdf_distingue_regards_deversants():
    from src.domain.rapport_pdf_indicateurs import Indicateurs, phrase_regards
    ind = Indicateurs()
    ind.nb_debordements, ind.nb_deversants = 42, 24
    assert phrase_regards(ind) == "42 regard(s) atteignent la surface, dont 24 déversent"
    ind.nb_deversants = 42
    assert phrase_regards(ind) == "42 regard(s) débordent"

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : Tests du scénario Avant/Après curage — comparatif de KPIs (P2-20)
================================================================================
"""
from api.services.comparaison_etat_service import construire_comparaison_etat as _construire_comparaison_etat


ETAT_CRITIQUE = {
    "scenario_nom": "critique", "colmatage_pct": 25.0,
    "facteur_vieillissement": 1.45, "cible_colmatage": "faibles_pentes",
    "seuil_pente_pct": 0.5, "appliquer_depots_sig": False,
}

AVANT = {
    "peak_outflow_m3s": 1.0, "total_outflow_m3": 1000.0,
    "total_runoff_volume_m3": 1200.0, "flooded_nodes_count": 3,
    "surcharged_nodes_count": 5, "surcharged_length_pct": 12.0,
}
APRES = {
    "peak_outflow_m3s": 0.8, "total_outflow_m3": 950.0,
    "total_runoff_volume_m3": 1200.0, "flooded_nodes_count": 1,
    "surcharged_nodes_count": 2, "surcharged_length_pct": 5.0,
}


class TestConstruireComparaisonEtat:
    def test_structure_et_deltas(self):
        comp = _construire_comparaison_etat(AVANT, APRES, ETAT_CRITIQUE)
        assert comp["statut"] == "ok"
        assert comp["scenario_avant"] == "critique"
        assert comp["colmatage_pct"] == 25.0
        assert comp["scenario_apres"] == "nominal (curé)"
        kpis = {l["kpi"]: l for l in comp["kpis"]}
        # Pic : avant 1.0 → après 0.8 → delta -20 % (amélioration)
        assert kpis["peak_outflow_m3s"]["delta_pct"] == -20.0
        assert kpis["peak_outflow_m3s"]["amelioration"] is True
        # Inondations : 3 → 1 → amélioration
        assert kpis["flooded_nodes_count"]["amelioration"] is True
        # Ruissellement identique → delta 0, pas d'amélioration flaggée
        assert kpis["total_runoff_volume_m3"]["delta_pct"] == 0.0

    def test_kpis_absents_ignores(self):
        comp = _construire_comparaison_etat({"peak_outflow_m3s": 1.0}, {}, ETAT_CRITIQUE)
        assert comp["kpis"] == []

    def test_sans_division_par_zero(self):
        avant = dict(AVANT, peak_outflow_m3s=0.0)
        comp = _construire_comparaison_etat(avant, APRES, ETAT_CRITIQUE)
        pic = [l for l in comp["kpis"] if l["kpi"] == "peak_outflow_m3s"][0]
        assert pic["delta_pct"] is None
        assert pic["delta"] == 0.8  # après (0.8) − avant (0.0)

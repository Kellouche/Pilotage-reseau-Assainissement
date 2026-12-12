"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-41 — tronçons virtuels (C_RACC_/C_BND_/C_OUT_) étiquetés, hors compteurs
        d'érosion/autocurage et sans action de curage ; budget PDF = note de décision
================================================================================
"""

from src.domain.agents_expertise.agent1_diagnostic import AgentDiagnosticCausal
from src.domain.agents_expertise.agent4_risques import AgentGestionRisques
from src.domain.elements_virtuels import est_conduite_virtuelle, type_conduite_virtuelle
from src.domain.rapport_pdf_indicateurs import calculer_indicateurs


def _resultats():
    return {
        "C_12": {"max_velocity_ms": 5.2, "flow_ratio": 0.4, "depth_ratio": 0.5},
        "C_RACC_orph_rejet_1_1": {"max_velocity_ms": 6.0, "flow_ratio": 0.3, "depth_ratio": 0.4},
        "C_RACC_orph_rejet_2_2": {"max_velocity_ms": 0.2, "flow_ratio": 0.3, "depth_ratio": 0.4},
        "C_BND_R9": {"max_velocity_ms": 0.1, "flow_ratio": 0.2, "depth_ratio": 0.3},
        "C_7": {"max_velocity_ms": 0.3, "flow_ratio": 0.2, "depth_ratio": 0.3},
    }


def test_identification_des_elements_virtuels():
    assert type_conduite_virtuelle("C_RACC_orph_rejet_1_1") == "raccordement"
    assert type_conduite_virtuelle("C_BND_R9") == "technique"
    assert type_conduite_virtuelle("C_OUT_X") == "technique"
    assert type_conduite_virtuelle("C_12") is None
    assert not est_conduite_virtuelle(None)


def test_liens_virtuels_listes_mais_non_comptes():
    diag = AgentDiagnosticCausal().analyser({}, _resultats(), {}, {})
    assert diag["nb_erosion"] == 1 and diag["nb_erosion_virtuels"] == 1
    assert diag["nb_autocurage_faible"] == 1 and diag["nb_autocurage_virtuels"] == 2
    # réels d'abord, virtuels conservés et marqués
    assert [x["cid"] for x in diag["high_velocity_links"]] == ["C_12", "C_RACC_orph_rejet_1_1"]
    assert diag["high_velocity_links"][1]["virtuel"] == "raccordement"
    assert diag["low_velocity_links"][0]["virtuel"] is None


def test_pas_de_curage_sur_un_lien_virtuel():
    diag = AgentDiagnosticCausal().analyser({}, _resultats(), {}, {})
    risques = AgentGestionRisques().prioriser(diag, {}, {})
    cibles = " ".join(str(a.get("cible")) for a in risques["actions_p3"]) if "actions_p3" in risques else str(risques)
    assert "C_RACC_" not in cibles and "C_BND_" not in cibles
    assert "C_7" in cibles


def test_budget_pdf_identique_a_la_note():
    agents = {
        "matrice_risques": {"synthese": {"cout_total_dzd": 1741400.0}},
        "analyse_variantes_financiere": {
            "variante_recommandee": "v2",
            "variantes": [{"id": "v1", "cout_retention_dzd": 0}, {"id": "v2", "cout_retention_dzd": 3419318.0}],
        },
    }
    ind = calculer_indicateurs({"meta": {}}, agents)
    assert ind.budget_plan_dzd == 1741400.0
    assert ind.cout_stockage_dzd == 3419318.0
    assert ind.enveloppe_dzd == 1741400.0 + 3419318.0   # plan + stockage, comme « Enveloppe globale » de la note


def test_sans_stockage_enveloppe_absente():
    agents = {"matrice_risques": {"synthese": {"cout_total_dzd": 100.0}},
              "analyse_variantes_financiere": {"variante_recommandee": "v1", "variantes": [{"id": "v1", "cout_retention_dzd": 0}]}}
    ind = calculer_indicateurs({"meta": {}}, agents)
    assert ind.enveloppe_dzd is None

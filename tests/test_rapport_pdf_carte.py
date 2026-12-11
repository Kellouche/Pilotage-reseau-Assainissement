"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-32 — cartographie du rapport PDF (géométrie lue dans le .inp
        simulé, palette du moteur, légende à effectifs, carte propre à chaque
        rapport) et cohérence des chiffres décisionnels avec les résultats.
================================================================================
"""

import re

import src.domain.rapport_diagnostic as rapport
from src.domain.agents_expertise.agent5_finance import AgentFinancierEtVariantes, _tri
from src.domain.agents_expertise.agent6_synthese import AgentSyntheseExecutive
from src.domain.agents_expertise.orchestrateur import recalculer_volet_decisionnel
from src.domain.rapport_carte_geometrie import (
    STATUTS_CONDUITES,
    STATUTS_NOEUDS,
    compter_elements_modele,
    crs_du_gpkg,
    geometrie_depuis_inp,
)
from src.domain.rapport_carte_reseau import _generer_carte_reseau_png

INP = """[TITLE]
Test
[JUNCTIONS]
;;Name Elev
J1   10  2
J2   9   2
J3   8   2
[OUTFALLS]
O1   7   FREE
[CONDUITS]
C_1  J1  J2  100  0.013
C_2  J2  J3  100  0.013
C_3  J3  O1  50   0.013
[COORDINATES]
J1   1000  2000
J2   1100  2000
J3   1200  2050
O1   1250  2100
X99  90000 90000
[VERTICES]
C_2  1150  2010
[POLYGONS]
S1   1000  1990
S1   1100  1990
S1   1100  2040
"""


def _simulation(inp: str = INP, **extra):
    data = {
        "inp_content": inp,
        "node_results": {"J1": {"status": "normal"}, "J2": {"status": "surcharged"},
                         "J3": {"status": "flooded"}},
        "conduit_results": {"C_1": {"status": "normal"}, "C_2": {"status": "critique"},
                            "C_3": {"status": "surcharge"}},
        "meta": {"bassin_nom": "Bassin test", "surface_totale_ha": 2.0},
        "peak_outflow_m3s": 0.5, "flooded_nodes_count": 1, "surcharged_nodes_count": 2,
    }
    data.update(extra)
    return data


# ------------------------------------------------------------------ géométrie
def test_geometrie_lue_dans_le_inp_simule():
    geo = geometrie_depuis_inp(INP)
    # X99 est dans [COORDINATES] mais n'est pas un nœud du modèle : ignoré
    assert set(geo.noeuds) == {"J1", "J2", "J3", "O1"}
    assert geo.exutoires == {"O1"}
    assert geo.liens["C_2"] == [(1100.0, 2000.0), (1150.0, 2010.0), (1200.0, 2050.0)]
    assert len(geo.polygones["S1"]) == 3


def test_effectifs_du_modele_et_non_du_gpkg():
    assert compter_elements_modele(INP) == {"regards": 3, "exutoires": 1, "conduites": 3}


def test_palette_identique_au_moteur():
    """Couleurs/seuils de src/domain/moteur_swmm/analyse_rapport_impl.py."""
    assert {k: v[0] for k, v in STATUTS_CONDUITES.items()} == {
        "normal": "#3b82f6", "moderee": "#22c55e", "critique": "#eab308", "surcharge": "#ef4444"}
    assert {k: v[0] for k, v in STATUTS_NOEUDS.items()} == {
        "normal": "#10b981", "surcharged": "#f97316", "flooded": "#dc2626"}


def test_crs_lu_dans_le_gpkg_demo():
    assert crs_du_gpkg("data/demo_reseau.gpkg")
    assert crs_du_gpkg("inexistant.gpkg") is None


# ---------------------------------------------------------------------- carte
def test_carte_generee_sans_gpkg_ni_reseau():
    png = _generer_carte_reseau_png(_simulation())
    assert png and png.startswith(b"\x89PNG")


def test_carte_absente_si_modele_sans_coordonnees():
    assert _generer_carte_reseau_png(_simulation(inp="[JUNCTIONS]\nJ1 1 1\n")) is None


def test_carte_propre_a_chaque_rapport(monkeypatch):
    """Ancien bug : la carte du premier rapport du processus était réutilisée."""
    appels = []

    def _espion(simulation_data):
        appels.append(simulation_data["meta"]["bassin_nom"])
        return None

    monkeypatch.setattr(rapport, "_generer_carte_reseau_png", _espion)
    rapport.generer_pdf_rapport_diagnostic(_simulation(meta={"bassin_nom": "A"}))
    rapport.generer_pdf_rapport_diagnostic(_simulation(meta={"bassin_nom": "B"}))
    assert appels == ["A", "B"]


def test_pdf_contient_la_carte():
    pdf = rapport.generer_pdf_rapport_diagnostic(_simulation())
    assert pdf.startswith(b"%PDF-")
    assert b"/Subtype /Image" in pdf


# ------------------------------------------------------------- volet décisionnel
_GC = {"cout_global_estime_dzd": 2_000_000.0, "metres_lineaires_totaux": 50.0,
       "nb_troncons_a_recalibrer": 2, "prescriptions": [{}, {}],
       "conduites_suffisantes_remous": [{"longueur_m": 10.0}]}
_LID = {"volume_tampon_requis_m3": 100.0, "surface_bassin_m2": 60.0}


def test_finance_derivee_du_bassin_sans_chiffres_figes():
    fin = AgentFinancierEtVariantes().analyser_variantes(
        {"peak_outflow_m3s": 0.5, "flooded_nodes_count": 1}, _GC, _LID, {"surface_totale_ha": 2.0})
    texte = str(fin)
    for fige in ("97 tronçons", "6 595", "7591", "15000", "1.73 m³/s", "RN4", "4.1 km"):
        assert fige not in texte, fige
    v1, v3 = (next(v for v in fin["variantes"] if v["id"] == i) for i in ("V1", "V3"))
    assert v3["nb_troncons"] == 2 and v3["recalibrage_ml"] == 50.0
    assert v1["nb_troncons"] == 3 and v1["recalibrage_ml"] == 60.0   # remous compris
    assert fin["ratios_directeurs"]["population_protegee_hab"] == 254  # 2 ha × 127
    assert "2 tronçons à déficit" in fin["note_technique"]


def test_finance_zero_troncon_ne_retombe_pas_sur_97():
    fin = AgentFinancierEtVariantes().analyser_variantes(
        {}, {"nb_troncons_a_recalibrer": 0, "metres_lineaires_totaux": 0}, {}, {})
    v3 = next(v for v in fin["variantes"] if v["id"] == "V3")
    assert v3["nb_troncons"] == 0 and v3["recalibrage_ml"] == 0
    assert fin["ratios_directeurs"]["payback_annees"] is None


def test_tri_coherent_avec_la_van_nulle():
    tri = _tri(1_000_000.0, 200_000.0, 20)
    r = tri / 100
    van = 200_000.0 * (1 - (1 + r) ** -20) / r - 1_000_000.0
    assert abs(van) < 5_000


def test_synthese_compte_les_debordements_et_non_les_actions_p1():
    risques = {"synthese": {"nb_p1_critique": 12, "nb_p2_majeur": 2}}
    diag = {"nb_debordements": 10, "nb_surcharges": 15}
    note = AgentSyntheseExecutive().generer_note(
        {"flooded_nodes_count": 10}, {}, diag, _GC, _LID, risques)
    assert re.search(r"\b10 point\(s\) de débordement", note["recommandation_cle"])
    assert "15 tronçon(s) en charge" in note["recommandation_cle"]
    assert "12 intervention(s) prioritaire(s)" in note["recommandation_cle"]


def test_recalcul_du_volet_decisionnel_remplace_les_sorties_stockees():
    agents = {
        "diagnostic_causal": {"nb_debordements": 1, "nb_surcharges": 1},
        "prescriptions_genie_civil": _GC,
        "solutions_hydrologie_durable": _LID,
        "matrice_risques": {"synthese": {"nb_p1_critique": 1, "nb_p2_majeur": 0}},
        "analyse_variantes_financiere": {"note_technique": "97 tronçons figés"},
        "synthese_executive": {"recommandation_cle": "12 point(s) noir(s)", "cle_aval": 1},
    }
    out = recalculer_volet_decisionnel(agents, {"flooded_nodes_count": 1}, {"surface_totale_ha": 2.0})
    assert "97" not in out["analyse_variantes_financiere"]["note_technique"]
    assert "point(s) noir(s)" not in out["synthese_executive"]["recommandation_cle"]
    assert out["synthese_executive"]["cle_aval"] == 1
    # Sortie amont manquante : rien n'est recalculé
    assert recalculer_volet_decisionnel({"diagnostic_causal": {}}, {}, {}) == {"diagnostic_causal": {}}

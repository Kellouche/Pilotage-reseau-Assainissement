"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-37 — variante 0 : un ouvrage implanté au droit d'un regard
        (distance < 1 m) est « déjà en place » : il n'est ni chiffré ni
        présenté comme un raccordement de 0,0 ml ; la variante 0 ne chiffre
        que les raccordements réels.
================================================================================
"""
import re

from src.domain.agents_expertise.agent5_finance import AgentFinancierEtVariantes

KPIS = {"peak_outflow_m3s": 1.2, "flooded_nodes_count": 3, "total_outflow_m3": 900.0}
GC = {"cout_global_estime_dzd": 9_000_000.0, "metres_lineaires_totaux": 200.0,
      "nb_troncons_a_recalibrer": 4, "prescriptions": [{}] * 4}
LID = {"volume_tampon_requis_m3": 400.0, "surface_bassin_m2": 250.0}
EN_PLACE = {"nom": "Exutoire / Rejet direct (Ouvrage #1)", "distance_m": 0.0,
            "cout_estime_dzd": 150000, "regard_proche_id": "R1"}  # payload antérieur à P3-37
REEL = {"nom": "Déversoir d'orage (DVO) (Code 10)", "distance_m": 22.4,
        "cout_estime_dzd": 1_008_000, "regard_proche_id": "R2", "deja_en_place": False}


def _analyser(raccordements):
    meta = {"surface_totale_ha": 10.0, "raccordements_orphelins": raccordements}
    return AgentFinancierEtVariantes().analyser_variantes(KPIS, GC, LID, meta)


def test_ouvrage_deja_en_place_ne_cree_pas_de_variante_0():
    res = _analyser([EN_PLACE])
    assert [v["id"] for v in res["variantes"]] == ["V1", "V2", "V3"]
    note = res["note_technique"]
    assert "déjà implanté(s) au droit du réseau" in note and "Ouvrage #1" in note
    assert not re.search(r"(?<![\d.,])0[.,]0 m", note)  # ni « 0,0 m » ni « 0.0 ml »


def test_variante_0_ne_chiffre_que_les_raccordements_reels():
    res = _analyser([EN_PLACE, REEL])
    v0 = res["variantes"][0]
    assert v0["id"] == "V0"
    assert v0["cout_total_dzd"] == 1_008_000
    assert v0["recalibrage_ml"] == 22.4 and v0["nb_troncons"] == 1
    assert "22,4 ml" in v0["description"] and "Ouvrage #1" not in v0["description"]
    assert "22,4 m au plus" in res["note_technique"]


def test_drapeau_explicite_prioritaire_sur_la_distance():
    res = _analyser([dict(EN_PLACE, distance_m=0.6, deja_en_place=False, cout_estime_dzd=150000)])
    assert res["variantes"][0]["id"] == "V0"
    assert res["variantes"][0]["cout_total_dzd"] == 150000


def test_sans_reseau_a_recalibrer_pas_de_pourcentage_absurde():
    gc_nul = dict(GC, cout_global_estime_dzd=0.0, metres_lineaires_totaux=0.0)
    meta = {"surface_totale_ha": 10.0, "raccordements_orphelins": [REEL]}
    res = AgentFinancierEtVariantes().analyser_variantes(KPIS, gc_nul, LID, meta)
    assert "% de moins" not in res["variantes"][0]["avis_expert"]

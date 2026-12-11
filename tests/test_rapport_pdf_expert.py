"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-35 — rapport PDF refondu : indicateurs à source unique
        (aucune valeur inventée), formats français, verdicts, sommaire et
        signets, structure des chapitres, tronçons suspects signalés,
        montants des agents harmonisés, marque DrainPilot en page de garde.
================================================================================
"""

import re

import pytest
import src.domain.rapport_pdf_charte as ch
from src.domain.rapport_diagnostic import generer_pdf_rapport_diagnostic
from src.domain.rapport_pdf_indicateurs import calculer_indicateurs, verdict

from tests.test_rapport_pdf_carte import INP


def _sim(**extra):
    data = {
        "simulation_id": "abcd1234-0000-0000-0000-000000000000",
        "inp_content": INP,
        "meta": {"bassin_nom": "BV test", "total_area_ha": 2.0, "buffer_m": 35.0,
                 "hydro_provenance": {"imperv_pct": "projet", "horton_f0": "defaut"}},
        "peak_outflow_m3s": 0.5, "peak_time_str": "01:10",
        "total_precipitation_volume_m3": 1000.0, "total_runoff_volume_m3": 600.0,
        "node_results": {
            "J1": {"node": "J1", "status": "normal"},
            "J2": {"node": "J2", "status": "surcharged"},
            "J3": {"node": "J3", "status": "flooded", "flood_volume_m3": 12.5, "hours_flooded": 0.4},
        },
        "conduit_results": {},
        "agents_expertise": {
            "diagnostic_causal": {"nb_surcharges": 2, "surcharged_links": [
                {"cid": "C_1", "conduit": "C_1 (J1➔J2)", "flow_ratio": 3.2, "depth_ratio": 1.0},
                {"cid": "C_2", "conduit": "C_2 (J2➔J3)", "flow_ratio": 0.6, "depth_ratio": 1.0}]},
            "controle_modele_hydraulique": {"fiabilite_modele": "SAIN", "anomalies": [
                {"code": "PENTE_NULLE", "message": "1 conduite à pente nulle", "details": {"conduites": ["C_1"]}}]},
        },
    }
    data.update(extra)
    return data


def _texte(pdf: bytes) -> str:
    fitz = pytest.importorskip("fitz")  # pymupdf : outil de dev, absent de la CI
    texte = "".join(p.get_text() for p in fitz.open(stream=pdf, filetype="pdf"))
    return " ".join(texte.split())  # retours à la ligne des paragraphes neutralisés


def test_indicateurs_derives_sans_valeur_inventee():
    sim = _sim()
    ind = calculer_indicateurs(sim, sim["agents_expertise"], organisme="Org X")
    assert ind.reference == "DP-ABCD1234"
    assert (ind.nb_conduites, ind.nb_regards, ind.nb_exutoires) == (3, 3, 1)
    assert ind.nb_debordements == 1 and ind.vol_deborde_m3 == 12.5
    assert ind.regard_plus_critique == "J3"
    assert ind.nb_regards_en_charge == 1 and ind.nb_troncons_charge == 2
    assert ind.taux_charge_max == 3.2
    # Données absentes → None (« n.c. »), jamais une valeur plausible par défaut.
    assert ind.budget_plan_dzd is None and ind.intensite_max_mmh is None
    assert ind.params_par_defaut == ["capacité d'infiltration initiale f0"]


def test_verdicts():
    sim = _sim()
    ind = calculer_indicateurs(sim, sim["agents_expertise"])
    assert "débordements" in verdict(ind)["libelle"]
    ind.nb_debordements = 0
    assert verdict(ind)["libelle"].startswith("Capacité limite")
    ind.nb_troncons_charge = 0
    assert verdict(ind)["couleur"] == ch.VERT


def test_formats_francais():
    assert ch.nombre(21957050) == "21 957 050"
    assert ch.montant(1234.6) == "1 235 DA"
    assert ch.nombre(None) == "n.c." and ch.montant(None) == "n.c."
    assert ch.pourcent(-1.51, 2, signe=True) == "−1,51 %"
    assert ch.harmoniser_montants("coût 1 891 092,00 DZD puis 5 DZD") == "coût 1 891 092 DA puis 5 DA"


def test_pdf_structure_sommaire_signets():
    pdf = generer_pdf_rapport_diagnostic(_sim(), "Réseau test", organisme="Org X")
    assert pdf.startswith(b"%PDF-") and b"/Outlines" in pdf
    fitz = pytest.importorskip("fitz")
    doc = fitz.open(stream=pdf, filetype="pdf")
    chapitres = [t[1] for t in doc.get_toc() if t[0] == 1]
    assert chapitres[:6] == ["1. Synthèse", "2. Données d'entrée et hypothèses de modélisation",
                             "3. Résultats de la simulation", "4. Diagnostic et programme de travaux",
                             "5. Variantes d'aménagement et évaluation économique",
                             "6. Conclusions et recommandations"]
    assert any(t.startswith("Annexe B") for t in chapitres)
    pages = [t[2] for t in doc.get_toc()]
    assert pages == sorted(pages) and max(pages) > 2  # signets vers les vraies pages
    texte = _texte(pdf)
    assert "Org X" in texte and "DP-ABCD1234" in texte
    assert re.search(r"\d+ / \d+", texte)  # pagination « X / Y »
    garde = " ".join(doc[0].get_text().split())
    assert "DrainPilot 5.2" in garde and "Établi avec la plateforme DrainPilot 5.2" in garde


def test_troncon_suspect_signale_et_remous_explique():
    texte = _texte(generer_pdf_rapport_diagnostic(_sim()))
    assert "C_1 (J1➔J2) *" in texte
    assert "pente nulle" in texte
    assert "mise en charge par remous" in texte


def test_pdf_minimal_sans_agents():
    pdf = generer_pdf_rapport_diagnostic({"meta": {}, "node_results": {}})
    assert pdf.startswith(b"%PDF-")


def test_listes_longues_renvoyees_en_annexe():
    """Au-delà de 15 désordres, le corps montre un extrait et l'annexe C la liste complète."""
    noeuds = {f"N{i}": {"node": f"N{i}", "status": "flooded", "flood_volume_m3": float(i)} for i in range(20)}
    texte = _texte(generer_pdf_rapport_diagnostic(_sim(node_results=noeuds)))
    assert "15 plus critiques sur 20 ; liste complète en Annexe C" in texte
    assert "Annexe C — Listes détaillées des désordres" in texte
    assert "Total (20 regards)" in texte

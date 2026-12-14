"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-14 (essai vers /register, connexion vers /login, P6-12)
Objet : Test D-05 (audit offre BET) — cohérence tarifaire : les montants
        45 000 DZD / mois et 450 000 DZD / an du plan BET doivent être
        identiques dans licensing.py et proforma.py (à 12 mois : 450 000).
        P6-02 : la landing ne présente plus d'offre (test dédié).
================================================================================
"""

import re
from pathlib import Path

import pytest
from api.core.licensing import calculate_default_amount_dzd
from api.core.proforma import generate_proforma_pdf

from tests.test_offre_bet_filigrane import _texte_pdf

LANDING = Path(__file__).resolve().parent.parent / "templates" / "landing.html"
MENSUEL = 45000
ANNUEL = 450000


def _entier(chaine: str) -> int:
    return int(re.sub(r"\D", "", chaine))


def _montants_pdf(duree_mois: int) -> dict:
    """Montants HT lus dans le texte du PDF proforma BET."""
    pdf = generate_proforma_pdf("Org Test", "Contact", "c@test.dz",
                                plan="bet", duration_months=duree_mois)
    texte = _texte_pdf(pdf)
    assert "Tj" in texte or "TJ" in texte, "extraction du PDF non concluante"
    return {"texte": texte,
            "montants": [_entier(m.split(".")[0]) for m in
                         re.findall(r"\d[\d ]*\.\d{2} DA", texte)]}


def test_licensing_mensuel_et_annuel():
    assert calculate_default_amount_dzd("bet", 1) == MENSUEL
    assert calculate_default_amount_dzd("bet", 12) == ANNUEL
    assert calculate_default_amount_dzd("bet", 24) == 2 * ANNUEL
    assert calculate_default_amount_dzd("bet", 6) == 6 * MENSUEL


def test_deux_mois_offerts_arithmetique():
    """« 2 mois offerts » : 12 mois facturés 10."""
    assert ANNUEL == 10 * MENSUEL
    assert 12 * MENSUEL - calculate_default_amount_dzd("bet", 12) == 2 * MENSUEL


def test_landing_ne_montre_que_la_version_demo():
    """P6-02 : plus aucune offre ni tarif sur la landing (Version Démo seule)."""
    html = LANDING.read_text(encoding="utf-8")
    for interdit in ("DZD", "proforma", "plan=bet", "plan=education",
                     "plan=exploitation", 'id="tarifs"'):
        assert interdit not in html, f"« {interdit} » ne doit plus figurer sur la landing"
    assert 'id="essai"' in html and "/register" in html and "/login" in html  # P6-12 : essai → inscription, connexion → /login


def test_landing_ne_promet_pas_le_mobile_hors_demo():
    """P6-02 : le plan Démo n'inclut pas l'accès mobile (has_mobile_access faux)."""
    from api.core.quotas import PLAN_PROFILES
    assert PLAN_PROFILES["demo"]["has_mobile_access"] is False
    html = LANDING.read_text(encoding="utf-8").lower()
    for interdit in ("application mobile", "hors-ligne", "fiches d'inspection", "fa-mobile"):
        assert interdit not in html, f"« {interdit} » : fonction hors Version Démo"


@pytest.mark.parametrize("duree,attendu_ht", [(1, MENSUEL), (12, ANNUEL)])
def test_proforma_total_ht_identique_a_licensing(duree, attendu_ht):
    lu = _montants_pdf(duree)
    assert attendu_ht == calculate_default_amount_dzd("bet", duree)
    assert attendu_ht in lu["montants"], (
        f"HT {attendu_ht} absent du proforma {duree} mois : {lu['montants']}")
    # TTC = HT + TVA 19 %
    assert round(attendu_ht * 1.19) in lu["montants"]


def test_proforma_12_mois_mentionne_450000_annuel():
    texte = _montants_pdf(12)["texte"]
    assert "450 000 DA HT / an" in texte

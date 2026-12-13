"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-08 — le cockpit (conçu pour ordinateur) affiche sur petit écran une
        page d'accueil claire ; la landing ne déborde plus sur téléphone.
        Contrôles statiques : le rendu est validé au navigateur (390×844).
================================================================================
"""

from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def _lire(chemin: str) -> str:
    return (RACINE / chemin).read_text(encoding="utf-8")


def test_cockpit_charge_l_ecran_mobile():
    html = _lire("templates/index.html")
    assert "/static/css/ecran_mobile.css" in html
    assert "/static/js/app/ecran_mobile.js" in html
    assert (RACINE / "static/css/ecran_mobile.css").is_file()
    assert (RACINE / "static/js/app/ecran_mobile.js").is_file()


def test_ecran_mobile_propose_lien_mail_et_acces_libre():
    js = _lire("static/js/app/ecran_mobile.js")
    assert "max-width: ' + LARGEUR_MAX_PETIT_ECRAN" in js
    assert "mailto:" in js                      # s'envoyer le lien
    assert "clipboard" in js                    # copier le lien
    assert 'data-action="continuer"' in js      # jamais bloquant définitivement
    assert "sessionStorage" in js               # choix mémorisé pour l'onglet


def test_landing_ne_deborde_pas_sur_petit_ecran():
    css = _lire("static/css/landing.css")
    assert "overflow-x: hidden" in css
    assert "overflow-wrap: anywhere" in css
    assert "@media (max-width: 576px)" in css

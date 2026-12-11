"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-36 — le panneau d'expertise multi-agents (modale à 7 onglets)
        reste accessible depuis l'interface : entrée du menu Actions activée
        avec les résultats, bouton dans l'onglet « Diagnostic IA » de la
        fenêtre de résultats, ouverture qui ferme la fenêtre de résultats.
================================================================================
"""
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]


def _lire(relatif: str) -> str:
    return (RACINE / relatif).read_text(encoding="utf-8")


def test_entree_menu_actions():
    topbar = _lire("templates/partials/topbar.html")
    assert 'id="action-item-interpretation"' in topbar
    assert "ouvrirModalInterpretation()" in topbar
    # L'entrée est pilotée (activée/désactivée) avec les autres actions de résultats
    assert "getElementById('action-item-interpretation')" in _lire("static/js/app/gestion_projet.js")


def test_bouton_onglet_diagnostic_ia():
    modale = _lire("templates/partials/modal_resultats_simulation.html")
    debut = modale.index('id="onglet-res-ia"')
    assert 'id="btn-ouvrir-panneau-agents"' in modale[debut:]
    assert 'onclick="ouvrirModalInterpretation()"' in modale[debut:]


def test_ouverture_ferme_la_fenetre_de_resultats():
    js = _lire("static/js/app/gestion_projet.js")
    corps = js[js.index("window.ouvrirModalInterpretation"):js.index("window.fermerModalInterpretation")]
    assert "fermerModalResultatsSimulation" in corps
    assert "genererRapportInterpretation" in corps

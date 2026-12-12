"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P3-48 — le voile de chargement d'un projet reste affiché jusqu'à
        l'affichage de la simulation du bassin restauré (ou de la dernière
        simulation), et la pastille signale le chargement d'un bassin.
================================================================================
"""

from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
APP = RACINE / "static" / "js" / "app"


def _lire(nom: str) -> str:
    return (APP / nom).read_text(encoding="utf-8")


def _corps_fonction(src: str, signature: str) -> str:
    """Corps d'une fonction `window.x = function` jusqu'à sa fermeture `};` en colonne."""
    debut = src.index(signature)
    fin = src.index("\n};", debut)
    return src[debut:fin]


def test_fin_de_chargement_attend_la_simulation_avant_de_retirer_le_voile():
    corps = _corps_fonction(_lire("carte_reseau_etat.js"), "window.finaliserChargementReseau = function")
    # Le voile n'est retiré que dans terminerChargement, appelé après la promesse
    assert corps.count("montrerChargement(false)") == 1
    assert "window._promesseSimBassin" in corps
    assert "attente = chargerDerniereSimulation()" in corps
    assert "Promise.race([attente.catch(() => null), plafond]).then(terminerChargement)" in corps
    # Plafond de sécurité : jamais de blocage indéfini
    assert "setTimeout(resoudre, 30000)" in corps
    # Le message du voile nomme le bassin restauré
    assert "Restauration du bassin" in corps


def test_carte_reseau_delegue_la_fin_de_chargement():
    src = _lire("carte_reseau.js")
    assert "window.finaliserChargementReseau();" in src
    # L'ancienne séquence (voile retiré juste après la restauration) a disparu
    assert "aRestaureBassin = !!window.restaurerDernierBassin()" not in src


def test_simulation_du_bassin_expose_sa_promesse_et_la_pastille_de_chargement():
    src = _lire("bassins_selection_affichage.js")
    corps = src[src.index("window.gererAffichageSimulationPourBassin = function"):]
    corps = corps[: corps.index("\n        };")]
    assert "const _promesse = fetch('/api/v1/simulations/bassin/'" in corps
    assert "window._promesseSimBassin = _promesse;" in corps
    assert "return _promesse;" in corps
    assert "return window._promesseSimBassin;" in corps
    assert "{ status: 'chargement' }" in corps


def test_pastille_connait_l_etat_chargement():
    src = _lire("bassins_selection.js")
    assert "state.status === 'chargement'" in src
    assert "CHARGEMENT DE LA SIMULATION" in src
    assert "window.restaurerDernierBassin = function" in src


def test_derniere_simulation_rend_sa_promesse():
    src = _lire("resultats_actions.js")
    assert "return fetch(_urlLatest" in src


def test_sectorisation_ne_perd_pas_le_bassin_memorise():
    src = _lire("bassins_detection.js")
    i = src.index("highlightCluster(null, clusterLayer);")
    avant, apres = src[i - 400 : i], src[i : i + 250]
    assert "_bassinMemorise = localStorage.getItem('drainpilot_dernier_bassin')" in avant
    assert "localStorage.setItem('drainpilot_dernier_bassin', _bassinMemorise)" in apres

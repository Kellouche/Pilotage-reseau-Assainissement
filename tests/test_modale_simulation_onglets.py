"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-05 — modale « Nouvelle simulation » en volets (menu à gauche, un seul
        sujet affiché), bouton Lancer fixé dans l'en-tête. Garde-fou : tous les
        ids lus pour lancer un calcul restent présents, chacun dans le bon volet,
        et aucun message « durée suffisante » n'est affiché.
================================================================================
"""

import re
from pathlib import Path

import jinja2
import pytest

_ENV = jinja2.Environment(loader=jinja2.FileSystemLoader("templates"), autoescape=True)

_VOLETS = ["bassin", "pluie", "duree", "sol", "etat", "dwf", "raccord", "avance", "resultat"]
_OBLIGATOIRES = {"bassin": ["sim-select-bassin"],
                 "pluie": ["sim-select-scenario", "sim-select-station", "sim-input-intensite-max"],
                 "duree": ["sim-select-duree", "sim-select-step"]}
_OPTIONNELS = {"sol": ["sim-select-typologie-sol", "sim-imperv-pct"],
               "etat": ["sim-etat-colmatage-range", "sim-etat-vieillissement-range",
                        "sim-etat-seuil-pente", "sim-chk-depots-sig"],
               "dwf": ["sim-chk-dwf-actif"],
               "raccord": ["sim-chk-valider-raccordement"],
               "avance": ["sim-pente-moyenne"]}


@pytest.fixture(scope="module")
def html() -> str:
    return _ENV.get_template("partials/modal_simulation.html").render()


def _volet(html: str, nom: str) -> str:
    debut = html.index(f'id="sim-volet-{nom}"')
    suite = [html.index(f'id="sim-volet-{v}"') for v in _VOLETS
             if v != nom and html.index(f'id="sim-volet-{v}"') > debut]
    return html[debut:min(suite) if suite else len(html)]


def test_chaque_volet_a_son_entree_de_menu(html):
    for v in _VOLETS:
        assert html.count(f'id="sim-volet-{v}"') == 1
        assert html.count(f'id="sim-nav-{v}"') == 1


def test_menu_distingue_obligatoire_et_optionnel(html):
    assert ">Obligatoire<" in html and ">Optionnel<" in html
    assert html.index(">Obligatoire<") < html.index('id="sim-nav-bassin"') < html.index(">Optionnel<")


def test_bouton_lancer_dans_l_entete_fixe(html):
    assert html.count('id="btn-run-sim-action"') == 1
    assert 'onclick="declencherSimulationSWMM()"' in html
    assert html.index('id="btn-run-sim-action"') < html.index('class="simmod-corps"')
    assert html.index('id="sim-status-message"') < html.index('class="simmod-corps"')


@pytest.mark.parametrize("volet,ids", list(_OBLIGATOIRES.items()) + list(_OPTIONNELS.items()))
def test_champs_dans_le_bon_volet(html, volet, ids):
    bloc = _volet(html, volet)
    for ident in ids:
        assert f'id="{ident}"' in bloc, f"{ident} absent du volet {volet}"


def test_aucun_id_duplique(html):
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})


def test_resultats_dans_leur_propre_volet(html):
    assert 'id="sim-results-card"' in _volet(html, "resultat")


def test_scripts_et_style_branches_dans_le_cockpit():
    index = Path("templates/index.html").read_text(encoding="utf-8")
    assert "modal_simulation.css" in index
    assert "simulation_onglets.js" in index


def test_duree_suffisante_n_affiche_aucun_message():
    js = Path("static/js/app/resultats_statistiques.js").read_text(encoding="utf-8")
    assert "_da.statut !== 'suffisante'" in js

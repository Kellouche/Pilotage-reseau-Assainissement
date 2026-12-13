"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-09 — cockpit sur téléphone. Contrôles statiques : le rendu est
        validé au navigateur (390×844 et 1366×768). Garde-fou principal : aucune
        règle de la feuille mobile ne doit s'appliquer hors @media, sinon le
        cockpit sur ordinateur serait modifié.
================================================================================
"""

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CSS = (RACINE / "static/css/cockpit_mobile.css").read_text(encoding="utf-8")


def test_aucune_regle_hors_media_query():
    sans_commentaires = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S).strip()
    assert sans_commentaires.startswith("@media (max-width: 820px)")
    # accolades équilibrées et un seul bloc @media englobant tout le fichier
    assert sans_commentaires.count("{") == sans_commentaires.count("}")
    assert sans_commentaires.count("@media") == 1
    assert sans_commentaires.endswith("}")


def test_couvre_les_ecrans_du_parcours():
    for selecteur in ("#sidebar", "#saas-topbar", ".simmod-fenetre",
                      "#modal-resultats-simulation", "#modal-project"):
        assert selecteur in CSS, selecteur


def test_cockpit_charge_la_feuille_et_le_script_mobiles():
    html = (RACINE / "templates/index.html").read_text(encoding="utf-8")
    assert "/static/css/cockpit_mobile.css" in html
    assert "/static/js/app/cockpit_mobile.js" in html
    js = (RACINE / "static/js/app/cockpit_mobile.js").read_text(encoding="utf-8")
    assert "max-width: 820px" in js
    assert "sidebar-collapsed" in js
    # la préférence enregistrée sur PC n'est jamais écrasée par le repli mobile
    assert "localStorage" not in js

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-38 — panneau « Expertise multi-agents » refondu : aucune
        valeur figée de l'ancien panneau, charte dédiée chargée, modules
        chargés avant l'assemblage, identifiants d'onglets conservés,
        outils d'exploitation présents (tri, recherche, CSV, localisation),
        fichiers sous la limite de 600 lignes.
================================================================================
"""
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
JS = RACINE / "static" / "js" / "app"
MODULES = ["panneau_expertise_outils.js", "panneau_expertise_sections.js", "panneau_expertise_decision.js",
           "multi_agents_garde_fou.js", "multi_agents_recommandations.js", "multi_agents_sensibilite.js"]


def _lire(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8")


def test_aucune_valeur_figee_de_l_ancien_panneau():
    code = "\n".join(_lire(JS / m) for m in MODULES[:5])
    for fige in ["703", "117.83", "74.9", "9.334", "240 384 400", "330 964 500", "90,58", "47871",
                 "16026", "14,8", "f₀=76.2", "tc ≈ 15.0", "ratios_decisionnels"]:
        assert fige not in code, fige


def test_charte_et_ordre_de_chargement():
    index = _lire(RACINE / "templates" / "index.html")
    assert "/static/css/panneau_expertise.css" in index
    positions = [index.index(f"/static/js/app/{m}") for m in MODULES]
    assert positions == sorted(positions), "les outils et sections doivent précéder l'assemblage"


def test_identifiants_d_onglets_conserves():
    code = _lire(JS / "multi_agents_recommandations.js") + _lire(JS / "panneau_expertise_outils.js")
    for onglet in ["diag", "gc", "lid", "risk", "finance", "synth", "buffer"]:
        assert f"'{onglet}'" in code
    assert 'id="btn-tab-agent-${id}"' in code and 'id="pane-agent-${id}"' in code
    assert "interpretation-modal-body" in _lire(RACINE / "templates" / "partials" / "modal_interpretation.html")


def test_outils_d_exploitation():
    outils = _lire(JS / "panneau_expertise_outils.js")
    for fonction in ["PE.trier", "PE.filtrer", "PE.exporterCsv", "PE.localiser", "PE.copier", "PE.rouvrir"]:
        assert f"{fonction} = function" in outils, fonction
    assert "'\\ufeff'" in outils  # CSV lisible par Excel (BOM UTF-8)


def test_textes_d_agents_echappes():
    sections = _lire(JS / "panneau_expertise_sections.js") + _lire(JS / "panneau_expertise_decision.js")
    # Les notes passent par PE.note / PE.paragraphes (échappement), jamais injectées brutes
    assert not re.search(r"\$\{\s*(diag|gc|lid|risk|synth|f)\.note_technique\s*\}", sections)


def test_taille_des_fichiers():
    for m in MODULES + ["resultats_statistiques.js"]:
        assert len(_lire(JS / m).splitlines()) <= 600, m
    assert len(_lire(RACINE / "static" / "css" / "panneau_expertise.css").splitlines()) <= 600

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : Tests P2-39 — étude morphologique du bassin et transformation
        pluie-débit : indicateurs de forme sur des formes synthétiques,
        plus long cheminement et pentes, temps de concentration (HEC-22,
        Kirpich), décalages pic à pic / barycentrique avec résolution,
        constats, réponse API, section PDF et fiche du cockpit.
================================================================================
"""

import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest
from src.domain.morphologie_bassin import (
    indicateurs_forme,
    temps_entree_onde_cinematique,
    temps_kirpich,
)
from src.domain.morphologie_inp import lire_donnees_morphologiques
from src.domain.transformation_pluie_debit import (
    VERSION_METHODE,
    analyser_morphologie_pluie_debit,
    decalages_pluie_debit,
    obtenir_morphologie,
)

RACINE = Path(__file__).resolve().parents[1]


def _inp(largeur_m: float = 400.0, hauteur_m: float = 100.0, pente_sb: float = 0.5,
         pentes_conduites=(0.01, 0.01, 0.01)) -> str:
    """Bassin rectangulaire de 2 sous-bassins, 3 conduites en série vers OUT1."""
    l2 = largeur_m / 2
    z = [100.0]
    for p in pentes_conduites:
        z.append(z[-1] - p * 100.0)
    return f"""[OPTIONS]
FLOW_UNITS CMS
[RAINGAGES]
RG1 INTENSITY 0:15 1.0 TIMESERIES TS1
[TIMESERIES]
TS1 00:00 0.0
TS1 00:15 10.0
TS1 00:30 40.0
TS1 00:45 10.0
TS1 01:00 0.0
[SUBCATCHMENTS]
SB_A RG1 N1 {largeur_m * hauteur_m / 2e4:.4f} 60 {hauteur_m:.1f} {pente_sb} 0
SB_B RG1 N3 {largeur_m * hauteur_m / 2e4:.4f} 70 {hauteur_m:.1f} {pente_sb} 0
[SUBAREAS]
SB_A 0.015 0.25 2 5 25 OUTLET
SB_B 0.015 0.25 2 5 25 OUTLET
[JUNCTIONS]
N1 {z[0]} 2 0 0 0
N2 {z[1]} 2 0 0 0
N3 {z[2]} 2 0 0 0
[OUTFALLS]
OUT1 {z[3]} FREE NO
[CONDUITS]
C1 N1 N2 100 0.013 0 0 0 0
C2 N2 N3 100 0.013 0 0 0 0
C3 N3 OUT1 100 0.013 0 0 0 0
[COORDINATES]
N1 0 50
N2 100 50
N3 200 50
OUT1 300 50
[POLYGONS]
SB_A 0 0
SB_A {l2} 0
SB_A {l2} {hauteur_m}
SB_A 0 {hauteur_m}
SB_B {l2} 0
SB_B {largeur_m} 0
SB_B {largeur_m} {hauteur_m}
SB_B {l2} {hauteur_m}
"""


def _resultats(inp: str, vitesse: float = 1.0) -> dict:
    steps = []
    for minute in range(0, 121):
        # Hydrogramme triangulaire : pic à 45 min (centre du bloc 30–45 = 37,5)
        q = max(0.0, 1.0 - abs(minute - 45) / 30.0)
        steps.append({"minute": minute, "outflow_m3s": round(q, 4), "rainfall_mmh": 0.0})
    return {
        "inp_content": inp,
        "outfall_loading_summary": {"OUT1": {"vol_10e6_ltr": 1.0}},
        "conduit_results": {c: {"link_id": c, "max_velocity_ms": vitesse} for c in ("C1", "C2", "C3")},
        "timeseries": {"steps": steps, "peak_rainfall_mmh": 40.0},
    }


# ------------------------------------------------------------------ forme
def test_kc_carre_compact_et_rectangle_allonge():
    carre = indicateurs_forme(lire_donnees_morphologiques(_inp(200.0, 200.0)))
    rect = indicateurs_forme(lire_donnees_morphologiques(_inp(400.0, 100.0)))
    assert carre["indice_compacite_kc"] == pytest.approx(0.28 * 0.8 / math.sqrt(0.04), abs=0.01)  # 1,12
    assert carre["interpretation_forme"] == "bassin compact (proche du cercle)"
    assert rect["indice_compacite_kc"] == pytest.approx(0.28 * 1.0 / math.sqrt(0.04), abs=0.01)  # 1,40
    assert rect["indice_compacite_kc"] > carre["indice_compacite_kc"]
    assert rect["surface_ha"] == pytest.approx(4.0, abs=0.01)


def test_rectangle_equivalent_restitue_le_rectangle():
    rect = indicateurs_forme(lire_donnees_morphologiques(_inp(400.0, 100.0)))["rectangle_equivalent"]
    assert rect["longueur_km"] * 1000 == pytest.approx(400.0, rel=0.02)
    assert rect["largeur_km"] * 1000 == pytest.approx(100.0, rel=0.02)


def test_facteur_de_forme_horton():
    f = indicateurs_forme(lire_donnees_morphologiques(_inp(400.0, 100.0)))
    lb = math.hypot(400.0, 100.0)  # diagonale du rectangle
    assert f["plus_grande_dimension_m"] == pytest.approx(lb, abs=1)
    assert f["facteur_forme_horton_rf"] == pytest.approx(40000.0 / lb ** 2, abs=0.002)


# ------------------------------------------------------------------ réseau et tc
def test_plus_long_cheminement_pentes_et_temps_reseau():
    m = analyser_morphologie_pluie_debit(_resultats(_inp(pentes_conduites=(0.04, 0.01, 0.01)), vitesse=2.0))
    r = m["reseau"]
    assert r["noeud_le_plus_eloigne"] == "N1"
    assert r["longueur_plus_long_cheminement_m"] == 300
    assert r["denivele_m"] == pytest.approx(6.0)
    assert r["pente_moyenne_pct"] == pytest.approx(2.0)
    # I = (ΣL / Σ L/√I)² = (300 / (100/0,2 + 2·100/0,1))² = 0,0144
    assert r["pente_ponderee_pct"] == pytest.approx(1.44, abs=0.01)
    assert r["temps_parcours_reseau_min"] == pytest.approx(300 / 2.0 / 60, abs=0.05)
    assert r["pentes_conduites_uniformes"] is False


def test_pentes_uniformes_signalees_dans_les_constats():
    m = analyser_morphologie_pluie_debit(_resultats(_inp()))
    assert m["reseau"]["pentes_conduites_uniformes"] is True
    assert m["surface"]["pente_uniforme"] is True
    texte = " ".join(m["constats"])
    assert "pente par défaut" in texte and "valeur par défaut" in texte
    assert any("0,50 %" in c for c in m["constats"])  # virgule décimale


def test_formules_hec22_et_kirpich():
    # HEC-22 SI : 6,943/i^0,4 · (n·L/√S)^0,6
    attendu = 6.943 / 40 ** 0.4 * (0.015 * 50 / math.sqrt(0.01)) ** 0.6
    assert temps_entree_onde_cinematique(50, 0.015, 0.01, 40) == pytest.approx(attendu)
    assert temps_kirpich(1000, 0.05) == pytest.approx(0.0195 * 1000 ** 0.77 * 0.05 ** -0.385)
    assert temps_kirpich(0, 0.05) is None and temps_entree_onde_cinematique(50, 0.015, 0, 40) is None


def test_tc_somme_entree_et_reseau():
    m = analyser_morphologie_pluie_debit(_resultats(_inp(), vitesse=1.0))
    tc = m["temps_concentration"]
    assert tc["tc_modele_min"] == pytest.approx(tc["temps_entree_min"] + tc["temps_parcours_reseau_min"], abs=0.11)
    assert tc["temps_entree_base"] == "sous-bassin rattaché au nœud le plus éloigné"
    assert "pente hors 3–10 %" in tc["kirpich_hors_domaine"]


# ------------------------------------------------------------------ décalages
def test_decalage_pic_a_pic_depuis_le_centre_du_bloc_avec_resolution():
    res = _resultats(_inp())
    lag = decalages_pluie_debit(lire_donnees_morphologiques(res["inp_content"]), res["timeseries"])
    assert lag["bloc_pluie_max"] == {"debut_min": 30.0, "fin_min": 45.0, "intensite_mm_h": 40.0}
    assert lag["centre_bloc_pluie_max_min"] == 37.5
    assert lag["decalage_pic_a_pic_min"] == 7.5
    assert lag["decalage_debut_bloc_min"] == 15.0          # ancienne mesure (début de bloc)
    assert lag["resolution_pic_a_pic_min"] == 8.0           # 15/2 + 1/2
    # Pluie symétrique centrée sur 37,5 min, hydrogramme symétrique sur 45 min
    assert lag["barycentre_pluie_min"] == pytest.approx(37.5)
    assert lag["decalage_barycentrique_min"] == pytest.approx(7.5, abs=0.1)
    assert lag["hydrogramme_tronque"] is False


def test_hydrogramme_tronque_signale():
    res = _resultats(_inp())
    for s in res["timeseries"]["steps"]:
        s["outflow_m3s"] = 1.0 if s["minute"] >= 45 else 0.5
    m = analyser_morphologie_pluie_debit(res)
    assert m["transformation"]["hydrogramme_tronque"] is True
    assert any("non revenu à l'étiage" in c for c in m["constats"])


# ------------------------------------------------------------------ robustesse
def test_sans_inp_non_disponible_et_jamais_d_exception():
    assert analyser_morphologie_pluie_debit({})["statut"] == "non_disponible"
    assert analyser_morphologie_pluie_debit({"inp_content": "[TITLE]\nrien"})["statut"] == "calcule"
    assert analyser_morphologie_pluie_debit({"inp_content": 12})["statut"] == "erreur"


def test_obtenir_morphologie_reutilise_l_etude_stockee_a_jour():
    stockee = {"statut": "calcule", "version_methode": VERSION_METHODE, "marque": 1}
    assert obtenir_morphologie({"morphologie_bassin": stockee}) is stockee
    perimee = {"statut": "calcule", "version_methode": "ancienne"}
    assert obtenir_morphologie({"morphologie_bassin": perimee, "inp_content": _inp()})["version_methode"] == VERSION_METHODE


def test_reponse_api_expose_la_morphologie():
    from api.services.simulation_execution_service import construire_reponse_simulation
    rep = construire_reponse_simulation(_resultats(_inp()), cached=True)
    assert rep["morphologie_bassin"]["statut"] == "calcule"
    assert rep["morphologie_bassin"]["forme"]["indice_compacite_kc"] is not None


def test_moteur_stocke_la_morphologie():
    source = (RACINE / "src/domain/moteur_swmm/moteur.py").read_text(encoding="utf-8")
    assert 'kpis["morphologie_bassin"] = analyser_morphologie_pluie_debit(kpis)' in source


# ------------------------------------------------------------------ PDF et cockpit
def test_section_pdf_morphologie():
    from reportlab.platypus import Paragraph
    from src.domain import rapport_pdf_charte as ch
    from src.domain.rapport_pdf_gabarit import Titres
    from src.domain.rapport_pdf_story_morphologie import story_morphologie

    st = ch.Styles()

    def _texte(flowables):
        out = []
        for f in flowables:
            if isinstance(f, Paragraph):
                out.append(f.getPlainText())
            for attr in ("_content", "_cellvalues"):
                v = getattr(f, attr, None)
                if v:
                    out.append(str(v))
        return " ".join(out)

    s = story_morphologie(_resultats(_inp()), Titres(st), st)
    texte = _texte(s)
    assert "Morphologie du bassin et transformation pluie-débit" in texte
    assert "Gravelius" in texte and "barycentrique" in texte and "7,5" in texte
    vide = _texte(story_morphologie({}, Titres(st), st))
    assert "Étude morphologique indisponible" in vide


def test_fiche_cockpit_sans_interpretation_par_ceff():
    hyeto = (RACINE / "static/js/app/hyeto_hydro.js").read_text(encoding="utf-8")
    fiche = (RACINE / "static/js/app/fiche_pluie_debit.js").read_text(encoding="utf-8")
    index = (RACINE / "templates/index.html").read_text(encoding="utf-8")
    assert "Bassin très réactif" not in hyeto and "Temps de concentration très court" not in hyeto
    assert "window.afficherFichePluieDebit()" in hyeto and "completerBadgeDecalage" in hyeto
    for cle in ("indice_compacite_kc", "decalage_pic_a_pic_min", "resolution_pic_a_pic_min",
                "decalage_barycentrique_min", "tc_modele_min", "constats"):
        assert cle in fiche
    assert index.index("fiche_pluie_debit.js") < index.index("hyeto_hydro.js")


NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="node absent")
def test_badge_decalage_lit_morphologie_au_premier_niveau_de_la_reponse():
    """La réponse API porte morphologie_bassin au premier niveau (kpis est une liste fermée) :
    le badge Δt doit la lire là, sinon il garde l'ancien « Δt (Lag) »."""
    fiche = (RACINE / "static/js/app/fiche_pluie_debit.js").read_text(encoding="utf-8")
    res = {"kpis": {}, "morphologie_bassin": {"statut": "calcule", "transformation": {
        "statut": "calcule", "decalage_pic_a_pic_min": 6.5, "resolution_pic_a_pic_min": 8.0,
        "decalage_barycentrique_min": 12.25}}}
    script = (
        "const badge = { innerHTML: 'ancien', title: '' };\n"
        "globalThis.window = globalThis;\n"
        "globalThis.document = { getElementById: (id) => id === 'badge-hyeto-lag' ? badge : null };\n"
        f"window._dernierResultatSimulation = {json.dumps(res)};\n"
        + fiche
        + "\nwindow.completerBadgeDecalage();\nprocess.stdout.write(badge.innerHTML);\n"
    )
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    assert "Δt pic à pic" in out.stdout and "barycentrique" in out.stdout

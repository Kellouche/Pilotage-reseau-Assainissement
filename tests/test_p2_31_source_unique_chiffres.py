"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : P2-31 — une source par chiffre affiché (contradictions C1, C2, C3 de
        l'audit d'usage) : compteurs de regards repris du moteur (débordants
        ≠ en charge), volume débordé à la résolution du rapport SWMM, surface
        de bassin nommée (emprise ≠ surface simulée), plus aucune valeur de
        repli inventée (surface, pluie, nombre de débordements, volume).
================================================================================
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS_APP = ROOT / "static" / "js" / "app"
CHIFFRES_JS = JS_APP / "chiffres_resultats.js"
NODE = shutil.which("node")


def _executer_js(expression: str):
    """Charge chiffres_resultats.js dans node (window simulé) et évalue une expression."""
    script = (
        "globalThis.window = globalThis;\n"
        + CHIFFRES_JS.read_text(encoding="utf-8")
        + f"\nprocess.stdout.write(JSON.stringify({expression}));\n"
    )
    res = subprocess.run([NODE, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


# Résultats nodaux au format du moteur (analyse_rapport_impl) : 3 débordants dont
# un à volume rapporté nul (arrondi du .rpt), 1 en charge seulement, 1 libre.
NOEUDS = {
    "R1": {"status": "flooded", "flood_volume_m3": 12.0, "hours_flooded": 0.4},
    "R2": {"status": "flooded", "flood_volume_m3": 0.0, "hours_flooded": 0.05},
    "R3": {"status": "flooded", "flood_volume_m3": 3.0, "hours_flooded": 0.1},
    "R4": {"status": "surcharged", "flood_volume_m3": 0.0},
    "R5": {"status": "normal", "flood_volume_m3": 0.0},
}


# --- C2 / C3 : compteurs et volume -------------------------------------------

@pytest.mark.skipif(not NODE, reason="node absent")
def test_c2_compteurs_repris_du_moteur():
    kpis = {"flooded_nodes_count": 51, "surcharged_nodes_count": 61}
    c = _executer_js(f"window.compteursRegardsMoteur({json.dumps(kpis)}, {json.dumps(NOEUDS)})")
    assert c["debordants"] == 51          # valeur moteur, pas un recomptage local
    assert c["enCharge"] == 61            # « en charge » = définition du moteur (débordants inclus)
    assert c["enChargeSeulement"] == 10
    assert c["debordantsSousResolution"] == 1


@pytest.mark.skipif(not NODE, reason="node absent")
def test_c2_recomptage_seulement_sans_kpi_moteur():
    c = _executer_js(f"window.compteursRegardsMoteur({{}}, {json.dumps(NOEUDS)})")
    assert (c["debordants"], c["enCharge"], c["enChargeSeulement"]) == (3, 4, 1)


@pytest.mark.skipif(not NODE, reason="node absent")
def test_c3_volume_nul_d_un_regard_debordant_n_est_pas_zero():
    v = _executer_js("[window.formaterVolumeDeborde(0, true), window.formaterVolumeDeborde(0, false),"
                     " window.formaterVolumeDeborde(12, true), window.formaterVolumeDeborde(null, true)]")
    assert v == ["< 0,5 m³", "0 m³", "12.0 m³", "< 0,5 m³"]


def test_c2_bandeau_sans_recomptage_local_ni_libelle_ambigu():
    remplir = (JS_APP / "resultats_statistiques_remplir.js").read_text(encoding="utf-8")
    assert "window.compteursRegardsMoteur(k, nRes)" in remplir
    assert "flooding_m3 && n.flooding_m3 > 0)) floodedCount++" not in remplir
    modal = (ROOT / "templates" / "partials" / "modal_resultats_simulation.html").read_text(encoding="utf-8")
    assert ">Regards en charge<" not in modal
    assert ">Regards débordants · en charge<" in modal


def test_c3_un_seul_format_de_volume_deborde():
    for js in JS_APP.glob("*.js"):
        assert "< 0.05 m³" not in js.read_text(encoding="utf-8"), js.name
    index = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert index.index("chiffres_resultats.js") < index.index("resultats_statistiques_remplir.js")


# --- C1 : surface nommée -------------------------------------------------------

@pytest.mark.skipif(not NODE, reason="node absent")
def test_c1_surface_simulee_si_meme_bassin_sinon_emprise_nommee():
    prepa = ("(() => { window._dernierResultatSimulation = {meta: {cluster_id: 'B1', total_area_ha: 31.01, buffer_m: 35}};"
             " window._simCorrespondAuBassin = (s, c) => String(s.meta.cluster_id) === String(c);"
             " return [window.surfaceBassinTexte('B1', {surface_ha: 20.72}),"
             " window.surfaceBassinTexte('B2', {surface_ha: 20.72}),"
             " window.surfaceSimuleeTexte({total_area_ha: 31.01}),"
             " window.surfaceSimuleeTexte({})]; })()")
    assert _executer_js(prepa) == [
        "31.01 ha simulés (tampon 35 m)", "20.72 ha d'emprise", "31.01 ha simulés (tampon inclus)", None,
    ]


def test_c1_selecteur_et_fiches_nomment_la_surface():
    affichage = (JS_APP / "bassins_selection_affichage.js").read_text(encoding="utf-8")
    assert affichage.count("(emprise ${f.properties.surface_ha} ha)") == 2
    for nom in ("bassins_detection.js", "bassins_selection.js"):
        assert "window.surfaceBassinTexte(" in (JS_APP / nom).read_text(encoding="utf-8"), nom
    assert "window.surfaceSimuleeTexte(m)" in (JS_APP / "bassins_selection_menu.js").read_text(encoding="utf-8")


# --- Plus de valeur de repli inventée -----------------------------------------

VALEURS_INVENTEES = [r"\b117\.67\b", r"\b53\.23\b", r"or 131\b", r"or 8970\.0", r"\|\| 74\.9\b"]


@pytest.mark.parametrize("motif", VALEURS_INVENTEES)
def test_aucune_valeur_de_repli_d_un_autre_reseau(motif):
    fichiers = list((ROOT / "src").rglob("*.py")) + list((ROOT / "api").rglob("*.py")) + list(JS_APP.glob("*.js"))
    fautifs = [f.name for f in fichiers if re.search(motif, f.read_text(encoding="utf-8", errors="ignore"))]
    assert not fautifs, (motif, fautifs)


def test_bilan_hydrologique_absent_reste_absent():
    from src.domain.moteur_swmm.timeseries_extractor import enrichir_timeseries_pluie

    ts = {"status": "SUCCESS", "steps": [
        {"minute": 0, "time_str": "00:00", "outflow_m3s": 0.0},
        {"minute": 5, "time_str": "00:05", "outflow_m3s": 1.0},
        {"minute": 10, "time_str": "00:10", "outflow_m3s": 0.5},
    ]}
    res = enrichir_timeseries_pluie(ts, {"meta": {}})
    assert res.get("total_surface_ha") is None
    assert res.get("total_rain_volume_m3") is None
    assert res.get("runoff_coefficient") is None


def test_finance_zero_debordement_reste_zero():
    from src.domain.agents_expertise.agent5_finance import AgentFinancierEtVariantes

    res = AgentFinancierEtVariantes().analyser_variantes(
        kpis={"flooded_nodes_count": 0, "total_outflow_m3": 0}, gc={}, lid={}, meta={})
    ratios = json.dumps(res, ensure_ascii=False, default=str)
    assert '"cout_par_debordement_resorbe_dzd": null' in ratios
    assert '"cout_par_m3_eau_regule_dzd": null' in ratios
    src = (ROOT / "src" / "domain" / "agents_expertise" / "agent5_finance.py").read_text(encoding="utf-8")
    assert "or 131" not in src and "or 8970" not in src  # plus de repli d'un autre réseau
    assert "if nb_debordements > 0 else None" in src

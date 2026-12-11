"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-41 — synthèse d'expertise imprimable (« Imprimer la
        synthèse ») : aucune valeur figée, ordre de chargement, et génération
        réelle du document par Node à partir d'un résultat « à plat »
        (valeurs restituées, texte échappé, pas de « undefined »/« NaN »).
================================================================================
"""
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
JS = RACINE / "static" / "js" / "app"
MODULES = ["rapport_libelles.js", "rapport_sections.js", "rapport_sections_decision.js", "rapport_print.js"]


def _source(nom):
    return (JS / nom).read_text(encoding="utf-8")


def test_aucune_valeur_figee_dans_le_document():
    # En-têtes exclus : ils citent les anciennes valeurs figées
    texte = "".join(re.sub(r"^\s*/\*\*.*?\*/", "", _source(n), flags=re.S) for n in MODULES[:3])
    for fige in ["Chlef", "76.2", "13.2", "4.14", "tc ≈ 15", "=== 45", "buffer_m || 35", "\\text", "$I_{max}",
                 "Habitat mixte urbain", "1 200 m", "-35%", "(Réf. 010501)"]:
        assert fige not in texte, fige


def test_ordre_de_chargement_et_taille():
    index = (RACINE / "templates" / "index.html").read_text(encoding="utf-8")
    positions = [index.index(f"/static/js/app/{n}") for n in MODULES]
    assert positions == sorted(positions)
    for n in MODULES:
        assert _source(n).count("\n") < 600, n


def _resultat():
    variantes = [
        {"id": "V1", "nom": "Variante 1 : 100 % tout-réseau", "cout_total_dzd": 1_000_000, "score_resilience": 6.0,
         "criteres_score": {"capacite_pct": 100.0, "ecretement_pct": 0.0}, "statut": "NON RETENU"},
        {"id": "V3", "nom": "Variante 3 : Mixte optimisée", "cout_total_dzd": 800_000, "score_resilience": None,
         "recalibrage_ml": 120.5, "volume_retention_m3": 900, "statut": "RECOMMANDÉ OFFICIELLEMENT"},
    ]
    return {
        "peak_outflow_m3s": 5.028, "total_outflow_m3": 17_770.0, "flooded_nodes_count": 2,
        "routing_continuity_error_pct": 0.12, "project_name": "Projet <script>alert(1)</script>",
        "meta": {"bassin_nom": "Zone 03", "total_area_ha": 15.08, "buffer_m": 35,
                 "pluvio_station": "Station témoin", "hydro_params": {"horton_f0": 75.0, "imperv_pct": 65.0},
                 "hydro_provenance": {"horton_f0": "defaut"}},
        "node_results": {"N1": {}, "N2": {}, "N3": {}},
        "conduit_results": {"C_1": {}, "C_2": {}},
        "buffer_sensitivity": {"active_buffer_m": 35, "recommended_buffer_m": 45, "curve": [
            {"buffer_m": 35, "surface_ha": 15.08, "peak_flow_m3s": 5.028, "volume_m3": 17770, "gain_pct": 0},
            {"buffer_m": 45, "surface_ha": 17.52, "peak_flow_m3s": 5.712, "volume_m3": 20645, "gain_pct": 16.2,
             "is_recommended": True}]},
        "agents_expertise": {
            "diagnostic_causal": {"nb_debordements": 2, "nb_surcharges": 1,
                                  "flooded_nodes": [{"node_id": "N1", "flood_volume_m3": 386.0},
                                                    {"node_id": "N2", "flood_volume_m3": 14.0}],
                                  "surcharged_links": [{"cid": "C_1", "flow_ratio": 1.4, "depth_ratio": 1.0}]},
            "synthese_executive": {"verdict": "VULNÉRABILITÉ ÉLEVÉE", "score_resilience_reseau": 38,
                                   "detail_resilience": {"regards_sans_debordement_pct": 31.7, "troncons_hors_charge_pct": 10.2,
                                                         "volume_contenu_pct": 74.4, "ponderation": "40/30/30"}},
            "analyse_variantes_financiere": {"variantes": variantes, "variante_recommandee": "V3",
                                             "economie_realisee_dzd": 200_000, "economie_pourcentage": 20.0},
            "prescriptions_genie_civil": {"nb_troncons_a_recalibrer": 1, "metres_lineaires_totaux": 1613.8,
                                          "decomposition_bpu": {"terrassement_blindage_pct": 30.0,
                                                                "montant_terrassement_dzd": 27_488_100.0}},
            "matrice_risques": {"synthese": {"nb_p1_critique": 1}, "actions_liste": [
                {"priorite": "P1", "cible": "C_1", "action_requise": "Recalibrage", "estimation_cout_dzd": 10}]},
        },
    }


HARNAIS = """
const fs = require('fs'); const vm = require('vm');
const ctx = { console, Date, Number, String, Math, Object, Array, JSON, isNaN, isFinite, RegExp };
ctx.window = ctx; vm.createContext(ctx);
for (const f of process.argv.slice(2, -1)) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, { filename: f });
const sim = JSON.parse(fs.readFileSync(process.argv[process.argv.length - 1], 'utf8'));
process.stdout.write(ctx._construireHtmlRapportDiagnostic(sim));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js requis")
def test_document_genere_depuis_un_resultat_a_plat(tmp_path):
    harnais = tmp_path / "harnais.js"
    harnais.write_text(HARNAIS, encoding="utf-8")
    donnees = tmp_path / "sim.json"
    donnees.write_text(json.dumps(_resultat()), encoding="utf-8")
    fichiers = [str(JS / n) for n in MODULES[:3]]
    sortie = subprocess.run(["node", str(harnais), *fichiers, str(donnees)], capture_output=True,
                            text=True, encoding="utf-8", timeout=60, check=True).stdout
    corps = re.sub(r"<style>.*?</style>", " ", sortie, flags=re.S)
    texte = html.unescape(re.sub(r"<[^>]+>", " ", corps))
    texte = re.sub(r"\s+", " ", texte.replace("\u202f", " ").replace("\xa0", " "))
    assert "<script>alert(1)" not in sortie and "&lt;script&gt;" in sortie
    for attendu in ["5,028 m³/s", "17 770 m³", "2 / 3", "1 / 2", "38 / 100", "400 m³", "Station témoin",
                    "75,0 mm/h", "valeur par défaut", "Terrassement et blindage (30 %) 27 488 100,00 DA",
                    "Total du programme : 1 conduites (1 613,8 ml)", "à évaluer par simulation de la variante",
                    "capacité 100 % · écrêtement 0 %", "Rayon recommandé : 45 m", "Simulé", "Recommandé",
                    "Analyse multicritère des variantes d'aménagement et décision d'investissement"]:
        assert attendu in texte, attendu
    for interdit in ["undefined", "NaN", "null", "[object Object]"]:
        assert interdit not in texte, interdit

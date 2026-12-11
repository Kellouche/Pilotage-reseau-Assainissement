"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-41/P3-42 — note de décision imprimable : aucune valeur
        figée, ordre de chargement, et génération réelle du document par
        Node à partir d'un résultat « à plat » (valeurs restituées, texte
        échappé, pas de « undefined »/« NaN »), structure courte de la note
        (aucune liste exhaustive, arbitrage chiffré, budget réconcilié).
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
         "recalibrage_ml": 140.0, "nb_troncons": 2, "volume_retention_m3": 0,
         "criteres_score": {"capacite_pct": 100.0, "ecretement_pct": 0.0}, "statut": "NON RETENU",
         "risque_aval": "ÉLEVÉ (report direct)", "emprise_fonciere": "Nulle", "delai_mois": "18 à 24 mois"},
        {"id": "V3", "nom": "Variante 3 : Mixte optimisée — recalibrage ciblé", "cout_total_dzd": 1_450_000,
         "cout_retention_dzd": 450_000, "score_resilience": 10.0, "recalibrage_ml": 120.5, "nb_troncons": 1,
         "volume_retention_m3": 900, "criteres_score": {"capacite_pct": 100.0, "ecretement_pct": 100.0},
         "statut": "RECOMMANDÉ", "risque_aval": "Minimal", "emprise_fonciere": "Modérée", "delai_mois": "10 à 14 mois"},
    ]
    # 12 regards déversants : la note n'en montre que 5 (listes complètes au PDF)
    deb = [{"node_id": f"N{i}", "flood_volume_m3": float(100 - i), "hours_flooded": 0.5} for i in range(12)]
    deb.append({"node_id": "N99", "flood_volume_m3": 0.0, "hours_flooded": 0.01})
    return {
        "simulation_id": "5f362b34-79a5-4ecc-bca3-eaa5ed8f0d54",
        "peak_outflow_m3s": 5.028, "peak_time_str": "01:15", "total_outflow_m3": 17_770.0, "total_runoff_volume_m3": 23_820.0,
        "flooded_nodes_count": 13, "runoff_continuity_error_pct": -0.36, "routing_continuity_error_pct": 0.12,
        "pluvio_periode_retour": "T = 10 ans", "pluvio_intensite_max_mmh": 92.4, "pluvio_hauteur_totale_mm": 48.0,
        "project_name": "Projet <script>alert(1)</script>",
        "meta": {"bassin_nom": "Zone 03", "total_area_ha": 15.08, "buffer_m": 35, "duree_heures": 4,
                 "source_altimetrique": "Pente moyenne utilisateur (1.0%)",
                 "hydro_provenance": {"horton_f0": "defaut", "imperv_pct": "projet"}},
        "node_results": {**{f"N{i}": {"type": "JUNCTION"} for i in range(20)}, "OUT_1": {"type": "OUTFALL"}},
        "conduit_results": {"C_1": {}, "C_2": {}, "C_3": {}},
        "buffer_sensitivity": {"active_buffer_m": 35, "recommended_buffer_m": 45, "curve": [
            {"buffer_m": 35, "surface_ha": 15.08, "peak_flow_m3s": 5.028},
            {"buffer_m": 45, "surface_ha": 17.52, "peak_flow_m3s": 5.712, "is_recommended": True}]},
        "agents_expertise": {
            "diagnostic_causal": {"nb_debordements": 13, "nb_surcharges": 2, "nb_goulots": 0, "flooded_nodes": deb,
                                  "surcharged_links": [{"cid": "C_1", "flow_ratio": 1.4, "upstream": "N1", "downstream": "N2"},
                                                       {"cid": "C_2", "flow_ratio": 0.9}]},
            "controle_modele_hydraulique": {"fiabilite_modele": "SAIN"},
            "analyse_variantes_financiere": {
                "variantes": variantes, "variante_recommandee": "V3", "methode_score": "Score sur 10 = 60/40.",
                "regle_decision": "Meilleur score, puis moindre coût.",
                "ratios_directeurs": {"van_actualisee_20ans_dzd": -300_000, "dommages_annuels_evites_dzd": 60_000,
                                      "population_protegee_hab": 1915, "payback_annees": 24.2, "taux_actualisation_pct": 6.0}},
            "prescriptions_genie_civil": {"nb_troncons_a_recalibrer": 1, "nb_troncons_suffisants_remous": 1,
                                          "metres_lineaires_totaux": 120.5, "cout_global_estime_dzd": 1_000_000,
                                          "prescriptions": [{"cid": "C_1", "diam_actuel_mm": 400, "diam_prescrit_mm": 600,
                                                             "materiau": "PEHD", "longueur_m": 120.5}]},
            "solutions_hydrologie_durable": {"surface_bassin_m2": 500},
            "matrice_risques": {
                "synthese": {"nb_p1_critique": 1, "nb_p2_majeur": 0, "nb_p3_maintenance": 0, "cout_p1_dzd": 1_000_000,
                             "cout_p2_dzd": 0, "cout_p3_dzd": 0, "cout_total_dzd": 1_000_000},
                "regards_sous_surveillance": ["N99"],
                "actions_liste": [{"priorite": "P1", "cible": "C_1 (N1→N2)", "type_risque": "Submersion voirie au regard N1 (99 m³)",
                                   "action_requise": "Recalibrage", "estimation_cout_dzd": 1_000_000}]},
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
    for attendu in ["Note de décision", "Assainissement pluvial du bassin Zone 03", "Rapport détaillé : DP-5F362B34",
                    "13 regard(s) sur 20 atteignent la surface, dont 12 déversent", "5,03 m³/s", "atteint à 01:15",
                    "Décision proposée", "Retenir la Variante 3 : Mixte optimisée (1,5 M DA)",
                    "Insuffisance de capacité : 1 tronçon(s)", "Mise en charge par remous : 1 tronçon(s)",
                    "P1 C_1 : Recalibrage", "Ces 5 regards concentrent", "1 regard(s) atteignent le tampon sans déversement mesurable",
                    "Ø 400 → DN 600", "10,0 / 10", "RECOMMANDÉ", "coûte 0,5 M DA de plus que la Variante 1",
                    "900 m³ de stockage", "n'amortissent pas l'investissement", "Enveloppe globale",
                    "Faire lever les cotes radier", "Valider les paramètres hydrologiques laissés à leur valeur par défaut : infiltration f₀.",
                    "Surveiller en épisode pluvieux les 1 regard(s)", "la surface drainée augmente de 16 % et le débit de pointe de 14 %",
                    "erreur de continuité maximale 0,36 %"]:
        assert attendu in texte, attendu
    # Note courte : ni liste exhaustive des regards, ni bordereau, ni sections du rapport PDF
    for absent in ["N11", "Bordereau", "Matrice comparative", "Sensibilité au rayon tampon", "Note exécutive"]:
        assert absent not in texte, absent
    for interdit in ["undefined", "NaN", "null", "[object Object]"]:
        assert interdit not in texte, interdit

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Objet : P2-02 — Tests unitaires des métriques précision/rappel/F1 contre la
        vérité terrain (scripts/metriques_verite_terrain.py).
================================================================================
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from metriques_verite_terrain import calculer_metriques, evaluer_gate  # noqa: E402


def _analyse():
    return {"anomalies": {
        "inversions_sens_ecoulement": [
            {"cle_anomalie": "K1", "id_conduite": "C1"},
            {"cle_anomalie": "K2", "id_conduite": "C2"},
        ],
        "pentes_suspectes": [
            {"cle_anomalie": "K3", "id_conduite": "C3"},
        ],
        "donnees_manquantes": [{"cle_anomalie": "KX"}],  # exclue
    }}


def _verite():
    return {"entrees": [
        # K1 réel détecté -> TP ; K_ABSENT réel non détecté -> FN ;
        # K3 labellisé faux positif mais présent -> FP ; K4 faux positif
        # absent -> négatif OK
        {"cle_anomalie": "K1", "categorie": "inversions_sens_ecoulement",
         "verdict": "anomalie_reelle", "source": "expert_x"},
        {"cle_anomalie": "K_ABSENT", "categorie": "inversions_sens_ecoulement",
         "verdict": "anomalie_reelle", "source": "expert_x"},
        {"cle_anomalie": "K3", "categorie": "pentes_suspectes",
         "verdict": "faux_positif", "source": "revue_hydraulicien"},
        {"cle_anomalie": "K4", "categorie": "pentes_suspectes",
         "verdict": "faux_positif", "source": "revue_hydraulicien"},
        {"cle_anomalie": "K5", "categorie": "inversions_sens_ecoulement",
         "verdict": "a_verifier", "source": "echantillon"},
        {"cle_anomalie": "KC", "categorie": "inversions_sens_ecoulement",
         "verdict": "anomalie_reelle", "source": "consensus"},
    ]}


def test_metriques_tp_fp_fn():
    r = calculer_metriques(_analyse(), _verite())
    inv = r["par_categorie"]["inversions_sens_ecoulement"]
    assert (inv["tp"], inv["fp"], inv["fn"]) == (1, 0, 1)
    assert inv["precision"] == 1.0
    assert inv["rappel"] == 0.5
    assert abs(inv["f1"] - 2 / 3) < 1e-6
    assert inv["a_verifier"] == 1

    pen = r["par_categorie"]["pentes_suspectes"]
    assert (pen["tp"], pen["fp"], pen["fn"]) == (0, 1, 0)
    assert pen["precision"] == 0.0
    assert pen["negatifs_ok"] == 1


def test_consensus_hors_score_officiel():
    r = calculer_metriques(_analyse(), _verite())
    # KC (consensus, absent du rapport) -> FN dans le bucket consensus,
    # pas dans le officiel.
    assert r["consensus"]["inversions_sens_ecoulement"]["fn"] == 1
    assert r["par_categorie"]["inversions_sens_ecoulement"]["fn"] == 1  # K_ABSENT seul


def test_categorie_exclue_donnees_manquantes():
    r = calculer_metriques(_analyse(), _verite())
    assert "donnees_manquantes" not in r["par_categorie"]


def test_gate_seuils():
    v, a = _verite(), _analyse()
    r = calculer_metriques(a, v)
    # Assez de labels ? non (2-3 par catégorie) -> gate passe sans verdict
    assert evaluer_gate(r, 0.9, 0.9) == 0
    # 6 faux positifs labellisés ET détectés -> precision effondrée
    for i in range(6):
        v["entrees"].append({
            "cle_anomalie": f"F{i}", "categorie": "inversions_sens_ecoulement",
            "verdict": "faux_positif", "source": "expert_x"})
        a["anomalies"]["inversions_sens_ecoulement"].append(
            {"cle_anomalie": f"F{i}"})
    r2 = calculer_metriques(a, v)
    # inversions : TP=1 FP=6 FN=1 -> precision 1/7≈0.14 < 0.9 -> échec
    assert evaluer_gate(r2, 0.9, 0.9) == 1


def test_labels_cockpit_sans_categorie():
    """Labels exportés du cockpit (usage_metier) : la catégorie est
    résolue dynamiquement depuis le rapport via cle_anomalie."""
    verite = {"entrees": [
        {"cle_anomalie": "K1", "categorie": "", "verdict": "anomalie_reelle",
         "source": "usage_metier"},
        {"cle_anomalie": "K3", "categorie": "", "verdict": "faux_positif",
         "source": "usage_metier"},
        {"cle_anomalie": "K_ABSENT", "categorie": "", "verdict": "anomalie_reelle",
         "source": "usage_metier"},
    ]}
    r = calculer_metriques(_analyse(), verite)
    inv = r["par_categorie"]["inversions_sens_ecoulement"]
    assert (inv["tp"], inv["fn"]) == (1, 0)
    pen = r["par_categorie"]["pentes_suspectes"]
    assert pen["fp"] == 1
    # K_ABSENT n'est plus détecté : sa catégorie est irrésoluble ->
    # bucket « inconnue » (honnête : impossible à rattacher).
    assert r["par_categorie"]["inconnue"]["fn"] == 1


def test_labels_cockpit_categorie_resolue_a_l_ecriture():
    """Quand le statut a stocké la catégorie (type_anomalie résolu au
    POST), l'export l'émet et les métriques l'utilisent même si
    l'anomalie n'est plus détectée."""
    verite = {"entrees": [
        {"cle_anomalie": "K_ABSENT", "categorie": "pentes_suspectes",
         "verdict": "anomalie_reelle", "source": "usage_metier"},
    ]}
    r = calculer_metriques(_analyse(), verite)
    assert r["par_categorie"]["pentes_suspectes"]["fn"] == 1
    assert "inconnue" not in r["par_categorie"]

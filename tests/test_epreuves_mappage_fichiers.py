"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : Fichiers d'épreuve du mappage des couches (data/epreuves_mappage/) :
        présence, couches et décomptes conformes à LISEZMOI.md, plafond de la
        Version Démo respecté par A et B et dépassé par le leurre de C.
================================================================================
"""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from pathlib import Path  # noqa: E402

import pyogrio  # noqa: E402
import pytest  # noqa: E402

DOSSIER = Path(__file__).resolve().parent.parent / "data" / "epreuves_mappage"
PLAFOND_DEMO = 2000  # regards, plan demo (api/core/quotas.py)


def _decomptes(nom_fichier):
    chemin = DOSSIER / nom_fichier
    assert chemin.exists(), f"fichier d'épreuve absent : {chemin}"
    return {n: pyogrio.read_info(chemin, layer=n)["features"] for n, _ in pyogrio.list_layers(chemin)}


def test_notice_presente():
    assert (DOSSIER / "LISEZMOI.md").exists()


def test_fichier_a_noms_neutres():
    d = _decomptes("A_couches_anonymes.gpkg")
    assert d["Calque_P1"] == 1587 and d["Calque_L1"] == 1595
    assert d["Calque_P2"] == 28 and d["Calque_P3"] == 22 and d["Calque_P4"] == 2
    assert sum(1 for n in d if n.startswith("log_")) == 8
    assert d["Calque_P1"] <= PLAFOND_DEMO


@pytest.mark.parametrize("couche,attendu", [
    ("collecteurs_2019", 1587), ("regards_lineaires", 1595), ("Station Nord", 28),
    ("Réseau EU (copie) l'été-2024", 22), ("Calque P4", 2), ("regards", 300), ("Calque_Z1", 1),
])
def test_fichier_b_pieges(couche, attendu):
    assert _decomptes("B_difficulte_maximale.gpkg")[couche] == attendu


def test_fichier_b_colonnes_renommees():
    chemin = DOSSIER / "B_difficulte_maximale.gpkg"
    regards = pyogrio.read_info(chemin, layer="collecteurs_2019")["fields"].tolist()
    canalisations = pyogrio.read_info(chemin, layer="regards_lineaires")["fields"].tolist()
    assert "IDENT" in regards and "Code" not in regards
    assert {"N_DEB", "N_FIN"} <= set(canalisations) and "ID_AMONT" not in canalisations


def test_fichier_c_leurre_depasse_le_plafond():
    d = _decomptes("C_piege_quota.gpkg")
    assert d["Calque_P1"] == 1587 <= PLAFOND_DEMO
    assert d["Calque_P9"] > PLAFOND_DEMO

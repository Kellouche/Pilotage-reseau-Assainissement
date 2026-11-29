# -*- coding: utf-8 -*-
"""
Tests de la configuration qualité par projet (seuils détecteurs,
grille de poids sévérité, seuils du verdict) — src/qualite_seuils.py
+ persistance projects.qualite_config + endpoints /qualite/config.
"""
import os
from pathlib import Path

import pytest

os.environ.setdefault("TESTING", "true")

from src.qualite_seuils import (
    SEUILS_QUALITE_DEFAUT,
    POIDS_SEVERITE_DEFAUT,
    config_bare,
    config_effective,
    fusionner_config,
)
from api.services.qualite_config_service import empreinte_config
from src.analyse_qualite_gpkg import analyser_qualite_gpkg


def _trouver_gpkg_ville() -> Path:
    for p in Path("uploads").glob("*/network_Assainissement_Ville.gpkg"):
        return p
    return None


GPKG_VILLE = _trouver_gpkg_ville()
pytestmark_db = pytest.mark.skipif(
    GPKG_VILLE is None or not GPKG_VILLE.exists(),
    reason="GPKG Assainissement_Ville absent (jeu de test non disponible)",
)


# ---------------------------------------------------------------------------
# Défauts & fusion
# ---------------------------------------------------------------------------

def test_config_effective_defauts():
    cfg = config_effective(None)
    assert cfg["source"] == "defauts"
    assert cfg["seuils"]["verdict_conforme_min"] == 95.0
    assert cfg["seuils"]["deconnexion_seuil_m"] == 50.0
    assert cfg["poids_severite"] == POIDS_SEVERITE_DEFAUT


def test_config_effective_surcharges():
    brut = {
        "seuils": {"verdict_conforme_min": 90.0, "cle_inconnue": 1.0},
        "poids_severite": {"majeure": 5, "bidon": 9},
    }
    cfg = config_effective(brut)
    assert cfg["source"] == "personnalisee"
    assert cfg["seuils"]["verdict_conforme_min"] == 90.0
    assert cfg["seuils"]["deconnexion_seuil_m"] == 50.0  # non écrasé
    assert "cle_inconnue" not in cfg["seuils"]           # clé inconnue ignorée
    assert cfg["poids_severite"]["majeure"] == 5
    assert cfg["poids_severite"]["critique"] == 4        # non écrasé
    assert "bidon" not in cfg["poids_severite"]


def test_config_effective_valeurs_invalides_ignorees():
    cfg = config_effective({"seuils": {"verdict_conforme_min": "abc"}})
    assert cfg["seuils"]["verdict_conforme_min"] == 95.0
    cfg2 = fusionner_config({"pente_faible_pct": None}, {"mineure": "x"})
    assert cfg2["seuils"]["pente_faible_pct"] == SEUILS_QUALITE_DEFAUT["pente_faible_pct"]
    assert cfg2["poids_severite"]["mineure"] == 1


def test_config_bare_ne_garde_que_les_cles_connues():
    brut = config_bare({
        "seuils": {"ecart_pose_max_m": 2.0, "hack": 1},
        "poids_severite": {"mineure": 2, "zzz": 0},
        "champ_parasite": True,
    })
    assert brut == {
        "seuils": {"ecart_pose_max_m": 2.0},
        "poids_severite": {"mineure": 2},
    }
    assert config_bare(None) == {}
    assert config_bare({"seuils": {"inconnu": 1}}) == {}


def test_empreinte_config_stable_et_sensible():
    a = empreinte_config(config_effective(None))
    b = empreinte_config(config_effective(None))
    c = empreinte_config(config_effective({"seuils": {"ecart_pose_max_m": 4.0}}))
    assert a == b and a != c
    assert len(a) == 40


# ---------------------------------------------------------------------------
# Moteur : config injectée = traçabilité + poids appliqués
# ---------------------------------------------------------------------------

@pytestmark_db
def test_moteur_config_qualite_personnalisee():
    cfg = config_effective({
        "seuils": {"deconnexion_seuil_m": 500.0},   # beaucoup plus tolérant
        "poids_severite": {"majeure": 7},
    })
    rapport = analyser_qualite_gpkg(GPKG_VILLE, "Assainissement_Ville",
                                    config_qualite=cfg)
    assert rapport["config_qualite"]["source"] == "personnalisee"
    assert rapport["config_qualite"]["poids_severite"]["majeure"] == 7
    assert rapport["scores_qualite"]["grille_poids_appliquee"]["majeure"] == 7
    # Le seuil de déconnexion élargi doit réduire les déconnexions spatiales
    rapport_defaut = analyser_qualite_gpkg(GPKG_VILLE, "Assainissement_Ville")
    n_defaut = len(rapport_defaut["anomalies"]["deconnexions_spatiales"])
    n_custom = len(rapport["anomalies"]["deconnexions_spatiales"])
    assert n_custom <= n_defaut


@pytestmark_db
def test_moteur_defauts_inchanges():
    """Sans config, le moteur applique les défauts (non-régression)."""
    rapport = analyser_qualite_gpkg(GPKG_VILLE, "Assainissement_Ville")
    assert rapport["config_qualite"]["source"] == "defauts"
    assert rapport["scores_qualite"]["grille_poids_appliquee"] == POIDS_SEVERITE_DEFAUT
    assert rapport["config_qualite"]["seuils"]["ecart_pose_max_m"] == 3.0

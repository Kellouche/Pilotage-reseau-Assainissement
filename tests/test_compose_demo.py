"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-07 — l'environnement déclaré par docker-compose.demo.yml doit être
        accepté par la validation de production (P1-11). Un premier essai réel
        avait échoué : API_RELOAD absent valait true, refusé en production.
================================================================================
"""

from pathlib import Path

import yaml
from config.settings import Settings

COMPOSE = Path(__file__).resolve().parent.parent / "docker-compose.demo.yml"


def test_environnement_du_compose_demo_est_valide_en_production(monkeypatch):
    service = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["demo"]
    for cle, valeur in service["environment"].items():
        valeur = str(valeur)
        if valeur.startswith("${"):  # variable interpolée par Compose
            valeur = "x" * 64 if cle == "JWT_SECRET_KEY" else ""
        monkeypatch.setenv(cle, valeur)

    reglages = Settings(_env_file=None)

    assert reglages.app_env == "production"
    assert reglages.est_mode_demo
    assert reglages.api_reload is False
    assert reglages.database_url.startswith("sqlite:///")

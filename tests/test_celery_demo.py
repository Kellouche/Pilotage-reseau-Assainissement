"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-07 — en mode Démo, Celery exécute les tâches dans le processus de
        l'API même si CELERY_TASK_ALWAYS_EAGER n'est pas défini (conteneur sans
        .env). Un premier essai réel avait répondu « Service de calcul
        asynchrone temporairement indisponible » : l'API cherchait un Redis.
        Sous-processus : le module lit sa configuration à l'import.
================================================================================
"""

import os
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def _config_celery(mode: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CELERY_", "REDIS_"))}
    env.update({"APP_MODE": mode, "APP_ENV": "development", "CELERY_TASK_ALWAYS_EAGER": "false"})
    code = (
        "from workers.celery_app import celery_app as c;"
        "print(c.conf.task_always_eager, c.conf.broker_url)"
    )
    sortie = subprocess.run(
        [sys.executable, "-c", code], cwd=RACINE, env=env,
        capture_output=True, text=True, timeout=120, check=True,
    )
    return sortie.stdout.strip().splitlines()[-1]


def test_mode_demo_force_l_execution_en_processus():
    eager, courtier = _config_celery("demo").split(" ", 1)
    assert eager == "True"
    assert courtier.startswith("memory://")


def test_mode_complet_garde_la_configuration_de_l_environnement():
    eager, _ = _config_celery("full").split(" ", 1)
    assert eager == "False"

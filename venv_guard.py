"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Garde-fou d'interpréteur — si le `python` invoqué ne possède pas les
        dépendances du projet (Python système, autre venv…), re-lance le
        script avec `.venv` local. Module volontairement SANS dépendance
        tierce pour être importable avant tout package du projet.
================================================================================
"""

import importlib.util
import os
import subprocess
import sys

_DEP_PROBE = "pydantic_settings"


def assurer_venv() -> None:
    """Re-exec sous `.venv` si les dépendances du projet sont absentes."""
    try:
        if importlib.util.find_spec(_DEP_PROBE) is not None:
            return
    except Exception:
        return
    base = os.path.dirname(os.path.abspath(__file__))
    for candidat in (
        os.path.join(base, ".venv", "Scripts", "python.exe"),   # Windows
        os.path.join(base, ".venv", "bin", "python"),           # Linux/macOS
    ):
        if os.path.isfile(candidat):
            print(f"[venv] Dépendances absentes — re-lancement avec {candidat}",
                  flush=True)
            code = subprocess.call([candidat] + sys.argv)
            sys.exit(code)

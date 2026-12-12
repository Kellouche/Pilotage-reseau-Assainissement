"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P2-26 — tests du script scripts/check_coverage.py (agrégation par
        paquet, normalisation des chemins Windows, codes de sortie du seuil).
================================================================================
"""

from __future__ import annotations

import json

import pytest
from scripts.check_coverage import couverture_par_paquet, main


def _rapport() -> dict:
    return {
        "files": {
            "api/core/a.py": {"summary": {"covered_lines": 80, "num_statements": 100}},
            "api\\core\\b.py": {"summary": {"covered_lines": 10, "num_statements": 20}},
            "api/services/x.py": {"summary": {"covered_lines": 70, "num_statements": 100}},
            "src/hors_perimetre.py": {"summary": {"covered_lines": 1, "num_statements": 1}},
        }
    }


def test_agregation_par_paquet_et_chemins_windows():
    resultat = couverture_par_paquet(_rapport(), ["api/core", "api/services"])
    couvertes, total, pct = resultat["api/core"]
    assert (couvertes, total) == (90, 120)
    assert pct == pytest.approx(75.0)
    assert resultat["api/services"][2] == pytest.approx(70.0)


def test_paquet_absent_signale():
    resultat = couverture_par_paquet({"files": {}}, ["api/core"])
    assert resultat["api/core"] == (0, 0, 0.0)


def test_main_sous_le_seuil_echoue(tmp_path, capsys):
    rapport = tmp_path / "coverage.json"
    rapport.write_text(json.dumps(_rapport()), encoding="utf-8")

    # 75 % < 80 % sur api/core -> échec
    assert main_code(["--json", str(rapport)]) == 1

    # --no-fail rapporte sans échouer
    assert main_code(["--json", str(rapport), "--no-fail"]) == 0


def test_main_seuil_ok(tmp_path):
    rapport = tmp_path / "coverage.json"
    rapport.write_text(json.dumps(_rapport()), encoding="utf-8")
    assert main_code(["--json", str(rapport), "--core", "75", "--services", "70"]) == 0


def test_main_rapport_absent(tmp_path):
    assert main_code(["--json", str(tmp_path / "absent.json")]) == 2


def main_code(argv: list[str]) -> int:
    """Appelle main() avec des arguments contrôlés (sys.argv simulé)."""
    import sys

    ancien = sys.argv
    sys.argv = ["check_coverage.py", *argv]
    try:
        return main()
    finally:
        sys.argv = ancien

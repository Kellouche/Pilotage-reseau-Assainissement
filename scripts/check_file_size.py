#!/usr/bin/env python3
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-06
Date de modification : 2026-12-06
Objet : P2-27 — contrôle CI de la taille des fichiers sources (CONVENTIONS_CODE §2).
        Échoue si un fichier NOUVEAU ou NOUVELLEMENT au-delà de la limite
        (600 lignes sources, 900 pour les tests) est introduit/modifié.
        Les fichiers historiques déjà > limite ne font qu'avertir (découpage
        progressif P2-24) — sinon toute retouche bloquerait la CI.
================================================================================

Usage : python scripts/check_file_size.py [--base <ref>]
  --base : ref de comparaison (défaut : env BASE_REF, sinon origin/master).
Sortie : 0 si OK, 1 si au moins un fichier enfreint la règle.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

LIMITE_SOURCE = 600
LIMITE_TEST = 900
EXTENSIONS = {".py", ".js", ".html", ".css"}
# Exclus : vendorisé intouchable, fichiers générés (convention §2.3),
# migrations Alembic (générées), dépendances.
EXCLUSIONS = (
    "static/js/vendor/",
    "static/css/leafel",
    "alembic/versions/",
    "node_modules/",
)
DOSSIER_TESTS = ("tests/", "test_")


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True
    ).stdout


def _nb_lignes(path: Path) -> int:
    try:
        with path.open("rb") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def _limite_pour(rel: str) -> int:
    return LIMITE_TEST if rel.startswith(DOSSIER_TESTS) or "/test_" in rel or rel.startswith("test_") else LIMITE_SOURCE


def _exclu(rel: str) -> bool:
    return any(rel.startswith(prefixe) or f"/{prefixe}" in rel for prefixe in EXCLUSIONS)


def fichiers_changes(base: str) -> list[str]:
    """Fichiers ajoutés/copiés/modifiés entre base et HEAD (merge-base)."""
    out = _git("diff", "--name-only", "--diff-filter=ACMR", f"{base}...HEAD")
    return [l.strip() for l in out.splitlines() if l.strip()]


def lignes_base(base: str, rel: str) -> int | None:
    """Nombre de lignes du fichier à la base ; None si absent (nouveau)."""
    try:
        contenu = _git("show", f"{base}:{rel}")
    except subprocess.CalledProcessError:
        return None
    return contenu.count("\n") + (1 if contenu and not contenu.endswith("\n") else 0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=None)
    args = ap.parse_args()
    base = args.base or __import__("os").environ.get("BASE_REF") or "origin/master"

    try:
        _git("rev-parse", "--verify", base)
    except subprocess.CalledProcessError:
        print(f"[taille] base introuvable ({base}) — contrôle ignoré")
        return 0

    racine = Path(__file__).resolve().parents[1]
    echecs: list[tuple[str, int, int, str]] = []
    avertissements: list[tuple[str, int, int]] = []

    for rel in fichiers_changes(base):
        if Path(rel).suffix not in EXTENSIONS or _exclu(rel):
            continue
        chemin = racine / rel
        if not chemin.is_file():
            continue
        n_new = _nb_lignes(chemin)
        limite = _limite_pour(rel)
        if n_new <= limite:
            continue
        n_old = lignes_base(base, rel)
        if n_old is None:
            echecs.append((rel, n_new, limite, "nouveau fichier"))
        elif n_old <= limite:
            echecs.append((rel, n_new, limite, f"franchit la limite ({n_old} → {n_new})"))
        else:
            avertissements.append((rel, n_new, limite))

    for rel, n, limite, motif in echecs:
        print(f"[taille] ECHEC {rel} : {n} lignes > {limite} — {motif}")
    for rel, n, limite in avertissements:
        print(f"[taille] WARN  {rel} : {n} lignes > {limite} — fichier historique, découpage progressif P2-24")

    if echecs:
        print(
            f"\n[taille] {len(echecs)} fichier(s) en infraction — CONVENTIONS_CODE §2 : "
            "découper en modules (limite 600 sources / 900 tests)."
        )
        return 1
    print(f"[taille] OK — {len(avertissements)} avertissement(s) sur fichiers historiques")
    return 0


if __name__ == "__main__":
    sys.exit(main())

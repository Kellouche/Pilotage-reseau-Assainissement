#!/usr/bin/env python3
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P2-26 — seuil de couverture par paquet. Lit le rapport JSON de
        coverage/pytest-cov et échoue si `api/core` < 80 % ou
        `api/services` < 70 % (couverture de lignes agrégée par paquet).

Usage : python scripts/check_coverage.py [--json coverage.json]
        [--core 80] [--services 70]
================================================================================
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SEUILS_DEFAUT = {"api/core": 80.0, "api/services": 70.0}


def _normaliser(chemin: str) -> str:
    """Chemin relatif au dépôt, séparateurs unifiés en '/'."""
    return chemin.replace("\\", "/").lstrip("./")


def couverture_par_paquet(rapport: dict, prefixes) -> dict:
    """Agrège lignes couvertes / instructions par préfixe de paquet.

    Retourne {prefixe: (couvertes, total, pourcentage)} ; un paquet absent
    du rapport (aucun fichier mesuré) est signalé avec total=0.
    """
    cumul = {p: [0, 0] for p in prefixes}
    for fichier, donnees in (rapport.get("files") or {}).items():
        rel = _normaliser(fichier)
        som = donnees.get("summary") or {}
        couvertes = int(som.get("covered_lines") or 0)
        total = int(som.get("num_statements") or 0)
        for p in prefixes:
            if rel == p or rel.startswith(p + "/"):
                cumul[p][0] += couvertes
                cumul[p][1] += total
                break
    resultat = {}
    for p, (couvertes, total) in cumul.items():
        pct = (couvertes / total * 100.0) if total else 0.0
        resultat[p] = (couvertes, total, pct)
    return resultat


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, default=Path("coverage.json"),
                    help="rapport JSON de coverage (défaut : coverage.json)")
    ap.add_argument("--core", type=float, default=SEUILS_DEFAUT["api/core"],
                    help="seuil api/core en %% (défaut 80)")
    ap.add_argument("--services", type=float, default=SEUILS_DEFAUT["api/services"],
                    help="seuil api/services en %% (défaut 70)")
    ap.add_argument("--no-fail", action="store_true",
                    help="rapporte sans échouer (mesure/CI informative)")
    args = ap.parse_args()

    if not args.json.exists():
        print(f"[coverage] rapport introuvable : {args.json}", file=sys.stderr)
        return 2

    rapport = json.loads(args.json.read_text(encoding="utf-8"))
    seuils = {"api/core": args.core, "api/services": args.services}
    resultat = couverture_par_paquet(rapport, seuils)

    echecs = []
    print("[coverage] seuils par paquet (P2-26)")
    for paquet, seuil in seuils.items():
        couvertes, total, pct = resultat[paquet]
        if total == 0:
            statut = "ABSENT"
            echecs.append(f"{paquet} : aucun fichier mesuré")
        elif pct + 1e-9 >= seuil:
            statut = "OK"
        else:
            statut = "SOUS LE SEUIL"
            echecs.append(f"{paquet} : {pct:.1f} % < {seuil:.0f} %")
        print(f"  {paquet:14s} {pct:6.1f} %  ({couvertes}/{total} lignes)"
              f"  seuil {seuil:.0f} %  -> {statut}")

    if echecs and not args.no_fail:
        print("[coverage] ECHEC : " + " ; ".join(echecs), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

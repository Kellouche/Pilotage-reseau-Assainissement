#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-11-30
Objet : Vérification des liens relatifs Markdown (job docs-links de la CI, P1-17).
        Usage : python scripts/check_docs_links.py [repertoires...]
================================================================================
"""

import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
LIEN = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
ANCRE = re.compile(r"^#")


def verifier_fichier(md: Path, racine: Path, erreurs: list) -> None:
    try:
        texte = md.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return
    for m in LIEN.finditer(texte):
        cible = m.group(1)
        if cible.startswith(("http://", "https://", "mailto:", "tel:")) or ANCRE.match(cible):
            continue
        chemin, _, fragment = cible.partition("#")
        chemin = unquote(chemin)
        if not chemin:
        # lien d'ancre pur déjà traité ci-dessus
            continue
        resolu = (md.parent / chemin).resolve() if not Path(chemin).is_absolute() else Path(chemin)
        if not resolu.exists():
            erreurs.append(f"{md.relative_to(racine)} -> {cible} (cible absente)")


def main() -> int:
    cibles = [(ROOT / d).resolve() if not Path(d).is_absolute() else Path(d)
              for d in sys.argv[1:]] or [ROOT / "docs", ROOT]
    fichiers = []
    for d in cibles:
        if d.is_file() and d.suffix == ".md":
            fichiers.append(d)
        elif d.is_dir():
            # Les archives historiques sont des instantanés figés : leurs
            # liens peuvent légitimement pointer vers des fichiers non
            # conservés — elles sont exclues du contrôle.
            fichiers.extend(
                f for f in d.rglob("*.md")
                if not any(p.startswith("_archive") for p in f.parts)
            )
    erreurs = []
    for f in fichiers:
        verifier_fichier(f, ROOT, erreurs)
    if erreurs:
        print(f"[docs-links] {len(erreurs)} lien(s) mort(s) :")
        for e in erreurs:
            print("  -", e)
        return 1
    print(f"[docs-links] OK — {len(fichiers)} fichiers Markdown vérifiés, 0 lien mort")
    return 0


if __name__ == "__main__":
    sys.exit(main())

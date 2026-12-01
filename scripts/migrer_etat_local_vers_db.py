"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Migration P1-47 — fichiers d'état locaux -> base de données (idempotent)

Déplace vers les tables `bassins_manuels` et `conventions_reseau` :
  - data/manual_overrides.json            (legacy global)
  - data/manual_overrides/{org}.json      (partitionné par organisation)
  - **/*.conventions.json                 (conventions de topologie, tout
    répertoire scané : data/, docs/, uploads temporaires)

Idempotence : une entrée existante (même cle / même (org_id, bassin_id) avec
payload identique) n'est jamais réinsérée ni écrasée. Relançable sans risque.

Retour arrière : les fichiers sources ne sont JAMAIS supprimés par ce script —
le rollback consiste à vider les tables (`DELETE FROM bassins_manuels`,
`DELETE FROM conventions_reseau`) ; les repli-fichier reprennent alors le
 relais automatiquement (persistance_manuelle / decouverte_conventions).

Usage :  python scripts/migrer_etat_local_vers_db.py [--data-dir data] [--dry-run]
================================================================================
"""

import argparse
import json
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
logger = logging.getLogger("migrer_etat_local_vers_db")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _org_depuis_nom_fichier(nom: str) -> str:
    return "".join(c for c in nom if c.isalnum() or c in ("-", "_"))


def migrer_bassins_manuels(db, data_dir: Path, dry_run: bool) -> dict:
    """Migre manual_overrides.json + manual_overrides/*.json -> bassins_manuels."""
    from api.models import BassinManuel
    from sqlalchemy import select

    sources = []
    legacy = data_dir / "manual_overrides.json"
    if legacy.exists():
        sources.append((legacy, ""))
    part_dir = data_dir / "manual_overrides"
    if part_dir.is_dir():
        for f in sorted(part_dir.glob("*.json")):
            sources.append((f, _org_depuis_nom_fichier(f.stem)))

    stats = {"fichiers": 0, "lignes_lues": 0, "inserees": 0, "deja_presents": 0, "ignorees": 0}
    for chemin, org_fichier in sources:
        try:
            items = json.loads(chemin.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning("Illisible %s : %s", chemin, e)
            stats["ignorees"] += 1
            continue
        if not isinstance(items, list):
            stats["ignorees"] += 1
            continue
        stats["fichiers"] += 1
        for item in items:
            if not isinstance(item, dict):
                stats["ignorees"] += 1
                continue
            stats["lignes_lues"] += 1
            org = str(item.get("org_id") or org_fichier or "")
            try:
                bassin_id = int(item.get("id") or 0)
            except (TypeError, ValueError):
                bassin_id = 0
            if bassin_id <= 0:
                stats["ignorees"] += 1
                continue
            payload = dict(item)
            payload["id"] = bassin_id
            payload["org_id"] = org or payload.get("org_id")
            existant = db.execute(
                select(BassinManuel).where(
                    BassinManuel.org_id == org,
                    BassinManuel.bassin_id == bassin_id,
                )
            ).scalars().first()
            if existant is not None:
                stats["deja_presents"] += 1
                continue
            if dry_run:
                stats["inserees"] += 1
                continue
            db.add(BassinManuel(org_id=org, project_id=payload.get("project_id"),
                                bassin_id=bassin_id, payload=payload))
            stats["inserees"] += 1
    if not dry_run:
        db.commit()
    return stats


def migrer_conventions(db, data_dir: Path, dry_run: bool) -> dict:
    """Migre les *.conventions.json -> conventions_reseau (clé = sha256 du GPKG voisin)."""
    from api.models import ConventionReseau
    from sqlalchemy import select
    from src.domain.topologie.decouverte_conventions import _cle_contenu

    stats = {"fichiers": 0, "inserees": 0, "deja_presents": 0, "ignorees": 0}
    for chemin in sorted(data_dir.rglob("*.conventions.json")):
        stats["fichiers"] += 1
        # Le GPKG source est le fichier voisin au nom <stem> (tout suffixe)
        stem = chemin.name[: -len(".conventions.json")]
        gpkg = None
        for suffixe in (".gpkg", ".gpkg.json", ""):
            candidat = chemin.with_name(stem + suffixe)
            if suffixe and candidat.exists():
                gpkg = candidat
                break
        if gpkg is None:
            # Recherche d'un frère partageant le préfixe
            for voisin in chemin.parent.iterdir():
                if voisin.name.startswith(stem) and voisin != chemin and voisin.is_file():
                    gpkg = voisin
                    break
        try:
            data = json.loads(chemin.read_text(encoding="utf-8"))
        except Exception:
            stats["ignorees"] += 1
            continue
        conv = data.get("conventions") if isinstance(data, dict) else None
        if not isinstance(conv, dict):
            stats["ignorees"] += 1
            continue
        cle = _cle_contenu(gpkg) if gpkg is not None else None
        if not cle:
            sig = data.get("fichier") or {}
            if sig.get("taille") is not None:
                cle = f"sig:{sig.get('taille')}:{sig.get('mtime')}"
        if not cle:
            stats["ignorees"] += 1
            continue
        existant = db.execute(
            select(ConventionReseau).where(ConventionReseau.cle == cle)
        ).scalars().first()
        if existant is not None:
            stats["deja_presents"] += 1
            continue
        if dry_run:
            stats["inserees"] += 1
            continue
        db.add(ConventionReseau(cle=cle, payload=conv))
        stats["inserees"] += 1
    if not dry_run:
        db.commit()
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Migration P1-47 fichiers d'état -> base")
    parser.add_argument("--data-dir", default="data", help="Répertoire racine des fichiers d'état")
    parser.add_argument("--dry-run", action="store_true", help="Simuler sans écrire")
    args = parser.parse_args()

    from api.database import SessionLocal

    data_dir = Path(args.data_dir)
    if not data_dir.exists():
        logger.info("Répertoire %s absent — rien à migrer.", data_dir)
        return 0

    db = SessionLocal()
    try:
        bassins = migrer_bassins_manuels(db, data_dir, args.dry_run)
        conventions = migrer_conventions(db, data_dir, args.dry_run)
    finally:
        db.close()

    logger.info("=== Rapport de migration %s ===", "(dry-run)" if args.dry_run else "")
    logger.info("bassins_manuels : %s", bassins)
    logger.info("conventions_reseau : %s", conventions)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

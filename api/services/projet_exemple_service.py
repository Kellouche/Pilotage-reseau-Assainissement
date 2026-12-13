"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-07 — réseau d'exemple versionné (data/demo_reseau.gpkg) attaché
        au projet initial d'un nouveau compte Démo, pour qu'il puisse lancer
        un premier calcul sans importer de données.
================================================================================

Le fichier est enregistré comme n'importe quel GeoPackage importé
(`enregistrer_version_gpkg` : validation, empreinte, stockage cloisonné par
organisation). Un échec n'empêche jamais l'inscription : le compte démarre
alors avec un projet vide, comme avant.
"""

import logging
from pathlib import Path
from typing import Any, Optional

from config.settings import ROOT_DIR
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def chemin_reseau_exemple() -> Path:
    """Chemin FIXE du réseau d'exemple : jamais `settings.gpkg_path`, que
    l'exploitant peut pointer vers un patrimoine réel (fuite vers les comptes Démo)."""
    return ROOT_DIR / "data" / "demo_reseau.gpkg"


def attacher_reseau_exemple(
    db: Session, projet: Any, created_by_id: Optional[str] = None
) -> bool:
    """Attache le réseau d'exemple au projet ; retourne True si c'est fait."""
    source = chemin_reseau_exemple()
    if not source.is_file():
        logger.warning("[exemple démo] %s absent : projet laissé vide", source)
        return False
    try:
        from api.services.gpkg_versions import enregistrer_version_gpkg

        version = enregistrer_version_gpkg(
            db, projet, source, filename_original=source.name,
            created_by_id=created_by_id,
        )
        meta = getattr(version, "_inventaire_meta", {}) or {}
        projet.nodes_count = meta.get("nb_regards", projet.nodes_count)
        projet.pipes_count = meta.get("nb_conduites", projet.pipes_count)
        db.commit()
        return True
    except Exception as exc:
        db.rollback()
        logger.error("[exemple démo] rattachement impossible : %s", exc)
        return False

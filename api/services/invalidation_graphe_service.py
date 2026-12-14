"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-14
Objet : Invalidation ciblée des caches graphe réseau / clusters (P3-31,
        piste 3). Remplace le vidage global `_reset_graph_cache()` qui, à
        chaque import d'une organisation, purgeait les graphes de TOUTES
        les organisations (≈ 15 s de reconstruction du réseau Ville).

        Principe : la clé du graphe est content-adressée (sha256[:16]|chemin)
        et les snapshots versionnés `data/.gpkg_cache/<sha>.gpkg` sont
        immuables. Une entrée n'est donc périmée que si le fichier de son
        chemin a changé de contenu (ou disparu). Seules ces entrées sont
        évincées ; les autres restent valides pour tous les locataires.
================================================================================
"""

import logging
import os
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Set

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def normaliser_chemin(chemin: Any) -> str:
    """Forme canonique d'un chemin GPKG (absolu, casse normalisée sous Windows)."""
    try:
        brut = str(Path(str(chemin)).resolve())
    except (OSError, RuntimeError, ValueError):
        brut = str(chemin)
    return os.path.normcase(brut).replace("\\", "/")


def _est_snapshot_immuable(chemin_norm: str) -> bool:
    """Vrai pour un snapshot content-adressé (contenu figé par son nom)."""
    from config.settings import settings
    racine = normaliser_chemin(settings.gpkg_cache_dir).rstrip("/") + "/"
    return chemin_norm.startswith(racine)


def chemins_gpkg_projet(db: Session, projet: Any) -> Set[str]:
    """Chemins GPKG d'un projet (source + snapshot de version), sans matérialiser."""
    chemins: Set[str] = set()
    if projet is None:
        return chemins
    if getattr(projet, "source_gpkg_key", None):
        chemins.add(str(projet.source_gpkg_key))
    if getattr(projet, "gpkg_version_id", None):
        try:
            from api.models import GpkgVersion
            from api.services.gpkg_versions import _chemin_materialise
            version = db.get(GpkgVersion, projet.gpkg_version_id)
            if version is not None and version.sha256:
                chemins.add(str(_chemin_materialise(version.sha256)))
        except Exception as exc:  # pragma: no cover - défensif
            logger.debug("Snapshot de version introuvable : %s", exc)
    return chemins


def chemins_gpkg_org(db: Session, org_id: str) -> Set[str]:
    """Chemins GPKG de tous les projets non archivés d'une organisation."""
    from api.models import Project
    chemins: Set[str] = set()
    projets = db.query(Project).filter(
        Project.org_id == org_id, Project.is_archived.is_(False)).all()
    for projet in projets:
        chemins |= chemins_gpkg_projet(db, projet)
    return chemins


def _empreinte_courante(chemin: str) -> Optional[str]:
    """sha256[:16] du fichier, None s'il est absent ou illisible."""
    try:
        p = Path(chemin)
        if not p.exists():
            return None
        from api.services.gpkg_versions import sha256_fichier
        return sha256_fichier(p)[:16]
    except Exception:
        return None


def invalider_caches_gpkg(chemins: Iterable[Any], force: bool = False) -> Dict[str, int]:
    """
    Évince des caches graphe (mémoire + disque partagé) et clusters les
    entrées des GPKG donnés — et uniquement eux.

    - force=False (imports, chargements de jeux) : n'évince que les graphes
      périmés (contenu du fichier changé ou fichier disparu) ; le cache
      clusters, indexé par chemin, est purgé pour les chemins mutables
      (jamais pour un snapshot immuable).
    - force=True (reconstruction admin) : évince tout ce qui concerne ces
      chemins, contenu courant compris.

    Retourne {"graphes": n_memoire, "disque": n_fichiers, "clusters": n}.
    """
    from api.core.shared_cache import get_shared_cache
    from api.routes import clusters

    cibles: Dict[str, str] = {}
    for chemin in chemins:
        if chemin:
            cibles[normaliser_chemin(chemin)] = str(chemin)
    bilan = {"graphes": 0, "disque": 0, "clusters": 0}
    if not cibles:
        return bilan

    empreintes = {norm: _empreinte_courante(brut) for norm, brut in cibles.items()}
    cles_disque: Set[str] = set()

    # 1. Graphes en mémoire : clé « sha16|chemin » (ou chemin seul en repli).
    for cle in list(clusters._GRAPH_CACHES.keys()):
        empreinte, sep, chemin = cle.partition("|")
        if not sep:
            empreinte, chemin = None, cle
        norm = normaliser_chemin(chemin)
        if norm not in cibles:
            continue
        if force or empreinte is None or empreinte != empreintes[norm]:
            clusters._GRAPH_CACHES.pop(cle, None)
            cles_disque.add(cle)
            bilan["graphes"] += 1

    # 2. Forcé : l'entrée disque du contenu courant a pu être écrite par
    #    un autre worker sans jamais passer par cette mémoire.
    if force:
        for norm, brut in cibles.items():
            if empreintes[norm]:
                cles_disque.add(f"{empreintes[norm]}|{brut}")

    from api.core.shared_cache import ESPACE_CACHE_GRAPHE
    partage = get_shared_cache(ESPACE_CACHE_GRAPHE, max_items=16)
    for cle in cles_disque:
        bilan["disque"] += partage.invalidate(cle)

    # 3. Cache clusters indexé par chemin (+ suffixe « |ovr=… »).
    mutables = {norm for norm in cibles if force or not _est_snapshot_immuable(norm)}
    if mutables:
        with clusters._CLUSTERS_LOCK:
            for cle in list(clusters._CLUSTERS_CACHE.keys()):
                chemin = cle.split("|ovr=", 1)[0]
                if chemin != "default" and normaliser_chemin(chemin) in mutables:
                    clusters._CLUSTERS_CACHE.pop(cle, None)
                    bilan["clusters"] += 1

    if any(bilan.values()):
        logger.info("Caches graphe invalidés (ciblé, force=%s) : %s", force, bilan)
    return bilan


def invalider_caches_org(db: Session, org_id: str,
                         anciens: Iterable[Any] = (), force: bool = False) -> Dict[str, int]:
    """Invalide les GPKG d'une organisation (+ chemins qu'elle vient de quitter).

    Ne lève jamais : un échec d'invalidation ne doit pas faire échouer
    l'import qui l'a déclenchée (la clé content-adressée reste correcte).
    """
    try:
        return invalider_caches_gpkg(set(anciens) | chemins_gpkg_org(db, org_id), force=force)
    except Exception as exc:
        logger.warning("Invalidation ciblée du graphe impossible : %s", exc)
        return {"graphes": 0, "disque": 0, "clusters": 0}

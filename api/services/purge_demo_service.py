"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-07 — purge des données d'une organisation Démo dont l'essai de
        14 jours est terminé (promesse « données conservées 14 jours puis
        supprimées »).
================================================================================

Ce qui est supprimé : projets, réseaux, versions GPKG, couches, simulations,
tâches et tous les fichiers de l'organisation dans le stockage d'artefacts.
Ce qui est conservé : l'organisation, ses utilisateurs et leurs appartenances
(pour afficher « essai terminé »), le journal d'audit et les compteurs d'usage.

En mode Démo il n'y a ni Redis ni beat Celery : la purge est déclenchée par
une boucle interne à l'API (voir `boucle_purge_demo`).

Garde-fou : seules les organisations au plan canonique « demo » dont l'essai
est échu sont éligibles ; `org_ids` permet de borner explicitement la purge
(utilisé par les tests pour ne jamais toucher d'autres données).
"""

import asyncio
import logging
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from api.core.quotas import get_trial_status, normalize_plan_name
from api.database import Base, SessionLocal
from api.models import Organization, Project

logger = logging.getLogger(__name__)

# Tables jamais purgées : identité, droits, preuve d'audit, facturation.
TABLES_CONSERVEES = frozenset({
    "organizations", "users", "memberships", "api_keys", "audit_logs",
    "usage_counters", "purchase_orders", "license_revocations",
})

INTERVALLE_PURGE_SECONDES = 6 * 3600


def _est_demo_expiree(org: Organization) -> bool:
    if normalize_plan_name(getattr(org, "billing_plan", None)) != "demo":
        return False
    statut = get_trial_status(org)
    return bool(statut["is_trial"] and statut["is_expired"])


def organisations_a_purger(
    db: Session, org_ids: Optional[Iterable[str]] = None
) -> List[Organization]:
    """Organisations Démo à J+14 qui possèdent encore au moins un projet."""
    requete = select(Organization).where(
        exists().where(Project.org_id == Organization.id)
    )
    if org_ids is not None:
        requete = requete.where(Organization.id.in_(list(org_ids)))
    return [o for o in db.execute(requete).scalars().all() if _est_demo_expiree(o)]


def purger_donnees_organisation(db: Session, org: Organization, store: Any) -> Dict[str, int]:
    """Supprime toutes les données métier de l'organisation (idempotent).

    Les lignes sont retirées table par table dans l'ordre inverse des
    dépendances, ce qui respecte les clés étrangères (dont les RESTRICT).
    """
    if not _est_demo_expiree(org):
        raise ValueError("Purge refusée : organisation non Démo ou essai en cours.")
    ids_projets = select(Project.id).where(Project.org_id == org.id)
    lignes = 0
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES_CONSERVEES:
            continue
        colonnes = table.c
        if "org_id" in colonnes:
            condition = colonnes.org_id == org.id
        elif "project_id" in colonnes:
            condition = colonnes.project_id.in_(ids_projets)
        elif "network_id" in colonnes:
            condition = colonnes.network_id.in_(ids_projets)
        else:
            continue
        lignes += db.execute(delete(table).where(condition)).rowcount or 0
    db.commit()
    objets = int(store.delete_prefix(f"{org.id}/") or 0)
    return {"lignes": lignes, "fichiers": objets}


def purger_organisations_demo_expirees(
    store: Any = None, org_ids: Optional[Iterable[str]] = None
) -> Dict[str, Dict[str, int]]:
    """Point d'entrée : purge les organisations Démo échues (bornées par `org_ids`)."""
    if store is None:
        from api.core.storage import get_storage
        store = get_storage()
    rapport: Dict[str, Dict[str, int]] = {}
    db = SessionLocal()
    try:
        for org in organisations_a_purger(db, org_ids):
            try:
                rapport[org.id] = purger_donnees_organisation(db, org, store)
                logger.info("[purge démo] org=%s purgée : %s", org.id, rapport[org.id])
            except Exception as exc:
                db.rollback()
                logger.error("[purge démo] org=%s échec : %s", org.id, exc)
    finally:
        db.close()
    return rapport


async def boucle_purge_demo() -> None:
    """Boucle d'arrière-plan du mode Démo (sans Celery) : purge toutes les 6 h."""
    while True:
        try:
            await asyncio.to_thread(purger_organisations_demo_expirees)
        except Exception as exc:
            logger.error("[purge démo] boucle : %s", exc)
        await asyncio.sleep(INTERVALLE_PURGE_SECONDES)

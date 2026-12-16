"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M3) — endpoints de la configuration des couches GPKG du
        projet actif : lecture (inventaire, détection, configuration,
        validation), nouvelle détection, enregistrement des affectations
        rôle -> couche, validation. Projet actif de l'organisation du
        jeton uniquement (aucun identifiant d'une autre organisation n'est
        accepté) ; requête invalide -> 422.
================================================================================
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.core.security import TenantContext, require_role
from api.database import get_db
from api.services import couches_config_service as svc

router = APIRouter(prefix="/network/couches-config", tags=["Réseau — configuration des couches"])


def _422(e: svc.ConfigurationInvalide) -> HTTPException:
    detail: Dict[str, Any] = {"message": str(e)}
    if e.details is not None:
        detail["validation"] = e.details
    return HTTPException(status_code=422, detail=detail)


@router.get("")
def obtenir_configuration_couches(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer")),
):
    """Configuration enregistrée du projet, ou proposition issue de la
    détection si aucune n'a encore été enregistrée."""
    return svc.construire_payload(db, ctx)


@router.post("/detecter")
def redetecter_couches(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("engineer")),
):
    """Nouvelle détection automatique (proposition, rien n'est enregistré)."""
    return svc.detecter_payload(db, ctx)


@router.put("")
def enregistrer_configuration_couches(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("engineer")),
):
    """Enregistre {roles: {role: {couche, champs: {theme: colonne}}}, exclusions}
    au statut « à valider » (ou « incomplet » si un rôle obligatoire manque)."""
    try:
        return svc.enregistrer(db, ctx, payload)
    except svc.ConfigurationInvalide as e:
        raise _422(e) from e


@router.post("/valider")
def valider_configuration_couches(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("engineer")),
):
    """Passe la configuration enregistrée au statut « valide » si elle ne
    présente aucune anomalie (sinon 422 avec le rapport de validation)."""
    try:
        return svc.valider_configuration(db, ctx)
    except svc.ConfigurationInvalide as e:
        raise _422(e) from e

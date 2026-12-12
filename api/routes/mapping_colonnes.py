"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-07
Date de modification : 2026-12-07
Objet : Endpoints du mapping sémantique des colonnes GPKG — proposition
        automatique des champs, validation/correction utilisateur,
        persistance (conventions_reseau) + projection et unité de mesure.
================================================================================
"""
from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.core.security import TenantContext, require_role
from api.database import get_db
from api.services import mapping_colonnes_service as svc

router = APIRouter(prefix="/network/mapping-colonnes", tags=["Réseau — mapping colonnes"])


@router.get("")
def obtenir_mapping_colonnes(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer")),
):
    """
    Retourne le schéma des couches du GPKG actif, la proposition
    automatique de signification de chaque champ, le mapping enregistré
    (choix utilisateur) et la projection/unité.
    """
    return svc.construire_payload(db, ctx)


@router.put("")
def enregistrer_mapping_colonnes(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("engineer")),
):
    """
    Enregistre le mapping validé par l'utilisateur :
    {couches: {<nom_couche>: {<theme>: <colonne>}},
     meta: {projection: "EPSG:…", unite: "m|mm|cm"}}
    """
    return svc.enregistrer_payload(db, ctx, payload)

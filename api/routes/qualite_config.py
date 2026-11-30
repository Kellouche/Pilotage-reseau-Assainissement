"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Paramétrage de l'audit qualité par projet (seuils détecteurs,
        grille de poids sévérité, seuils du verdict) — persisté sur
        projects.qualite_config, défauts dans src/qualite_seuils.py.

GET  /qualite/config → config brute + effective + catalogue (viewer)
PUT  /qualite/config → enregistre les surcharges (engineer)
================================================================================
"""

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.core.security import TenantContext, require_role
from api.database import get_db
from api.services.qualite_cache_service import reinitialiser_cache_qualite
from api.services.qualite_config_service import (
    catalogue as catalogue_seuils_qualite,
)
from api.services.qualite_config_service import (
    config_bare as config_qualite_bare,
)
from api.services.qualite_config_service import (
    config_effective as config_qualite_effective,
)
from api.services.qualite_config_service import (
    resoudre_projet_qualite,
)

router = APIRouter(prefix="/qualite", tags=["Qualité réseau — Configuration"])


@router.get("/config", response_model=Dict[str, Any])
async def lire_config_qualite(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Configuration qualité effective du projet actif : seuils détecteurs,
    grille de poids sévérité, seuils du verdict — défauts + surcharges.
    """
    project, _vid = resoudre_projet_qualite(db, ctx)
    if project is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    brut = getattr(project, "qualite_config", None) or {}
    return {
        "project_id": project.id,
        "project_name": project.name,
        "config_brute": brut,
        "config_effective": config_qualite_effective(brut),
        "catalogue": catalogue_seuils_qualite(),
    }


@router.put("/config", response_model=Dict[str, Any])
async def ecrire_config_qualite(
    request: Dict[str, Any],
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("engineer"))
):
    """
    Enregistre les surcharges qualité du projet actif.
    Corps : {"seuils": {cle: valeur}, "poids_severite": {sev: poids}} —
    seules les clés connues sont persistées ; l'empreinte de config
    invalide automatiquement les audits en cache.
    """
    project, _vid = resoudre_projet_qualite(db, ctx)
    if project is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    brut = config_qualite_bare(request)
    project.qualite_config = brut or None
    db.commit()
    db.refresh(project)
    reinitialiser_cache_qualite()
    return {
        "status": "success",
        "project_id": project.id,
        "config_brute": project.qualite_config,
        "config_effective": config_qualite_effective(project.qualite_config),
    }

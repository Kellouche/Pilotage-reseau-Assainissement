"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-02
Date de modification : 2026-12-11
Objet : Paramétrage hydrologique par projet (P2-14) — Horton, imperméabili-
        sation, pente/largeur sous-bassins, buffer. Persisté sur
        projects.hydro_config ; défauts « par défaut — à valider ».

GET /simulations/hydro-config → config brute + effective + catalogue (viewer)
PUT /simulations/hydro-config → enregistre les surcharges (engineer)
================================================================================
"""

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.core.modules_souscrits import require_module
from api.core.security import TenantContext, require_role
from api.database import get_db
from api.services.hydro_config_service import (
    catalogue as catalogue_hydro,
)
from api.services.hydro_config_service import (
    config_bare as config_hydro_bare,
)
from api.services.hydro_config_service import (
    config_effective as config_hydro_effective,
)
from api.services.qualite_config_service import resoudre_projet_qualite

router = APIRouter(prefix="/simulations", tags=["Simulations — Paramètres hydrologiques"])


def _resoudre_projet_hydro(db: Session, ctx: TenantContext):
    """Projet actif du tenant (même résolution que les autres configs)."""
    proj, _vid = resoudre_projet_qualite(db, ctx)
    return proj


@router.get("/hydro-config", response_model=Dict[str, Any])
def lire_config_hydro(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer"))
):
    """
    Configuration hydrologique effective du projet actif : défauts moteur
    + surcharges projet, avec catalogue (bornes, libellés, défauts).
    """
    proj = _resoudre_projet_hydro(db, ctx)
    if proj is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    brut = getattr(proj, "hydro_config", None) or {}
    return {
        "project_id": proj.id,
        "project_name": proj.name,
        "config_brute": brut,
        "config_effective": config_hydro_effective(brut),
        "catalogue": catalogue_hydro(),
        # P2-14 : chaque paramètre non surchargé est un défaut « à valider »
        "a_valider": [k for k in config_hydro_effective(brut)
                      if k not in brut],
    }


@router.put("/hydro-config", response_model=Dict[str, Any], dependencies=[Depends(require_module("C"))])
def ecrire_config_hydro(
    request: Dict[str, Any],
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("engineer"))
):
    """
    Enregistre les surcharges hydrologiques du projet actif.
    Corps : {"hydro_config": {cle: valeur}} — seules les clés connues,
    numériques et dans les bornes sont persistées.
    """
    proj = _resoudre_projet_hydro(db, ctx)
    if proj is None:
        raise HTTPException(status_code=404, detail="Projet introuvable.")
    brut = config_hydro_bare(request)
    # Préserve la provenance d'import .inp : l'UI n'envoie que les clés
    # hydro connues, source_inp serait sinon effacé à chaque PUT.
    precedent = getattr(proj, "hydro_config", None) or {}
    meta_inp = precedent.get("source_inp") if isinstance(precedent, dict) else None
    if meta_inp:
        brut["source_inp"] = meta_inp
    proj.hydro_config = brut or ({"source_inp": meta_inp} if meta_inp else None)
    db.commit()
    db.refresh(proj)
    return {
        "status": "success",
        "project_id": proj.id,
        "config_brute": proj.hydro_config,
        "config_effective": config_hydro_effective(proj.hydro_config),
        "a_valider": [k for k in config_hydro_effective(proj.hydro_config)
                      if k not in (proj.hydro_config or {})],
    }

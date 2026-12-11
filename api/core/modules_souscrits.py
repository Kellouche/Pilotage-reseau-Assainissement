"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Modules souscrits du plan « exploitation » (P0-22) — A mobile terrain,
        B diagnostics autocurage & capacitaire, C modélisation SWMM & MNT
================================================================================

Règles :
- seul le plan « exploitation » est modulaire ; tous les autres plans (demo,
  education, bet) gardent l'ensemble des modules ;
- ``Organization.modules_souscrits`` à NULL = tous les modules (organisations
  existantes : leurs accès ne changent pas) ;
- un module non souscrit rend ses routes invisibles : 404 strict, comme
  ``require_feature`` (aucune fuite d'existence) ;
- B (diagnostics) s'appuie sur les résultats de simulation : il exige C.
"""

import logging
from typing import Iterable, List, Optional, Tuple

from fastapi import Depends, HTTPException, status

from api.core.quotas import normalize_plan_name
from api.core.security import TenantContext, get_tenant_context

logger = logging.getLogger(__name__)

MODULES: Tuple[str, ...] = ("A", "B", "C")

LIBELLES_MODULES = {
    "A": "Module A — Application mobile terrain",
    "B": "Module B — Diagnostic autocurage & capacitaire",
    "C": "Module C — Modélisation SWMM & MNT",
}

PLAN_MODULAIRE = "exploitation"

# Jalons du profil en long qui relèvent du diagnostic d'autocurage (module B).
JALONS_MODULE_B = frozenset({"vitesse_autocurage", "autocurage_insuffisant"})


def modules_actifs(org) -> List[str]:
    """Liste triée des modules accessibles à l'organisation."""
    if org is None:
        return list(MODULES)
    if normalize_plan_name(getattr(org, "billing_plan", None)) != PLAN_MODULAIRE:
        return list(MODULES)
    souscrits = getattr(org, "modules_souscrits", None)
    if souscrits is None:
        return list(MODULES)
    return [m for m in MODULES if m in souscrits]


def module_actif(org, module: str) -> bool:
    """Vrai si l'organisation a accès au module (A, B ou C)."""
    return module in modules_actifs(org)


def require_module(module: str):
    """Dépendance FastAPI : 404 strict si le module n'est pas souscrit."""
    if module not in MODULES:
        raise ValueError(f"Module inconnu : {module}")

    def verifier_module(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if not module_actif(ctx.org, module):
            logger.info("Accès masqué (404) au module %s pour org=%s", module,
                        getattr(ctx.org, "id", None))
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                detail="Ressource introuvable.")
        return ctx
    return verifier_module


def valider_modules_inscription(plan: str, modules: Optional[Iterable[str]]) -> Optional[List[str]]:
    """Valide la sélection de modules saisie à l'inscription.

    Retourne la liste normalisée à enregistrer (None = tous les modules).
    Lève ``ValueError`` avec un message explicatif si la sélection est invalide.
    """
    if normalize_plan_name(plan) != PLAN_MODULAIRE or modules is None:
        return None
    selection = sorted({str(m).strip().upper() for m in modules})
    inconnus = [m for m in selection if m not in MODULES]
    if inconnus:
        raise ValueError(f"Module(s) inconnu(s) : {', '.join(inconnus)}. Modules disponibles : A, B, C.")
    if not selection:
        raise ValueError("Sélectionnez au moins un module (A, B ou C).")
    if "B" in selection and "C" not in selection:
        raise ValueError(
            "Le module B (diagnostic autocurage & capacitaire) s'appuie sur les résultats "
            "de simulation du module C (modélisation SWMM & MNT) : ajoutez le module C "
            "ou retirez le module B.")
    return selection

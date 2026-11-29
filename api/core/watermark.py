# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Filigrane des exports (P0-11) — mention « non contractuel » imposée
        sur tous les livrables des plans sans `has_custom_reports`
        (démo & académique) : .inp, .rpt, PDF, ZIP pochoir.
================================================================================
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from api.core.quotas import get_organization_features, normalize_plan_name
from api.models import Organization

logger = logging.getLogger(__name__)

WATERMARK_ACADEMIQUE = (
    "DOCUMENT PÉDAGOGIQUE NON CONTRACTUEL — Formation & Recherche — DrainPilot 5.2"
)
WATERMARK_EVALUATION = (
    "VERSION D'ÉVALUATION DRAINPILOT 5.2 — DONNÉES NON CONTRACTUELLES"
)


def needs_watermark(org: Optional[Organization]) -> bool:
    """True si le plan de l'organisation impose un filigrane sur les exports."""
    if org is None:
        return False
    return not bool(get_organization_features(org).get("has_custom_reports", False))


def watermark_label(org: Optional[Organization]) -> Optional[str]:
    """Libellé du filigrane selon le plan, ou None si le plan est certifié."""
    if not needs_watermark(org):
        return None
    plan = normalize_plan_name(getattr(org, "billing_plan", ""))
    if plan == "education":
        return WATERMARK_ACADEMIQUE
    return WATERMARK_EVALUATION


def apply_inp_watermark(inp_content: str, org: Optional[Organization]) -> str:
    """Préfixe un contenu .inp de lignes de commentaire SWMM (`;;`) filigranées.

    Sans effet si le plan de l'organisation est certifié (BET / exploitation).
    """
    label = watermark_label(org)
    if not label or not inp_content:
        return inp_content
    horodatage = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    en_tete = (
        ";; ============================================================\n"
        f";; FILIGRANE : {label}\n"
        f";; Généré par DrainPilot 5.2 le {horodatage} — usage interne uniquement.\n"
        ";; ============================================================\n"
    )
    return en_tete + inp_content


def apply_texte_watermark(content: str, org: Optional[Organization]) -> str:
    """Préfixe un contenu texte (.rpt…) d'une bannière de filigrane."""
    label = watermark_label(org)
    if not label or not content:
        return content
    horodatage = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    en_tete = (
        "============================================================\n"
        f"FILIGRANE : {label}\n"
        f"Généré par DrainPilot 5.2 le {horodatage} — usage interne uniquement.\n"
        "============================================================\n\n"
    )
    return en_tete + content

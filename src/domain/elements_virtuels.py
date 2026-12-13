"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : Identification des tronçons créés par le moteur (absents des couches SIG) :
        raccordements virtuels C_RACC_, exutoires frontières C_BND_ et C_OUT_ (P2-41)
================================================================================
"""

from typing import Optional

PREFIXE_RACCORDEMENT = "C_RACC_"
PREFIXES_TECHNIQUES = ("C_BND_", "C_OUT_")


def type_conduite_virtuelle(cid: object) -> Optional[str]:
    """'raccordement' | 'technique' si l'identifiant désigne un tronçon créé par le moteur, sinon None."""
    texte = str(cid or "")
    if texte.startswith(PREFIXE_RACCORDEMENT):
        return "raccordement"
    if texte.startswith(PREFIXES_TECHNIQUES):
        return "technique"
    return None


def est_conduite_virtuelle(cid: object) -> bool:
    return type_conduite_virtuelle(cid) is not None

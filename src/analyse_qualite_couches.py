"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M5b) — choix des couches lues par l'audit qualité.
        - Sans configuration (couches=None) : recherche historique par
          fragments de noms, strictement inchangée (déplacée depuis
          analyse_qualite_gpkg / analyse_qualite_helpers), annexes
          multi-couches comprises.
        - Avec une configuration validée : une couche par rôle, celle que la
          configuration désigne ; un rôle non affecté n'est jamais lu
          (arbitrage du propriétaire du 2026-12-15).
================================================================================
"""
from typing import Any, List, Optional, Tuple

ROLES_ANNEXES = ("stations_relevage", "step", "ouvrages_speciaux")


def annexes_historiques(layers: List[str]) -> List[str]:
    """Stations, STEP et ouvrages : toutes les couches dont le nom contient
    « station », « step » ou « ouvrage » (comportement historique)."""
    return [lyr for lyr in layers
            if any(k in str(lyr).lower() for k in ("station", "step", "ouvrage"))]


def couches_audit(layers: List[str], couches: Optional[Any] = None
                  ) -> Tuple[Optional[str], Optional[str], Optional[str], List[str]]:
    """(regards, canalisations, rejets, annexes) à lire pour l'audit."""
    if couches is not None:
        annexes = [couches.nom(r) for r in ROLES_ANNEXES if couches.nom(r)]
        return couches.nom("regards"), couches.nom("canalisations"), couches.nom("rejets"), annexes
    regard_layer = next((l for l in layers if "regard" in l.lower()), None)
    pipe_layer = next((l for l in layers if any(k in l.lower() for k in ["canalisat", "conduit", "pipe", "troncon"]) and "désaffect" not in l.lower() and "desaffect" not in l.lower()), None)
    rejet_layer = next((l for l in layers if any(k in l.lower() for k in ["rejet", "exutoire", "outfall"])), None)
    return regard_layer, pipe_layer, rejet_layer, annexes_historiques(layers)

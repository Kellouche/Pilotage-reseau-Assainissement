"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-02
Date de modification : 2026-12-02
Objet : Sanitisation bornée des profondeurs radier/fil d'eau (spec CQ V2.1
        §4.2–4.3) — module partagé entre le moteur qualité, le moteur SWMM,
        l'orientation des conduites et les services altimétrie.
================================================================================
"""

from typing import Optional, Tuple

PROFONDEUR_MIN_M = 0.30
PROFONDEUR_MAX_M = 10.0
# Bornes plus larges pour les profondeurs de fil d'eau (PROF_FE_*) dont
# le plancher utile est plus bas que celui du radier (spec §4.4).
PROF_FE_MIN_M = 0.05


def sanitiser_profondeur_m(val, min_m: float = PROFONDEUR_MIN_M,
                           max_m: float = PROFONDEUR_MAX_M
                           ) -> Tuple[Optional[float], bool]:
    """
    Sanitise une profondeur supposée exprimée en mètres.

    - `min_m`–`max_m` : acceptée telle quelle (`convertie=False`) ;
    - au-delà de `max_m` jusqu'à 12 000 : unité suspecte (mm/cm)
      convertie si le résultat tombe dans la plage plausible
      (`convertie=True`) ;
    - hors limites ou non numérique : rejetée → `(None, False)`.

    Une profondeur rejetée ne doit JAMAIS être comparée ni soustraite
    comme si elle était une cote NGF : l'appelant bascule alors en
    « donnée manquante » (N3) ou ignore la valeur.
    """
    try:
        v = float(val)
    except (TypeError, ValueError):
        return None, False
    if v != v or v in (float("inf"), float("-inf")):  # NaN / inf
        return None, False
    if min_m <= v <= max_m:
        return v, False
    if max_m < v <= 12000.0:
        conv = v / 1000.0 if v > 300.0 else v / 100.0
        if min_m <= conv <= max_m:
            return conv, True
    return None, False

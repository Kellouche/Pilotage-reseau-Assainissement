"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-33 — diagnostic commun de l'altimétrie (contrôle qualité et moteur).
        Des cotes radier présentes dans le SIG ne sont pas forcément mesurées :
        un réseau dont presque toutes les conduites ont exactement la même
        pente porte une altimétrie générée (pente uniforme propagée depuis
        l'exutoire), pas un levé. Le contrôle qualité ne doit pas la certifier
        et le moteur doit l'annoncer comme synthétique.
================================================================================
"""

from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Une altimétrie est jugée « à pente uniforme » quand au moins 80 % des
# conduites évaluées ont la même pente à 0,05 point près (un réseau levé
# présente toujours une dispersion bien supérieure).
PART_UNIFORME_MIN = 0.80
TOLERANCE_PENTE_PT = 0.05
NB_CONDUITES_MIN = 10


def pentes_depuis_cotes(cotes: Dict[str, float],
                        troncons: Iterable[Tuple[Any, Any, Optional[float]]]) -> List[float]:
    """Pentes (%) des tronçons (amont, aval, longueur m) dont les deux
    extrémités ont une cote ; les longueurs nulles ou absentes sont ignorées."""
    pentes: List[float] = []
    for amont, aval, longueur in troncons:
        za, zv = cotes.get(str(amont)), cotes.get(str(aval))
        if za is None or zv is None or not longueur or longueur <= 0:
            continue
        pentes.append(100.0 * (float(za) - float(zv)) / float(longueur))
    return pentes


def diagnostiquer_pentes(pentes: List[float]) -> Dict[str, Any]:
    """Statut de l'altimétrie d'après la dispersion des pentes :
    « uniforme » (synthétique probable), « mesuree » ou « insuffisant »."""
    n = len(pentes)
    if n < NB_CONDUITES_MIN:
        return {"statut": "insuffisant", "nb_conduites": n,
                "pente_dominante_pct": None, "part_uniforme_pct": None}
    dominante = median(pentes)
    part = sum(1 for p in pentes if abs(p - dominante) <= TOLERANCE_PENTE_PT) / n
    return {
        "statut": "uniforme" if part >= PART_UNIFORME_MIN else "mesuree",
        "nb_conduites": n,
        "pente_dominante_pct": round(dominante, 2),
        "part_uniforme_pct": round(100.0 * part, 1),
    }


def diagnostiquer_cotes(cotes: Dict[str, float],
                        troncons: Iterable[Tuple[Any, Any, Optional[float]]]) -> Dict[str, Any]:
    """Raccourci : pentes des tronçons puis diagnostic."""
    return diagnostiquer_pentes(pentes_depuis_cotes(cotes, troncons))


def libelle_pente_uniforme(colonne: str, diag: Dict[str, Any]) -> str:
    """Libellé de provenance commun (moteur, garde-fou, rapport)."""
    pente = f"{diag['pente_dominante_pct']:.2f}".replace(".", ",")
    return (f"Cotes SIG à pente uniforme ({colonne} : {pente} % sur "
            f"{diag['part_uniforme_pct']:.0f} % des conduites) — altimétrie "
            f"synthétique probable, à confirmer par levé")

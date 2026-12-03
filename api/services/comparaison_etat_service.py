"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : Comparaison Avant/Après curage des KPIs de simulation (P2-20)
================================================================================
"""

from typing import Any, Dict

_CLES_COMPARAISON_ETAT = (
    "peak_outflow_m3s", "total_outflow_m3", "total_runoff_volume_m3",
    "flooded_nodes_count", "surcharged_nodes_count", "surcharged_length_pct",
)


def construire_comparaison_etat(avant: Dict[str, Any], apres: Dict[str, Any],
                                etat: Dict[str, Any]) -> Dict[str, Any]:
    """Compare les KPIs « avant curage » (état demandé) et « après curage »
    (état nominal) : valeurs, deltas absolus et relatifs."""
    lignes = []
    for cle in _CLES_COMPARAISON_ETAT:
        va = avant.get(cle)
        vb = apres.get(cle)
        if va is None or vb is None:
            continue
        try:
            va, vb = float(va), float(vb)
        except Exception:
            continue
        delta = round(vb - va, 4)
        delta_pct = round((vb - va) / abs(va) * 100.0, 2) if va else None
        lignes.append({
            "kpi": cle, "avant": round(va, 4), "apres": round(vb, 4),
            "delta": delta, "delta_pct": delta_pct,
            "amelioration": delta < 0 if "flooded" in cle or "surcharged" in cle or "peak" in cle else delta > 0,
        })
    return {
        "statut": "ok",
        "scenario_avant": etat.get("scenario_nom", "personnalise"),
        "colmatage_pct": etat.get("colmatage_pct"),
        "facteur_vieillissement": etat.get("facteur_vieillissement"),
        "scenario_apres": "nominal (curé)",
        "kpis": lignes,
        "interpretation": (
            "Le curage ramène le réseau à l'état nominal : comparaison des pics, "
            "volumes et indicateurs de saturation avant/après."
        ),
    }

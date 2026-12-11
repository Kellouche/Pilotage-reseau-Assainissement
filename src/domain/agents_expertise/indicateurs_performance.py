"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Indicateurs de performance des agents d'expertise (P3-40), dérivés
        des résultats de la simulation : score de résilience du réseau
        (agent 6) et score de couverture des variantes (agent 5).
        Remplacent les valeurs figées (résilience 92/100 ou 98/100 selon la
        seule présence d'actions P1, scores 9,6 / 5,5 / 6,0 / 9,2 des
        variantes, « ~62 % de réduction des débordements »).
        Seules les pondérations sont des choix d'expertise, et elles sont
        publiées avec chaque score.
================================================================================
"""

from typing import Any, Dict, Optional, Tuple

# Pondérations publiées avec les scores (choix d'expertise documenté)
POIDS_RESILIENCE = {"regards": 0.4, "troncons": 0.3, "volume": 0.3}
POIDS_VARIANTE = {"capacite": 0.6, "ecretement": 0.4}


def nombre(valeur: Any, defaut: float = 0.0) -> float:
    """Valeur numérique ; le défaut ne s'applique qu'aux valeurs absentes."""
    try:
        return float(valeur) if valeur is not None else defaut
    except (TypeError, ValueError):
        return defaut


def volume_deborde_m3(diag: Optional[Dict[str, Any]]) -> float:
    """Volume total débordé aux regards (agent 1)."""
    return round(sum(nombre(f.get("flood_volume_m3")) for f in (diag or {}).get("flooded_nodes") or []), 1)


def part_pct(numerateur: float, denominateur: float) -> Optional[float]:
    """Part en %, None si le dénominateur est nul."""
    return round(100.0 * numerateur / denominateur, 1) if denominateur > 0 else None


def _effectif(kpis: Dict[str, Any], meta: Dict[str, Any], cle_resultats: str, cle_meta: str) -> int:
    resultats = kpis.get(cle_resultats)
    if isinstance(resultats, dict) and resultats:
        return len(resultats)
    return int(nombre(meta.get(cle_meta)))


def _moyenne_ponderee(composantes: Dict[str, Optional[float]], poids: Dict[str, float]) -> Optional[float]:
    """Moyenne pondérée des composantes disponibles (0-1) ; None si aucune."""
    dispo = {k: v for k, v in composantes.items() if v is not None}
    total = sum(poids[k] for k in dispo)
    if total <= 0:
        return None
    return sum(poids[k] * v for k, v in dispo.items()) / total


def score_resilience_reseau(kpis: Dict[str, Any], meta: Dict[str, Any],
                            diag: Optional[Dict[str, Any]]) -> Tuple[Optional[int], Dict[str, Any]]:
    """Score de résilience du réseau sur 100 pour l'événement simulé.

    Moyenne pondérée de trois parts mesurées par la simulation :
    regards sans débordement, tronçons hors charge et volume ruisselé
    contenu dans le réseau (non débordé). Retourne (None, détail) si les
    effectifs du modèle sont inconnus.
    """
    diag = diag or {}
    nb_regards = _effectif(kpis, meta, "node_results", "junctions_count")
    nb_troncons = _effectif(kpis, meta, "conduit_results", "conduits_count")
    nb_deb = int(nombre(diag.get("nb_debordements"), nombre(kpis.get("flooded_nodes_count"))))
    nb_charge = int(nombre(diag.get("nb_surcharges")))
    vol_deb = volume_deborde_m3(diag)
    vol_ruisselle = nombre(kpis.get("total_runoff_volume_m3")) or (nombre(kpis.get("total_outflow_m3")) + vol_deb)

    composantes = {
        "regards": 1.0 - min(1.0, nb_deb / nb_regards) if nb_regards > 0 else None,
        "troncons": 1.0 - min(1.0, nb_charge / nb_troncons) if nb_troncons > 0 else None,
        "volume": 1.0 - min(1.0, vol_deb / vol_ruisselle) if vol_ruisselle > 0 else None,
    }
    moyenne = _moyenne_ponderee(composantes, POIDS_RESILIENCE)
    pct = {k: (round(v * 100.0, 1) if v is not None else None) for k, v in composantes.items()}
    detail = {
        "regards_sans_debordement_pct": pct["regards"],
        "troncons_hors_charge_pct": pct["troncons"],
        "volume_contenu_pct": pct["volume"],
        "nb_regards": nb_regards,
        "nb_regards_debordants": nb_deb,
        "nb_troncons": nb_troncons,
        "nb_troncons_en_charge": nb_charge,
        "volume_deborde_m3": vol_deb,
        "volume_ruisselle_m3": round(vol_ruisselle, 1),
        "ponderation": "40 % regards sans débordement, 30 % tronçons hors charge, 30 % volume contenu",
    }
    return (int(round(moyenne * 100.0)) if moyenne is not None else None), detail


def score_variante(nb_traites: int, nb_en_charge: int, vol_stocke: float,
                   vol_cible: float) -> Tuple[Optional[float], Dict[str, Any]]:
    """Score de couverture d'une variante sur 10.

    capacité   = tronçons en charge traités / tronçons en charge simulés ;
    écrêtement = volume stocké / volume à stocker (volume débordé simulé,
                 à défaut volume tampon de l'agent 3), plafonné à 1.
    """
    capacite = min(1.0, nb_traites / nb_en_charge) if nb_en_charge > 0 else None
    ecretement = min(1.0, vol_stocke / vol_cible) if vol_cible > 0 else None
    moyenne = _moyenne_ponderee({"capacite": capacite, "ecretement": ecretement}, POIDS_VARIANTE)
    criteres = {
        "capacite_pct": round(capacite * 100.0, 1) if capacite is not None else None,
        "ecretement_pct": round(ecretement * 100.0, 1) if ecretement is not None else None,
        "ponderation": "60 % capacité rétablie, 40 % volume débordé stocké",
    }
    return (round(moyenne * 10.0, 1) if moyenne is not None else None), criteres

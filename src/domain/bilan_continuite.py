"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Objet : Bilan de continuité massique systématique post-simulation (P2-17)

Agrège les deux erreurs de continuité publiées par le moteur EPA SWMM dans le
rapport .rpt — « Flow Routing Continuity » (routage) et « Runoff Quantity
Continuity » (ruissellement) — en un verdict unique à trois niveaux :

  - conforme      : |erreur| ≤ seuil_alerte
  - avertissement : seuil_alerte < |erreur| ≤ seuil_bloquant
  - bloquant      : |erreur| > seuil_bloquant → rapport NON certifiable

Seuils par défaut conformes à la roadmap : avertissement ≥ 2 %, bloquant
≥ 5 %. Configurables par simulation via `seuils_continuite`
({avertissement_pct, bloquant_pct}) — propagé dans meta par le moteur.

Note d'investigation (réseau de référence, Chlef) : le cas historique
« −4,18 % ruissellement » provenait de pentes de sous-bassins fixes et
irréalistes ; avec les pentes MNT réelles (P2-16) l'erreur runoff est
retombée à ≈ −2,5 %, dans la bande d'avertissement. Une erreur runoff
négative signifie que le volume ruisselé dépasse Slightment les pertes
(abstraction initiale / dépression), ce qui reste dans la tolérance
classique SWMM (< 5-10 %) tant que le routage reste < 1 %.
================================================================================
"""

from typing import Any, Dict, Optional

SEUILS_DEFAUT = {"avertissement_pct": 2.0, "bloquant_pct": 5.0}


def _borne_seuils(seuils: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Fusionne les seuils fournis avec les défauts et borne les valeurs."""
    out = dict(SEUILS_DEFAUT)
    if isinstance(seuils, dict):
        try:
            out["avertissement_pct"] = float(seuils.get("avertissement_pct", out["avertissement_pct"]))
        except Exception:
            pass
        try:
            out["bloquant_pct"] = float(seuils.get("bloquant_pct", out["bloquant_pct"]))
        except Exception:
            pass
    out["avertissement_pct"] = max(0.0, out["avertissement_pct"])
    out["bloquant_pct"] = max(out["avertissement_pct"], out["bloquant_pct"])
    return out


def evaluer_bilan_continuite(
    routing_error_pct: Optional[float],
    runoff_error_pct: Optional[float],
    seuils: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Évalue le bilan de continuité. Retourne :
      {"statut": "conforme"|"avertissement"|"bloquant"|"non_verifiable",
       "erreur_max_pct": float, "erreurs": {"routage_pct","ruissellement_pct"},
       "seuils": {...}, "certifiable": bool, "detail": str}
    `certifiable` est False dès qu'une erreur dépasse le seuil bloquant.
    """
    seuils_eff = _borne_seuils(seuils)
    erreurs = {
        "routage_pct": routing_error_pct,
        "ruissellement_pct": runoff_error_pct,
    }
    vals = [abs(float(v)) for v in (routing_error_pct, runoff_error_pct)
            if v is not None]
    if not vals:
        return {
            "statut": "non_verifiable",
            "erreur_max_pct": None,
            "erreurs": erreurs,
            "seuils": seuils_eff,
            "certifiable": False,
            "detail": "Erreurs de continuité absentes du rapport .rpt",
        }
    erreur_max = round(max(vals), 3)
    if erreur_max > seuils_eff["bloquant_pct"]:
        statut = "bloquant"
    elif erreur_max > seuils_eff["avertissement_pct"]:
        statut = "avertissement"
    else:
        statut = "conforme"
    return {
        "statut": statut,
        "erreur_max_pct": erreur_max,
        "erreurs": erreurs,
        "seuils": seuils_eff,
        "certifiable": statut != "bloquant",
        "detail": (
            f"Erreur de continuité max {erreur_max} % "
            f"(avertissement > {seuils_eff['avertissement_pct']:g} %, "
            f"bloquant > {seuils_eff['bloquant_pct']:g} %)"
        ),
    }

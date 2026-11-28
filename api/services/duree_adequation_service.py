# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-28
Date de modification : 2026-11-28
Objet : Évaluation post-simulation de l'adéquation de la durée de calcul.
        Compare la fenêtre simulée à la fin réelle de l'épisode pluvieux et
        à la fin de la décrue à l'exutoire — avertit l'utilisateur quand la
        durée choisie est insuffisante (ou la confirme quand elle l'est).
================================================================================
"""

import logging
import math
from typing import Any, Dict, List, Optional

logger = logging.getLogger("swmm_platform.services.duree_adequation")

# Seuils documentés (valeurs indicatives d'ingénierie) :
#   - décrue « terminée » = débit exutoire repassé durablement sous 5 % du pic ;
#   - « limite » = décrue terminée mais débit résiduel > 5 % du pic à la fin ;
#   - pluie « encore active » = intensité > 0,05 mm/h sur les derniers pas.
_SEUIL_DECRUE_PCT = 5.0
_SEUIL_PLUIE_MMH = 0.05
# Paliers de durée proposés dans la modale (heures)
_PALIERS_DUREE_H = (2.0, 4.0, 6.0, 12.0, 24.0)


def _serie_num(resultat: Dict[str, Any], cle: str) -> List[float]:
    ts = (resultat.get("timeseries") or {})
    brut = ts.get(cle) or []
    out = []
    for v in brut:
        try:
            out.append(float(v))
        except (TypeError, ValueError):
            out.append(0.0)
    return out


def _estimer_fin_decrue_h(of: List[float], ipic: int, seuil: float,
                          pas_min: float) -> Optional[float]:
    """
    Estime (heures depuis le début) l'instant où le débit repasse sous
    `seuil` en fin de décrue, par régression log-linéaire sur la branche
    de tarissement (Q > seuil). Retourne None si la décrue n'est pas
    extrapolable (moins de 5 points ou pente non négative).
    """
    pts = [(i, v) for i, v in enumerate(of) if i >= ipic and v > seuil]
    if len(pts) < 5:
        return None
    # Brancher sur la seconde moitié de la tarissance (plus stable)
    pts = pts[len(pts) // 2:]
    n = len(pts)
    sx = sum(p[0] for p in pts)
    sy = sum(math.log(max(p[1], 1e-9)) for p in pts)
    sxx = sum(p[0] * p[0] for p in pts)
    sxy = sum(p[0] * math.log(max(p[1], 1e-9)) for p in pts)
    den = n * sxx - sx * sx
    if abs(den) < 1e-9:
        return None
    a = (n * sxy - sx * sy) / den   # pente de ln(Q) par pas
    b = (sy - a * sx) / n           # ordonnée à l'origine
    if a >= -1e-9:
        return None                 # pas de décroissance → non extrapolable
    # ln(seuil) = a*i + b  →  i = (ln(seuil)-b)/a
    i_cible = (math.log(max(seuil, 1e-9)) - b) / a
    if i_cible <= pts[-1][0]:
        return None                 # seuil déjà atteint dans la série
    return (i_cible * pas_min) / 60.0


def evaluer_duree_adequation(resultat: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Évalue si la durée de simulation choisie suffit à couvrir l'épisode
    pluvieux ET la décrue complète à l'exutoire.

    Retourne None si aucune série de débits n'est disponible ; sinon un
    dict {statut, duree_h, ...} avec :
      - statut : 'suffisante' | 'limite' | 'insuffisante' | 'non_evaluable'
      - pluie_encore_active : la pluie n'est pas terminée en fin de calcul
      - decrue_terminee     : Q exutoire repassé durablement sous 5 % du pic
      - temps_decrue_h      : instant (h) de fin de décrue si observé
      - duree_estimee_h     : durée minimale estimée par extrapolation
      - message / recommandation : texte prêt pour l'affichage.
    """
    if not isinstance(resultat, dict):
        return None
    of = _serie_num(resultat, "outflow_series")
    if len(of) < 10:
        return None
    rf = _serie_num(resultat, "rainfall_series")
    ts = resultat.get("timeseries") or {}
    try:
        duree_h = float(ts.get("duration_hours")
                         or (resultat.get("meta") or {}).get("duree_heures") or 0.0)
    except (TypeError, ValueError):
        duree_h = 0.0
    n = len(of)
    pas_min = (duree_h * 60.0 / (n - 1)) if (duree_h > 0 and n > 1) else 1.0

    pic = max(of)
    ipic = of.index(pic)
    fin = of[-1]
    ratio_fin = (fin / pic) if pic > 0 else 0.0
    seuil = max(pic * _SEUIL_DECRUE_PCT / 100.0, 1e-6)

    # Pluie encore active en fin de simulation ? (intensité résiduelle
    # sur les derniers pas — une averse qui court jusqu'au bout de la
    # fenêtre rend toute conclusion hydraulique caduque.)
    queue_rain = rf[-max(3, n // 10):] if rf else []
    pluie_encore_active = bool(queue_rain) and max(queue_rain) > _SEUIL_PLUIE_MMH

    # Décrue terminée : premier instant après le pic où Q reste <= seuil
    # jusqu'à la fin de la série.
    t_decrue_idx = None
    for i in range(ipic, n):
        if all(v <= seuil for v in of[i:]):
            t_decrue_idx = i
            break
    decrue_terminee = t_decrue_idx is not None
    temps_decrue_h = (t_decrue_idx * pas_min / 60.0) if t_decrue_idx is not None else None

    # Palier de durée conseillé : le premier palier strictement au-dessus
    # de la durée courante (marge 0,5 h pour ne pas reproposer le palier
    # déjà choisi quand la durée est dérivée, ex. 3,98 h ≈ 4 h).
    _idx_palier = next((i for i, p in enumerate(_PALIERS_DUREE_H)
                        if p > duree_h + 0.5), len(_PALIERS_DUREE_H) - 1)
    palier_suivant = _PALIERS_DUREE_H[min(_idx_palier, len(_PALIERS_DUREE_H) - 1)]

    if pic <= 1e-9:
        return {
            "statut": "non_evaluable",
            "duree_h": round(duree_h, 2),
            "pic_m3s": 0.0,
            "debit_fin_m3s": round(fin, 4),
            "ratio_fin_pic": 0.0,
            "pluie_encore_active": pluie_encore_active,
            "decrue_terminee": True,
            "temps_decrue_h": None,
            "duree_estimee_h": None,
            "message": "Aucun écoulement significatif à l'exutoire — "
                       "l'adéquation de la durée n'est pas évaluable.",
            "recommandation": None,
        }

    duree_estimee_h = None
    palier_recommande = palier_suivant
    if not decrue_terminee or pluie_encore_active:
        duree_estimee_h = _estimer_fin_decrue_h(of, ipic, seuil, pas_min)
        if duree_estimee_h:
            # Le palier recommandé doit couvrir l'estimation de fin de
            # décrue — pas seulement « le cran au-dessus ».
            _palier_est = next((p for p in _PALIERS_DUREE_H
                                if p >= duree_estimee_h), _PALIERS_DUREE_H[-1])
            palier_recommande = max(palier_suivant, _palier_est)

    if pluie_encore_active:
        statut = "insuffisante"
        message = (
            f"La pluie n'est pas terminée à la fin des {duree_h:.0f} h de calcul "
            f"(intensité résiduelle en cours) — l'épisode pluvieux lui-même "
            f"dépasse la fenêtre simulée.")
        recommandation = (
            f"Reprendre la simulation avec une durée ≥ {palier_recommande:.0f} h "
            f"afin de couvrir la fin de l'averse puis la décrue.")
    elif not decrue_terminee:
        statut = "insuffisante"
        est = (f" Décrue extrapolée : retour sous {seuil:.3f} m³/s "
               f"(5 % du pic) estimé vers {duree_estimee_h:.1f} h."
               if duree_estimee_h else "")
        message = (
            f"Décrue non terminée : le débit à l'exutoire vaut encore "
            f"{fin:.3f} m³/s en fin de calcul ({ratio_fin * 100:.0f} % du pic "
            f"de {pic:.3f} m³/s) — l'effet de l'averse n'est pas dissipé.{est}")
        recommandation = (
            f"Reprendre la simulation avec une durée ≥ {palier_recommande:.0f} h "
            f"(voire davantage si le réseau est très amortissant).")
    elif ratio_fin > _SEUIL_DECRUE_PCT / 100.0:
        statut = "limite"
        message = (
            f"Décrue terminée à {temps_decrue_h:.1f} h mais débit résiduel "
            f"élevé en fin de calcul ({fin:.3f} m³/s, {ratio_fin * 100:.0f} % "
            f"du pic) — résultats de queue de crue à interpréter avec prudence.")
        recommandation = (
            f"Une durée de {duree_h:.0f} h est acceptable ; pour une "
            f"marge de sécurité viser ≥ {palier_suivant:.0f} h.")
    else:
        statut = "suffisante"
        message = (
            f"Durée suffisante : la décrue est terminée à {temps_decrue_h:.1f} h "
            f"et le débit résiduel en fin de calcul est négligeable "
            f"({fin:.3f} m³/s, {ratio_fin * 100:.0f} % du pic).")
        recommandation = None

    return {
        "statut": statut,
        "duree_h": round(duree_h, 2),
        "pic_m3s": round(pic, 4),
        "debit_fin_m3s": round(fin, 4),
        "ratio_fin_pic": round(ratio_fin, 4),
        "pluie_encore_active": pluie_encore_active,
        "decrue_terminee": decrue_terminee,
        "temps_decrue_h": (round(temps_decrue_h, 2)
                           if temps_decrue_h is not None else None),
        "duree_estimee_h": (round(duree_estimee_h, 2)
                            if duree_estimee_h is not None else None),
        "palier_suivant_h": palier_suivant,
        "palier_recommande_h": palier_recommande,
        "message": message,
        "recommandation": recommandation,
    }

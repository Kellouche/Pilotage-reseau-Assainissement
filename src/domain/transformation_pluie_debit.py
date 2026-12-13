"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-39 — transformation pluie-débit mesurée sur la simulation :
        - décalage pic à pic, mesuré depuis le CENTRE du bloc de pluie de
          pointe (une pluie SWMM au pas Δt tient sa valeur de t à t+Δt), avec
          sa résolution ±Δt/2 ;
        - décalage barycentrique (barycentre du hyétogramme → barycentre de
          l'hydrogramme à l'exutoire), indépendant du pas de la pluie ;
        - point d'entrée analyser_morphologie_pluie_debit(resultats) qui
          assemble forme, réseau, surface, temps de concentration et
          constats ; calculable a posteriori sur toute simulation qui a
          conservé son .inp, ses vitesses et ses séries temporelles.
================================================================================
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from src.domain.morphologie_bassin import (
    indicateurs_forme,
    indicateurs_reseau,
    indicateurs_surface,
    temps_concentration,
)
from src.domain.morphologie_inp import lire_donnees_morphologiques

logger = logging.getLogger(__name__)

VERSION_METHODE = "P2-39 v1"


def _r(v: Optional[float], n: int = 1) -> Optional[float]:
    return None if v is None else round(v, n)


def _blocs_pluie(donnees: Dict[str, Any], steps: List[Dict[str, Any]]) -> Tuple[List[Tuple[float, float, float]], Optional[float], str]:
    """Blocs (début, fin, intensité) de la pluie appliquée ; source .inp sinon séries."""
    pluie = donnees.get("pluie") or {}
    pas = pluie.get("pas_min")
    blocs = pluie.get("blocs") or []
    if pas and blocs and (pluie.get("format") or "INTENSITY") == "INTENSITY":
        return [(t, t + pas, i) for t, i in blocs if i > 0], float(pas), "série de pluie du modèle (.inp)"
    pts = [(float(s["minute"]), float(s.get("rainfall_mmh") or 0.0)) for s in steps if s.get("minute") is not None]
    if len(pts) < 2:
        return [], None, ""
    dt = pts[1][0] - pts[0][0]
    return [(t, t + dt, i) for t, i in pts if i > 0], dt, "séries temporelles de la simulation"


def decalages_pluie_debit(donnees: Dict[str, Any], timeseries: Dict[str, Any]) -> Dict[str, Any]:
    steps = [s for s in (timeseries.get("steps") or []) if isinstance(s, dict)]
    blocs, pas_pluie, source = _blocs_pluie(donnees, steps)
    hydro = [(float(s["minute"]), float(s.get("outflow_m3s") or 0.0)) for s in steps
             if s.get("minute") is not None]
    if not blocs or len(hydro) < 2:
        return {"statut": "non_calculable",
                "detail": "pluie ou hydrogramme à l'exutoire absents de la simulation"}
    vol_p = sum((f - d) * i for d, f, i in blocs)
    g_pluie = sum((f - d) * i * (d + f) / 2.0 for d, f, i in blocs) / vol_p
    d_max, f_max, i_max = max(blocs, key=lambda b: b[2])
    centre_max = (d_max + f_max) / 2.0

    somme_q = sum(q for _, q in hydro)
    if somme_q <= 0:
        return {"statut": "non_calculable", "detail": "aucun débit à l'exutoire"}
    g_debit = sum(t * q for t, q in hydro) / somme_q
    t_qmax, q_max = max(hydro, key=lambda p: p[1])
    pas_hydro = hydro[1][0] - hydro[0][0]
    q_fin = hydro[-1][1]
    tronque = q_max > 0 and q_fin / q_max > 0.05
    debut_ruissellement = next((t for t, q in hydro if q > 0.01 * q_max), None)
    return {
        "statut": "calcule",
        "source_pluie": source,
        "pas_pluie_min": _r(pas_pluie, 1),
        "pas_hydrogramme_min": _r(pas_hydro, 1),
        "bloc_pluie_max": {"debut_min": _r(d_max), "fin_min": _r(f_max), "intensite_mm_h": _r(i_max, 2)},
        "centre_bloc_pluie_max_min": _r(centre_max),
        "instant_debit_max_min": _r(t_qmax),
        "debit_max_m3s": _r(q_max, 3),
        "decalage_pic_a_pic_min": _r(t_qmax - centre_max),
        "resolution_pic_a_pic_min": _r(pas_pluie / 2.0 + pas_hydro / 2.0, 1),
        "decalage_debut_bloc_min": _r(t_qmax - d_max),
        "barycentre_pluie_min": _r(g_pluie),
        "barycentre_debit_min": _r(g_debit),
        "decalage_barycentrique_min": _r(g_debit - g_pluie),
        "temps_montee_min": _r(t_qmax - debut_ruissellement) if debut_ruissellement is not None else None,
        "hydrogramme_tronque": tronque,
        "debit_fin_simulation_pct_pointe": _r(100.0 * q_fin / q_max, 1) if q_max else None,
    }


def _constats(forme: Dict[str, Any], reseau: Dict[str, Any], surface: Dict[str, Any],
              tc: Dict[str, Any], lag: Dict[str, Any]) -> List[str]:
    c: List[str] = []
    kc = forme.get("indice_compacite_kc")
    if kc is not None:
        c.append(f"Forme : Kc = {kc:.2f}, {forme.get('interpretation_forme')}.")
    if lag.get("statut") == "calcule":
        pas = lag.get("pas_pluie_min")
        c.append(
            f"Décalage pic à pic : {lag['decalage_pic_a_pic_min']:.1f} min (± {lag['resolution_pic_a_pic_min']:.1f} min) "
            f"mesuré depuis le centre du bloc de pluie de pointe ; la pluie de projet est discrétisée au pas de "
            f"{pas:.0f} min, ce qui borne la précision de ce décalage.")
        c.append(f"Décalage barycentrique (centre de masse pluie → débit) : {lag['decalage_barycentrique_min']:.1f} min.")
        if lag.get("hydrogramme_tronque"):
            c.append(f"Hydrogramme non revenu à l'étiage en fin de simulation ({lag['debit_fin_simulation_pct_pointe']:.0f} % "
                     "de la pointe) : le barycentre du débit est sous-estimé.")
    if tc.get("tc_modele_min") is not None:
        c.append(f"Temps de concentration estimé : {tc['tc_modele_min']:.1f} min "
                 f"(entrée {tc['temps_entree_min']:.1f} min + réseau {tc['temps_parcours_reseau_min']:.1f} min "
                 f"sur {reseau.get('longueur_plus_long_cheminement_m'):,.0f} m).".replace(",", "\u202f"))
        if lag.get("statut") == "calcule" and lag.get("pas_pluie_min") and tc["tc_modele_min"] < lag["pas_pluie_min"]:
            c.append("Le temps de concentration est inférieur au pas de la pluie : le débit de pointe suit le bloc de "
                     "pluie de pointe et le décalage observé reflète surtout la discrétisation de la pluie, "
                     "pas la forme du bassin.")
    if reseau.get("pentes_conduites_uniformes"):
        c.append(f"{reseau.get('part_conduites_pente_mediane_pct'):.0f} % des conduites ont la même pente "
                 f"({reseau.get('pente_mediane_conduites_pct'):.2f} %) : cotes radier vraisemblablement "
                 "reconstituées avec une pente par défaut ; les temps de parcours en dépendent.")
    if surface.get("pente_uniforme"):
        c.append(f"Pente des sous-bassins uniforme ({surface.get('pente_ponderee_sous_bassins_pct'):.2f} %) : valeur par "
                 "défaut, non issue du relief ; la réponse de surface ne différencie pas les bassins.")
    if surface.get("impermeabilisation_uniforme"):
        c.append(f"Imperméabilisation uniforme ({surface.get('impermeabilisation_ponderee_pct'):.0f} %) sur tous les "
                 "sous-bassins : valeur de typologie, non mesurée par sous-bassin.")
    # Virgule décimale française dans les textes affichés (UI et PDF)
    return [re.sub(r"(\d)\.(\d)", r"\1,\2", t) for t in c]


def analyser_morphologie_pluie_debit(resultats: Dict[str, Any]) -> Dict[str, Any]:
    """Étude morphologique + transformation pluie-débit d'une simulation. Ne lève jamais."""
    try:
        inp = resultats.get("inp_content")
        if not inp:
            return {"statut": "non_disponible", "detail": "modèle .inp non conservé : relancer la simulation",
                    "version_methode": VERSION_METHODE}
        donnees = lire_donnees_morphologiques(inp)
        ts = resultats.get("timeseries") or {}
        forme = indicateurs_forme(donnees)
        surface = indicateurs_surface(donnees)
        reseau = indicateurs_reseau(donnees, resultats, forme.get("surface_ha") or surface.get("surface_sous_bassins_ha"))
        lag = decalages_pluie_debit(donnees, ts)
        i_max = (lag.get("bloc_pluie_max") or {}).get("intensite_mm_h") or ts.get("peak_rainfall_mmh")
        tc = temps_concentration(donnees, reseau, i_max)
        return {
            "statut": "calcule",
            "version_methode": VERSION_METHODE,
            "perimetre": "bassin modélisé (bassin et zone tampon simulés)",
            "forme": forme,
            "reseau": reseau,
            "surface": surface,
            "temps_concentration": tc,
            "transformation": lag,
            "constats": _constats(forme, reseau, surface, tc, lag),
        }
    except Exception as e:  # l'étude ne doit jamais casser une simulation
        logger.warning("Étude morphologique impossible : %s", e, exc_info=True)
        return {"statut": "erreur", "detail": str(e), "version_methode": VERSION_METHODE}


def obtenir_morphologie(resultats: Dict[str, Any]) -> Dict[str, Any]:
    """Étude stockée si elle existe et est à jour, sinon calculée à la volée."""
    m = (resultats or {}).get("morphologie_bassin")
    if isinstance(m, dict) and m.get("version_methode") == VERSION_METHODE and m.get("statut") == "calcule":
        return m
    return analyser_morphologie_pluie_debit(resultats or {})

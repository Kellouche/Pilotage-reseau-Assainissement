"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : Rapport PDF (P2-39) — section « Morphologie du bassin et transformation
        pluie-débit » du chapitre 3 : forme, réseau et relief, temps
        caractéristiques, réponse mesurée (décalages pic à pic avec
        résolution et barycentrique) et constats. Valeurs lues dans
        morphologie_bassin (stockée, ou recalculée depuis le .inp simulé).
================================================================================
"""

from typing import Any, Dict, List, Optional

from reportlab.lib.units import cm
from reportlab.platypus import Paragraph
from src.domain import rapport_pdf_charte as ch
from src.domain.transformation_pluie_debit import obtenir_morphologie


def _hhmm(minutes: Optional[float]) -> str:
    if minutes is None:
        return "n.c."
    m = int(round(minutes))
    return f"{m // 60:02d}:{m % 60:02d}"


def _avec(val: Optional[float], dec: int, unite: str) -> str:
    return f"{ch.nombre(val, dec)} {unite}" if val is not None else "n.c."


def story_morphologie(sim: Dict[str, Any], titres: Any, st: ch.Styles) -> List[Any]:
    kpis = sim.get("kpis") or sim
    m = obtenir_morphologie(kpis)
    s: List[Any] = titres.h2("Morphologie du bassin et transformation pluie-débit")
    if m.get("statut") != "calcule":
        return s + ch.encadre("vigilance", "Étude morphologique indisponible",
                              ch.echapper(m.get("detail") or "données de simulation insuffisantes"), st)
    f, r, su = m.get("forme") or {}, m.get("reseau") or {}, m.get("surface") or {}
    tc, tr = m.get("temps_concentration") or {}, m.get("transformation") or {}
    rect = f.get("rectangle_equivalent") or {}

    intro = Paragraph(
        "La forme du bassin et la structure de son réseau gouvernent le délai entre la pluie et le débit "
        "à l'exutoire. Les indicateurs ci-dessous sont calculés sur le bassin modélisé (bassin et zone tampon "
        "simulés), à partir du modèle SWMM effectivement exécuté et des vitesses qu'il a calculées.", st.corps)
    s = [ch.bloc(*s, intro)]  # titre jamais orphelin en bas de page
    lignes = [
        ["Surface · périmètre", f"{_avec(f.get('surface_ha'), 2, 'ha')} · {_avec(f.get('perimetre_km'), 2, 'km')}"],
        ["Indice de compacité de Gravelius Kc = 0,28·P/√A",
         f"{ch.nombre(f.get('indice_compacite_kc'), 2)} ({ch.echapper(f.get('interpretation_forme') or '')})"],
        ["Rectangle équivalent (longueur × largeur)",
         f"{ch.nombre((rect.get('longueur_km') or 0) * 1000, 0)} × {ch.nombre((rect.get('largeur_km') or 0) * 1000, 0)} m"
         if rect.get("longueur_km") else "sans objet (bassin compact)"],
        ["Facteur de forme de Horton Rf = A/Lb²", ch.nombre(f.get("facteur_forme_horton_rf"), 3)],
        ["Coefficient d'allongement M = L/√A", ch.nombre(r.get("coefficient_allongement_m"), 2)],
        ["Plus long cheminement hydraulique L", f"{_avec(r.get('longueur_plus_long_cheminement_m'), 0, 'm')} "
         f"({r.get('nb_conduites_cheminement', 'n.c.')} conduites, jusqu'à {ch.echapper(r.get('exutoire_principal'))})"],
        ["Dénivelé · pente moyenne · pente pondérée", f"{_avec(r.get('denivele_m'), 2, 'm')} · "
         f"{_avec(r.get('pente_moyenne_pct'), 2, '%')} · {_avec(r.get('pente_ponderee_pct'), 2, '%')}"],
        ["Densité de réseau", _avec(r.get("densite_reseau_km_km2"), 1, "km/km²")],
        ["Imperméabilisation pondérée · pente des sous-bassins",
         f"{_avec(su.get('impermeabilisation_ponderee_pct'), 0, '%')} · {_avec(su.get('pente_ponderee_sous_bassins_pct'), 2, '%')}"],
    ]
    s.append(ch.tableau(["Indicateur morphologique", "Valeur"], lignes, [9.6 * cm, 8.0 * cm], st, droite=(1,)))
    s.append(st.tab("Indicateurs de forme, de réseau et de relief du bassin modélisé.", st.legende))

    hors = tc.get("kirpich_hors_domaine") or []
    lignes = [
        ["Temps d'entrée (onde cinématique, HEC-22)", _avec(tc.get("temps_entree_min"), 1, "min")],
        ["Temps de parcours dans le réseau (Σ L/V, vitesses SWMM)", _avec(tc.get("temps_parcours_reseau_min"), 1, "min")],
        ["Temps de concentration tc (somme des deux)", _avec(tc.get("tc_modele_min"), 1, "min")],
        ["tc de Kirpich (comparaison)", _avec(tc.get("tc_kirpich_min"), 1, "min")
         + (f" — hors domaine : {ch.echapper(', '.join(hors))}" if hors else "")],
        ["Bloc de pluie de pointe", f"{_avec((tr.get('bloc_pluie_max') or {}).get('intensite_mm_h'), 1, 'mm/h')} de "
         f"{_hhmm((tr.get('bloc_pluie_max') or {}).get('debut_min'))} à {_hhmm((tr.get('bloc_pluie_max') or {}).get('fin_min'))} "
         f"(pas de {ch.nombre(tr.get('pas_pluie_min'), 0)} min)"],
        ["Débit de pointe à l'exutoire", f"{_avec(tr.get('debit_max_m3s'), 3, 'm³/s')} à {_hhmm(tr.get('instant_debit_max_min'))}"],
        ["Décalage pic à pic (depuis le centre du bloc de pointe)",
         f"{_avec(tr.get('decalage_pic_a_pic_min'), 1, 'min')} ± {ch.nombre(tr.get('resolution_pic_a_pic_min'), 1)} min"],
        ["Décalage barycentrique (pluie → débit)", _avec(tr.get("decalage_barycentrique_min"), 1, "min")],
        ["Temps de montée de l'hydrogramme", _avec(tr.get("temps_montee_min"), 0, "min")],
    ]
    s.append(ch.tableau(["Temps caractéristique", "Valeur"], lignes, [9.6 * cm, 8.0 * cm], st, droite=(1,)))
    s.append(st.tab("Temps de concentration estimés et transformation pluie-débit mesurée sur la simulation. "
                    "Le décalage barycentrique ne dépend pas du pas de la pluie de projet ; le décalage pic à pic "
                    "n'est connu qu'à la résolution indiquée.", st.legende))
    s += ch.encadre("avis", "Lecture de la transformation pluie-débit",
                    [ch.echapper(c) for c in m.get("constats") or []], st)
    return s

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-39 — étude morphologique du bassin modélisé, à partir du .inp
        simulé et des vitesses SWMM :
        - forme : surface, périmètre, indice de compacité de Gravelius
          Kc = 0,28·P/√A, rectangle équivalent, facteur de forme de Horton
          Rf = A/Lb², coefficient d'allongement M = L/√A (Caquot) ;
        - réseau : plus long cheminement hydraulique jusqu'à l'exutoire,
          dénivelé, pente moyenne et pente pondérée I = (ΣL / Σ(L/√I))²,
          densité de réseau ;
        - surface : imperméabilisation, pente et largeur des sous-bassins,
          avec détection des valeurs uniformes (paramètres par défaut) ;
        - temps de concentration : temps d'entrée (onde cinématique,
          HEC-22 SI : Ti = 6,943/i^0,4·(n·L/√S)^0,6) + temps de parcours
          réseau Σ L/V avec les vitesses maximales SWMM ; Kirpich
          (tc = 0,0195·L^0,77·S^-0,385) donné pour comparaison avec son
          domaine de validité.
        Aucune valeur inventée : un indicateur non calculable vaut None.
================================================================================
"""

import heapq
import math
from typing import Any, Dict, List, Optional, Tuple

V_PLANCHER_MS = 0.3      # vitesse minimale retenue pour un parcours (conduite quasi sèche)
I_PLANCHER = 0.0005      # pente minimale retenue (0,05 %) pour les pentes nulles / négatives


def _arrondi(v: Optional[float], n: int = 2) -> Optional[float]:
    return None if v is None or not math.isfinite(v) else round(v, n)


# ---------------------------------------------------------------- forme
def _contour_bassin(donnees: Dict[str, Any]):
    """Union des contours des sous-bassins (shapely) ; repli : enveloppe des nœuds."""
    from shapely.geometry import MultiPoint, Polygon
    from shapely.ops import unary_union

    polys = []
    for pts in donnees["contours"].values():
        if len(pts) >= 3:
            p = Polygon(pts)
            if not p.is_valid:
                p = p.buffer(0)
            if not p.is_empty and p.area > 0:
                polys.append(p)
    if polys:
        # Petit tampon de fermeture : les polygones de Voronoï jointifs
        # peuvent laisser des interstices numériques.
        return unary_union([p.buffer(0.5) for p in polys]).buffer(-0.5), "contours des sous-bassins"
    pts = list(donnees["coordonnees"].values())
    if len(pts) >= 3:
        return MultiPoint(pts).convex_hull, "enveloppe convexe des regards (contours absents)"
    return None, None


def _plus_grande_dimension(geom) -> Optional[float]:
    """Plus grande distance entre deux sommets de l'enveloppe convexe (Lb)."""
    try:
        coords = list(geom.convex_hull.exterior.coords)
    except AttributeError:
        return None
    dmax = 0.0
    for i in range(len(coords)):
        xi, yi = coords[i]
        for j in range(i + 1, len(coords)):
            d = math.hypot(xi - coords[j][0], yi - coords[j][1])
            dmax = max(dmax, d)
    return dmax or None


def indicateurs_forme(donnees: Dict[str, Any]) -> Dict[str, Any]:
    geom, source = _contour_bassin(donnees)
    if geom is None or geom.area <= 0:
        return {"source_contour": None}
    a_km2 = geom.area / 1e6
    p_km = geom.length / 1e3
    kc = 0.28 * p_km / math.sqrt(a_km2)
    rect: Dict[str, Optional[float]] = {"longueur_km": None, "largeur_km": None}
    if kc >= 1.128:
        racine = math.sqrt(max(0.0, 1.0 - (1.128 / kc) ** 2))
        long_km = kc * math.sqrt(a_km2) / 1.128 * (1.0 + racine)
        rect = {"longueur_km": _arrondi(long_km, 3), "largeur_km": _arrondi(a_km2 / long_km, 3)}
    lb = _plus_grande_dimension(geom)
    rf = (geom.area / lb ** 2) if lb else None
    nb_parties = len(getattr(geom, "geoms", [geom]))
    return {
        "source_contour": source,
        "surface_ha": _arrondi(geom.area / 1e4, 2),
        "perimetre_km": _arrondi(p_km, 3),
        "indice_compacite_kc": _arrondi(kc, 2),
        "rectangle_equivalent": rect,
        "plus_grande_dimension_m": _arrondi(lb, 0),
        "facteur_forme_horton_rf": _arrondi(rf, 3),
        "nb_parties_disjointes": nb_parties,
        "interpretation_forme": (
            "bassin compact (proche du cercle)" if kc < 1.15
            else "bassin moyennement allongé" if kc < 1.5
            else "bassin allongé" if kc < 2.0 else "bassin très allongé ou découpé"),
    }


# ---------------------------------------------------------------- réseau
def _pente_conduite(c: Dict[str, Any], cotes: Dict[str, float]) -> Optional[float]:
    za, zv = cotes.get(c["amont"]), cotes.get(c["aval"])
    if za is None or zv is None or c["longueur_m"] <= 0:
        return None
    return ((za + (c.get("decalage_amont_m") or 0.0)) - (zv + (c.get("decalage_aval_m") or 0.0))) / c["longueur_m"]


def _exutoire_principal(donnees: Dict[str, Any], resultats: Dict[str, Any]) -> Optional[str]:
    synthese = resultats.get("outfall_loading_summary") or {}
    candidats = [n for n in synthese if n in donnees["cotes_radier"]]
    if candidats:
        return max(candidats, key=lambda n: (synthese[n] or {}).get("vol_10e6_ltr") or 0.0)
    return donnees["exutoires"][0] if donnees["exutoires"] else None


def _vitesses_swmm(resultats: Dict[str, Any]) -> Dict[str, float]:
    vit: Dict[str, float] = {}
    cr = resultats.get("conduit_results") or {}
    lignes = cr.values() if isinstance(cr, dict) else cr
    for r in lignes:
        if isinstance(r, dict) and r.get("link_id") is not None:
            try:
                vit[str(r["link_id"])] = float(r.get("max_velocity_ms"))
            except (TypeError, ValueError):
                continue
    return vit


def plus_long_cheminement(donnees: Dict[str, Any], resultats: Dict[str, Any]) -> Dict[str, Any]:
    """Plus long des plus courts chemins hydrauliques (Dijkstra inversé depuis l'exutoire)."""
    exu = _exutoire_principal(donnees, resultats)
    if not exu:
        return {}
    entrants: Dict[str, List[Tuple[str, str]]] = {}
    for nom, c in donnees["conduites"].items():
        entrants.setdefault(c["aval"], []).append((c["amont"], nom))
    dist: Dict[str, float] = {exu: 0.0}
    suivant: Dict[str, str] = {}
    tas = [(0.0, exu)]
    while tas:
        d, n = heapq.heappop(tas)
        if d > dist.get(n, math.inf):
            continue
        for amont, nom_c in entrants.get(n, []):
            nd = d + donnees["conduites"][nom_c]["longueur_m"]
            if nd < dist.get(amont, math.inf):
                dist[amont], suivant[amont] = nd, nom_c
                heapq.heappush(tas, (nd, amont))
    if len(dist) <= 1:
        return {"exutoire": exu}
    origine = max(dist, key=dist.get)
    chemin: List[str] = []
    n = origine
    while n != exu and n in suivant:
        chemin.append(suivant[n])
        n = donnees["conduites"][suivant[n]]["aval"]
    return {"exutoire": exu, "origine": origine, "conduites": chemin,
            "longueur_m": dist[origine], "nb_noeuds_relies": len(dist)}


def indicateurs_reseau(donnees: Dict[str, Any], resultats: Dict[str, Any],
                       surface_ha: Optional[float]) -> Dict[str, Any]:
    pc = plus_long_cheminement(donnees, resultats)
    if not pc.get("conduites"):
        return {"exutoire_principal": pc.get("exutoire")}
    cotes, cond = donnees["cotes_radier"], donnees["conduites"]
    vitesses = _vitesses_swmm(resultats)
    somme_l, somme_l_sur_rac, t_s, n_planch_v, n_planch_i, n_v_absente = 0.0, 0.0, 0.0, 0, 0, 0
    for nom in pc["conduites"]:
        c = cond[nom]
        lg = c["longueur_m"]
        i = _pente_conduite(c, cotes)
        if i is None or i < I_PLANCHER:
            n_planch_i += 1
            i = I_PLANCHER
        somme_l += lg
        somme_l_sur_rac += lg / math.sqrt(i)
        v = vitesses.get(nom)
        if v is None:
            n_v_absente += 1
            v = V_PLANCHER_MS
        elif v < V_PLANCHER_MS:
            n_planch_v += 1
            v = V_PLANCHER_MS
        t_s += lg / v
    z_orig, z_exu = cotes.get(pc["origine"]), cotes.get(pc["exutoire"])
    denivele = (z_orig - z_exu) if z_orig is not None and z_exu is not None else None
    longueur_totale = sum(c["longueur_m"] for c in cond.values())
    pentes = sorted(p for p in (_pente_conduite(c, cotes) for c in cond.values()) if p is not None)
    mediane = pentes[len(pentes) // 2] if pentes else None
    part_mediane = (sum(1 for p in pentes if abs(p - mediane) < 1e-4) / len(pentes)) if pentes else 0.0
    a_km2 = (surface_ha or 0) / 100.0
    return {
        "exutoire_principal": pc["exutoire"],
        "noeud_le_plus_eloigne": pc["origine"],
        "longueur_plus_long_cheminement_m": _arrondi(pc["longueur_m"], 0),
        "nb_conduites_cheminement": len(pc["conduites"]),
        "conduites_cheminement": pc["conduites"],
        "denivele_m": _arrondi(denivele, 2),
        "pente_moyenne_pct": _arrondi(100.0 * denivele / pc["longueur_m"], 2) if denivele is not None else None,
        "pente_ponderee_pct": _arrondi(100.0 * (somme_l / somme_l_sur_rac) ** 2, 2) if somme_l_sur_rac else None,
        "longueur_reseau_km": _arrondi(longueur_totale / 1e3, 3),
        "densite_reseau_km_km2": _arrondi(longueur_totale / 1e3 / a_km2, 1) if a_km2 > 0 else None,
        "coefficient_allongement_m": _arrondi(pc["longueur_m"] / math.sqrt((surface_ha or 0) * 1e4), 2)
        if surface_ha else None,
        "temps_parcours_reseau_min": _arrondi(t_s / 60.0, 1),
        "nb_conduites_vitesse_plancher": n_planch_v + n_v_absente,
        "nb_conduites_pente_plancher": n_planch_i,
        "pente_mediane_conduites_pct": _arrondi(100.0 * mediane, 2) if mediane is not None else None,
        "part_conduites_pente_mediane_pct": _arrondi(100.0 * part_mediane, 0),
        "pentes_conduites_uniformes": part_mediane >= 0.9,
    }


# ---------------------------------------------------------------- surface
def _uniforme(valeurs: List[float]) -> bool:
    return len(valeurs) > 1 and (max(valeurs) - min(valeurs)) < 1e-6


def indicateurs_surface(donnees: Dict[str, Any]) -> Dict[str, Any]:
    sb = donnees["sous_bassins"]
    if not sb:
        return {"nb_sous_bassins": 0}
    surf = sum(v["surface_ha"] for v in sb.values())
    if surf <= 0:
        return {"nb_sous_bassins": len(sb)}

    def pond(cle: str) -> float:
        return sum(v[cle] * v["surface_ha"] for v in sb.values()) / surf

    pentes = [v["pente_pct"] for v in sb.values()]
    imperv = [v["imperméabilisation_pct"] for v in sb.values()]
    longueurs_ruissellement = [v["surface_ha"] * 1e4 / v["largeur_m"] for v in sb.values() if v["largeur_m"] > 0]
    return {
        "nb_sous_bassins": len(sb),
        "surface_sous_bassins_ha": _arrondi(surf, 2),
        "impermeabilisation_ponderee_pct": _arrondi(pond("imperméabilisation_pct"), 1),
        "pente_ponderee_sous_bassins_pct": _arrondi(pond("pente_pct"), 2),
        "pente_uniforme": _uniforme(pentes),
        "impermeabilisation_uniforme": _uniforme(imperv),
        "longueur_ruissellement_mediane_m": _arrondi(sorted(longueurs_ruissellement)[len(longueurs_ruissellement) // 2], 0)
        if longueurs_ruissellement else None,
    }


# ---------------------------------------------------------------- temps de concentration
def temps_entree_onde_cinematique(longueur_m: float, n_manning: float, pente: float,
                                  intensite_mm_h: float) -> Optional[float]:
    """HEC-22 (FHWA, unités SI) : Ti[min] = 6,943/i^0,4 · (n·L/√S)^0,6."""
    if longueur_m <= 0 or n_manning <= 0 or pente <= 0 or intensite_mm_h <= 0:
        return None
    return 6.943 / intensite_mm_h ** 0.4 * (n_manning * longueur_m / math.sqrt(pente)) ** 0.6


def temps_kirpich(longueur_m: float, pente: float) -> Optional[float]:
    """Kirpich (1940) : tc[min] = 0,0195·L^0,77·S^-0,385 (L en m, S en m/m)."""
    if longueur_m <= 0 or pente <= 0:
        return None
    return 0.0195 * longueur_m ** 0.77 * pente ** -0.385


def temps_concentration(donnees: Dict[str, Any], reseau: Dict[str, Any],
                        intensite_max_mm_h: Optional[float]) -> Dict[str, Any]:
    """tc = temps d'entrée du sous-bassin le plus éloigné + parcours réseau SWMM."""
    sb = donnees["sous_bassins"]
    origine = reseau.get("noeud_le_plus_eloigne")
    rattaches = [v for v in sb.values() if v["exutoire"] == origine]
    base = "sous-bassin rattaché au nœud le plus éloigné"
    if not rattaches:
        rattaches, base = list(sb.values()), "médiane de tous les sous-bassins"
    t_entree, sous_bassin_retenu = None, None
    if rattaches and intensite_max_mm_h:
        candidats = []
        for v in rattaches:
            if v["largeur_m"] <= 0:
                continue
            t = temps_entree_onde_cinematique(v["surface_ha"] * 1e4 / v["largeur_m"],
                                              v.get("n_impermeable") or 0.015,
                                              v["pente_pct"] / 100.0, intensite_max_mm_h)
            if t is not None:
                candidats.append(t)
        if candidats:
            t_entree = sorted(candidats)[len(candidats) // 2]
            sous_bassin_retenu = base
    t_reseau = reseau.get("temps_parcours_reseau_min")
    tc = (t_entree or 0.0) + t_reseau if t_reseau is not None and t_entree is not None else None
    lg = reseau.get("longueur_plus_long_cheminement_m")
    pente = (reseau.get("pente_moyenne_pct") or 0) / 100.0
    kirpich = temps_kirpich(lg, pente) if lg and pente > 0 else None
    surface = sum(v["surface_ha"] for v in sb.values())
    hors_domaine = []
    if surface > 45:
        hors_domaine.append("surface > 45 ha")
    if pente and not (0.03 <= pente <= 0.10):
        hors_domaine.append("pente hors 3–10 %")
    return {
        "temps_entree_min": _arrondi(t_entree, 1),
        "temps_entree_base": sous_bassin_retenu,
        "temps_parcours_reseau_min": t_reseau,
        "tc_modele_min": _arrondi(tc, 1),
        "tc_kirpich_min": _arrondi(kirpich, 1),
        "kirpich_hors_domaine": hors_domaine,
        "methode": ("temps d'entrée par onde cinématique (HEC-22, intensité de pointe de la pluie "
                    "de projet, rugosité et pente du sous-bassin) + parcours réseau Σ L/V le long "
                    "du plus long cheminement, avec les vitesses maximales calculées par SWMM"),
    }

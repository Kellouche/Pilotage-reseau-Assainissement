"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-39 — lecture, dans le .inp réellement simulé, des données utiles à
        l'étude morphologique du bassin : sous-bassins (surface, imperméa-
        bilisation, largeur, pente, exutoire), contours, conduites, cotes des
        nœuds, coordonnées et pluie de projet (série + pas du pluviographe).
        Lecture tolérante : une section absente donne une structure vide.
================================================================================
"""

from typing import Any, Dict, List, Optional, Tuple


def _sections(inp_content: str) -> Dict[str, List[List[str]]]:
    """Découpe le .inp en sections → listes de lignes tokenisées (commentaires ôtés)."""
    sections: Dict[str, List[List[str]]] = {}
    courante: Optional[str] = None
    for brute in (inp_content or "").splitlines():
        ligne = brute.split(";", 1)[0].strip()
        if not ligne:
            continue
        if ligne.startswith("[") and ligne.endswith("]"):
            courante = ligne[1:-1].upper()
            sections.setdefault(courante, [])
            continue
        if courante is not None:
            sections[courante].append(ligne.split())
    return sections


def _flottant(val: Any) -> Optional[float]:
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _minutes_hhmm(texte: str) -> Optional[float]:
    """« 1:15 » / « 01:15 » / « 1.25 » (heures décimales) → minutes."""
    if texte is None:
        return None
    if ":" in texte:
        morceaux = texte.split(":")
        try:
            h, m = int(morceaux[0]), int(morceaux[1])
            s = int(morceaux[2]) if len(morceaux) > 2 else 0
        except ValueError:
            return None
        return h * 60.0 + m + s / 60.0
    v = _flottant(texte)
    return v * 60.0 if v is not None else None


def _pluie(sections: Dict[str, List[List[str]]]) -> Dict[str, Any]:
    """Pluie de projet du premier pluviographe : pas (min) et blocs [(début_min, i_mm_h)]."""
    gages = sections.get("RAINGAGES") or []
    if not gages or len(gages[0]) < 3:
        return {}
    g = gages[0]
    pas_min = _minutes_hhmm(g[2])
    nom_serie = g[-1] if len(g) >= 6 and g[4].upper() == "TIMESERIES" else None
    if not nom_serie:
        return {"format": g[1].upper(), "pas_min": pas_min, "blocs": []}
    blocs: List[Tuple[float, float]] = []
    for t in sections.get("TIMESERIES") or []:
        if not t or t[0] != nom_serie:
            continue
        # Formes « NOM HH:MM VAL » ou « NOM DATE HH:MM VAL »
        if len(t) >= 4 and _minutes_hhmm(t[2]) is not None and _flottant(t[3]) is not None:
            m, v = _minutes_hhmm(t[2]), _flottant(t[3])
        elif len(t) >= 3:
            m, v = _minutes_hhmm(t[1]), _flottant(t[2])
        else:
            continue
        if m is not None and v is not None:
            blocs.append((m, v))
    blocs.sort()
    return {"format": g[1].upper(), "pas_min": pas_min, "serie": nom_serie, "blocs": blocs}


def lire_donnees_morphologiques(inp_content: str) -> Dict[str, Any]:
    """Extrait du .inp les données nécessaires à l'étude morphologique."""
    s = _sections(inp_content)

    sous_bassins: Dict[str, Dict[str, Any]] = {}
    for t in s.get("SUBCATCHMENTS") or []:
        if len(t) < 7:
            continue
        sous_bassins[t[0]] = {
            "exutoire": t[2],
            "surface_ha": _flottant(t[3]) or 0.0,
            "imperméabilisation_pct": _flottant(t[4]) or 0.0,
            "largeur_m": _flottant(t[5]) or 0.0,
            "pente_pct": _flottant(t[6]) or 0.0,
        }
    for t in s.get("SUBAREAS") or []:
        if len(t) >= 3 and t[0] in sous_bassins:
            sous_bassins[t[0]]["n_impermeable"] = _flottant(t[1])
            sous_bassins[t[0]]["n_permeable"] = _flottant(t[2])

    contours: Dict[str, List[Tuple[float, float]]] = {}
    for t in s.get("POLYGONS") or []:
        if len(t) >= 3:
            x, y = _flottant(t[1]), _flottant(t[2])
            if x is not None and y is not None:
                contours.setdefault(t[0], []).append((x, y))

    cotes: Dict[str, float] = {}
    for nom_sec in ("JUNCTIONS", "OUTFALLS", "STORAGE", "DIVIDERS"):
        for t in s.get(nom_sec) or []:
            if len(t) >= 2 and _flottant(t[1]) is not None:
                cotes[t[0]] = float(t[1])
    exutoires = [t[0] for t in (s.get("OUTFALLS") or []) if t]

    conduites: Dict[str, Dict[str, Any]] = {}
    for t in s.get("CONDUITS") or []:
        if len(t) < 4:
            continue
        conduites[t[0]] = {
            "amont": t[1], "aval": t[2],
            "longueur_m": _flottant(t[3]) or 0.0,
            "decalage_amont_m": _flottant(t[5]) if len(t) > 5 else 0.0,
            "decalage_aval_m": _flottant(t[6]) if len(t) > 6 else 0.0,
        }

    coordonnees: Dict[str, Tuple[float, float]] = {}
    for t in s.get("COORDINATES") or []:
        if len(t) >= 3 and _flottant(t[1]) is not None and _flottant(t[2]) is not None:
            coordonnees[t[0]] = (float(t[1]), float(t[2]))

    return {
        "sous_bassins": sous_bassins,
        "contours": contours,
        "cotes_radier": cotes,
        "exutoires": exutoires,
        "conduites": conduites,
        "coordonnees": coordonnees,
        "pluie": _pluie(s),
    }

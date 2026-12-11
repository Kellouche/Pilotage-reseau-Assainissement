"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Géométrie de la cartographie du rapport PDF (P3-32) — lue dans le
        modèle .inp réellement simulé ([COORDINATES], [VERTICES],
        [POLYGONS], liens hydrauliques) : identifiants identiques aux
        résultats SWMM, emprise = bassin simulé (et non le GPKG complet,
        dont les noms de couches varient d'un réseau à l'autre).
        Palette et libellés = ceux du moteur (analyse_rapport_impl) et du
        cockpit : la carte et sa légende ne peuvent pas diverger.
================================================================================
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

Point = Tuple[float, float]

# Statuts → (couleur, libellé, ordre) — mêmes seuils/couleurs que
# src/domain/moteur_swmm/analyse_rapport_impl.py (et la carte du cockpit).
STATUTS_CONDUITES: Dict[str, Tuple[str, str, int]] = {
    "normal": ("#3b82f6", "Normal (< 50 %)", 0),
    "moderee": ("#22c55e", "Modéré (50-80 %)", 1),
    "critique": ("#eab308", "Critique (80-100 %)", 2),
    "surcharge": ("#ef4444", "Surcharge (> 100 %)", 3),
}
STATUTS_NOEUDS: Dict[str, Tuple[str, str, int]] = {
    "normal": ("#10b981", "Fonctionnement normal", 0),
    "surcharged": ("#f97316", "En charge", 1),
    "flooded": ("#dc2626", "Débordement", 2),
}
_ALIAS_STATUTS = {
    "surcharged": "surcharged", "surcharge": "surcharged", "flooded": "flooded",
    "inonde": "flooded", "libre": "normal", "normal": "normal",
}
COULEUR_SANS_RESULTAT = "#94a3b8"

_SECTIONS_LIENS = ("CONDUITS", "PUMPS", "ORIFICES", "WEIRS", "OUTLETS")
_SECTIONS_NOEUDS = ("JUNCTIONS", "OUTFALLS", "STORAGE", "DIVIDERS")


@dataclass
class GeometrieCarte:
    """Géométrie du modèle simulé, en coordonnées du projet."""
    noeuds: Dict[str, Point] = field(default_factory=dict)
    exutoires: Set[str] = field(default_factory=set)
    liens: Dict[str, List[Point]] = field(default_factory=dict)
    polygones: Dict[str, List[Point]] = field(default_factory=dict)

    @property
    def vide(self) -> bool:
        return not self.noeuds and not self.liens


def _sections_inp(inp: str) -> Dict[str, List[List[str]]]:
    """Découpe un .inp en {SECTION: [champs de chaque ligne utile]}."""
    sections: Dict[str, List[List[str]]] = {}
    courante: Optional[str] = None
    for ligne in inp.splitlines():
        brute = ligne.split(";", 1)[0].strip()
        if not brute:
            continue
        m = re.match(r"^\[([^\]]+)\]$", brute)
        if m:
            courante = m.group(1).strip().upper()
            sections.setdefault(courante, [])
            continue
        if courante:
            sections[courante].append(brute.split())
    return sections


def _flottant(val: str) -> Optional[float]:
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def geometrie_depuis_inp(inp: str) -> GeometrieCarte:
    """Extrait nœuds, liens (avec sommets) et polygones d'un .inp SWMM 5."""
    geo = GeometrieCarte()
    if not inp:
        return geo
    sec = _sections_inp(inp)
    # Seuls les nœuds déclarés au modèle : [COORDINATES] peut contenir des
    # ouvrages hors bassin (ignorés par SWMM) qui dilateraient l'emprise.
    declares = {c[0] for nom in _SECTIONS_NOEUDS for c in sec.get(nom, []) if c}
    for champs in sec.get("COORDINATES", []):
        if len(champs) >= 3 and champs[0] in declares:
            x, y = _flottant(champs[1]), _flottant(champs[2])
            if x is not None and y is not None:
                geo.noeuds[champs[0]] = (x, y)
    geo.exutoires = {c[0] for c in sec.get("OUTFALLS", []) if c}
    sommets: Dict[str, List[Point]] = {}
    for champs in sec.get("VERTICES", []):
        if len(champs) >= 3:
            x, y = _flottant(champs[1]), _flottant(champs[2])
            if x is not None and y is not None:
                sommets.setdefault(champs[0], []).append((x, y))
    for nom_section in _SECTIONS_LIENS:
        for champs in sec.get(nom_section, []):
            if len(champs) < 3:
                continue
            lid, amont, aval = champs[0], champs[1], champs[2]
            if amont in geo.noeuds and aval in geo.noeuds:
                geo.liens[lid] = [geo.noeuds[amont], *sommets.get(lid, []), geo.noeuds[aval]]
    for champs in sec.get("POLYGONS", []):
        if len(champs) >= 3:
            x, y = _flottant(champs[1]), _flottant(champs[2])
            if x is not None and y is not None:
                geo.polygones.setdefault(champs[0], []).append((x, y))
    return geo


def compter_elements_modele(inp: str) -> Dict[str, int]:
    """Effectifs du modèle SWMM réellement simulé (regards, exutoires, liens).

    Les compteurs de `meta` décrivent les couches GPKG AVANT génération ;
    le modèle y ajoute liaisons d'exutoire et raccordements d'ouvrages.
    """
    sec = _sections_inp(inp or "")
    return {
        "regards": sum(len(sec.get(n, [])) for n in ("JUNCTIONS", "STORAGE", "DIVIDERS")),
        "exutoires": len(sec.get("OUTFALLS", [])),
        "conduites": sum(len(sec.get(n, [])) for n in _SECTIONS_LIENS),
    }


def libelle_elements_modele(simulation_data: Dict[str, Any]) -> Optional[str]:
    """« 79 conduites - 79 regards - 2 exutoires » d'après le .inp simulé."""
    eff = compter_elements_modele(simulation_data.get("inp_content") or "")
    if not eff["regards"] and not eff["conduites"]:
        return None
    return (f"{eff['conduites']} conduites - {eff['regards']} regards - "
            f"{eff['exutoires']} exutoire{'s' if eff['exutoires'] > 1 else ''}")


def crs_du_gpkg(chemin: Optional[str]) -> Optional[str]:
    """CRS déclaré par la première couche géographique du GPKG (sinon None).

    Sans CRS (import en coordonnées locales), aucun fond de carte n'est
    superposé : il serait géoréférencé à tort.
    """
    if not chemin or not Path(str(chemin)).exists():
        return None
    try:
        import pyogrio
        for nom, type_geom in pyogrio.list_layers(str(chemin)):
            if not type_geom:
                continue
            crs = pyogrio.read_info(str(chemin), layer=nom).get("crs")
            if crs:
                return str(crs)
    except Exception:
        return None
    return None


def statut_noeud(res: Dict[str, Any]) -> Optional[str]:
    """Statut normalisé d'un nœud (normal | surcharged | flooded) ou None."""
    statut = str((res or {}).get("status", "")).strip().lower()
    return _ALIAS_STATUTS.get(statut)


def statut_conduite(res: Dict[str, Any]) -> Optional[str]:
    """Statut normalisé d'une conduite (normal | moderee | critique | surcharge) ou None."""
    statut = str((res or {}).get("status", "")).strip().lower()
    return statut if statut in STATUTS_CONDUITES else None


def indexer_resultats(resultats: Any, *cles: str) -> Dict[str, Dict[str, Any]]:
    """Accepte un dict {id: res} ou une liste de res ; clés normalisées en str."""
    if isinstance(resultats, dict):
        return {str(k): v for k, v in resultats.items() if isinstance(v, dict)}
    index: Dict[str, Dict[str, Any]] = {}
    for res in resultats or []:
        if isinstance(res, dict):
            ident = next((res[c] for c in cles if res.get(c) not in (None, "")), None)
            if ident is not None:
                index[str(ident)] = res
    return index

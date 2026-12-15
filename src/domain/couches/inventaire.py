"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M1) — inventaire des couches d'un GeoPackage sans charger les
        géométries (pyogrio.read_info) : nom, genre de géométrie, champs et
        types, nombre d'entités, CRS. Les tables techniques et les couches
        produites par DrainPilot sont classées à part (jamais candidates).
================================================================================
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pyogrio
from src.domain.colonnes_semantiques import normaliser_nom
from src.domain.couches.roles import COUCHES_PRODUITES, LIGNE, POINT, POLYGONE, PREFIXES_TECHNIQUES

# Catégories d'une couche dans l'inventaire.
EXPLOITABLE, PRODUITE, TECHNIQUE, SANS_GEOMETRIE = "exploitable", "produite", "technique", "sans_geometrie"


@dataclass(frozen=True)
class CoucheInventaire:
    """Description d'une couche physique du GPKG (sans ses géométries)."""

    nom: str
    ordre: int  # position dans le catalogue physique
    geometrie: Optional[str]  # type OGR brut, ex. 'MultiLineString'
    genre: Optional[str]  # point | ligne | polygone | None
    champs: Tuple[str, ...] = ()
    types: Dict[str, str] = field(default_factory=dict)
    nb_entites: int = 0
    crs: Optional[str] = None
    categorie: str = EXPLOITABLE

    def en_dict(self) -> Dict:
        return {
            "nom": self.nom, "ordre": self.ordre, "geometrie": self.geometrie,
            "genre": self.genre, "champs": list(self.champs), "types": dict(self.types),
            "nb_entites": self.nb_entites, "crs": self.crs, "categorie": self.categorie,
        }


def genre_geometrie(type_ogr: Optional[str]) -> Optional[str]:
    """'MultiLineString' -> 'ligne', 'Point Z' -> 'point', 'Polygon' -> 'polygone'."""
    bas = (type_ogr or "").lower()
    if "point" in bas:
        return POINT
    if "line" in bas:
        return LIGNE
    if "polygon" in bas:
        return POLYGONE
    return None


def categorie_couche(nom: str, genre: Optional[str]) -> str:
    """Classe une couche : exploitable, produite, technique ou sans géométrie."""
    bas = str(nom).lower()
    if bas.startswith(PREFIXES_TECHNIQUES) or bas.endswith("_tile"):
        return TECHNIQUE
    if bas in COUCHES_PRODUITES or normaliser_nom(nom) in {normaliser_nom(c) for c in COUCHES_PRODUITES}:
        return PRODUITE
    if genre is None:
        return SANS_GEOMETRIE
    return EXPLOITABLE


def _crs_texte(info: Dict) -> Optional[str]:
    crs = info.get("crs")
    return str(crs) if crs else None


def inventorier(gpkg_path: Path) -> List[CoucheInventaire]:
    """Inventaire des couches, dans l'ordre physique du catalogue."""
    chemin = str(gpkg_path)
    couches: List[CoucheInventaire] = []
    for ordre, (nom, type_ogr) in enumerate(pyogrio.list_layers(chemin).tolist()):
        genre = genre_geometrie(type_ogr)
        try:
            info = pyogrio.read_info(chemin, layer=nom)
        except Exception:  # couche illisible : inventoriée sans détail
            info = {}
        noms_champs = [str(c) for c in (info.get("fields") if info.get("fields") is not None else [])]
        types_champs = info.get("dtypes") if info.get("dtypes") is not None else []
        types = {c: str(t) for c, t in zip(noms_champs, types_champs, strict=False)}
        couches.append(CoucheInventaire(
            nom=str(nom), ordre=ordre, geometrie=type_ogr, genre=genre,
            champs=tuple(noms_champs), types=types,
            nb_entites=int(info.get("features") or 0), crs=_crs_texte(info),
            categorie=categorie_couche(str(nom), genre),
        ))
    return couches


def candidates(inventaire: List[CoucheInventaire]) -> List[CoucheInventaire]:
    """Couches pouvant tenir un rôle (ni produites, ni techniques, avec géométrie)."""
    return [c for c in inventaire if c.categorie == EXPLOITABLE]

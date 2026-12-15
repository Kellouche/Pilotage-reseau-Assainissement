"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M2) — résolveur central des couches : ResolutionCouches
        (immuable) donne la couche physique de chaque rôle, la lit, expose
        ses champs (en réutilisant le mapping de colonnes EXISTANT, passé en
        paramètre : le domaine ne dépend pas de l'API) et une empreinte pour
        les clés de cache. resolution_historique reproduit à l'identique la
        recherche par fragments de chaque module (comportement couches=None).
        Distingue couche reconnue / affectée et champs reconnus / pris en
        charge par le moteur (arbitrage §13.C : aucune fausse garantie).
================================================================================
"""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Tuple

import geopandas as gpd
import pyogrio
from src.domain.couches.detection import CERTAINE, DetectionRole
from src.domain.couches.roles import PROFILS_HISTORIQUES, ROLES_OBLIGATOIRES, ROLES_PAR_CODE

HISTORIQUE, MIGRE_AUTO, VALIDE, A_VALIDER, INCOMPLET = (
    "historique", "migre_auto", "valide", "a_valider", "incomplet")

# resoudre_colonne(gpkg_path, nom_couche, theme) -> colonne | None
# (ex. api.services.mapping_colonnes_service.resoudre_colonne_theme).
ResolveurColonne = Callable[[Path, str, str], Optional[str]]


@dataclass(frozen=True)
class AffectationRole:
    """Couche physique affectée à un rôle, avec ses champs explicites."""

    role: str
    couche: str
    champs: Tuple[Tuple[str, str], ...] = ()  # (thème, colonne) triés
    confiance: Optional[str] = None

    def en_dict(self) -> Dict:
        return {"couche": self.couche, "champs": dict(self.champs), "confiance": self.confiance}


class ResolutionCouches:
    """Correspondance rôle -> couche d'un GPKG. Immuable : aucune méthode ne
    modifie l'objet ; une couche non affectée n'est jamais remplacée par une
    autre (pas de repli silencieux)."""

    __slots__ = ("_gpkg", "_aff", "_provenance", "_resoudre_colonne")

    def __init__(self, gpkg_path: Path, affectations: Iterable[AffectationRole],
                 provenance: str, resoudre_colonne: Optional[ResolveurColonne] = None):
        object.__setattr__(self, "_gpkg", Path(gpkg_path))
        object.__setattr__(self, "_aff", MappingProxyType({a.role: a for a in affectations}))
        object.__setattr__(self, "_provenance", provenance)
        object.__setattr__(self, "_resoudre_colonne", resoudre_colonne)

    def __setattr__(self, *_):
        raise AttributeError("ResolutionCouches est immuable")

    @property
    def gpkg_path(self) -> Path:
        return self._gpkg

    @property
    def provenance(self) -> str:
        return self._provenance

    @property
    def affectations(self) -> Mapping[str, AffectationRole]:
        return self._aff

    def nom(self, role: str) -> Optional[str]:
        a = self._aff.get(role)
        return a.couche if a else None

    def lire(self, role: str, colonnes: Optional[List[str]] = None) -> gpd.GeoDataFrame:
        """GeoDataFrame de la couche du rôle ; vide si le rôle n'est pas affecté."""
        nom = self.nom(role)
        if not nom:
            return gpd.GeoDataFrame()
        return gpd.read_file(str(self._gpkg), layer=nom, columns=colonnes)

    def champs(self, role: str) -> Dict[str, str]:
        """thème -> colonne : champs explicites de l'affectation, complétés par
        le mapping de colonnes existant (s'il est fourni)."""
        a = self._aff.get(role)
        if a is None:
            return {}
        out = dict(a.champs)
        r = ROLES_PAR_CODE.get(role)
        if r is not None and self._resoudre_colonne is not None:
            for theme in tuple(r.themes_requis) + tuple(r.champs_moteur.keys()):
                if theme not in out:
                    col = self._resoudre_colonne(self._gpkg, a.couche, theme)
                    if col:
                        out[theme] = col
        return out

    def etat_champs(self, role: str) -> Dict[str, Dict]:
        """Par thème : colonne, reconnue (trouvée) et prise en charge par le
        moteur (nom effectivement lu en dur aujourd'hui, avant M8)."""
        r = ROLES_PAR_CODE.get(role)
        if r is None or role not in self._aff:
            return {}
        ch = self.champs(role)
        themes = list(dict.fromkeys(tuple(r.themes_requis) + tuple(r.champs_moteur.keys())))
        return {t: {"colonne": ch.get(t), "reconnu": ch.get(t) is not None,
                    "pris_en_charge_moteur": ch.get(t) in r.champs_moteur.get(t, ())}
                for t in themes}

    @property
    def empreinte(self) -> str:
        """Hash du mappage (rôle, couche, champs) : à intégrer aux clés de cache."""
        donnees = {r: [a.couche, sorted(a.champs)] for r, a in sorted(self._aff.items())}
        return hashlib.sha256(json.dumps(donnees, sort_keys=True, ensure_ascii=True).encode()).hexdigest()

    def en_dict(self) -> Dict:
        return {"provenance": self._provenance, "empreinte": self.empreinte,
                "roles": {r: a.en_dict() for r, a in sorted(self._aff.items())}}


def noms_couches(gpkg_path: Path) -> List[str]:
    """Noms des couches dans l'ordre du catalogue (comme gpd.list_layers)."""
    return [str(n) for n, _g in pyogrio.list_layers(str(gpkg_path)).tolist()]


def resolution_historique(gpkg_path: Path, profil: str = "moteur",
                          couches: Optional[List[str]] = None) -> ResolutionCouches:
    """Reproduit à l'identique la recherche par fragments du module `profil`
    (cf. roles.PROFILS_HISTORIQUES). `couches` : ordre du catalogue tel que
    le module le lit (défaut : ordre de pyogrio/geopandas)."""
    regles = PROFILS_HISTORIQUES[profil]
    noms = couches if couches is not None else noms_couches(gpkg_path)
    affs = []
    for role, regle in regles.items():
        nom = regle.choisir(noms)
        if nom:
            affs.append(AffectationRole(role=role, couche=nom))
    return ResolutionCouches(gpkg_path, affs, HISTORIQUE)


def _affectation(role: str, d: Mapping) -> AffectationRole:
    champs = tuple(sorted((str(t), str(c)) for t, c in (d.get("champs") or {}).items() if c))
    return AffectationRole(role=role, couche=str(d["couche"]), champs=champs, confiance=d.get("confiance"))


def resolution_depuis_config(gpkg_path: Path, config: Mapping,
                             resoudre_colonne: Optional[ResolveurColonne] = None) -> ResolutionCouches:
    """ResolutionCouches d'une configuration persistée
    {statut, roles: {role: {couche, champs, confiance}}}."""
    roles = (config or {}).get("roles") or {}
    affs = [_affectation(r, d) for r, d in roles.items() if (d or {}).get("couche")]
    statut = (config or {}).get("statut")
    provenance = statut if statut in (VALIDE, MIGRE_AUTO) else A_VALIDER
    return ResolutionCouches(gpkg_path, affs, provenance, resoudre_colonne)


def resolution_depuis_transmission(gpkg_path: Path, transmise: Optional[Mapping]) -> Optional[ResolutionCouches]:
    """Reconstruit la résolution transmise par l'API (ResolutionCouches.en_dict(),
    sérialisable pour Celery) sur le GPKG effectivement lu. None → None
    (comportement historique). L'empreinte doit être conservée : sinon la
    transmission a été altérée et elle est refusée (ValueError)."""
    if not transmise:
        return None
    affs = [_affectation(r, d) for r, d in (transmise.get("roles") or {}).items() if (d or {}).get("couche")]
    res = ResolutionCouches(gpkg_path, affs, transmise.get("provenance") or A_VALIDER)
    attendue = transmise.get("empreinte")
    if attendue and attendue != res.empreinte:
        raise ValueError("Configuration des couches transmise incohérente (empreinte).")
    return res


def config_initiale(detection: Mapping[str, DetectionRole],
                    historique: Optional[ResolutionCouches] = None) -> Dict:
    """Configuration proposée avant toute validation utilisateur.
    Seules les détections certaines sont affectées (jamais une incertaine).
    Statut : `migre_auto` si chaque rôle obligatoire est certain ET concorde
    avec le choix historique (§13.F) ; `incomplet` si un obligatoire n'a
    aucun candidat ; sinon `a_valider`."""
    roles: Dict[str, Dict] = {}
    for code, d in detection.items():
        if d.affectable_auto:
            premier = next((c for c in d.candidats if c.couche == d.couche), None)
            roles[code] = {"couche": d.couche, "champs": dict(premier.champs) if premier else {},
                           "confiance": d.niveau}
    if any(detection.get(r) is None or (detection[r].couche is None and not detection[r].candidats)
           for r in ROLES_OBLIGATOIRES):
        statut = INCOMPLET
    elif all(detection[r].niveau == CERTAINE and r in roles
             and (historique is None or historique.nom(r) == detection[r].couche)
             for r in ROLES_OBLIGATOIRES):
        statut = MIGRE_AUTO
    else:
        statut = A_VALIDER
    return {"version_schema": 1, "statut": statut, "roles": roles, "exclusions": {}}

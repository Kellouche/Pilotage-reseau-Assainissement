"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M1) — validation d'une configuration de couches contre
        l'inventaire réel du GPKG (couche ou champ disparu, géométrie,
        CRS, couche affectée à deux rôles, rôle obligatoire absent) et
        contrôle SELON L'OPÉRATION demandée (arbitrage §13.B) : une couche
        obligatoire absente bloque la simulation, pas la consultation.
        Jamais de repli silencieux vers une autre couche.
================================================================================
"""
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Tuple

from src.domain.couches.inventaire import CoucheInventaire
from src.domain.couches.roles import ROLES_OBLIGATOIRES, ROLES_PAR_CODE

# Rôles nécessaires à chaque opération (§13.B : contrôle par opération).
ROLES_PAR_OPERATION: Dict[str, Tuple[str, ...]] = {
    "simulation": ("regards", "canalisations"),
    "qualite": ("regards", "canalisations"),
    "graphe": ("regards", "canalisations"),
    "export": ("regards", "canalisations"),
    "carte": (),  # consultation : possible avec toute couche valide
}


@dataclass(frozen=True)
class Constat:
    """Anomalie (bloquante pour le rôle) ou avertissement."""

    code: str
    message: str
    role: Optional[str] = None
    bloquant: bool = True

    def en_dict(self) -> Dict:
        return {"code": self.code, "message": self.message, "role": self.role, "bloquant": self.bloquant}


@dataclass(frozen=True)
class RapportValidation:
    anomalies: Tuple[Constat, ...] = ()
    avertissements: Tuple[Constat, ...] = ()
    roles_valides: Tuple[str, ...] = ()
    operations: Dict[str, bool] = field(default_factory=dict)

    @property
    def valide(self) -> bool:
        return not self.anomalies

    def en_dict(self) -> Dict:
        return {"valide": self.valide, "anomalies": [a.en_dict() for a in self.anomalies],
                "avertissements": [a.en_dict() for a in self.avertissements],
                "roles_valides": list(self.roles_valides), "operations": dict(self.operations)}


def operations_possibles(roles_valides) -> Dict[str, bool]:
    """Opérations autorisées compte tenu des rôles valides."""
    ok = set(roles_valides)
    return {op: (all(r in ok for r in requis) if requis else bool(ok))
            for op, requis in ROLES_PAR_OPERATION.items()}


def valider(affectations: Mapping[str, Mapping], inventaire: List[CoucheInventaire]) -> RapportValidation:
    """Valide `affectations` : {role: {couche, champs: {theme: colonne}}}."""
    par_nom = {c.nom: c for c in inventaire}
    anomalies: List[Constat] = []
    avert: List[Constat] = []
    valides: List[str] = []
    vues: Dict[str, str] = {}

    for role_code, aff in affectations.items():
        role = ROLES_PAR_CODE.get(role_code)
        if role is None:
            anomalies.append(Constat("role_inconnu", f"Rôle inconnu : {role_code}.", role_code))
            continue
        nom = (aff or {}).get("couche")
        if not nom:
            continue
        couche = par_nom.get(nom)
        if couche is None:
            anomalies.append(Constat("couche_absente", f"La couche « {nom} » n'existe plus dans le GPKG.", role_code))
            continue
        erreurs_role = []
        if couche.genre not in role.geometries:
            erreurs_role.append(Constat(
                "geometrie", f"« {nom} » ({couche.geometrie}) n'a pas la géométrie attendue pour {role.libelle}.",
                role_code))
        if nom in vues:
            erreurs_role.append(Constat("couche_partagee", f"« {nom} » est déjà affectée au rôle {vues[nom]}.", role_code))
        for theme, col in ((aff or {}).get("champs") or {}).items():
            if col and col not in couche.champs:
                erreurs_role.append(Constat("champ_absent", f"Champ « {col} » ({theme}) absent de « {nom} ».", role_code))
        if couche.nb_entites == 0:
            avert.append(Constat("couche_vide", f"La couche « {nom} » ne contient aucune entité.", role_code, False))
        vues.setdefault(nom, role_code)
        anomalies.extend(erreurs_role)
        if not erreurs_role:
            valides.append(role_code)

    for code in ROLES_OBLIGATOIRES:
        if not ((affectations.get(code) or {}).get("couche")):
            anomalies.append(Constat("obligatoire_absent",
                                     f"Rôle obligatoire non affecté : {ROLES_PAR_CODE[code].libelle}.", code))

    crs = {r: par_nom[(affectations.get(r) or {}).get("couche")].crs
           for r in ROLES_OBLIGATOIRES if (affectations.get(r) or {}).get("couche") in par_nom}
    if len({c for c in crs.values() if c}) > 1:
        avert.append(Constat("crs_divergents", f"CRS différents entre couches obligatoires : {crs}.", None, False))

    return RapportValidation(tuple(anomalies), tuple(avert), tuple(valides), operations_possibles(valides))

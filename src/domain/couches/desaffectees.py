"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M1, arbitrage §13.E) — proposition d'exclusion des conduites
        désaffectées, UNIQUEMENT quand un attribut de statut reconnu les
        identifie sans ambiguïté. Statut absent, inconnu ou ambigu : aucune
        déduction (jamais d'après le nom de la couche). La proposition est
        modifiable par l'utilisateur.
================================================================================
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import pyogrio
from src.domain.colonnes_semantiques import normaliser_nom

# Noms (normalisés) de colonnes reconnues comme statut d'exploitation.
COLONNES_STATUT = ("etat", "statut", "status", "fonctionmt", "fonctionnement",
                   "situation", "etatconduite", "etatservice", "enservice")
# Valeurs (normalisées) signifiant sans ambiguïté « désaffectée ».
VALEURS_DESAFFECTEES = ("desaffect", "abandon", "horsservice", "nonutilise", "inactif")


@dataclass(frozen=True)
class PropositionExclusion:
    """Exclusion proposée : entités dont `colonne` prend une de `valeurs`."""

    colonne: str
    valeurs: Tuple[str, ...]
    nb_entites: int
    nb_total: int

    def en_dict(self) -> Dict:
        return {"colonne": self.colonne, "valeurs": list(self.valeurs),
                "nb_entites": self.nb_entites, "nb_total": self.nb_total}


def est_valeur_desaffectee(valeur) -> bool:
    n = normaliser_nom(valeur)
    return any(v in n for v in VALEURS_DESAFFECTEES)


def colonnes_statut(champs: Iterable[str]) -> List[str]:
    return [c for c in champs if normaliser_nom(c) in COLONNES_STATUT]


def proposer_exclusion(gpkg_path: Path, couche: str, champs: Iterable[str]) -> Optional[PropositionExclusion]:
    """Proposition d'exclusion, ou None si aucun statut reconnu ne désigne
    de conduite désaffectée, ou si plusieurs statuts se contredisent."""
    cols = colonnes_statut(champs)
    if not cols:
        return None
    try:
        df = pyogrio.read_dataframe(str(gpkg_path), layer=couche, columns=cols, read_geometry=False)
    except Exception:
        return None
    propositions = []
    lignes = []
    for col in cols:
        serie = df[col]
        masque = serie.map(lambda v: v is not None and str(v).strip() != "" and est_valeur_desaffectee(v))
        if masque.any():
            valeurs = tuple(sorted({str(v) for v in serie[masque]}))
            propositions.append(PropositionExclusion(col, valeurs, int(masque.sum()), len(df)))
            lignes.append(frozenset(df.index[masque]))
    if not propositions:
        return None
    # Deux statuts qui désignent des conduites différentes : ambigu, rien n'est déduit.
    if len(set(lignes)) > 1:
        return None
    return propositions[0]

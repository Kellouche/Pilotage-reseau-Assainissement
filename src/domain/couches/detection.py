"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-16
Objet : P2-44 (M1) — détection multicritère de la couche physique tenant
        chaque rôle fonctionnel : nom (FR/EN), géométrie (éliminatoire),
        champs requis (mapping de colonnes existant, réutilisé), relations
        (extrémités des canalisations retrouvées parmi les nœuds).
        Niveaux certaine / probable / incertaine / manquante ; une couche
        incertaine n'est jamais affectée automatiquement. Le résultat ne
        dépend pas de l'ordre physique des couches (tri par score puis nom).
        Correctif D4 (épreuves) : pour une couche dont le nom désigne déjà
        le rôle, un champ requis est acquis quand elle porte une colonne que
        le moteur lit pour lui (Rejets avec CODE et NOM n'est plus « probable »
        à cause de colonnes d'identifiant rivales). Sans nom reconnu, rien ne
        change : les couches anonymes ne gagnent aucun point.
================================================================================
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

import pyogrio
from src.domain.colonnes_semantiques import normaliser_nom, proposer_mapping_couche
from src.domain.couches.inventaire import CoucheInventaire, candidates, inventorier
from src.domain.couches.roles import POINT, ROLES, RoleCouche

CERTAINE, PROBABLE, INCERTAINE, MANQUANTE = "certaine", "probable", "incertaine", "manquante"

POIDS = {"nom": 0.5, "champs": 0.3, "relations": 0.2}
MARGE_AMBIGUITE = 0.1  # écart minimal avec le 2e candidat
SEUIL_CERTAINE, SEUIL_PROBABLE = 0.8, 0.5
_VALEUR_CONFIANCE = {"haute": 1.0, "moyenne": 1.0, "basse": 0.5}
_DESAFFECT = ("desaffect", "abandon")


@dataclass(frozen=True)
class Candidat:
    """Une couche candidate à un rôle, avec le détail de son score."""

    couche: str
    score: float
    criteres: Dict[str, Optional[float]] = field(default_factory=dict)
    champs: Dict[str, str] = field(default_factory=dict)  # thème -> colonne proposée

    def en_dict(self) -> Dict:
        return {"couche": self.couche, "score": round(self.score, 3),
                "criteres": {k: (None if v is None else round(v, 3)) for k, v in self.criteres.items()},
                "champs": dict(self.champs)}


@dataclass(frozen=True)
class DetectionRole:
    """Résultat de la détection pour un rôle."""

    role: str
    niveau: str
    couche: Optional[str]  # proposition (affectée automatiquement si certaine)
    candidats: Tuple[Candidat, ...] = ()

    @property
    def affectable_auto(self) -> bool:
        return self.niveau == CERTAINE and self.couche is not None

    def en_dict(self) -> Dict:
        return {"role": self.role, "niveau": self.niveau, "couche": self.couche,
                "affectable_auto": self.affectable_auto,
                "candidats": [c.en_dict() for c in self.candidats]}


# ---------------------------------------------------------------------------
# Critères
# ---------------------------------------------------------------------------

def score_nom(nom: str, role: RoleCouche) -> float:
    """1 si le nom contient un mot-clé du rôle, 0,5 s'il évoque une couche
    désaffectée ou ne contient que des mots-clés faibles (trop génériques
    pour fonder une détection certaine), 0 sinon (ou si une exclusion du
    rôle apparaît)."""
    n = normaliser_nom(nom)
    if any(e in n for e in role.exclusions):
        return 0.0
    trouves = [m for m in role.mots_cles if m in n]
    if not trouves:
        return 0.0
    if any(d in n for d in _DESAFFECT) or all(m in role.mots_cles_faibles for m in trouves):
        return 0.5
    return 1.0


def champs_proposes(couche: CoucheInventaire) -> Dict[str, Dict]:
    """Proposition du mapping de colonnes existant pour cette couche."""
    return proposer_mapping_couche(couche.nom, couche.geometrie, list(couche.champs), couche.types)


def score_champs(role: RoleCouche, proposition: Dict[str, Dict],
                 colonnes: Iterable[str] = ()) -> Optional[float]:
    """Part des thèmes requis trouvés (basse confiance = demi-point) ; un
    thème est acquis si la couche porte une colonne que le moteur lit pour
    lui (champs_moteur), quelle que soit l'ambiguïté du mapping. None si le
    rôle n'exige aucun champ."""
    if not role.themes_requis:
        return None
    presentes = set(colonnes)

    def valeur(theme: str) -> float:
        if presentes & set(role.champs_moteur.get(theme, ())):
            return 1.0
        return _VALEUR_CONFIANCE.get((proposition.get(theme) or {}).get("confiance"), 0.0)

    return sum(valeur(t) for t in role.themes_requis) / len(role.themes_requis)


def _texte_id(v) -> str:
    """Identifiant comparable : 12.0 -> '12', ' R1 ' -> 'R1'."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _valeurs(gpkg_path: Path, couche: str, colonnes: Optional[Iterable[str]] = None) -> Dict[str, Set[str]]:
    """Valeurs (identifiants normalisés) par colonne, sans lire les géométries.
    `colonnes` None = toutes les colonnes de la couche."""
    cols = None if colonnes is None else [c for c in colonnes if c]
    if cols == []:
        return {}
    try:
        df = pyogrio.read_dataframe(str(gpkg_path), layer=couche, columns=cols, read_geometry=False)
    except Exception:
        return {}
    return {str(c): {t for t in (_texte_id(v) for v in df[c].dropna()) if t} for c in df.columns}


def _taux(extremites: Set[str], noeuds: Set[str]) -> Optional[float]:
    if not extremites:
        return None
    return len(extremites & noeuds) / len(extremites)


# ---------------------------------------------------------------------------
# Détection
# ---------------------------------------------------------------------------

def _score(criteres: Dict[str, Optional[float]]) -> float:
    utiles = {k: v for k, v in criteres.items() if v is not None}
    if not utiles:
        return 0.0
    return sum(POIDS[k] * v for k, v in utiles.items()) / sum(POIDS[k] for k in utiles)


def _relations(gpkg_path: Path, couches: List[CoucheInventaire],
               props: Dict[str, Dict[str, Dict]]) -> Tuple[Dict[str, Set[str]], Dict[str, Set[str]]]:
    """Extrémités des couches de lignes (colonnes amont/aval proposées) et,
    pour chaque couche de points, les identifiants de la colonne qui recoupe
    le mieux ces extrémités (indépendant de la colonne « id » proposée)."""
    extremites: Dict[str, Set[str]] = {}
    for c in couches:
        if c.genre != "ligne":
            continue
        p = props.get(c.nom) or {}
        am = (p.get("id_amont") or {}).get("colonne")
        av = (p.get("id_aval") or {}).get("colonne")
        if am and av:
            v = _valeurs(gpkg_path, c.nom, [am, av])
            extremites[c.nom] = v.get(am, set()) | v.get(av, set())
    toutes_ext = set().union(*extremites.values()) if extremites else set()
    ids_points: Dict[str, Set[str]] = {}
    if not toutes_ext:
        return ids_points, extremites
    for c in couches:
        if c.genre != POINT:
            continue
        par_col = _valeurs(gpkg_path, c.nom)
        if par_col:
            # Départage déterministe : recoupement, puis nom de colonne.
            _n, _col, meilleure = max((len(v & toutes_ext), col, v) for col, v in par_col.items())
            ids_points[c.nom] = meilleure
    return ids_points, extremites


def _criteres(role: RoleCouche, c: CoucheInventaire, prop: Dict[str, Dict],
              ids_points: Dict[str, Set[str]], extremites: Dict[str, Set[str]]) -> Dict[str, Optional[float]]:
    nom = score_nom(c.nom, role)
    # Colonnes lues par le moteur : confirmation d'un nom reconnu seulement.
    confirmees = c.champs if nom == 1.0 else ()
    criteres: Dict[str, Optional[float]] = {"nom": nom, "champs": score_champs(role, prop, confirmees),
                                            "relations": None}
    if role.code == "canalisations":
        tous_noeuds = set().union(*ids_points.values()) if ids_points else set()
        criteres["relations"] = _taux(extremites.get(c.nom, set()), tous_noeuds)
    elif role.code == "regards" and c.nom in ids_points:
        toutes_ext = set().union(*extremites.values()) if extremites else set()
        criteres["relations"] = _taux(toutes_ext, ids_points[c.nom])
    elif role.code == "rejets" and c.nom in ids_points:
        # Exutoires : part de leurs identifiants qui terminent une canalisation.
        # Critère de confirmation seulement : un raccordement purement
        # géométrique (sans identifiant) ne doit pas pénaliser la couche.
        toutes_ext = set().union(*extremites.values()) if extremites else set()
        taux = _taux(ids_points[c.nom], toutes_ext)
        criteres["relations"] = taux if taux is not None and taux >= 0.5 else None
    return criteres


def _niveau(premier: Candidat, second: Optional[Candidat]) -> str:
    if second is not None and premier.score - second.score < MARGE_AMBIGUITE:
        return INCERTAINE
    cr = premier.criteres
    champs, rel = cr.get("champs"), cr.get("relations")
    # Certaine : nom reconnu, et champs requis tous trouvés ou, à défaut,
    # relations topologiques quasi complètes (≥ 90 %) qui confirment le rôle.
    if (premier.score >= SEUIL_CERTAINE and cr.get("nom") == 1.0
            and (rel is None or rel >= 0.5)
            and (champs is None or champs == 1.0 or (champs >= 0.5 and rel is not None and rel >= 0.9))):
        return CERTAINE
    return PROBABLE if premier.score >= SEUIL_PROBABLE else INCERTAINE


def detecter(gpkg_path: Path, inventaire: Optional[List[CoucheInventaire]] = None,
             roles: Tuple[RoleCouche, ...] = ROLES) -> Dict[str, DetectionRole]:
    """Détecte la couche de chaque rôle. Une couche ne tient qu'un rôle :
    attribution gloutonne par score décroissant, puis priorité du rôle, puis nom."""
    inventaire = inventaire if inventaire is not None else inventorier(gpkg_path)
    couches = sorted(candidates(inventaire), key=lambda c: c.nom)
    props = {c.nom: champs_proposes(c) for c in couches}
    ids_points, extremites = _relations(gpkg_path, couches, props)

    par_role: Dict[str, List[Candidat]] = {}
    for role in roles:
        liste = []
        for c in couches:
            if c.genre not in role.geometries:
                continue
            criteres = _criteres(role, c, props[c.nom], ids_points, extremites)
            s = _score(criteres)
            if s <= 0:
                continue
            champs = {t: v["colonne"] for t, v in props[c.nom].items() if v.get("colonne")}
            liste.append(Candidat(couche=c.nom, score=s, criteres=criteres, champs=champs))
        par_role[role.code] = sorted(liste, key=lambda k: (-k.score, k.couche))

    priorite = {r.code: i for i, r in enumerate(roles)}
    paires = sorted(((k.score, r, k) for r, ks in par_role.items() for k in ks),
                    key=lambda t: (-t[0], priorite[t[1]], t[2].couche))
    attribue: Dict[str, Candidat] = {}
    utilisees: Set[str] = set()
    for _s, r, k in paires:
        if r in attribue or k.couche in utilisees:
            continue
        attribue[r] = k
        utilisees.add(k.couche)

    score_attribue = {k.couche: k.score for k in attribue.values()}
    resultat: Dict[str, DetectionRole] = {}
    for role in roles:
        cands = par_role[role.code]
        premier = attribue.get(role.code)
        if premier is None:
            resultat[role.code] = DetectionRole(role.code, MANQUANTE if not cands else INCERTAINE, None, tuple(cands))
            continue
        # Un autre candidat reste un rival, sauf s'il tient un autre rôle où
        # il obtient un meilleur score (il y est mieux à sa place).
        rivaux = [k for k in cands if k.couche != premier.couche
                  and score_attribue.get(k.couche, -1.0) <= k.score]
        niveau = _niveau(premier, rivaux[0] if rivaux else None)
        resultat[role.code] = DetectionRole(role.code, niveau, premier.couche, tuple(cands))
    return resultat

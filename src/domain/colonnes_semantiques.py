"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-07
Date de modification : 2026-12-16
Objet : Mapping sémantique des colonnes GPKG — chaque export SIG nomme
        différemment ses champs (PROFRADI, Profondeur, COT_RADIER…). Ce
        module propose automatiquement la signification de chaque colonne
        détectée, que l'utilisateur peut corriger une fois puis persister.
        P2-44, correctif D3 (épreuves) : une colonne ne porte qu'un thème
        (« Code » n'est plus aussi la cote radier) et l'inclusion exige
        3 caractères des deux côtés (« id » n'est plus « id_amont »).
================================================================================

Trois niveaux de résolution, par ordre de confiance :
1. correspondance exacte d'alias normalisé (casse/accents/séparateurs
   ignorés : « PROF_FE_AM » ≡ « prof fe am » ≡ « proffeam ») ;
2. similarité floue (difflib + containment) pour les abréviations
   (« PROFRADI » ≈ « prof_radier ») ;
3. aucun match → colonne non proposée, remontée à l'utilisateur.

Le mapping est persisté par projet via conventions_reseau (voir
api/services/mapping_colonnes_service.py) et ré-éditable à tout moment.
"""
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Catalogue sémantique — les « thèmes » que le moteur sait exploiter.
# aliases : formes normalisées (minuscules, sans accents ni séparateurs).
# ---------------------------------------------------------------------------

SEUIL_MATCH_FAIBLE = 0.72   # en dessous : pas de proposition
MARGE_MATCH = 0.04          # écart minimal entre le 1er et le 2e meilleur thème

THEMES_NOEUDS = [
    {"cle": "id", "label": "Identifiant du nœud", "numerique": False,
     "aliases": ["code", "id", "identifiant", "noeud", "nom", "intitule",
                 "swmmid", "codeouvrage", "reference", "codeobjet",
                 "identifiantouvrage", "ida", "idn", "numero"]},
    {"cle": "profondeur_radier", "label": "Profondeur du radier (m)",
     "numerique": True,
     # Ordre = priorité : les formes explicites (« radier ») avant le
     # générique « profondeur » pour départager les ex æquo.
     "aliases": ["profradi", "profrad", "profondeurradier", "profradier",
                 "profondeur", "profondradier", "profRadier".lower(), "profong",
                 "prof", "hprofondeur", "profondeurfond", "profdig",
                 "profondeurne", "profondeurregard", "proffond",
                 "profondeurouvrage", "hauteurprofondeur", "hprof",
                 "hauteurradier"]},
    {"cle": "cote_radier_ngf", "label": "Côte radier NGF (m)", "numerique": True,
     "aliases": ["coteradier", "cotrad", "zradier", "coteradiern gf".replace(" ", ""),
                 "cotengf", "altradier", "zngf", "coterad", "coter", "cote",
                 "altitude", "alt", "z", "cngf"]},
    {"cle": "diametre", "label": "Diamètre (mm)", "numerique": True,
     "aliases": ["diametre", "diameter", "diam", "dn", "diamnominal",
                 "diametrenominal", "largeur", "grosseur"]},
]

THEMES_CONDUITES = [
    {"cle": "id", "label": "Identifiant du tronçon", "numerique": False,
     "aliases": ["id", "identifiant", "code", "nom", "intitule", "reference",
                 "codeouvrage", "numero", "troncon", "idas", "idc"]},
    {"cle": "id_amont", "label": "Nœud amont", "numerique": False,
     "aliases": ["idamont", "amont", "noeudamont", "noeudam", "ndamont",
                 "fromnode", "upstream", "noamel", "noeamont", "idnoeudamont",
                 "debut", "entree", "originedepart", "nodeamont",
                 "ndeb", "ndebut", "noeuddeb", "noeuddebut"]},
    {"cle": "id_aval", "label": "Nœud aval", "numerique": False,
     "aliases": ["idaval", "aval", "noeudaval", "ndaval", "tonode",
                 "downstream", "noaval", "idnoeudaval", "fin", "sortie",
                 "destination", "nodeaval", "nfin", "noeudfin"]},
    {"cle": "longueur", "label": "Longueur (m)", "numerique": True,
     "aliases": ["longueur", "longeur", "length", "lng", "dist", "long",
                 "longtot", "longeurtot", "developpement", "mesure"]},
    {"cle": "diametre", "label": "Diamètre (mm)", "numerique": True,
     "aliases": ["diametre", "diameter", "diam", "dn", "diamnominal",
                 "diametrenominal", "section"]},
    {"cle": "prof_amont", "label": "Profondeur fil d'eau amont (m)",
     "numerique": True,
     "aliases": ["proffeam", "profamont", "profondeuramont", "profam",
                 "feam", "proffea", "profondeurfame", "hprofam"]},
    {"cle": "prof_aval", "label": "Profondeur fil d'eau aval (m)",
     "numerique": True,
     "aliases": ["proffeav", "profaval", "profondeuraval", "profav",
                 "feav", "proffev", "profondeurfave", "hprofav"]},
    {"cle": "materiau", "label": "Matériau", "numerique": False,
     "aliases": ["materiau", "material", "mat", "nature", "typeconduite",
                 "typeouvrage", "type", "fourniture"]},
]

THEMES = {"point": THEMES_NOEUDS, "ligne": THEMES_CONDUITES}

# Couches à ignorer (tables techniques GPKG, logos…)
_MOTS_IGNORES = ("log_", "gpkg_", "rtree", "tat_")


def normaliser_nom(nom: Any) -> str:
    """Minuscules, sans accents ni séparateurs : 'PROF_FE_AM' -> 'proffeam'."""
    txt = unicodedata.normalize("NFKD", str(nom or ""))
    txt = "".join(c for c in txt if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", txt.lower())


def type_couche(nom: str, geom_type: Optional[str]) -> str:
    """Classe la couche : 'point' (nœuds), 'ligne' (conduites) ou 'autre'."""
    low = (nom or "").lower()
    if low.startswith(_MOTS_IGNORES) or low.endswith("_tile"):
        return "autre"
    gt = (geom_type or "").lower()
    if "point" in gt:
        return "point"
    if "line" in gt:
        return "ligne"
    return "autre"


def _score_alias(col_norm: str, alias: str) -> float:
    """Score 0..1 entre un nom de colonne normalisé et un alias."""
    if not col_norm or not alias:
        return 0.0
    if col_norm == alias:
        return 1.0
    # Containment : 'profrad' ⊂ 'profradi'. Réservé aux chaînes de 3
    # caractères au moins, des deux côtés : sinon 'z' matcherait 'baz' et
    # une colonne 'id' serait prise pour 'idamont' (correctif D3).
    if min(len(alias), len(col_norm)) >= 3 and (alias in col_norm or col_norm in alias):
        return 0.85
    return SequenceMatcher(None, col_norm, alias).ratio()


def proposer_mapping_couche(nom_couche: str, geom_type: Optional[str],
                            colonnes: List[str],
                            types_colonnes: Optional[Dict[str, str]] = None
                            ) -> Dict[str, Dict[str, Any]]:
    """
    Propose le thème de chaque colonne détectée d'une couche.
    Retourne {theme: {colonne, score, confiance}} — confiance None si
    aucun candidat ne dépasse le seuil (à mapper manuellement).
    """
    genre = type_couche(nom_couche, geom_type)
    if genre == "autre":
        return {}
    types_colonnes = types_colonnes or {}

    classements: Dict[str, List[tuple]] = {}
    for theme in THEMES[genre]:
        # Meilleur score par colonne ; départage : alias le plus prioritaire
        # (les aliases sont ordonnés du plus spécifique au plus générique),
        # puis ordre d'apparition des colonnes.
        candidats = []
        for idx_col, col in enumerate(colonnes):
            cn = normaliser_nom(col)
            for idx_alias, alias in enumerate(theme["aliases"]):
                s = _score_alias(cn, alias)
                # Bonus si le type est numérique pour un thème numérique.
                if theme["numerique"] and types_colonnes.get(col, "").lower() in (
                        "integer", "float", "double", "real", "numeric"):
                    s = min(1.0, s + 0.03)
                if s > 0:
                    candidats.append((s, idx_alias, idx_col, col))
        if not candidats:
            classements[theme["cle"]] = []
            continue
        # Regroupe par colonne : ne garder que le meilleur alias de chacune
        # (priorité à l'alias le plus spécifique = plus petit index).
        par_col: Dict[str, tuple] = {}
        for s, ia, ic, col in candidats:
            if col not in par_col or (s, -ia, -ic) > par_col[col][0]:
                par_col[col] = ((s, -ia, -ic), s)
        classements[theme["cle"]] = sorted(
            par_col.items(),
            key=lambda kv: (-kv[1][0][0], -kv[1][0][1], -kv[1][0][2]))

    # Une colonne ne porte qu'un thème : les thèmes sont servis par meilleur
    # score décroissant (ordre du catalogue en cas d'égalité), chacun parmi
    # les colonnes que les précédents n'ont pas retenues.
    ordre = [t["cle"] for t in THEMES[genre]]
    servis = sorted(ordre, key=lambda c: (-(classements[c][0][1][1] if classements[c] else 0.0),
                                          ordre.index(c)))
    prises: set = set()
    resultat: Dict[str, Dict[str, Any]] = {}
    for cle in servis:
        tries = [kv for kv in classements[cle] if kv[0] not in prises]
        resultat[cle] = _decider(tries)
        if resultat[cle]["colonne"]:
            prises.add(resultat[cle]["colonne"])
    return {c: resultat[c] for c in ordre}


def _decider(tries: List[tuple]) -> Dict[str, Any]:
    """Colonne retenue pour un thème parmi ses candidates classées, avec sa
    confiance ; aucune si le meilleur score est trop bas ou trop disputé."""
    aucune = {"colonne": None, "score": 0.0, "confiance": None}
    if not tries:
        return aucune
    meilleure_col = tries[0][0]
    meilleur_score = tries[0][1][1]
    second_score = tries[1][1][1] if len(tries) > 1 else 0.0
    if not (meilleur_score >= SEUIL_MATCH_FAIBLE
            and (meilleur_score - second_score >= MARGE_MATCH
                 or second_score < SEUIL_MATCH_FAIBLE
                 or meilleur_score >= 0.99)):
        return aucune
    confiance = ("haute" if meilleur_score >= 0.95 else
                 "moyenne" if meilleur_score >= 0.8 else "basse")
    # Ex æquo entre deux colonnes : proposition ambiguë -> basse.
    if second_score >= SEUIL_MATCH_FAIBLE and meilleur_score - second_score < 0.01:
        confiance = "basse"
    return {"colonne": meilleure_col, "score": round(meilleur_score, 3), "confiance": confiance}


def themes_pour_couche(nom_couche: str, geom_type: Optional[str]) -> List[Dict[str, Any]]:
    """Liste des thèmes applicables à une couche (pour l'UI)."""
    genre = type_couche(nom_couche, geom_type)
    if genre == "autre":
        return []
    return [{"cle": t["cle"], "label": t["label"], "numerique": t["numerique"]}
            for t in THEMES[genre]]

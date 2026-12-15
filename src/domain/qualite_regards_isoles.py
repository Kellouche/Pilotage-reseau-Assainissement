"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-15 (P6-10 : coordonnées d'affichage aussi sans projection)
Objet : Source unique des regards isolés (nœud regard sans aucune conduite
        raccordée) et de leur effet sur le verdict qualité (P2-32).
        Détection, seuil en % du nombre de regards et plafonnement du verdict,
        réutilisés par /network/orphelins, la synthèse qualité et la synthèse
        légère. Aucun calcul hydraulique.
================================================================================
"""

from typing import Any, Dict, Iterable, List, Mapping, Optional

# Catégorie d'anomalie produite par le moteur d'audit et affichée par le cockpit.
CATEGORIE = "regards_isoles"

# Clé de seuil (config qualité par projet) : pourcentage maximal de regards
# isolés toléré sans basculer le verdict en « action requise ».
CLE_SEUIL_PCT = "verdict_regards_isoles_max_pct"
SEUIL_PCT_DEFAUT = 5.0

# Types de nœuds considérés comme des regards. Le graphe nomme le type du
# nœud à partir de la couche d'origine et retombe sur « regard » par défaut.
_TYPES_REGARD = frozenset({"regard", "regards", "noeud", "node", ""})

# Niveaux de plafonnement, du plus faible au plus fort.
_NIVEAU_AUCUN = None
_NIVEAU_SURVEILLER = "a_surveiller"
_NIVEAU_ACTION = "action_requise"

# Dimensions qui entrent dans le verdict réseau (même liste que le cockpit).
DIMENSIONS_VERDICT = ("completude", "topologie", "geometrie",
                      "hydraulique", "altimetrie")


def est_regard(type_noeud: Any) -> bool:
    """True si `type_noeud` désigne un regard (défaut du graphe inclus)."""
    t = str(type_noeud or "").strip().lower()
    return t in _TYPES_REGARD or "regard" in t


def _degre(noeud: Mapping[str, Any]) -> int:
    try:
        return int(noeud.get("degre") or 0)
    except (TypeError, ValueError):
        return 0


def compter_regards(noeuds: Optional[Iterable[Mapping[str, Any]]]) -> int:
    """Nombre de regards distincts dans `noeuds` (identifiants non vides)."""
    vus = set()
    for n in noeuds or ():
        if not est_regard(n.get("type_noeud", n.get("type"))):
            continue
        nid = str(n.get("id") or "").strip()
        if nid:
            vus.add(nid)
    return len(vus)


def noeuds_regards_depuis_graphe(
    graphe: Any,
    convertir_coordonnees: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """
    Construit l'entrée de `analyser_regard_isoles` depuis un graphe de type
    networkx (duck-typé : `.nodes(data=True)` et `.degree(n)`).

    `convertir_coordonnees` : optionnel, callable (x, y) -> (lat, lon).
    Retourne, pour chaque nœud de type regard : id, type, degré et position.
    """
    noeuds: List[Dict[str, Any]] = []
    for nid, data in graphe.nodes(data=True):
        if not est_regard(data.get("type")):
            continue
        lat = lon = None
        if convertir_coordonnees is not None:
            try:
                lat, lon = convertir_coordonnees(data.get("x"), data.get("y"))
            except Exception:
                lat = lon = None
        noeuds.append({
            "id": str(nid),
            "type_noeud": "regard",
            "degre": graphe.degree(nid),
            "latitude": lat,
            "longitude": lon,
        })
    return noeuds


def convertisseur_wgs84(crs_source: Any):
    """
    Fabrique un callable (x, y) -> (lat, lon) arrondis dans le repère
    d'affichage de la carte, ou None si la transformation est impossible.

    Conversion unique partagée par /network/orphelins et l'audit, alignée
    sur `src.domain.crs_affichage` : WGS84 si le réseau déclare une
    projection ; sans projection (P6-10), les coordonnées du fichier, que la
    carte affiche sur sa grille X/Y — jamais de CRS de repli inventé.
    """
    import math

    from src.domain.crs_affichage import transformateur_vers_affichage

    try:
        transformer = transformateur_vers_affichage(crs_source or None)
    except Exception:
        return None

    def _convertir(x, y):
        if x is None or y is None:
            return None, None
        try:
            lon, lat = transformer(float(x), float(y))
        except Exception:
            return None, None
        if not (math.isfinite(lon) and math.isfinite(lat)):
            return None, None
        return round(lat, 6), round(lon, 6)

    return _convertir


def detecter_regards_isoles(
    noeuds: Optional[Iterable[Mapping[str, Any]]],
) -> List[Dict[str, Any]]:
    """
    Regards isolés = regards (type regard) de degré 0, dédupliqués par id.

    `noeuds` : itérable de dicts {"id", "type_noeud" (ou "type"), "degre",
    "latitude"?, "longitude"?, "nom"?}. Retourne la liste d'anomalies au
    format du moteur d'audit : catégorie dédiée, sévérité majeure, statut
    « a_traiter » par défaut, identifiant et coordonnées du regard.
    """
    vus = set()
    isoles: List[Dict[str, Any]] = []
    for n in noeuds or ():
        if not est_regard(n.get("type_noeud", n.get("type"))):
            continue
        nid = str(n.get("id") or "").strip()
        if not nid or nid in vus:
            continue
        vus.add(nid)
        if _degre(n) != 0:
            continue
        isoles.append({
            "id_regard": nid,
            "type": "regard_isole",
            "severite": "majeure",
            "statut": "a_traiter",
            "description": "Regard isolé : aucune conduite raccordée "
                           "(degré 0 dans le graphe)",
            "latitude": n.get("latitude"),
            "longitude": n.get("longitude"),
        })
    return isoles


def evaluer_regards_isoles(
    nb_isoles: int,
    nb_regards: int,
    seuils: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Évalue le taux de regards isolés (dénominateur = nombre de regards) et le
    niveau de plafonnement du verdict :
      - au-delà du seuil (%) : « action_requise » ;
      - sous le seuil mais au moins un isolé : « a_surveiller » ;
      - aucun isolé : pas de plafonnement.
    """
    seuils = seuils or {}
    try:
        seuil_pct = float(seuils.get(CLE_SEUIL_PCT, SEUIL_PCT_DEFAUT))
    except (TypeError, ValueError):
        seuil_pct = SEUIL_PCT_DEFAUT
    nb_regards = max(0, int(nb_regards or 0))
    nb_isoles = max(0, int(nb_isoles or 0))
    pct = round(100.0 * nb_isoles / nb_regards, 2) if nb_regards else None

    niveau: Optional[str] = _NIVEAU_AUCUN
    if nb_isoles > 0:
        if pct is not None and pct > seuil_pct:
            niveau = _NIVEAU_ACTION
        else:
            niveau = _NIVEAU_SURVEILLER
    return {
        "nb_isoles": nb_isoles,
        "nb_regards": nb_regards,
        "pct": pct,
        "seuil_pct": seuil_pct,
        "niveau": niveau,
    }


def plafonner_verdict(verdict: Optional[str],
                      evaluation: Optional[Mapping[str, Any]]) -> Optional[str]:
    """
    Applique le plafond des regards isolés à un verdict déjà calculé.

    - niveau « action_requise » : le verdict devient « action_requise » ;
    - niveau « a_surveiller » : un verdict « conforme » est déclassé en
      « a_surveiller » (un verdict « indetermine » n'affirme rien et reste
      inchangé) ;
    - aucun niveau : verdict inchangé.
    """
    niveau = (evaluation or {}).get("niveau")
    if niveau == _NIVEAU_ACTION:
        return _NIVEAU_ACTION
    if niveau == _NIVEAU_SURVEILLER and verdict == "conforme":
        return _NIVEAU_SURVEILLER
    return verdict


def analyser_regards_isoles(
    noeuds: Optional[Iterable[Mapping[str, Any]]],
    seuils: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Fonction composite : anomalies regard isolé + évaluation du seuil."""
    liste_noeuds = list(noeuds or ())
    anomalies = detecter_regards_isoles(liste_noeuds)
    evaluation = evaluer_regards_isoles(
        len(anomalies), compter_regards(liste_noeuds), seuils)
    return {"anomalies": anomalies, "evaluation": evaluation}


def pire_score_dimensions(
    scores_qualite: Optional[Mapping[str, Any]],
) -> Optional[float]:
    """Plus faible score déterministe parmi les dimensions du verdict."""
    valeurs = []
    for dim in DIMENSIONS_VERDICT:
        d = (scores_qualite or {}).get(dim) or {}
        v = d.get("score_qualite")
        if v is not None:
            valeurs.append(v)
    return min(valeurs) if valeurs else None


def verdict_depuis_score(
    score_pire: Optional[float],
    seuils: Optional[Mapping[str, Any]] = None,
) -> str:
    """Verdict de base à partir du pire score et des seuils configurables."""
    seuils = seuils or {}
    try:
        seuil_conforme = float(seuils.get("verdict_conforme_min", 95.0))
        seuil_surveillance = float(seuils.get("verdict_surveillance_min", 80.0))
    except (TypeError, ValueError):
        seuil_conforme, seuil_surveillance = 95.0, 80.0
    if score_pire is None:
        return "indetermine"
    if score_pire >= seuil_conforme:
        return "conforme"
    if score_pire >= seuil_surveillance:
        return "a_surveiller"
    return "action_requise"


def calculer_verdict_qualite(
    scores_qualite: Optional[Mapping[str, Any]],
    anomalies: Optional[Mapping[str, Iterable[Mapping[str, Any]]]],
    nb_regards: int,
    seuils: Optional[Mapping[str, Any]] = None,
    controles: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Verdict réseau unique (P2-32), partagé par la synthèse, la synthèse légère
    et utilisable par /network/orphelins :

      1. pire score des dimensions ;
      2. verrou « conforme » : une anomalie critique ou une déconnexion
         spatiale interdit le verdict favorable ;
      3. contrôle des regards isolés non effectué (graphe indisponible) :
         plafond à « a_surveiller », comme une dimension indéterminée ;
      4. plafond regards isolés (seuil en % du nombre de regards).

    Retourne {"verdict", "score_pire", "regards_isoles", "controle"}.
    """
    score_pire = pire_score_dimensions(scores_qualite)
    verdict = verdict_depuis_score(score_pire, seuils)

    anomalies = anomalies or {}
    if verdict == "conforme":
        a_critique = any(
            a.get("severite") == "critique"
            for items in anomalies.values() for a in (items or ()))
        a_deconnexion = bool(anomalies.get("deconnexions_spatiales"))
        if a_critique or a_deconnexion:
            verdict = _NIVEAU_SURVEILLER

    controle = dict((controles or {}).get(CATEGORIE) or {})
    controle_effectue = controle.get("effectue", True)
    if not controle_effectue and verdict in ("conforme", "indetermine"):
        verdict = _NIVEAU_SURVEILLER

    evaluation = evaluer_regards_isoles(
        len(list(anomalies.get(CATEGORIE) or ())), nb_regards, seuils)
    verdict = plafonner_verdict(verdict, evaluation)
    return {"verdict": verdict, "score_pire": score_pire,
            "regards_isoles": evaluation,
            "controle": {"effectue": controle_effectue,
                         "motif": controle.get("motif")}}

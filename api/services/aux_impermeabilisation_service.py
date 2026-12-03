"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : P2-15 — Résolution de la couche auxiliaire d'occupation du sol pour
        la simulation : localise la couche `occupation_sol` (ou `bv_officiel`
        porteur de classes d'occupation) du projet, vérifie qu'elle est
        opérationnelle et fournit au moteur le chemin matérialisé + la
        colonne d'occupation à utiliser. Le calcul effectif (intersection
        surfacique par sous-bassin) se fait côté moteur, là où les polygones
        Voronoï existent — src/domain/occupation_sol.py.
================================================================================
"""

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("swmm_platform.services.aux_impermeabilisation")

# Types de couches auxiliaires exploitables pour l'occupation du sol.
_TYPES_OCCUPATION = ("occupation_sol", "bv_officiel")


def resoudre_couche_occupation(
    db, org_id: str, project_id: str, layer_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Localise la couche d'occupation du sol à injecter dans la simulation.

    Retourne {"statut": "ok", "layer_id", "storage_key", "nom",
              "colonne_occupation", "chemin", "attributs"} ou
    {"statut": <raison>, ...} — l'appelant décide (422 si l'utilisateur a
    explicitement demandé le mode et qu'aucune couche n'est exploitable).
    """
    from api.models import ProjectAuxLayer
    from api.services.aux_layers_service import lire_gdf_couche, _chemin_materialise

    if layer_id:
        couche = db.query(ProjectAuxLayer).filter(
            ProjectAuxLayer.id == layer_id,
            ProjectAuxLayer.project_id == project_id,
            ProjectAuxLayer.org_id == org_id,
        ).first()
        if couche is None:
            return {"statut": "absent", "raison": "Couche occupation introuvable."}
    else:
        # Couche dédiée en priorité, sinon bv_officiel (peut porter des
        # classes d'occupation dans ses attributs).
        couche = db.query(ProjectAuxLayer).filter(
            ProjectAuxLayer.project_id == project_id,
            ProjectAuxLayer.org_id == org_id,
            ProjectAuxLayer.type == "occupation_sol",
            ProjectAuxLayer.statut == "ok",
        ).order_by(ProjectAuxLayer.created_at.desc()).first()
        if couche is None:
            couche = db.query(ProjectAuxLayer).filter(
                ProjectAuxLayer.project_id == project_id,
                ProjectAuxLayer.org_id == org_id,
                ProjectAuxLayer.type == "bv_officiel",
                ProjectAuxLayer.statut == "ok",
            ).order_by(ProjectAuxLayer.created_at.desc()).first()
        if couche is None:
            return {
                "statut": "absent",
                "raison": "Aucune couche d'occupation du sol opérationnelle "
                           "sur ce projet (type 'occupation_sol' ou 'bv_officiel').",
            }

    if couche.type not in _TYPES_OCCUPATION:
        return {
            "statut": "type_incompatible",
            "raison": f"La couche « {couche.nom} » est de type « {couche.type} », "
                      "pas une couche d'occupation du sol.",
        }

    # Détection de la colonne d'occupation : première colonne texte non
    # géométrique ; l'utilisateur peut la préciser via couche.attributs ou
    # le paramètre de requête (prioritaire, géré par l'appelant).
    colonne = None
    try:
        gdf = lire_gdf_couche(couche.id, couche.storage_key)
        texte = [c for c in gdf.columns
                 if c != "geometry"
                 and str(gdf[c].dtype) in ("object", "string", "str",
                                          "large_string", "category")]
        colonne = texte[0] if texte else None
        nb_features = len(gdf)
    except Exception as e:
        logger.warning("Lecture couche occupation %s impossible : %s", couche.id, e)
        return {"statut": "illisible", "raison": f"Couche occupation illisible : {e}"}

    if colonne is None:
        return {
            "statut": "colonne_absente",
            "raison": "La couche d'occupation ne contient aucune colonne "
                      "textuelle exploitable (classe d'occupation).",
        }

    try:
        chemin = str(_chemin_materialise(couche.id, couche.storage_key))
    except Exception as e:
        return {"statut": "illisible", "raison": f"Matérialisation impossible : {e}"}

    return {
        "statut": "ok",
        "layer_id": couche.id,
        "storage_key": couche.storage_key,
        "nom": couche.nom,
        "colonne_occupation": colonne,
        "chemin": chemin,
        "nb_features": nb_features,
        "attributs": list(getattr(couche, "attributs", None) or []),
    }


def preparer_occupation_sol(
    db, org_id: str, project_id: str,
    layer_id: Optional[str] = None,
    colonne: Optional[str] = None,
    defaut_pct: float = 65.0,
) -> Dict[str, Any]:
    """
    Résout et prépare les paramètres d'imperméabilisation par occupation
    du sol pour une simulation (chemin synchrone ET worker async —
    même contrat). Retourne le dict de la couche (statut « ok ») enrichi
    de `colonne_occupation` explicite et `defaut_pct` ; l'appelant
    décide du sort d'un statut ≠ « ok » (422 côté route, échec côté
    worker — jamais de repli silencieux quand l'option est demandée).
    """
    res = resoudre_couche_occupation(db, org_id, project_id, layer_id=layer_id)
    if res.get("statut") != "ok":
        return res
    if colonne:
        res["colonne_occupation"] = colonne
    res["defaut_pct"] = float(defaut_pct or 65.0)
    return res

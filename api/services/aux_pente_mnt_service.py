"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : P2-16 — Résolution de la source MNT pour la pente des
        sous-bassins : localise la couche `altimetrie_points` du projet,
        garantit que sa grille IDW (derive/grid.npz) existe, la
        matérialise dans le cache local et rend au moteur le chemin du
        npz. Le calcul effectif (ajustement de plan par sous-bassin) se
        fait côté moteur, là où les polygones Voronoï existent —
        src/domain/pente_mnt.py. Repli sur pente_sous_bassin_pct
        (hydro-configurable) tracé quand la source est indisponible.
================================================================================
"""

import logging
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("swmm_platform.services.aux_pente_mnt")


def _materialiser_grille_npz(org_id: str, project_id: str, layer_id: str) -> Optional[Path]:
    """Télécharge derive/grid.npz de l'ArtifactStore vers le cache local."""
    from api.services.aux_layers_service import cle_couche_aux, _store

    cache_dir = Path("data/.aux_layers_cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cible = cache_dir / f"{layer_id}.grid.npz"
    if cible.exists():
        return cible
    cle = cle_couche_aux(org_id, project_id, layer_id, "derive/grid.npz")
    store = _store()
    if not store.exists(cle):
        return None
    tmp = cache_dir / f"{layer_id}.grid.tmp.npz"
    try:
        store.get_file(cle, tmp)
        tmp.replace(cible)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    return cible


def resoudre_pente_mnt(
    db, org_id: str, project_id: str, layer_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Localise la couche altimétrique à utiliser pour la pente des
    sous-bassins et matérialise sa grille IDW.

    Retourne {"statut": "ok", "layer_id", "nom", "grid_path",
              "colonne_z", "resolution_m", "nb_points", "attributs"} ou
    {"statut": <raison>, ...} — l'appelant décide (422 si l'utilisateur a
    explicitement demandé le mode et qu'aucune source n'est exploitable).
    """
    from api.models import ProjectAuxLayer
    from api.services.aux_altimetrie_grille import (
        _charger_grille,
        construire_grille_altimetrie,
    )

    if layer_id:
        couche = db.query(ProjectAuxLayer).filter(
            ProjectAuxLayer.id == layer_id,
            ProjectAuxLayer.project_id == project_id,
            ProjectAuxLayer.org_id == org_id,
        ).first()
        if couche is None:
            return {"statut": "absent", "raison": "Couche altimétrique introuvable."}
    else:
        couche = db.query(ProjectAuxLayer).filter(
            ProjectAuxLayer.project_id == project_id,
            ProjectAuxLayer.org_id == org_id,
            ProjectAuxLayer.type == "altimetrie_points",
            ProjectAuxLayer.statut == "ok",
        ).order_by(ProjectAuxLayer.created_at.desc()).first()
        if couche is None:
            return {
                "statut": "absent",
                "raison": "Aucune couche altimétrique opérationnelle "
                          "sur ce projet (type 'altimetrie_points').",
            }

    if couche.type != "altimetrie_points":
        return {
            "statut": "type_incompatible",
            "raison": f"La couche « {couche.nom} » est de type « {couche.type} », "
                      "pas une couche de points cotés.",
        }

    # Garantir la grille IDW : construite à l'upload, mais les couches
    # anciennes peuvent en être dépourvues → construction à la demande.
    meta_grille = None
    try:
        _charger_grille(org_id, project_id, couche.id)
    except Exception:
        pass
    chemin = _materialiser_grille_npz(org_id, project_id, couche.id)
    if chemin is None:
        try:
            meta_grille = construire_grille_altimetrie(
                org_id=org_id,
                project_id=project_id,
                layer_id=couche.id,
                storage_key=couche.storage_key,
                colonne_z=couche.colonne_z,
            )
        except Exception as e:
            logger.warning("[pente_mnt] construction grille impossible : %s", e)
            return {"statut": "grille_absente", "raison": f"Grille IDW impossible : {e}"}
        chemin = _materialiser_grille_npz(org_id, project_id, couche.id)
        if chemin is None:
            return {"statut": "grille_absente", "raison": "Grille IDW non matérialisable."}

    return {
        "statut": "ok",
        "layer_id": couche.id,
        "storage_key": couche.storage_key,
        "nom": couche.nom,
        "grid_path": str(chemin),
        "colonne_z": getattr(couche, "colonne_z", None),
        "attributs": list(getattr(couche, "attributs", None) or []),
        "meta_grille": meta_grille,
    }


def preparer_pente_mnt(
    db, org_id: str, project_id: str,
    layer_id: Optional[str] = None,
    defaut_pct: float = 0.5,
) -> Dict[str, Any]:
    """
    Même contrat que preparer_occupation_sol : résolution + enrichissement
    (`defaut_pct` = pente de repli hydro-configurée) pour les chemins
    synchrone et worker async.
    """
    res = resoudre_pente_mnt(db, org_id, project_id, layer_id=layer_id)
    if res.get("statut") != "ok":
        return res
    res["defaut_pct"] = float(defaut_pct or 0.5)
    return res

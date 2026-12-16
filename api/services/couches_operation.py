"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-16
Objet : P2-44 (M5a) — résolution des couches transmise aux modules selon
        l'opération demandée (arbitrages du propriétaire du 2026-12-15) :
        - seule une configuration `valide` ou `migre_auto`, établie sur le
          schéma courant, fait foi (rôles non affectés jamais lus) ; elle est
          contrôlée pour l'opération (§13.B) ;
        - sinon, si la recherche historique trouve regards et canalisations,
          comportement historique strictement inchangé (couches=None) avec un
          avertissement « configuration à valider » ;
        - sinon, opération bloquée (HTTP 409 couches_a_configurer).
        Le projet est toujours celui de la requête, déjà filtré par org_id :
        aucune configuration n'est jamais recherchée par chemin ou SHA.
        M5b : la carte n'est jamais bloquée (resolution_carte) ; la qualité
        résout le projet actif de l'organisation (couches_qualite).
        Correctif D1 (épreuves) : un refus dû à un avertissement de la
        validation (colonnes d'extrémités) porte ce message, pas l'invite
        générique à configurer les couches.
        M7 : sites secondaires (profil en long, apports DWF, altimétrie,
        corrections, orphelins, pochoir, conventions) par resolution_site :
        configuration du projet si utilisable, sinon recherche historique.
================================================================================
"""
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException
from src.domain.couches.inventaire import inventorier
from src.domain.couches.resolution import (
    MIGRE_AUTO,
    VALIDE,
    ResolutionCouches,
    resolution_depuis_config,
    resolution_historique,
)
from src.domain.couches.validation import valider

logger = logging.getLogger(__name__)

AVERTISSEMENT_A_VALIDER = "configuration_a_valider"
CODE_BLOCAGE = "couches_a_configurer"


class CouchesNonConfigurees(Exception):
    """Opération impossible : aucune configuration de couches utilisable."""

    def __init__(self, operation: str, statut: Optional[str], message: str):
        super().__init__(message)
        self.operation, self.statut, self.message = operation, statut, message

    def en_detail(self) -> Dict[str, Any]:
        return {"code": CODE_BLOCAGE, "operation": self.operation, "statut": self.statut,
                "message": self.message}


def _message(operation: str, raison: str) -> str:
    return (f"Opération « {operation} » impossible : {raison} "
            "Configurez les couches du GeoPackage (rôles regards et canalisations) puis validez.")


def resolution_pour_operation(db, project, gpkg_path, operation: str
                              ) -> Tuple[Optional[ResolutionCouches], Dict[str, Any]]:
    """(résolution | None, info). None = comportement historique inchangé.
    Lève CouchesNonConfigurees si aucune voie n'est utilisable."""
    from api.services.couches_config_cycle import configuration_perimee
    from api.services.couches_config_service import signature_schema
    from api.services.mapping_colonnes_service import resoudre_colonne_theme
    gpkg = Path(gpkg_path)
    cfg = getattr(project, "couches_config", None) or {}
    statut = cfg.get("statut")
    if statut in (VALIDE, MIGRE_AUTO) and cfg.get("roles"):
        inventaire = inventorier(gpkg)
        if not configuration_perimee(cfg, signature_schema(inventaire)):
            rapport = valider(cfg["roles"], inventaire)
            if not rapport.operations.get(operation, False):
                motif = next((a.message for a in rapport.avertissements
                              if a.code == "extremites_non_lues"), None) if not rapport.anomalies else None
                raise CouchesNonConfigurees(operation, statut, (
                    f"Opération « {operation} » impossible. {motif}" if motif else _message(
                        operation, "la configuration des couches ne couvre pas cette opération ou "
                        "présente des anomalies.")))
            return resolution_depuis_config(gpkg, cfg, resoudre_colonne_theme), {"statut": statut}
        statut = "perimee"
    try:
        historique = resolution_historique(gpkg, "moteur")
    except Exception as e:  # GPKG illisible : le comportement historique lève sa propre erreur
        logger.warning("[couches] résolution historique impossible (%s) : %s", gpkg, e)
        return None, {"statut": statut or "absente", "avertissement": AVERTISSEMENT_A_VALIDER}
    if historique.nom("regards") and historique.nom("canalisations"):
        return None, {"statut": statut or "absente", "avertissement": AVERTISSEMENT_A_VALIDER}
    raise CouchesNonConfigurees(operation, statut, _message(
        operation, "les couches regards et canalisations ne sont pas identifiées."))


def resolution_ou_409(db, project, gpkg_path, operation: str
                      ) -> Tuple[Optional[ResolutionCouches], Dict[str, Any]]:
    """Variante pour les routes : CouchesNonConfigurees → HTTP 409."""
    try:
        return resolution_pour_operation(db, project, gpkg_path, operation)
    except CouchesNonConfigurees as e:
        raise HTTPException(status_code=409, detail=e.en_detail()) from e


def couches_transmises(res: Optional[ResolutionCouches]) -> Optional[Dict[str, Any]]:
    """Forme sérialisable (params Celery) ; None → historique."""
    return res.en_dict() if res is not None else None


def empreinte_couches(res: Optional[ResolutionCouches]) -> str:
    """Composante des clés de cache : 'historique' ou empreinte du mappage."""
    return res.empreinte if res is not None else "historique"


def graphe_projet(db, project, gpkg_path, operation: str = "graphe"):
    """Graphe du réseau pour le projet, construit avec la résolution de
    l'opération (même graphe pour la sectorisation et la simulation)."""
    from api.routes.clusters import _get_graph
    couches, _info = resolution_ou_409(db, project, gpkg_path, operation)
    return _get_graph(str(gpkg_path), **({"couches": couches} if couches is not None else {}))


def couches_du_chemin_projet(db, project, gpkg_path, operation: str = "graphe") -> Optional[ResolutionCouches]:
    """Résolution seule (None = historique) pour les routes qui passent le
    graphe ou les couches à un service ; bloque (409) si inutilisable."""
    return resolution_ou_409(db, project, gpkg_path, operation)[0]


def graphe_org(db, org_id: Optional[str], chemin_gpkg, operation: str = "graphe", project=None):
    """Graphe du GPKG effectif de l'organisation : projet actif filtré par
    org_id (même règle que les routes), résolution de l'opération, puis
    graphe en cache (clé par contenu + mappage). Sans projet → historique."""
    from api.models import Project
    from api.routes.clusters import _get_graph
    if project is None and db is not None and org_id:
        project = db.query(Project).filter(Project.org_id == org_id, Project.is_archived.is_(False)).first()
    couches = None
    if project is not None and chemin_gpkg and Path(str(chemin_gpkg)).exists():
        couches = resolution_ou_409(db, project, chemin_gpkg, operation)[0]
    chemin = str(chemin_gpkg) if chemin_gpkg else None
    return _get_graph(chemin, **({"couches": couches} if couches is not None else {}))


def resolution_carte(db, project, gpkg_path) -> Tuple[Optional[ResolutionCouches], Optional[Dict[str, Any]]]:
    """Carte (M5b) : jamais bloquée. Sans configuration utilisable ni noms
    reconnus, comportement historique (None) et signalement dans `info`."""
    try:
        return resolution_pour_operation(db, project, gpkg_path, "carte")
    except CouchesNonConfigurees as e:
        return None, e.en_detail()
    except Exception as e:  # GPKG illisible : la carte garde son repli historique
        logger.warning("[couches] résolution carte impossible (%s) : %s", gpkg_path, e)
        return None, None


def couches_qualite(db, org_id: Optional[str], gpkg_path) -> Tuple[Optional[ResolutionCouches], str]:
    """Qualité (M5b) : résolution du projet actif de l'organisation (même
    règle que get_active_project_and_gpkg) ; 409 si inutilisable.
    Retourne (résolution | None, empreinte pour les clés de cache)."""
    from api.models import Project
    if db is None or not org_id or not gpkg_path or not Path(str(gpkg_path)).exists():
        return None, empreinte_couches(None)
    project = db.query(Project).filter(Project.org_id == org_id, Project.is_archived.is_(False)).first()
    if project is None:
        return None, empreinte_couches(None)
    couches = resolution_ou_409(db, project, gpkg_path, "qualite")[0]
    return couches, empreinte_couches(couches)


def message_role_absent(role: str) -> str:
    """Message commun quand un site ne trouve pas la couche d'un rôle."""
    return (f"Couche « {role} » non identifiée dans le GeoPackage. Affectez-la dans "
            "la fenêtre « Couches du GeoPackage » puis validez.")


def resolution_site(db, project, gpkg_path, profil: str = "moteur") -> ResolutionCouches:
    """M7 : couches d'un site secondaire, jamais None.

    Configuration validée du projet si elle est utilisable (rôle non affecté
    jamais lu, même règle que les opérations principales) ; sinon recherche
    historique du profil, à l'identique. Ne bloque jamais : le site signale
    lui-même un rôle introuvable (message_role_absent). Le projet est celui
    de la requête, déjà filtré par org_id."""
    gpkg = Path(gpkg_path)
    if project is not None:
        try:
            res, _info = resolution_pour_operation(db, project, gpkg, "carte")
            if res is not None:
                return res
        except CouchesNonConfigurees:
            pass
        except Exception as e:  # GPKG illisible : la recherche historique lèvera sa propre erreur
            logger.warning("[couches] résolution de site impossible (%s) : %s", gpkg, e)
    return resolution_historique(gpkg, profil)


def resolution_site_org(db, org_id: Optional[str], gpkg_path, profil: str = "moteur") -> ResolutionCouches:
    """resolution_site pour une route qui n'a que l'organisation : projet
    actif de l'organisation (même règle que graphe_org et couches_qualite)."""
    from api.models import Project
    project = None
    if db is not None and org_id:
        project = db.query(Project).filter(Project.org_id == org_id,
                                           Project.is_archived.is_(False)).first()
    return resolution_site(db, project, gpkg_path, profil)

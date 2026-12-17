"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-16
Objet : P2-44 (M4) — cycle de vie de la configuration des couches GPKG :
        import non bloquant (derrière le réglage couches_import_non_bloquant,
        activé par défaut depuis M6), configuration `valide` des producteurs à noms
        fixes (.inp, démo, jeux de données), report sur une nouvelle version
        au schéma identique, invalidation tracée sur changement de schéma, et
        migration automatique des anciens projets (correspondance certaine
        uniquement, §13.F). N'effectue jamais de commit : l'appelant garde la
        maîtrise de la transaction (quota P0-09 refusé → rollback).
================================================================================
"""
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import settings
from sqlalchemy.orm import Session
from src.domain.couches.detection import detecter
from src.domain.couches.inventaire import EXPLOITABLE, CoucheInventaire, inventorier
from src.domain.couches.resolution import (
    A_VALIDER,
    MIGRE_AUTO,
    VALIDE,
    config_initiale,
    resolution_historique,
)
from src.domain.couches.roles import POINT, ROLES_OBLIGATOIRES
from src.domain.couches.validation import valider

logger = logging.getLogger(__name__)

# Motifs tracés dans la configuration (visibles dans l'interface en M6).
MOTIF_MIGRATION = "migration_automatique"
MOTIF_SIGNATURE = "signature_modifiee"
MOTIF_REPORT = "report_version"
MOTIF_PRODUCTEUR = "producteur_noms_fixes"


def _maintenant() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def import_non_bloquant() -> bool:
    """Vrai si l'import accepte un GPKG aux noms de couches non reconnus.
    Activé par défaut depuis M6 (fenêtre de configuration des couches)."""
    return bool(getattr(settings, "couches_import_non_bloquant", False))


# ---------------------------------------------------------------------------
# Inventaire d'import (valider_gpkg, réglage activé)
# ---------------------------------------------------------------------------

def _nb(inventaire: List[CoucheInventaire], nom: Optional[str]) -> int:
    return next((int(c.nb_entites or 0) for c in inventaire if c.nom == nom), 0)


def meta_import_detection(path: Path, couches: List[str]) -> Dict[str, Any]:
    """Métadonnées d'import issues de la détection (et non des fragments de
    noms). Le nombre de regards sert au quota (P0-09) : il ne tombe jamais à 0
    faute de couche reconnue — repli sur le plus grand compte de couches de
    points exploitables, pour qu'un renommage ne contourne pas le plafond."""
    inventaire = inventorier(path)
    detection = detecter(path, inventaire)
    choix = {r: (detection.get(r).couche if detection.get(r) else None)
             for r in ("regards", "canalisations", "rejets")}
    points = [int(c.nb_entites or 0) for c in inventaire
              if c.categorie == EXPLOITABLE and c.genre == POINT]
    nb_regards = _nb(inventaire, choix["regards"]) if choix["regards"] else 0
    # Correctif D6 : couche réellement comptée pour le quota et origine du
    # décompte, pour que le message de refus la nomme.
    if nb_regards:
        couche_quota, origine_quota = choix["regards"], detection.get("regards").niveau
    else:
        plus_grande = max((c for c in inventaire if c.categorie == EXPLOITABLE and c.genre == POINT),
                          key=lambda c: int(c.nb_entites or 0), default=None)
        couche_quota, origine_quota = (plus_grande.nom if plus_grande else None), "repli"
    meta: Dict[str, Any] = {
        "couches": couches,
        "couche_regards": choix["regards"],
        "couche_canalisations": choix["canalisations"],
        "couche_rejets": choix["rejets"],
        "nb_regards": nb_regards or max(points, default=0),
        "nb_conduites": _nb(inventaire, choix["canalisations"]),
        "detection_couches": True,
        "couche_quota": couche_quota,
        "origine_quota": origine_quota,
    }
    if choix["rejets"]:
        meta["nb_rejets"] = _nb(inventaire, choix["rejets"])
    return meta


# ---------------------------------------------------------------------------
# Construction des configurations
# ---------------------------------------------------------------------------

def _champs_detectes(detection, role: str, couche: str) -> Dict[str, str]:
    d = detection.get(role)
    cand = next((c for c in (d.candidats if d else ()) if c.couche == couche), None)
    return dict(cand.champs) if cand else {}


def config_producteur(gpkg: Path, inventaire, detection, producteur: str) -> Optional[Dict]:
    """Configuration `valide` d'un GPKG écrit par DrainPilot sous noms fixes :
    reprise du choix historique, seulement s'il est complet et sans anomalie
    bloquante (sinon None → parcours normal, rien n'est présumé)."""
    historique = resolution_historique(gpkg, "moteur")
    roles = {}
    for role in historique.affectations:
        nom = historique.nom(role)
        roles[role] = {"couche": nom, "champs": _champs_detectes(detection, role, nom),
                       "confiance": "producteur"}
    if any(r not in roles for r in ROLES_OBLIGATOIRES) or not valider(roles, inventaire).valide:
        return None
    return {"version_schema": 1, "statut": VALIDE, "roles": roles, "exclusions": {},
            "provenance": {"source": "producteur", "producteur": producteur},
            "motif": MOTIF_PRODUCTEUR, "valide_le": _maintenant()}


def _estampiller(cfg: Dict, version, signature: str) -> Dict:
    cfg = dict(cfg)
    cfg.update({"gpkg_version_id": getattr(version, "id", None),
                "gpkg_sha256": getattr(version, "sha256", None), "signature_schema": signature})
    return cfg


def _ecrire(db: Session, project, version, cfg: Dict) -> None:
    """Écrit la configuration du projet et sa copie de version (sans commit)."""
    project.couches_config = cfg
    if version is not None:
        version.couches_config = dict(cfg)
    db.flush()


def _resume(cfg: Optional[Dict], persistee: bool) -> Dict[str, Any]:
    cfg = cfg or {}
    return {"statut": cfg.get("statut"), "motif": cfg.get("motif"), "persistee": persistee}


def configuration_nouvelle_version(project, version, gpkg: Path, producteur: Optional[str] = None,
                                   inventaire=None, detection=None):
    """Configuration à associer à une nouvelle version : (cfg, persister).
    - producteur à noms fixes → `valide` ;
    - configuration précédente au schéma identique → reportée telle quelle
      (statut conservé, jamais promu) ;
    - schéma modifié → recalcul par la détection, ancienne configuration
      archivée (`precedente`), jamais de `valide` hérité ;
    - aucune configuration précédente → écrite seulement si `migre_auto`."""
    from api.services.couches_config_service import signature_schema
    inventaire = inventaire if inventaire is not None else inventorier(gpkg)
    detection = detection if detection is not None else detecter(gpkg, inventaire)
    signature = signature_schema(inventaire)
    precedente = getattr(project, "couches_config", None) or None

    if producteur:
        cfg = config_producteur(gpkg, inventaire, detection, producteur)
        if cfg is not None:
            return _estampiller(cfg, version, signature), True

    if precedente and precedente.get("roles") is not None and precedente.get("signature_schema") == signature:
        cfg = _estampiller(precedente, version, signature)
        if precedente.get("gpkg_version_id") != getattr(version, "id", None):
            cfg.update({"reportee_depuis": precedente.get("gpkg_version_id"),
                        "reportee_le": _maintenant(), "motif": MOTIF_REPORT})
        return cfg, True

    cfg = _estampiller(config_initiale(detection, resolution_historique(gpkg, "moteur")), version, signature)
    if precedente and precedente.get("roles") is not None:
        cfg.update({"motif": MOTIF_SIGNATURE, "invalidee_le": _maintenant(), "precedente": {
            "statut": precedente.get("statut"), "signature_schema": precedente.get("signature_schema"),
            "gpkg_version_id": precedente.get("gpkg_version_id"), "roles": precedente.get("roles")}})
        return cfg, True
    if cfg["statut"] == MIGRE_AUTO:
        cfg.update({"motif": MOTIF_MIGRATION, "migre_le": _maintenant()})
        return cfg, True
    return cfg, False


def assurer_configuration_version(db: Session, project, version, gpkg_path,
                                  producteur: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Appelé après l'enregistrement d'une version GPKG. Ne fait jamais
    échouer l'import : toute erreur est journalisée (même politique que le
    versionnement). Retourne le résumé {statut, motif, persistee}."""
    if project is None or version is None or gpkg_path is None:
        return None
    try:
        cfg, persister = configuration_nouvelle_version(project, version, Path(gpkg_path), producteur)
        if persister:
            _ecrire(db, project, version, cfg)
        return _resume(cfg, persister)
    except Exception as e:  # pragma: no cover - défensif
        logger.warning("[couches_config] cycle de vie impossible pour %s : %s",
                       getattr(project, "id", "?"), e)
        return None


def migrer_si_certain(proposition: Dict, version, signature: str) -> Optional[Dict]:
    """Migration paresseuse d'un ancien projet (sans configuration) au premier
    GET : configuration à persister si `migre_auto`, sinon None (rien écrit)."""
    if proposition.get("statut") != MIGRE_AUTO:
        return None
    cfg = _estampiller(proposition, version, signature)
    cfg.update({"motif": MOTIF_MIGRATION, "migre_le": _maintenant()})
    return cfg


def configuration_perimee(cfg: Optional[Dict], signature: str) -> bool:
    """Vrai si la configuration persistée a été établie sur un autre schéma."""
    sig = (cfg or {}).get("signature_schema")
    return bool(sig) and sig != signature


__all__ = ["A_VALIDER", "MOTIF_MIGRATION", "MOTIF_PRODUCTEUR", "MOTIF_REPORT", "MOTIF_SIGNATURE",
           "assurer_configuration_version", "configuration_nouvelle_version", "configuration_perimee",
           "import_non_bloquant", "meta_import_detection", "migrer_si_certain"]

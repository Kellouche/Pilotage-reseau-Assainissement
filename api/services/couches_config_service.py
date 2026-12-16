"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M3, M4) — service de configuration des couches GPKG du projet
        actif : inventaire, détection, configuration (projects.couches_config
        + copie dans gpkg_versions.couches_config), validation, statut, et
        helper unique resolution_projet() qui construit la ResolutionCouches
        transmise au domaine. Isolation multi-tenant : tout est filtré par
        org_id ; une empreinte SHA-256 identique ne partage jamais de
        configuration entre organisations (§13.A).
================================================================================
"""
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from sqlalchemy.orm import Session
from src.domain.couches.desaffectees import proposer_exclusion
from src.domain.couches.detection import detecter
from src.domain.couches.inventaire import CoucheInventaire, inventorier
from src.domain.couches.resolution import (
    A_VALIDER,
    INCOMPLET,
    VALIDE,
    ResolutionCouches,
    config_initiale,
    resolution_depuis_config,
    resolution_historique,
)
from src.domain.couches.roles import ROLES, ROLES_OBLIGATOIRES, ROLES_PAR_CODE
from src.domain.couches.validation import valider

from api.core.security import TenantContext
from api.models import Project
from api.models_simulation import GpkgVersion
from api.services.mapping_colonnes_service import resoudre_colonne_theme


class ConfigurationInvalide(ValueError):
    """Requête de configuration refusée (rôle ou couche inconnus, anomalies)."""

    def __init__(self, message: str, details: Optional[Any] = None):
        super().__init__(message)
        self.details = details


# ---------------------------------------------------------------------------
# Accès projet / version (toujours filtré par org_id)
# ---------------------------------------------------------------------------

def projet_actif(db: Session, ctx: TenantContext) -> Optional[Project]:
    """Projet actif de l'organisation (même règle que le mapping de colonnes)."""
    return db.query(Project).filter(Project.org_id == ctx.org_id, Project.is_archived.is_(False)).first()


def _gpkg_et_version(db: Session, project: Project) -> Tuple[Optional[Path], Optional[GpkgVersion]]:
    from api.services.simulation_cache_service import resoudre_gpkg_effectif_pour_projet_avec_meta
    chemin, meta = resoudre_gpkg_effectif_pour_projet_avec_meta(db, project)
    version_id = (meta or {}).get("version_id") or getattr(project, "gpkg_version_id", None)
    version = None
    if version_id:
        version = db.query(GpkgVersion).filter(
            GpkgVersion.id == version_id, GpkgVersion.org_id == project.org_id,
            GpkgVersion.project_id == project.id).first()
    if chemin is None or not Path(chemin).exists():
        return None, version
    return Path(chemin), version


def signature_schema(inventaire) -> str:
    """Empreinte du schéma (noms, géométries, champs) : sert à reporter un
    mappage sur une nouvelle version au schéma identique (M4)."""
    donnees = sorted((c.nom, c.geometrie or "", list(c.champs)) for c in inventaire)
    return hashlib.sha256(json.dumps(donnees, ensure_ascii=True).encode()).hexdigest()


# ---------------------------------------------------------------------------
# Résolution transmise au domaine
# ---------------------------------------------------------------------------

def resolution_projet(db: Session, project: Project, gpkg_path: Path) -> ResolutionCouches:
    """ResolutionCouches du projet : configuration persistée du projet si
    elle existe, sinon comportement historique (couches=None, profil moteur).
    Jamais de recherche de configuration par chemin ou empreinte du GPKG."""
    cfg = getattr(project, "couches_config", None)
    if cfg and (cfg.get("roles") or {}):
        return resolution_depuis_config(gpkg_path, cfg, resoudre_colonne_theme)
    return resolution_historique(gpkg_path, "moteur")


# ---------------------------------------------------------------------------
# Lecture (GET) et proposition (détecter)
# ---------------------------------------------------------------------------

def _roles_payload(cfg: Mapping, resolution: ResolutionCouches, detection) -> list:
    sortie = []
    for role in ROLES:
        aff = (cfg.get("roles") or {}).get(role.code) or {}
        d = detection.get(role.code)
        sortie.append({
            "role": role.code, "libelle": role.libelle, "obligatoire": role.obligatoire,
            "geometries": list(role.geometries),
            "couche": aff.get("couche"), "confiance": aff.get("confiance"),
            "champs": resolution.etat_champs(role.code) if aff.get("couche") else {},
            "detection": d.en_dict() if d else None,
        })
    return sortie


def _exclusions_proposees(gpkg: Path, cfg: Mapping, par_nom: Dict[str, CoucheInventaire]) -> Dict:
    nom = ((cfg.get("roles") or {}).get("canalisations") or {}).get("couche")
    if not nom or nom not in par_nom:
        return {}
    prop = proposer_exclusion(gpkg, nom, par_nom[nom].champs)
    return {"canalisations": prop.en_dict()} if prop else {}


def _payload(gpkg: Path, project: Project, cfg: Dict, persistee: bool, inventaire, detection) -> Dict[str, Any]:
    resolution = resolution_depuis_config(gpkg, cfg, resoudre_colonne_theme)
    rapport = valider(cfg.get("roles") or {}, inventaire)
    par_nom = {c.nom: c for c in inventaire}
    return {
        "statut": "ok", "gpkg": gpkg.name,
        "configuration": {"statut": cfg.get("statut"), "persistee": persistee,
                          "valide_le": cfg.get("valide_le"), "empreinte": resolution.empreinte,
                          "exclusions": cfg.get("exclusions") or {},
                          # M4 — traçabilité du cycle de vie (badge en M6)
                          "motif": cfg.get("motif"), "provenance": cfg.get("provenance"),
                          "migre_le": cfg.get("migre_le"), "reportee_depuis": cfg.get("reportee_depuis"),
                          "precedente_statut": (cfg.get("precedente") or {}).get("statut")},
        "roles": _roles_payload(cfg, resolution, detection),
        "inventaire": [c.en_dict() for c in inventaire],
        "validation": rapport.en_dict(),
        "exclusions_proposees": _exclusions_proposees(gpkg, cfg, par_nom),
    }


def _contexte(db: Session, ctx: TenantContext):
    project = projet_actif(db, ctx)
    if project is None:
        return None, None, None, {"statut": "absent", "raison": "Aucun projet actif."}
    gpkg, version = _gpkg_et_version(db, project)
    if gpkg is None:
        return project, None, version, {"statut": "absent", "raison": "Aucun GPKG résolu pour le projet."}
    return project, gpkg, version, None


def construire_payload(db: Session, ctx: TenantContext) -> Dict[str, Any]:
    """GET : configuration persistée (si établie sur le schéma courant), sinon
    proposition issue de la détection. M4 : une configuration périmée (schéma
    modifié) n'est jamais servie comme affectation ; un ancien projet sans
    configuration est migré et tracé si la correspondance est certaine."""
    from api.services.couches_config_cycle import (
        MOTIF_SIGNATURE,
        configuration_perimee,
        migrer_si_certain,
    )
    project, gpkg, version, absent = _contexte(db, ctx)
    if absent:
        return absent
    inventaire = inventorier(gpkg)
    detection = detecter(gpkg, inventaire)
    signature = signature_schema(inventaire)
    cfg = getattr(project, "couches_config", None) or {}
    persistee = cfg.get("roles") is not None
    if persistee and not configuration_perimee(cfg, signature):
        return _payload(gpkg, project, cfg, True, inventaire, detection)
    proposition = config_initiale(detection, resolution_historique(gpkg, "moteur"))
    if persistee:  # schéma modifié : ancienne affectation non servie
        proposition.update({"motif": MOTIF_SIGNATURE, "precedente": {
            "statut": cfg.get("statut"), "signature_schema": cfg.get("signature_schema")}})
        return _payload(gpkg, project, proposition, False, inventaire, detection)
    migree = migrer_si_certain(proposition, version, signature)
    if migree is not None:
        _persister(db, project, version, migree)
        return _payload(gpkg, project, migree, True, inventaire, detection)
    return _payload(gpkg, project, proposition, False, inventaire, detection)


def detecter_payload(db: Session, ctx: TenantContext) -> Dict[str, Any]:
    """POST detecter : nouvelle proposition, sans rien enregistrer."""
    project, gpkg, _version, absent = _contexte(db, ctx)
    if absent:
        return absent
    inventaire = inventorier(gpkg)
    detection = detecter(gpkg, inventaire)
    proposition = config_initiale(detection, resolution_historique(gpkg, "moteur"))
    return _payload(gpkg, project, proposition, False, inventaire, detection)


# ---------------------------------------------------------------------------
# Écriture (PUT) et validation (POST valider)
# ---------------------------------------------------------------------------

def _normaliser_roles(payload: Mapping, par_nom: Dict[str, CoucheInventaire]) -> Dict[str, Dict]:
    roles_in = (payload or {}).get("roles")
    if not isinstance(roles_in, Mapping):
        raise ConfigurationInvalide("Le corps doit contenir 'roles' : {role: {couche, champs}}.")
    roles: Dict[str, Dict] = {}
    for code, d in roles_in.items():
        if code not in ROLES_PAR_CODE:
            raise ConfigurationInvalide(f"Rôle inconnu : {code}.")
        couche = (d or {}).get("couche")
        if not couche:
            continue  # rôle retiré
        if couche not in par_nom:
            raise ConfigurationInvalide(f"Couche inconnue dans le GPKG : {couche}.")
        champs = {str(t): str(c) for t, c in ((d or {}).get("champs") or {}).items() if c}
        roles[code] = {"couche": str(couche), "champs": champs, "confiance": "utilisateur"}
    return roles


def _persister(db: Session, project: Project, version: Optional[GpkgVersion], cfg: Dict) -> None:
    project.couches_config = cfg
    if version is not None:
        version.couches_config = dict(cfg)
    db.commit()


def enregistrer(db: Session, ctx: TenantContext, payload: Mapping) -> Dict[str, Any]:
    """PUT : enregistre les affectations choisies (statut à valider)."""
    project, gpkg, version, absent = _contexte(db, ctx)
    if absent:
        return absent
    inventaire = inventorier(gpkg)
    roles = _normaliser_roles(payload, {c.nom: c for c in inventaire})
    exclusions = (payload or {}).get("exclusions") or {}
    statut = INCOMPLET if any(r not in roles for r in ROLES_OBLIGATOIRES) else A_VALIDER
    cfg = {"version_schema": 1, "statut": statut, "roles": roles, "exclusions": dict(exclusions),
           "gpkg_version_id": getattr(version, "id", None), "gpkg_sha256": getattr(version, "sha256", None),
           "signature_schema": signature_schema(inventaire)}
    _persister(db, project, version, cfg)
    return _payload(gpkg, project, cfg, True, inventaire, detecter(gpkg, inventaire))


def valider_configuration(db: Session, ctx: TenantContext) -> Dict[str, Any]:
    """POST valider : passe la configuration enregistrée au statut `valide`
    si elle ne présente aucune anomalie ; sinon ConfigurationInvalide."""
    project, gpkg, version, absent = _contexte(db, ctx)
    if absent:
        return absent
    cfg = dict(getattr(project, "couches_config", None) or {})
    if cfg.get("roles") is None:
        raise ConfigurationInvalide("Aucune configuration enregistrée à valider.")
    inventaire = inventorier(gpkg)
    rapport = valider(cfg["roles"], inventaire)
    if not rapport.valide:
        raise ConfigurationInvalide("La configuration présente des anomalies.", rapport.en_dict())
    cfg.update({"statut": VALIDE, "valide_par": getattr(ctx.user, "id", None),
                "valide_le": datetime.now(UTC).isoformat(timespec="seconds")})
    _persister(db, project, version, cfg)
    return _payload(gpkg, project, cfg, True, inventaire, detecter(gpkg, inventaire))

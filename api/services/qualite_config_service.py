"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-12-12
Objet : Configuration qualité par projet (seuils détecteurs, grille de
        poids sévérité, seuils du verdict) — persistée sur
        `projects.qualite_config` (JSON nullable), défauts dans
        src/qualite_seuils.py. Fournit aussi l'empreinte de config
        utilisée pour invalider les caches d'audit.
================================================================================
"""

import hashlib
import json
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session
from src.qualite_seuils import (  # noqa: F401  (ré-exportés pour les routes)
    POIDS_SEVERITE_DEFAUT,
    SEUILS_QUALITE_DEFAUT,
    catalogue,
    config_bare,
    config_effective,
    fusionner_config,
)

from api.core.security import TenantContext


def resoudre_projet_qualite(db: Session, ctx: TenantContext):
    """
    Projet actif du tenant (même règle que `_projet_et_version` :
    org_id + non archivé, jamais de `.first()` hors tenant).
    Retourne (project, gpkg_version_id) ou (None, "").
    """
    from api.models import Project
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet_avec_meta

    project = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False),
    ).first()
    if project is None:
        return None, ""
    _chemin, meta = resoudre_gpkg_effectif_pour_projet_avec_meta(db, project)
    return project, (meta or {}).get("version_id") or ""


def config_pour_contexte(db: Session, ctx: TenantContext
                         ) -> Tuple[Optional[Any], Dict[str, Any]]:
    """
    (project, qualite_config BRUTE) du projet actif — la config effective
    est calculée par le moteur (`analyser_qualite_gpkg`) et par
    `config_effective` côté API. Retourner le brut évite le double-merge
    qui marquerait toutes les clés comme surcharges (`source` erronée).
    Sans projet : (None, {}).
    """
    project, _vid = resoudre_projet_qualite(db, ctx)
    if project is None:
        return None, {}
    return project, (getattr(project, "qualite_config", None) or {})


def empreinte_config(cfg: Optional[Dict[str, Any]]) -> str:
    """
    Empreinte stable (SHA-1) de la config effective : tout changement de
    seuil ou de poids invalide le cache d'audit persisté. Le marqueur
    « v2 » sale le hash : les empreintes antérieures (calculées sur une
    config déjà fusionnée — bug de double-merge) sont rejetées une fois.
    « v3 » (P2-32) : la formule du score de topologie change (regards isolés
    rapportés au nombre de regards) — tout audit persisté est recalculé.
    À incrémenter à chaque changement de formule de score ou de détecteur.
    """
    # v4 (P2-33) : altimétrie à pente uniforme non certifiée — incrémenter à
    # chaque changement de formule ou de règle (v3 = P2-32, autre branche).
    payload = {"v": 4, "cfg": cfg or {}}
    brut = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(brut.encode("utf-8"), usedforsecurity=False).hexdigest()

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM

Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-12
Date de modification : 2026-12-16
Objet : LOT P1.3/P1.4 — Résolution et validation des apports DWF pour une
        simulation

Point d'entrée UNIQUE de récupération des apports de temps sec actifs
d'un projet, strictement borné à (org_id, project_id). Le résultat est
une liste de dicts sérialisables (contrat ApportDwf.to_dict()) prête à
être transmise au moteur INP — aucune dépendance FastAPI.

LOT P1.4 — politique stricte de cohérence GPKG :
--------------------------------------------------------------------------------
Un apport n'est injectable que s'il est ESTAMPILLÉ sur la version exacte
du GeoPackage utilisé par la simulation (même gpkg_version_id ET même
gpkg_sha256 pour un projet versionné ; même gpkg_sha256 et aucun
gpkg_version_id pour un projet legacy). Toute divergence, estampillage
absent (apport historique non réconcilié) ou nœud absent du snapshot
matérialisé → ApportsDwfIncompatiblesError AVANT toute génération INP
et avant tout lancement moteur (synchrone comme Celery).

La réconciliation d'un apport historique s'effectue via
POST /api/v1/apports/{id}/revalider (routes/apports.py).
================================================================================
"""

import logging
from datetime import UTC
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

logger = logging.getLogger("swmm_platform.services.apports_dwf")


class ApportsDwfIncompatiblesError(Exception):
    """
    Levée quand au moins un apport DWF actif n'est pas réconcilié avec la
    version exacte du GPKG simulé. `details` = liste de dictionnaires
    identifiant chaque apport en cause (id, nœud, estampillage enregistrée,
    version demandée, motif, action attendue).
    """

    def __init__(self, details: List[Dict[str, Any]]):
        self.details = details
        resume = "; ".join(
            f"apport {d.get('apport_id')} (nœud {d.get('node_id')}) : "
            f"{d.get('motif')}" for d in details)
        super().__init__(
            "Apports DWF incompatibles avec la version du réseau "
            f"simulé — {len(details)} apport(s) non réconcilié(s) : {resume}. "
            "Action attendue : revalidation de l'apport "
            "(POST /api/v1/apports/{id}/revalider) ou correction.")


def resoudre_apports_dwf(db: Session, proj: Any) -> List[Dict[str, Any]]:
    """
    Retourne les apports DWF actifs du projet, STRICTEMENT dans le
    périmètre organisation/projet (org_id ET project_id du projet résolu).
    Aucun `.first()` arbitraire : filtrage explicite sur les deux clés.
    """
    from api.models import ApportDwf

    if proj is None:
        return []
    rows = (
        db.query(ApportDwf)
        .filter(
            ApportDwf.org_id == proj.org_id,
            ApportDwf.project_id == proj.id,
            ApportDwf.actif.is_(True),
        )
        .order_by(ApportDwf.created_at, ApportDwf.id)
        .all()
    )
    return [r.to_dict() for r in rows]


def empreinte_apports(apports: List[Dict[str, Any]]) -> str:
    """Empreinte canonique du jeu d'apports (pour la clé de cache)."""
    from src.domain.moteur_swmm.dwf_injection import empreinte_apports_dwf
    return empreinte_apports_dwf(apports or [])


def noeuds_du_gpkg(gpkg_path: Any, couches: Any = None) -> Set[str]:
    """
    Ensemble des identifiants de nœuds du GPKG = _clean_node_id(Code) de la
    couche des regards. Utilisé pour la validation stricte P1.4 : un apport
    est rejeté si son nœud est absent du snapshot réellement simulé.
    `couches` (P2-44 M7) : résolution du projet ; None = recherche historique.
    """
    import geopandas as gpd
    from src.domain.couches.resolution import resolution_historique
    from src.domain.moteur_swmm.constants import _clean_node_id

    gpkg_path = Path(gpkg_path)
    regard_layer = (couches or resolution_historique(gpkg_path, "moteur")).nom("regards")
    if not regard_layer:
        return set()
    regards = gpd.read_file(str(gpkg_path), layer=regard_layer,
                            columns=["Code"])
    noeuds = {_clean_node_id(c) for c in regards.get("Code", [])}
    noeuds.discard("")
    return noeuds


def _motif_incompatibilite(a: Dict[str, Any],
                           version_meta: Dict[str, Any]) -> Optional[str]:
    """
    Compare l'estampillage de l'apport à la version exacte simulée.
    Retourne None si admissible, sinon un motif explicite.

    version_meta (résolution resoudre_version_pour_simulation) :
      - projet versionné : {version_id, sha256, storage_kind, ...}
      - projet legacy   : {version_id: None, sha256, storage_kind: "LEGACY"}
    """
    vid = version_meta.get("version_id")
    sha = version_meta.get("sha256")
    a_vid = a.get("gpkg_version_id")
    a_sha = a.get("gpkg_sha256")

    # Estampillage totalement absent → apport historique non réconcilié.
    if a_vid is None and a_sha is None:
        return "non_reconcilie"

    if vid:
        # Projet versionné : version_id ET sha256 doivent correspondre
        # EXACTEMENT — un même Code sur une autre version ne suffit pas.
        if a_vid != vid:
            return (f"version_differencee "
                    f"(apport={a_vid or 'aucune'}, simulation={vid})")
        if not sha or a_sha != sha:
            return (f"sha256_difference "
                    f"(apport={str(a_sha)[:12] or 'absent'}…, "
                    f"simulation={str(sha)[:12]}…)")
    else:
        # Projet legacy : comparaison stricte de l'empreinte réelle ;
        # un apport estampillé sur une version ne peut pas être assimilé
        # à un réseau non versionné.
        if a_vid is not None:
            return ("apport_estampille_version_alors_que_le_projet_est_legacy "
                    f"(version_apport={a_vid})")
        if not sha or a_sha != sha:
            return (f"sha256_difference_legacy "
                    f"(apport={str(a_sha)[:12] or 'absent'}…, "
                    f"simulation={str(sha)[:12] if sha else 'inconnue'}…)")
    return None


def _details_incompatibilite(a: Dict[str, Any], motif: str,
                             version_meta: Dict[str, Any],
                             noeud_present: bool = False) -> Dict[str, Any]:
    # LOT P1.5.1 / LOT A2-DWF — `code` = code motif STABLE ;
    # `noeud_present` = qualification de présence physique du nœud dans le réseau courant
    code = motif.split(" (", 1)[0].strip()
    return {
        "code": code,
        "apport_id": a.get("id"),
        "node_id": a.get("node_id"),
        "noeud_present": bool(noeud_present),
        "apport_gpkg_version_id": a.get("gpkg_version_id"),
        "apport_gpkg_sha256": a.get("gpkg_sha256"),
        "simulation_gpkg_version_id": version_meta.get("version_id"),
        "simulation_gpkg_sha256": version_meta.get("sha256"),
        "simulation_storage_kind": version_meta.get("storage_kind"),
        "motif": motif,
        "action_attendue": ("revalidation de l'apport sur le réseau "
                            "actuel (POST /api/v1/apports/{id}/revalider) "
                            "ou correction de l'apport"),
    }


def valider_apports_pour_version(
    apports: List[Dict[str, Any]],
    version_meta: Dict[str, Any],
    gpkg_path: Any,
    couches: Any = None,
) -> List[Dict[str, Any]]:
    """
    Valide chaque apport actif contre la version exacte simulée.

    Retourne la liste des apports ADMISSIBLES (inchangés). Lève
    ApportsDwfIncompatiblesError dès qu'un apport est non réconcilié,
    sur une autre version, sur une empreinte différente, sans
    estampillage, ou sur un nœud absent du snapshot matérialisé.
    """
    if not apports:
        return []

    version_meta = version_meta or {}
    noeuds_snapshot: Optional[Set[str]] = None
    if gpkg_path is not None:
        try:
            noeuds_snapshot = noeuds_du_gpkg(gpkg_path, couches)
        except Exception as e:
            logger.warning("Lecture des nœuds du snapshot impossible : %s", e)
            noeuds_snapshot = None
    # gpkg_path=None : pas de contrôle nœud — les estampilles (version+sha256
    # épinglés) garantissent déjà que le contenu GPKG validé à l'écriture est
    # identique au contenu simulé.

    incompatibles: List[Dict[str, Any]] = []
    for a in apports:
        motif = _motif_incompatibilite(a, version_meta)
        noeud_present = False
        if noeuds_snapshot is not None:
            nid = str(a.get("node_id") or "").strip()
            noeud_present = (nid in noeuds_snapshot)
            if motif is None and not noeud_present:
                motif = "noeud_absent_du_snapshot"
        if motif is not None:
            incompatibles.append(
                _details_incompatibilite(a, motif, version_meta, noeud_present=noeud_present)
            )

    if incompatibles:
        raise ApportsDwfIncompatiblesError(incompatibles)
    return apports


def preparer_apports_pour_simulation(
    db: Session,
    proj: Any,
    dwf_actif: Optional[bool] = None,
    version_meta: Optional[Dict[str, Any]] = None,
    gpkg_path: Any = None,
    dwf_compatibles_seulement: bool = False,
    user_id: Optional[str] = None,
    cluster_id: Optional[Any] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Résout les apports à injecter pour une simulation.

    `dwf_actif` : None/True → apports actifs du projet injectés (défaut,
    DWF actif en temps sec comme en pluie) ; False → désactivation
    explicite du scénario, aucun apport injecté et AUCUNE validation
    de version (comportement historique conservé).

    `dwf_compatibles_seulement` (LOT A3-DWF) : si True, n'interrompt pas la
    simulation en cas d'apports incompatibles. Les incompatibles sont isolés,
    journalisés dans l'historique d'audit (action 'sim_exclusion') et dans
    les ignorés du rapport, et la simulation s'exécute avec les seuls apports
    compatibles. Si False (défaut), lève ApportsDwfIncompatiblesError (rejet strict 422).

    `version_meta` / `gpkg_path` : version EXACTE résolue pour la
    simulation (resoudre_version_pour_simulation). Obligatoires dès que
    le projet possède des apports actifs : sans eux, tout apport actif
    est rejeté comme non vérifiable.

    Retourne (apports_a_injecter, info_cache) où info_cache contient
    l'empreinte à intégrer dans params_dict (clé de cache) :
      - "apports_dwf_sha256" : empreinte du jeu résolu ;
      - "dwf_actif"          : drapeau explicite de désactivation.
    """
    actif = dwf_actif is not False  # None et True → injection autorisée
    if not actif or proj is None:
        return [], {
            "dwf_actif": False,
            "apports_dwf_sha256": empreinte_apports([]),
            "apports_dwf_count": 0,
            "apports_dwf_ignores_count": 0,
            "apports_dwf_ignores": [],
        }

    apports = resoudre_apports_dwf(db, proj)
    if apports and cluster_id is not None and str(cluster_id).strip().lower() not in ("", "tous", "all", "null", "undefined") and gpkg_path:
        try:
            from api.routes.apports import _noeuds_cluster_gpkg
            # `cluster_id` peut être la PK ORM : la résolution spatiale
            # attend l'identité moteur (exutoire_noeud, index, nom). On
            # essaie d'abord les références métier persistées du cluster,
            # puis la valeur brute — le premier jeu de nœuds non vide
            # l'emporte (jamais de filtrage silencieux par identité
            # non résoluble).
            candidats_cid = [str(cluster_id)]
            try:
                from api.models import Cluster as _ClusterModele
                _cl_row = db.get(_ClusterModele, int(cluster_id))
            except (TypeError, ValueError):
                _cl_row = None
            if _cl_row is not None:
                for _ref in (getattr(_cl_row, "exutoire_noeud", None),
                             getattr(_cl_row, "bassin_ref", None)):
                    if _ref and str(_ref) not in candidats_cid:
                        candidats_cid.insert(0, str(_ref))
            c_nodes = set()
            for _cid_c in candidats_cid:
                c_nodes = _noeuds_cluster_gpkg(Path(gpkg_path), _cid_c, db, proj)
                if c_nodes:
                    break
            if c_nodes:
                apports = [
                    a for a in apports
                    if str(a.get("node_id") or "").strip() in c_nodes
                    or str(a.get("node_id") or "").strip().removesuffix(".0") in c_nodes
                ]
            # Identité cluster non résoluble dans le GPKG : on NE filtre
            # PAS — vider les apports ici contournerait la validation de
            # version (rejet 422) et ignorerait silencieusement des DWF.
            # La validation d'estampillage s'applique à tous les apports.
        except Exception as _ex_cl:
            logger.warning("Filtrage DWF par cluster_id=%s ignoré: %s", cluster_id, _ex_cl)
    apports_retenus = apports
    apports_ignores: List[Dict[str, Any]] = []

    if apports:
        # P2-44 M7 : nœuds lus dans la couche des regards du projet.
        couches_proj = None
        if gpkg_path:
            from api.services.couches_operation import resolution_site
            couches_proj = resolution_site(db, proj, gpkg_path)
        if not dwf_compatibles_seulement:
            valider_apports_pour_version(apports, version_meta or {}, gpkg_path, couches_proj)
        else:
            try:
                valider_apports_pour_version(apports, version_meta or {}, gpkg_path, couches_proj)
            except ApportsDwfIncompatiblesError as e:
                ids_incompatibles = {d["apport_id"]: d for d in e.details}
                apports_retenus = [a for a in apports if a.get("id") not in ids_incompatibles]
                from api.services.apports_dwf_history_service import enregistrer_exclusion_simulation
                for a in apports:
                    aid = a.get("id")
                    if aid is None:
                        continue
                    if aid in ids_incompatibles:
                        detail_inc = ids_incompatibles[aid]
                        motif_excl = "exclusion_utilisateur"
                        apports_ignores.append({
                            "id": aid,
                            "node_id": a.get("node_id"),
                            "code_apport": a.get("code_apport"),
                            "motif": motif_excl,
                            "detail_incompatibilite": detail_inc.get("motif"),
                            "code_incompatibilite": detail_inc.get("code"),
                        })
                        try:
                            enregistrer_exclusion_simulation(
                                db=db,
                                apport_id=aid,
                                org_id=proj.org_id,
                                project_id=proj.id,
                                simulation_id=None,
                                motif=motif_excl,
                                details=detail_inc,
                                user_id=user_id,
                            )
                            db.flush()
                        except Exception as ex_hist:
                            logger.warning("Erreur audit exclusion apport %s: %s", aid, ex_hist)

    return apports_retenus, {
        "dwf_actif": True,
        "apports_dwf_sha256": empreinte_apports(apports_retenus),
        "apports_dwf_count": len(apports_retenus),
        "apports_dwf_ignores_count": len(apports_ignores),
        "apports_dwf_ignores": apports_ignores,
        "dwf_compatibles_seulement": bool(dwf_compatibles_seulement),
    }


# ============================================================================
# LOT A1-DWF — Clé Métier Unique `code_apport` (AP-YYYY-NNNN)
# ============================================================================

def generer_code_apport(db: Session, project_id: str, annee: Optional[int] = None) -> str:
    """
    Génère un code métier unique au format AP-YYYY-NNNN pour un projet donné.
    La numérotation est séquentielle, scopée par projet et par année civile.
    Exemples : AP-2026-0001, AP-2026-0002.
    """
    import re
    from datetime import datetime

    from api.models import ApportDwf

    if annee is None:
        annee = datetime.now(UTC).year

    prefix = f"AP-{annee}-"
    codes = (
        db.query(ApportDwf.code_apport)
        .filter(
            ApportDwf.project_id == project_id,
            ApportDwf.code_apport.like(f"{prefix}%"),
        )
        .all()
    )

    max_seq = 0
    pattern = re.compile(rf"^AP-{annee}-(\d+)$")
    for (code,) in codes:
        if code:
            m = pattern.match(code.strip())
            if m:
                try:
                    val = int(m.group(1))
                    if val > max_seq:
                        max_seq = val
                except ValueError:
                    pass

    next_seq = max_seq + 1
    return f"{prefix}{next_seq:04d}"


def backfill_codes_apports(db: Session, project_id: Optional[str] = None) -> int:
    """
    Attribue rétroactivement un code_apport unique séquentiel à tous les apports
    existants qui n'en possèdent pas encore.
    Retourne le nombre d'enregistrements mis à jour.
    """
    from api.models import ApportDwf

    q = db.query(ApportDwf).filter(
        (ApportDwf.code_apport.is_(None)) | (ApportDwf.code_apport == "")
    )
    if project_id:
        q = q.filter(ApportDwf.project_id == project_id)

    apports_sans_code = q.order_by(ApportDwf.created_at, ApportDwf.id).all()
    count = 0
    for apport in apports_sans_code:
        annee = apport.created_at.year if apport.created_at else None
        apport.code_apport = generer_code_apport(db, apport.project_id, annee=annee)
        db.flush()
        count += 1

    if count > 0:
        db.commit()
    return count


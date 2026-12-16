"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-16
Objet : Vérification et respect des quotas de calculs et stockage multi-tenant
================================================================================
"""

import logging
from datetime import UTC, datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.models import Job, Membership, Network, Organization, Simulation

logger = logging.getLogger(__name__)

PLAN_PROFILES: Dict[str, Dict[str, Any]] = {
    "demo": {
        "code": "demo",
        "name": "Version Démo (14 jours)",
        "max_nodes": 2000,
        "trial_days": 14,
        "max_concurrent_simulations": 1,
        "max_simulation_minutes": 5,
        "max_projects": 3,
        "max_simulations_per_month": 50,
        "max_members": 2,
        # Feature Gating métier Assainissement
        "has_mnt_analysis": True,
        "has_mobile_access": False,
        "has_custom_reports": False,
        "retention_days": 14,
    },
    "education": {
        "code": "education",
        "name": "Académique & Recherche",
        "max_nodes": 500,
        "trial_days": None,
        "max_concurrent_simulations": 1,
        "max_simulation_minutes": 5,
        "max_projects": 3,
        "max_simulations_per_month": 50,
        "max_members": 1,  # Compte individuel strict
        # Feature Gating métier Assainissement
        "has_mnt_analysis": False,
        "has_mobile_access": False,
        "has_custom_reports": False,  # Filigrane pédagogique imposé
        "retention_days": 30,
    },
    "bet": {
        "code": "bet",
        "name": "Bureau d'Études (BET)",
        "max_nodes": 15000,
        "trial_days": None,
        "max_concurrent_simulations": 3,
        "max_simulation_minutes": 15,
        "max_projects": 25,
        "max_simulations_per_month": 300,
        "max_members": 5,  # Jusqu'à 5 collaborateurs
        # Feature Gating métier Assainissement
        "has_mnt_analysis": True,
        "has_mobile_access": False,
        "has_custom_reports": True,  # Rapports certifiés sans filigrane avec logo BET
        "retention_days": 365,
    },
    "exploitation": {
        "code": "exploitation",
        "name": "Système Modulaire — Régies & Entreprises de Gestion",
        "max_nodes": None,  # Réseau communal complet
        "trial_days": None,
        "max_concurrent_simulations": 10,
        "max_simulation_minutes": 25,
        "max_projects": None,  # Patrimoine global multi-secteurs
        "max_simulations_per_month": None,  # Illimité
        "max_members": 15,  # Équipe technique du service assainissement
        # Feature Gating métier Assainissement
        "has_mnt_analysis": True,
        "has_mobile_access": True,  # Application mobile terrain & synchronisation des réclamations/inspections
        "has_custom_reports": True,
        "retention_days": 365,
    },
}

# Table de correspondance des alias
PLAN_ALIASES: Dict[str, str] = {
    "trial": "demo",
    "demo": "demo",
    "essai": "demo",
    "education": "education",
    "academique": "education",
    "recherche": "education",
    "decouverte": "education",
    "bet": "bet",
    "pro": "bet",
    "ingenierie": "bet",
    "exploitation": "exploitation",
    "regie": "exploitation",
    "entreprise": "exploitation",
    "collectivite": "exploitation",
}

FEATURE_LABELS: Dict[str, str] = {
    "has_mnt_analysis": "l'analyse morphologique et l'extraction de bassins versants via MNT / DEM",
    "has_mobile_access": "l'accès à l'application mobile de terrain et la synchronisation des réclamations & inspections",
    "has_custom_reports": "l'export de rapports d'ingénierie certifiés sans filigrane",
}


def normalize_plan_name(raw_name: Optional[str]) -> str:
    """Normalise un code ou alias de plan vers son profil canonique (défaut : demo)."""
    if not raw_name:
        return "demo"
    return PLAN_ALIASES.get(raw_name.strip().lower(), "demo")


def get_plan_limits(plan_name: Optional[str]) -> Dict[str, Any]:
    """Retourne la configuration complète pour un plan donné."""
    canonical = normalize_plan_name(plan_name)
    return PLAN_PROFILES[canonical]


def plan_effectif(org: Optional[Organization]) -> Dict[str, Any]:
    """Profil de limites réellement appliqué à l'organisation (P2-42).

    Une organisation BET ou Régies encore en essai (`billing_status == "trial"`)
    est bornée au périmètre de la Version Démo (regards, filigrane, simulations) ;
    le profil payant s'applique dès l'activation de la licence.
    """
    canonique = normalize_plan_name(getattr(org, "billing_plan", None) if org else None)
    if org is not None and canonique in ("bet", "exploitation") \
            and getattr(org, "billing_status", None) == "trial":
        return PLAN_PROFILES["demo"]
    return get_plan_limits(canonique)


def get_organization_features(org: Optional[Organization]) -> Dict[str, Any]:
    """Retourne l'ensemble des indicateurs de fonctionnalités pour l'organisation."""
    plan_name = getattr(org, "billing_plan", None) if org else "education"
    plan = plan_effectif(org) if org else get_plan_limits(plan_name)
    # P0-22 : le plan exploitation est modulaire (A mobile, B diagnostics, C SWMM & MNT)
    from api.core.modules_souscrits import modules_actifs  # import local : évite le cycle
    modules = modules_actifs(org)
    return {
        "has_mnt_analysis": bool(plan.get("has_mnt_analysis", False)) and "C" in modules,
        "has_mobile_access": bool(plan.get("has_mobile_access", False)) and "A" in modules,
        "has_custom_reports": bool(plan.get("has_custom_reports", False)),
        "modules_souscrits": modules,
        "plan_code": plan.get("code", "demo"),
        "plan_name": plan.get("name", "Version Démo (14 jours)"),
    }


def check_feature_access(org: Optional[Organization], feature_name: str) -> Tuple[bool, Optional[str]]:
    """
    Vérifie si le plan de l'organisation autorise une fonctionnalité métier spécifique.
    Principe d'invisibilité : si non autorisé, renvoie 'Ressource introuvable.' sans divulgation.
    """
    if not org:
        return True, None

    features = get_organization_features(org)
    allowed = bool(features.get(feature_name, False))
    if not allowed:
        return False, "Ressource introuvable."
    return True, None


def get_trial_status(org: Optional[Organization]) -> Dict[str, Any]:
    """
    Retourne le statut d'évaluation ou de licence active pour l'organisation.
    """
    if not org:
        return {"is_trial": False, "days_remaining": 0, "is_expired": False, "total_days": 14}

    now = datetime.now(UTC)
    billing_status = getattr(org, "billing_status", None)
    valid_until = getattr(org, "license_valid_until", None)

    # 1. Licence B2B/B2G active validée par bon de commande
    if billing_status == "active" and valid_until:
        if valid_until.tzinfo is None:
            valid_until = valid_until.replace(tzinfo=UTC)
        is_expired = now > valid_until
        delta = valid_until - now
        return {
            "is_trial": False,
            "days_remaining": max(0, delta.days),
            "is_expired": is_expired,
            "total_days": 365,
        }

    # 2. Formule Académique permanente
    canonical_plan = normalize_plan_name(getattr(org, "billing_plan", ""))
    if canonical_plan == "education" and billing_status == "active":
        return {"is_trial": False, "days_remaining": 9999, "is_expired": False, "total_days": 9999}

    # 3. Période d'évaluation (Version Démo 14 jours)
    if canonical_plan == "demo" or billing_status == "trial":
        if valid_until:
            if valid_until.tzinfo is None:
                valid_until = valid_until.replace(tzinfo=UTC)
            delta = valid_until - now
            remaining = max(0, delta.days)
            return {
                "is_trial": True,
                "days_remaining": remaining,
                "is_expired": now > valid_until,
                "total_days": 14,
            }
        created_at = getattr(org, "created_at", None)
        if not created_at:
            return {"is_trial": True, "days_remaining": 14, "is_expired": False, "total_days": 14}
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        elapsed = (now - created_at).days
        remaining = max(0, 14 - elapsed)
        return {
            "is_trial": True,
            "days_remaining": remaining,
            "is_expired": remaining <= 0,
            "total_days": 14,
        }

    return {"is_trial": False, "days_remaining": 0, "is_expired": False, "total_days": 14}


MESSAGE_ESSAI_TERMINE = (
    "Votre période d'essai de 14 jours est terminée : la création de projets, "
    "de comptes et de simulations est fermée. Vos résultats restent consultables "
    "jusqu'à leur purge."
)


def _essai_termine(org: Optional[Organization]) -> bool:
    """Vrai si l'essai (ou la licence) de l'organisation est échu."""
    return bool(org) and bool(get_trial_status(org)["is_expired"])


def _precision_couche_quota(couche: Optional[str], origine: Optional[str], node_count: int) -> str:
    """Correctif D6 : nomme la couche comptée ; si elle n'a pas été reconnue
    avec certitude, explique pourquoi elle a été retenue et comment corriger."""
    if not couche:
        return ""
    texte = f" Décompte fait sur la couche « {couche} » ({node_count} points)"
    if origine == "certaine":
        return texte + "."
    pourquoi = ("faute de couche de regards identifiée, c'est la plus grande couche de points du fichier"
                if origine == "repli" else "son nom ne désigne pas clairement des regards : elle a été retenue par défaut")
    return (texte + f", {pourquoi}. Si elle ne contient pas vos regards, retirez-la du fichier ou donnez à la "
            "couche des regards un nom qui la désigne (par exemple « regards »), puis réimportez.")


def check_network_size_quota(org: Optional[Organization], node_count: int, couche: Optional[str] = None,
                             origine: Optional[str] = None) -> Tuple[bool, Optional[str]]:
    """
    Vérifie si la taille du réseau (nombre de regards) respecte le quota du plan de l'organisation.
    `couche` et `origine` (niveau de détection ou « repli ») précisent le message de refus (D6).
    """
    if not org:
        return True, None

    trial_status = get_trial_status(org)
    if trial_status["is_expired"]:
        return False, MESSAGE_ESSAI_TERMINE

    plan = plan_effectif(org)
    max_nodes = plan.get("max_nodes")

    if max_nodes is not None and node_count > max_nodes:
        if trial_status["is_trial"]:
            msg = (
                f"Quota dépassé : la Version Démo est plafonnée à {max_nodes} regards (le fichier en comporte {node_count})."
                f"{_precision_couche_quota(couche, origine, node_count)} "
                f"Pour un réseau plus grand : formule Bureau d'Études (15 000 regards) ou Régies (illimité)."
            )
        else:
            msg = (
                f"Quota dépassé pour la formule « {plan['name']} » : ce réseau comporte {node_count} regards, "
                f"alors que votre plan est limité à {max_nodes} regards maximum."
                f"{_precision_couche_quota(couche, origine, node_count)} "
                f"Veuillez passer à la formule Bureau d'Études (BET) ou Régies."
            )
        return False, msg

    return True, None


def check_projects_count_quota(session: Session, org: Optional[Organization]) -> Tuple[bool, Optional[str]]:
    """
    Vérifie si l'organisation n'a pas atteint le nombre maximum de réseaux/projets autorisés.
    """
    if not org:
        return True, None

    if _essai_termine(org):
        return False, MESSAGE_ESSAI_TERMINE

    plan = plan_effectif(org)
    max_projects = plan.get("max_projects")

    if max_projects is not None:
        current_count = session.execute(
            select(func.count(Network.id)).where(
                Network.org_id == org.id,
                Network.is_archived.is_(False),
            )
        ).scalar() or 0

        if current_count >= max_projects:
            msg = (
                f"Nombre maximal de projets atteint pour la formule « {plan['name']} » ({current_count}/{max_projects}). "
                f"Veuillez archiver ou supprimer un projet existant ou souscrire à une formule supérieure."
            )
            return False, msg

    return True, None


def check_concurrent_simulations_quota(session: Session, org: Optional[Organization]) -> Tuple[bool, Optional[str]]:
    """
    Vérifie si l'organisation n'a pas dépassé son quota de calculs simultanés en cours.
    """
    if not org:
        return True, None

    plan = plan_effectif(org)
    max_concurrent = plan.get("max_concurrent_simulations", 1)

    # create_job() positionne status="pending" : sans lui dans la liste,
    # le quota ne verrait jamais les calculs en file d'attente.
    active_jobs = session.execute(
        select(func.count(Job.id)).where(
            Job.org_id == org.id,
            Job.job_type == "simulation_swmm",
            Job.status.in_(["pending", "queued", "running"]),
        )
    ).scalar() or 0

    if active_jobs >= max_concurrent:
        msg = (
            f"Limite de calculs SWMM simultanés atteinte pour la formule « {plan['name']} » ({active_jobs}/{max_concurrent}). "
            f"Veuillez patienter pendant la finalisation des calculs en cours ou passer à la formule supérieure."
        )
        return False, msg

    return True, None


def check_simulations_per_month_quota(session: Session, org: Optional[Organization]) -> Tuple[bool, Optional[str]]:
    """
    Vérifie le quota mensuel de simulations SWMM de l'organisation
    (mois calendaire UTC). `max_simulations_per_month = None` → illimité.
    """
    if not org:
        return True, None

    if _essai_termine(org):
        return False, MESSAGE_ESSAI_TERMINE

    plan = plan_effectif(org)
    max_monthly = plan.get("max_simulations_per_month")

    if max_monthly is not None:
        now = datetime.now(UTC)
        debut_mois = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        current_count = session.execute(
            select(func.count(Simulation.id)).where(
                Simulation.org_id == org.id,
                Simulation.created_at >= debut_mois,
            )
        ).scalar() or 0

        if current_count >= max_monthly:
            msg = (
                f"Quota mensuel de simulations atteint pour la formule « {plan['name']} » "
                f"({current_count}/{max_monthly} ce mois-ci). "
                f"Veuillez patienter le mois prochain ou passer à la formule supérieure."
            )
            return False, msg

    return True, None


def check_members_count_quota(session: Session, org: Optional[Organization]) -> Tuple[bool, Optional[str]]:
    """
    Vérifie si l'organisation n'a pas atteint le nombre maximum de collaborateurs autorisés.
    """
    if not org:
        return True, None

    if _essai_termine(org):
        return False, MESSAGE_ESSAI_TERMINE

    plan = plan_effectif(org)
    max_members = plan.get("max_members")

    if max_members is not None:
        current_count = session.execute(
            select(func.count(Membership.id)).where(Membership.org_id == org.id)
        ).scalar() or 0

        if current_count >= max_members:
            msg = (
                f"Nombre maximal de collaborateurs atteint pour la formule « {plan['name']} » ({current_count}/{max_members}). "
                f"Veuillez passer à la formule supérieure pour autoriser des collaborateurs supplémentaires."
            )
            return False, msg

    return True, None


def can_access_collaborators(role: str, plan_name: str) -> bool:
    """
    Règle d'invisibilité stricte pour l'espace Collaborateurs :
    - Formule Académique : Jamais (404)
    - Rôles simples (engineer, viewer, field_operator) : Jamais (404)
    - Administrateur délégué (admin) : Uniquement si formule Régies & Exploitation
    - Super Administrateur / Owner : Bureau d'Études et Régies
    """
    canonical_plan = normalize_plan_name(plan_name)
    if canonical_plan == "education":
        return False

    norm_role = (role or "").strip().lower()
    if norm_role in ("super_admin", "owner"):
        return True
    if norm_role == "admin" and canonical_plan == "exploitation":
        return True
    return False


def get_assignable_roles(actor_role: str, plan_name: str) -> List[Tuple[str, str]]:
    """
    Retourne la liste des rôles sélectionnables selon l'acteur et le plan.
    """
    canonical_plan = normalize_plan_name(plan_name)
    norm_role = (actor_role or "").strip().lower()

    if canonical_plan == "exploitation" and norm_role in ("super_admin", "owner"):
        return [
            ("engineer", "Ingénieur Hydraulique"),
            ("viewer", "Observateur / Décideur"),
            ("field_operator", "Opérateur de Terrain (ITV / Curage)"),
            ("admin", "Administrateur Délégué"),
        ]

    if canonical_plan == "exploitation" and norm_role == "admin":
        return [
            ("engineer", "Ingénieur Hydraulique"),
            ("viewer", "Observateur / Décideur"),
            ("field_operator", "Opérateur de Terrain (ITV / Curage)"),
        ]

    if canonical_plan == "bet" and norm_role in ("super_admin", "owner"):
        return [
            ("engineer", "Ingénieur Hydraulique"),
            ("viewer", "Observateur / Décideur"),
        ]

    return []


def get_simulation_timeout_seconds(org: Optional[Organization]) -> int:
    """
    LOT P1-41 — délai maximal de calcul par plan (secondes), borné par
    la limite dure Celery (task_time_limit = 1800 s) côté worker.
    """
    plan = plan_effectif(org) if org else {}
    minutes = plan.get("max_simulation_minutes", 25)
    return int(minutes) * 60

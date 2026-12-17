"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-27
Date de modification : 2026-12-11 (P0-18 : export/suppression compte)
Objet : Profil utilisateur, changement de mot de passe, endpoint /me et gestion
        des cles API (extrait de routes/auth.py)
================================================================================
"""

import logging
from datetime import UTC, datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from api.core.auth import generate_api_key
from api.core.quotas import (
    get_organization_features,
    get_trial_status,
)
from api.core.security import TenantContext, get_tenant_context, require_role
from api.database import get_db
from api.models import ApiKey, AuditLog, Membership, Organization, User
from api.models_simulation import Incident, Inspection
from api.schemas_auth import (
    ApiKeyCreatedResponse,
    ApiKeyCreateRequest,
    ApiKeySummary,
    OrgSummary,
    UserMeResponse,
    UserSummary,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentification & Multi-Tenant"])


class ProfileUpdateRequest(BaseModel):
    full_name: str


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


class AccountDeletionRequest(BaseModel):
    current_password: str


def _identifiants_personnels(user: User) -> List[str]:
    """Valeurs sous lesquelles l'utilisateur peut apparaître dans les fiches terrain."""
    return [v for v in (user.id, user.email, user.full_name) if v]


@router.get("/me/export")
def export_personal_data(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Export des données personnelles de l'utilisateur connecté (droit d'accès,
    P0-18). Retourne un JSON structuré : profil, adhésions, clés API (métadonnées
    uniquement), journaux d'audit et fiches terrain rattachées au compte.
    """
    user = ctx.user
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié.")

    memberships = []
    for m in user.memberships:
        org_rel = db.execute(
            select(Organization).where(Organization.id == m.org_id)
        ).scalar_one_or_none()
        memberships.append({
            "org_id": m.org_id,
            "org_name": org_rel.name if org_rel else None,
            "role": m.role,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        })

    api_keys = db.execute(
        select(ApiKey).where(ApiKey.user_id == user.id)
    ).scalars().all()

    audit_logs = db.execute(
        select(AuditLog).where(AuditLog.user_id == user.id)
        .order_by(AuditLog.created_at.desc()).limit(1000)
    ).scalars().all()

    identifiants = _identifiants_personnels(user)
    inspections = db.execute(
        select(Inspection).where(Inspection.inspecteur.in_(identifiants))
        .order_by(Inspection.date_inspection.desc()).limit(1000)
    ).scalars().all()
    incidents = db.execute(
        select(Incident).where(Incident.signale_par.in_(identifiants))
        .order_by(Incident.date_signalement.desc()).limit(1000)
    ).scalars().all()

    return {
        "export_generated_at": datetime.now(UTC).isoformat(),
        "profile": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "locale": user.locale,
            "is_superadmin": user.is_superadmin,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "email_verified": user.email_verified,
        },
        "memberships": memberships,
        "api_keys": [
            {
                "id": k.id,
                "label": k.label,
                "prefix": k.prefix,
                "scopes": k.scopes,
                "created_at": k.created_at.isoformat() if k.created_at else None,
                "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            }
            for k in api_keys
        ],
        "audit_logs": [
            {
                "action": a.action,
                "target_type": a.target_type,
                "target_id": a.target_id,
                "ip_address": a.ip_address,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in audit_logs
        ],
        "field_records": {
            "inspections": [i.to_dict() for i in inspections],
            "incidents": [i.to_dict() for i in incidents],
        },
        "note": (
            "Les données des organisations (réseaux, simulations, projets) "
            "appartiennent à l'organisation en tant que responsable de "
            "traitement et ne sont pas couvertes par cet export personnel."
        ),
    }


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(
    payload: AccountDeletionRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Suppression définitive du compte utilisateur (droit à l'effacement, P0-18).

    - Mot de passe actuel requis ;
    - refusé si l'utilisateur est le dernier « owner » d'une organisation
      (transfert de propriété ou suppression de l'organisation préalables) ;
    - anonymisation des journaux d'audit (user_id → NULL, conservés pour la
      sécurité de l'organisation) et des fiches terrain (identité remplacée
      par « [compte supprimé] ») ;
    - suppression des adhésions et des clés API personnelles.
    """
    user = ctx.user
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié.")

    from api.core.auth import verify_password
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(
            status_code=400,
            detail="Le mot de passe actuel renseigné est incorrect.")

    # Garde-fou : dernier owner d'une organisation
    for m in user.memberships:
        if m.role != "owner":
            continue
        autres_owners = db.execute(
            select(Membership).where(
                Membership.org_id == m.org_id,
                Membership.role == "owner",
                Membership.user_id != user.id,
                Membership.invitation_en_attente.is_(False),
            )
        ).scalars().all()
        if not autres_owners:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Vous êtes le dernier propriétaire de l'organisation "
                    "« %s ». Transférez la propriété ou supprimez "
                    "l'organisation avant de supprimer votre compte."
                ) % (ctx.org.name if ctx.org and ctx.org.id == m.org_id else m.org_id),
            )

    identifiants = _identifiants_personnels(user)

    # Anonymisation des journaux d'audit (conservés pour sécurité, P0-18)
    org_ids = [m.org_id for m in user.memberships]
    db.execute(
        update(AuditLog).where(AuditLog.user_id == user.id)
        .values(user_id=None)
    )
    # P2-23 — user_id est couvert par l'empreinte : recalculer la chaîne
    # des organisations touchées pour conserver l'intégrité vérifiable.
    from api.services.audit_chain import rechainera_org
    for org_id in set(org_ids):
        rechainera_org(db, org_id)

    # Anonymisation des fiches terrain rattachées au compte
    if identifiants:
        for model, colonne in ((Inspection, Inspection.inspecteur),
                                (Incident, Incident.signale_par)):
            db.execute(
                update(model).where(colonne.in_(identifiants))
                .values(**{colonne.key: "[compte supprimé]"})
            )

    # Clés API personnelles : détachées puis supprimées avec l'utilisateur
    db.execute(
        update(ApiKey).where(ApiKey.user_id == user.id)
        .values(user_id=None)
    )

    # Journal de suppression : tracé sans identifiant direct (RGPD, P0-18)
    from api.services.audit_chain import chainer_entree_audit
    chainer_entree_audit(db, AuditLog(
        org_id=org_ids[0] if org_ids else "",
        user_id=None,
        action="user.account_deleted",
        details={"deleted_user_id": user.id, "nb_orgs": len(org_ids)},
    ))

    db.delete(user)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/profile")
def update_user_profile(
    payload: ProfileUpdateRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Met à jour les informations du profil utilisateur connecté."""
    user = ctx.user
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié.")
    if not payload.full_name or not payload.full_name.strip():
        raise HTTPException(status_code=400, detail="Le nom complet ne peut pas être vide.")
    user.full_name = payload.full_name.strip()
    db.commit()
    db.refresh(user)
    return {
        "status": "ok",
        "message": "Profil mis à jour avec succès.",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name
        }
    }


@router.post("/change-password")
def change_user_password(
    payload: PasswordChangeRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Permet à l'utilisateur de modifier son mot de passe de connexion."""
    user = ctx.user
    if not user:
        raise HTTPException(status_code=401, detail="Non authentifié.")
    from api.core.auth import hash_password, validate_password_strength, verify_password
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(status_code=400, detail="Le mot de passe actuel renseigné est incorrect.")
    try:
        validate_password_strength(payload.new_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    user.password_hash = hash_password(payload.new_password)
    # P0-08 : révoque les refresh tokens émis avant ce changement
    user.password_changed_at = datetime.now(UTC)
    # P0-21 : le mot de passe provisoire est remplacé, l'accès est rétabli
    user.mot_de_passe_provisoire = False
    db.commit()
    return {"status": "ok", "message": "Votre mot de passe a été modifié avec succès."}


@router.get("/me", response_model=UserMeResponse)
def get_current_user_profile(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Retourne le profil de l'utilisateur connecté, son organisation active,
    la liste de ses adhésions et l'ensemble de ses droits métier SaaS.
    """
    user = ctx.user
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Opération non supportée via clé d'API machine.",
        )

    # Rafraîchir les adhésions
    user_memberships = []
    invitations = []  # P0-21 : invitations en attente, sans accès
    for m in user.memberships:
        org_rel = db.execute(select(Organization).where(Organization.id == m.org_id)).scalar_one_or_none()
        entree = {
            "org_id": m.org_id,
            "org_name": org_rel.name if org_rel else "Inconnue",
            "org_slug": org_rel.slug if org_rel else "",
            "role": m.role,
            "billing_plan": org_rel.billing_plan if org_rel else "demo",
        }
        (invitations if m.invitation_en_attente else user_memberships).append(entree)

    features = get_organization_features(ctx.org)
    trial_status = get_trial_status(ctx.org)

    return UserMeResponse(
        user=UserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_superadmin=user.is_superadmin,
            email_verified=user.email_verified,
            mot_de_passe_provisoire=bool(user.mot_de_passe_provisoire),
        ),
        active_organization=OrgSummary(
            id=ctx.org.id,
            name=ctx.org.name,
            slug=ctx.org.slug,
            billing_plan=ctx.org.billing_plan,
            billing_status=ctx.org.billing_status,
            org_type=ctx.org.org_type,
            role=ctx.role,
        ),
        memberships=user_memberships,
        invitations_en_attente=invitations,
        features=features,
        trial_status=trial_status,
    )


# ============================================================
# CLÉS D'API MACHINE-TO-MACHINE (M2M)
# ============================================================

@router.get("/api-keys", response_model=List[ApiKeySummary])
def list_api_keys(
    ctx: TenantContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """
    Liste les clés d'API créées pour l'organisation active (réservé admin et owner).
    """
    keys = db.execute(
        select(ApiKey).where(ApiKey.org_id == ctx.org.id).order_by(ApiKey.created_at.desc())
    ).scalars().all()

    return [
        ApiKeySummary(
            id=k.id,
            label=k.label,
            prefix=k.prefix,
            scopes=k.scopes.split(",") if isinstance(k.scopes, str) else k.scopes,
            created_at=k.created_at,
            last_used_at=k.last_used_at,
        )
        for k in keys
    ]


@router.post("/api-keys", response_model=ApiKeyCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_new_api_key(
    payload: ApiKeyCreateRequest,
    ctx: TenantContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """
    Génère une nouvelle clé d'API Machine-to-Machine pour l'organisation active.
    Attention : la valeur secrète n'est transmise qu'une seule fois dans la réponse !
    """
    raw_key, prefix, key_hash = generate_api_key("sp_live")

    new_key = ApiKey(
        org_id=ctx.org.id,
        user_id=ctx.user.id if ctx.user else None,
        label=payload.label.strip(),
        prefix=prefix,
        key_hash=key_hash,
        scopes=",".join(payload.scopes) if isinstance(payload.scopes, list) else payload.scopes,
    )
    db.add(new_key)
    db.commit()
    db.refresh(new_key)

    scopes_list = new_key.scopes.split(",") if isinstance(new_key.scopes, str) else new_key.scopes

    return ApiKeyCreatedResponse(
        id=new_key.id,
        label=new_key.label,
        prefix=new_key.prefix,
        scopes=scopes_list,
        created_at=new_key.created_at,
        last_used_at=new_key.last_used_at,
        key=raw_key,
    )


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_key(
    key_id: str,
    ctx: TenantContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """
    Révoque et supprime définitivement une clé d'API de l'organisation active.
    """
    key = db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.org_id == ctx.org.id)
    ).scalar_one_or_none()

    if not key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clé d'API introuvable.",
        )

    db.delete(key)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

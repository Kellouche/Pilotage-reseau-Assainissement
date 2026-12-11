"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-11
Objet : Gestion multi-tenant des organisations et espaces de travail.
        P0-21 : plus de mot de passe par défaut (mot de passe provisoire
        aléatoire, changement imposé), invitation d'un compte existant sans
        accès avant acceptation, pas d'attribution d'un rôle supérieur au sien.
================================================================================
"""

import logging
import secrets
import string
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.core.auth import hash_password, validate_password_strength
from api.core.quotas import check_members_count_quota
from api.core.security import ROLE_HIERARCHY, TenantContext, require_role
from api.crud import log_audit
from api.database import get_db
from api.models import Membership, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/organization", tags=["Gestion d'Organisation & Équipe"])

# Rôles attribuables au sein d'une organisation (super_admin est un statut plateforme).
ROLES_ORGANISATION = ("owner", "admin", "engineer", "field_operator", "viewer")


# ============================================================
# SCHÉMAS
# ============================================================

class MemberSummary(BaseModel):
    user_id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    joined_at: datetime
    statut: str = "actif"  # « actif » ou « invitation_en_attente » (P0-21)
    # Renseigné une seule fois, à la création d'un compte sans mot de passe fourni.
    mot_de_passe_temporaire: Optional[str] = None


class AddMemberRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2)
    role: str = Field("engineer", description="owner, admin, engineer, field_operator, viewer")
    temp_password: Optional[str] = Field(None, min_length=8)


class UpdateRoleRequest(BaseModel):
    role: str = Field(..., description="owner, admin, engineer, field_operator, viewer")


# ============================================================
# OUTILS
# ============================================================

def _verifier_role_attribuable(ctx: TenantContext, role: str) -> str:
    """422 si le rôle n'existe pas ; 403 s'il dépasse le rôle de l'acteur."""
    role = (role or "").strip().lower()
    if role not in ROLES_ORGANISATION:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Rôle inconnu. Rôles possibles : {', '.join(ROLES_ORGANISATION)}.",
        )
    if ROLE_HIERARCHY[role] > ROLE_HIERARCHY.get(ctx.role, 0):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Vous ne pouvez attribuer qu'un rôle inférieur ou égal au vôtre.",
        )
    return role


def generer_mot_de_passe_provisoire(longueur: int = 16) -> str:
    """Mot de passe aléatoire (module `secrets`) conforme à la politique."""
    alphabet = string.ascii_letters + string.digits + "!@#$%&*?"
    for _ in range(100):
        candidat = "".join(secrets.choice(alphabet) for _ in range(longueur))
        try:
            validate_password_strength(candidat)
            return candidat
        except ValueError:
            continue
    raise RuntimeError("Génération du mot de passe provisoire impossible.")


def _resume_membre(user: User, m: Membership, mot_de_passe: Optional[str] = None) -> MemberSummary:
    return MemberSummary(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name or user.email,
        role=m.role,
        is_active=user.is_active,
        joined_at=m.created_at,
        statut="invitation_en_attente" if m.invitation_en_attente else "actif",
        mot_de_passe_temporaire=mot_de_passe,
    )


# ============================================================
# ENDPOINTS
# ============================================================

@router.get("/collaborators", response_model=List[MemberSummary])
def list_collaborators(
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db),
):
    """Liste les membres et invitations de l'organisation active (isolation stricte par org_id)."""
    memberships = db.execute(
        select(Membership)
        .where(Membership.org_id == ctx.org_id)
        .order_by(Membership.created_at)
    ).scalars().all()

    results = []
    for m in memberships:
        user = db.get(User, m.user_id)
        if user:
            results.append(_resume_membre(user, m))
    return results


@router.post("/collaborators", response_model=MemberSummary, status_code=status.HTTP_201_CREATED)
def add_collaborator(
    payload: AddMemberRequest,
    ctx: TenantContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """
    Ajoute un collaborateur à l'organisation (P0-21).

    - Nouveau compte : mot de passe provisoire (aléatoire s'il n'est pas fourni,
      renvoyé une seule fois), à changer avant tout accès aux données.
    - Compte existant : invitation en attente, sans aucun accès avant acceptation
      par l'intéressé. L'inscription publique révélant déjà l'existence d'un
      e-mail, le statut renvoyé à l'administrateur n'ajoute pas de fuite.
    - Rôle inconnu : 422 ; rôle supérieur à celui de l'acteur : 403.
    """
    role = _verifier_role_attribuable(ctx, payload.role)

    can_add, err_msg = check_members_count_quota(db, ctx.org)
    if not can_add:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=err_msg or "Plafond de membres atteint pour cette organisation.",
        )

    clean_email = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()

    mot_de_passe_affiche = None
    invitation_en_attente = user is not None
    if user is None:
        mot_de_passe = payload.temp_password or generer_mot_de_passe_provisoire()
        try:
            validate_password_strength(mot_de_passe)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if not payload.temp_password:
            mot_de_passe_affiche = mot_de_passe
        user = User(
            email=clean_email,
            password_hash=hash_password(mot_de_passe),
            full_name=payload.full_name.strip(),
            is_active=True,
            email_verified=True,
            mot_de_passe_provisoire=True,
        )
        db.add(user)
        db.flush()

    existing_mem = db.execute(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.org_id == ctx.org_id,
        )
    ).scalar_one_or_none()
    if existing_mem:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cet utilisateur est déjà membre de votre organisation ou y est déjà invité.",
        )

    membership = Membership(
        user_id=user.id,
        org_id=ctx.org_id,
        role=role,
        invitation_en_attente=invitation_en_attente,
    )
    db.add(membership)
    db.commit()
    db.refresh(membership)

    log_audit(
        db=db,
        action="organization.collaborator.invite" if invitation_en_attente else "organization.collaborator.create",
        org_id=ctx.org_id,
        user_id=getattr(ctx.user, "id", None),
        target_type="user",
        target_id=user.id,
        details={"role": role},
    )
    return _resume_membre(user, membership, mot_de_passe_affiche)


@router.delete("/collaborators/{user_id}")
def remove_collaborator(
    user_id: str,
    ctx: TenantContext = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """
    Révoque un collaborateur (ou annule une invitation).
    Empêche le dernier gestionnaire de se révoquer et un administrateur de
    révoquer un membre de rang supérieur (P0-21).
    """
    if ctx.user and ctx.user.id == user_id:
        other_admins = db.execute(
            select(func.count(Membership.id)).where(
                Membership.org_id == ctx.org_id,
                Membership.user_id != user_id,
                Membership.role.in_(["owner", "admin"]),
                Membership.invitation_en_attente.is_(False),
            )
        ).scalar() or 0
        if other_admins == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Vous ne pouvez pas révoquer votre propre accès tant qu'aucun autre administrateur n'est désigné.",
            )

    membership = db.execute(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.org_id == ctx.org_id,
        )
    ).scalar_one_or_none()

    if not membership:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membre introuvable.")
    if ROLE_HIERARCHY.get(membership.role, 0) > ROLE_HIERARCHY.get(ctx.role, 0):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Vous ne pouvez pas révoquer un membre de rang supérieur au vôtre.",
        )

    db.delete(membership)
    db.commit()
    return {"status": "ok", "message": "Collaborateur révoqué avec succès."}


def _invitation_de_l_appelant(db: Session, ctx: TenantContext, org_id: str) -> Membership:
    """Invitation en attente de l'utilisateur courant pour `org_id`, sinon 404."""
    invitation = None
    if ctx.user is not None:
        invitation = db.execute(
            select(Membership).where(
                Membership.user_id == ctx.user.id,
                Membership.org_id == org_id,
                Membership.invitation_en_attente.is_(True),
            )
        ).scalar_one_or_none()
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation introuvable.")
    return invitation


@router.post("/invitations/{org_id}/accepter")
def accepter_invitation(
    org_id: str,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    """L'utilisateur invité accepte de rejoindre l'organisation `org_id` (P0-21)."""
    invitation = _invitation_de_l_appelant(db, ctx, org_id)
    invitation.invitation_en_attente = False
    db.commit()
    log_audit(db=db, action="organization.invitation.accept", org_id=org_id,
              user_id=ctx.user.id, target_type="user", target_id=ctx.user.id,
              details={"role": invitation.role})
    return {"status": "ok", "org_id": org_id, "role": invitation.role}


@router.post("/invitations/{org_id}/refuser")
def refuser_invitation(
    org_id: str,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    """L'utilisateur invité décline l'invitation : l'adhésion en attente est supprimée."""
    invitation = _invitation_de_l_appelant(db, ctx, org_id)
    db.delete(invitation)
    db.commit()
    log_audit(db=db, action="organization.invitation.refuse", org_id=org_id,
              user_id=ctx.user.id, target_type="user", target_id=ctx.user.id)
    return {"status": "ok", "org_id": org_id}

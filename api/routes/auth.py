"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-10
Objet : Endpoints d'authentification JWT, inscription, connexion et sessions
================================================================================
"""

import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Optional, Tuple

from config.settings import env
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.core.auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
    check_user_credentials,
    code_verification_valide,
    create_access_token,
    create_refresh_token,
    create_user_with_org,
    decode_token,
    hacher_code_verification,
    is_academic_email,
)
from api.core.mailer import send_activation_email
from api.core.quotas import (
    normalize_plan_name,
)
from api.database import get_db
from api.models import AuditLog, Organization, User
from api.schemas_auth import (
    LoginRequest,
    OrgSummary,
    RefreshTokenRequest,
    RegisterRequest,
    ResendCodeRequest,
    TokenResponse,
    UserSummary,
    VerifyCodeRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentification & Multi-Tenant"])

# ---------------------------------------------------------------------------
# P0-05 / P1-44 — limitation de /resend-code : 1 demande / minute et 5 / heure
# par adresse e-mail, sur fenêtre glissante PARTAGÉE (Redis, repli mémoire)
# — compteur identique pour tous les workers uvicorn.
# ---------------------------------------------------------------------------
_RESEND_MIN_INTERVALLE_S = 60.0
_RESEND_MAX_PAR_HEURE = 5
_RESEND_FENETRE_S = 3600.0
from api.core.rate_limit import get_limiter as _get_limiter

_RESEND_MIN = _get_limiter("resend_min", max_hits=1, window_s=_RESEND_MIN_INTERVALLE_S)
_RESEND_HEURE = _get_limiter("resend_h", max_hits=_RESEND_MAX_PAR_HEURE, window_s=_RESEND_FENETRE_S)

# P0-04 — anti force-brute sur /login : 5 ÉCHECS par couple (email, IP) puis
# blocage 15 min. Seuls les échecs consomment le quota (un succès le remet à
# zéro). Compteur partagé Redis entre workers, repli mémoire en dev/tests.
_LOGIN_MAX_ECHECS = 5
_LOGIN_FENETRE_S = 900.0
_LOGIN_ECHECS = _get_limiter("login_echecs", max_hits=_LOGIN_MAX_ECHECS,
                             window_s=_LOGIN_FENETRE_S)


def _ip_client(request: Optional[Request]) -> str:
    """IP du client pour la clé anti force-brute (P0-04).

    Respecte `X-Forwarded-For` quand l'app est derrière un reverse proxy
    (Caddy), sinon l'adresse de socket. ``request`` peut être None lors
    d'appels directs en test → valeur neutre.
    """
    if request is None:
        return "inconnue"
    entete = request.headers.get("x-forwarded-for") if request.headers else None
    if entete:
        return entete.split(",")[0].strip() or "inconnue"
    return getattr(getattr(request, "client", None), "host", None) or "inconnue"


def _cle_echecs_login(email: str, ip: str) -> str:
    """Clé de comptage des échecs : couple (e-mail normalisé, IP)."""
    return f"{(email or '').strip().lower()}|{ip}"


def _auditer_echec_login(db: Session, email: str, ip: str, motif: str) -> None:
    """Journalise un échec de connexion dans la chaîne d'audit (P0-04).

    L'e-mail n'est stocké que sous forme d'empreinte SHA-256 (RGPD, P0-18) :
    on conserve de quoi corréler les tentatives sans identifiant direct.
    Ne doit jamais transformer un 401 en 500 : toute erreur est avalée.
    """
    try:
        from api.services.audit_chain import chainer_entree_audit
        empreinte = hashlib.sha256(
            (email or "").strip().lower().encode("utf-8")).hexdigest()
        chainer_entree_audit(db, AuditLog(
            org_id="",
            user_id=None,
            action="auth.login_failed",
            details={"email_sha256": empreinte, "ip": ip, "motif": motif},
        ))
        db.commit()
    except Exception as exc:  # pragma: no cover - l'audit ne bloque pas l'auth
        db.rollback()
        logger.warning("Audit d'échec de connexion impossible : %s", exc)


def _resend_autorise(email: str) -> Tuple[bool, int]:
    """Retourne (autorisé, retry_after_secondes). Enregistre la demande si OK.

    peek+record : un refus (minute OU heure) n'enregistre aucun hit —
    le quota n'est consommé que par une demande réellement servie.
    """
    ok_min, retry_min = _RESEND_MIN.peek(f"min:{email}")
    if not ok_min:
        return False, retry_min
    ok_h, retry_h = _RESEND_HEURE.peek(f"h:{email}")
    if not ok_h:
        return False, retry_h
    _RESEND_MIN.record(f"min:{email}")
    _RESEND_HEURE.record(f"h:{email}")
    return True, 0


def _code_dev_expose() -> bool:
    """Le code d'activation n'est renvoyé en clair qu'hors production (P0-05).

    En production, seul l'e-mail contient le code — sinon la vérification
    serait contournable en lisant la réponse API.
    """
    return env("APP_ENV", "development").strip().lower() != "production"


def _parametres_cookies() -> Tuple[bool, str]:
    """(secure, samesite) — P0-02 : Secure en production, SameSite configurable.

    SameSite=None impose Secure=True (exigence navigateur).
    """
    prod = env("APP_ENV", "development").strip().lower() == "production"
    samesite = env("COOKIE_SAMESITE", "lax").strip().lower()
    if samesite not in ("lax", "strict", "none"):
        samesite = "lax"
    secure = prod or samesite == "none"
    return secure, samesite


def _set_auth_cookies(response: Response, access_token: str, refresh_token: Optional[str] = None):
    """Injecte les cookies de session sécurisés (valides 7 jours)."""
    secure, samesite = _parametres_cookies()
    cookie_max_age = REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600
    response.set_cookie(
        key="access_token",
        value=access_token,
        max_age=cookie_max_age,
        httponly=False,  # Permet la synchronisation avec le JavaScript client
        samesite=samesite,
        secure=secure,
        path="/"
    )
    if refresh_token:
        response.set_cookie(
            key="refresh_token",
            value=refresh_token,
            max_age=cookie_max_age,
            httponly=True,
            samesite=samesite,
            secure=secure,
            path="/"
        )
    # P0-06 — jeton CSRF double-submit : lisible par le JS (httponly=False),
    # renvoyé dans l'en-tête X-CSRF-Token des requêtes mutantes.
    response.set_cookie(
        key="csrf_token",
        value=secrets.token_urlsafe(32),
        max_age=cookie_max_age,
        httponly=False,
        samesite=samesite,
        secure=secure,
        path="/"
    )


def _clear_auth_cookies(response: Response):
    """Supprime les cookies de session."""
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/")
    response.delete_cookie(key="csrf_token", path="/")


@router.get("/check-email")
def check_email(
    email: str = Query(..., description="Adresse email à vérifier"),
    db: Session = Depends(get_db),
):
    """Vérifie si une adresse email est déjà enregistrée en base de données."""
    clean_email = email.strip().lower()
    if not clean_email or "@" not in clean_email:
        return {"exists": False}
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    return {"exists": user is not None}


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Crée un nouvel utilisateur et son organisation locataire (Workspace).
    Attribution automatique du rôle 'owner' sur la nouvelle organisation.
    """
    clean_plan = normalize_plan_name(payload.billing_plan)

    # Règle d'éligibilité stricte pour l'offre éducation
    if clean_plan == "education" and not is_academic_email(payload.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "L'offre Académique & Recherche requiert impérativement une adresse e-mail institutionnelle "
                "universitaire reconnue (.univ.dz, .edu, polytech...). "
                "Pour les adresses professionnelles ou de bureaux d'études, veuillez sélectionner la formule BET ou Démo."
            ),
        )

    code = f"{secrets.randbelow(1000000):06d}"

    try:
        user, org, membership = create_user_with_org(
            session=db,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            org_name=payload.org_name or "",
            role="owner",
            billing_plan=clean_plan,
            org_type=payload.org_type,
            is_active=True,
            email_verified=False,
        )
        user.verification_code = hacher_code_verification(code)
        user.verification_code_expires_at = datetime.now(UTC) + timedelta(minutes=15)
        user.verification_attempts = 0
        db.commit()
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # Expédition de l'email d'activation (réel ou simulé)
    send_activation_email(user.email, code, user.full_name)

    # NOTE DE SÉCURITÉ : Aucun cookie de session ni jeton valide tant que l'email n'est pas activé
    _clear_auth_cookies(response)

    return TokenResponse(
        access_token="",
        refresh_token="",
        expires_in=0,
        user=UserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_superadmin=user.is_superadmin,
            email_verified=user.email_verified,
        ),
        organization=OrgSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            billing_plan=org.billing_plan,
            billing_status=org.billing_status,
            org_type=org.org_type,
            role=membership.role,
        ),
        requires_verification=True,
        dev_code=code if _code_dev_expose() else None,
    )


@router.post("/verify-email", response_model=TokenResponse)
def verify_email_code(
    payload: VerifyCodeRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Vérifie le code d'activation à 6 chiffres reçu par e-mail.
    Active le compte utilisateur et délivre les jetons de session.
    """
    clean_email = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    if not user.email_verified:
        now = datetime.now(UTC)
        if not user.verification_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Aucun code d'activation en cours. Veuillez en demander un nouveau.",
            )
        if not code_verification_valide(user.verification_code, payload.code.strip()):
            # P0-05 : 5 échecs maximum puis invalidation du code
            user.verification_attempts = (user.verification_attempts or 0) + 1
            if user.verification_attempts >= 5:
                user.verification_code = None
                user.verification_code_expires_at = None
                user.verification_attempts = 0
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Trop de tentatives incorrectes : le code a été invalidé. Demandez un nouveau code.",
                )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Code d'activation incorrect. Veuillez vérifier votre boîte de réception.",
            )
        # Note : en sqlite datetime peut être naïf ou conscient, gestion robuste :
        exp = user.verification_code_expires_at
        if exp and exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        if exp and exp < now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ce code d'activation a expiré. Veuillez demander un nouveau code.",
            )

        user.email_verified = True
        user.verification_code = None
        user.verification_code_expires_at = None
        user.verification_attempts = 0
        db.commit()

    # Récupération de l'organisation
    memberships = user.memberships
    if not memberships:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Aucune organisation active rattachée.")
    primary_membership = memberships[0]
    org = db.execute(select(Organization).where(Organization.id == primary_membership.org_id)).scalar_one()

    token_data = {"sub": user.id, "email": user.email, "org_id": org.id, "role": primary_membership.role}
    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)
    _set_auth_cookies(response, access_token, refresh_token)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_superadmin=user.is_superadmin,
            email_verified=user.email_verified,
        ),
        organization=OrgSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            billing_plan=org.billing_plan,
            billing_status=org.billing_status,
            org_type=org.org_type,
            role=primary_membership.role,
        ),
        requires_verification=False,
    )


@router.post("/resend-code")
def resend_verification_code(
    payload: ResendCodeRequest,
    db: Session = Depends(get_db),
):
    """Génère et renvoie un nouveau code d'activation par e-mail."""
    clean_email = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable.")

    if user.email_verified:
        return {"status": "already_verified", "message": "Cette adresse email est déjà validée."}

    autorise, retry_after = _resend_autorise(clean_email)
    if not autorise:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de demandes de code. Veuillez patienter avant de réessayer.",
            headers={"Retry-After": str(retry_after)},
        )

    code = f"{secrets.randbelow(1000000):06d}"
    user.verification_code = hacher_code_verification(code)
    user.verification_code_expires_at = datetime.now(UTC) + timedelta(minutes=15)
    user.verification_attempts = 0
    db.commit()

    send_activation_email(user.email, code, user.full_name)

    return {
        "status": "ok",
        "message": "Un nouveau code d'activation a été envoyé par email.",
        "dev_code": code if _code_dev_expose() else None,
    }


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    request: Request = None,
):
    """
    Authentifie l'utilisateur par e-mail et mot de passe (vérification Argon2id).
    Génère les jetons JWT et configure la session HTTP-Only.
    """
    # P0-04 — anti force-brute : 5 ÉCHECS par couple (e-mail, IP) puis blocage
    # 15 min ; seuls les échecs consomment le quota, un succès le remet à zéro.
    _email_login = (payload.email or "").strip().lower()
    _ip_login = _ip_client(request)
    _cle_login = _cle_echecs_login(_email_login, _ip_login)
    _ok_login, _retry_login = _LOGIN_ECHECS.peek(_cle_login)
    if not _ok_login:
        logger.warning("Connexion bloquée (force-brute) : e-mail=%s ip=%s",
                       _email_login, _ip_login)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives de connexion. Veuillez patienter avant de réessayer.",
            headers={"Retry-After": str(_retry_login)},
        )

    user, auth_status = check_user_credentials(db, payload.email, payload.password)
    if auth_status in ("not_found", "invalid_password"):
        _LOGIN_ECHECS.record(_cle_login)
        _auditer_echec_login(db, _email_login, _ip_login, auth_status)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants incorrects. Veuillez vérifier vos accès ou créer un compte si ce n'est pas déjà fait.",
        )
    if auth_status == "inactive":
        _LOGIN_ECHECS.record(_cle_login)
        _auditer_echec_login(db, _email_login, _ip_login, auth_status)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ce compte utilisateur est inactif ou désactivé.",
        )

    # Authentification réussie : le compteur d'échecs repart de zéro.
    _LOGIN_ECHECS.reset(_cle_login)

    # Récupération de l'adhésion par défaut
    memberships = user.memberships
    if not memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Aucune organisation active rattachée à cet utilisateur.",
        )

    primary_membership = memberships[0]
    org = db.execute(select(Organization).where(Organization.id == primary_membership.org_id)).scalar_one_or_none()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organisation principale introuvable.",
        )

    # SÉCURITÉ : Si l'utilisateur n'a pas validé son email, bloquer tout jeton de session et exiger le code
    if not user.email_verified:
        now = datetime.now(UTC)
        code = f"{secrets.randbelow(1000000):06d}"
        user.verification_code = hacher_code_verification(code)
        user.verification_code_expires_at = now + timedelta(minutes=15)
        user.verification_attempts = 0
        db.commit()
        send_activation_email(user.email, code, user.full_name)

        # Détruire tout cookie résiduel dans le navigateur
        _clear_auth_cookies(response)

        return TokenResponse(
            access_token="",
            refresh_token="",
            expires_in=0,
            user=UserSummary(
                id=user.id,
                email=user.email,
                full_name=user.full_name,
                is_active=user.is_active,
                is_superadmin=user.is_superadmin,
                email_verified=False,
            ),
            organization=OrgSummary(
                id=org.id,
                name=org.name,
                slug=org.slug,
                billing_plan=org.billing_plan,
                billing_status=org.billing_status,
                org_type=org.org_type,
                role=primary_membership.role,
            ),
            requires_verification=True,
            dev_code=code if _code_dev_expose() else None,
        )

    # Utilisateur vérifié : émission des jetons de session et cookies sécurisés
    token_data = {"sub": user.id, "email": user.email, "org_id": org.id, "role": primary_membership.role}
    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)

    _set_auth_cookies(response, access_token, refresh_token)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserSummary(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_superadmin=user.is_superadmin,
            email_verified=True,
        ),
        organization=OrgSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            billing_plan=org.billing_plan,
            billing_status=org.billing_status,
            org_type=org.org_type,
            role=primary_membership.role,
        ),
        requires_verification=False,
        dev_code=None,
    )


@router.post("/refresh")
def refresh_token(
    request: Request,
    response: Response,
    payload: Optional[RefreshTokenRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Renouvelle un jeton d'accès expiré à partir d'un jeton de rafraîchissement valide.
    """
    raw_refresh = None
    if payload and payload.refresh_token:
        raw_refresh = payload.refresh_token
    elif "refresh_token" in request.cookies:
        raw_refresh = request.cookies.get("refresh_token")

    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton de rafraîchissement manquant.",
        )

    decoded = decode_token(raw_refresh)
    if not decoded or decoded.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Jeton de rafraîchissement invalide ou expiré.",
        )

    user_id = decoded.get("sub")
    user = db.execute(select(User).where(User.id == user_id, User.is_active.is_(True))).scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Utilisateur inactif ou introuvable.",
        )

    # P0-08 : révocation des refresh tokens émis avant le dernier
    # changement de mot de passe (comparaison avec le claim iat).
    if user.password_changed_at is not None:
        iat = decoded.get("iat") or 0
        pwd_changed_ts = user.password_changed_at.replace(tzinfo=UTC).timestamp() \
            if user.password_changed_at.tzinfo is None else user.password_changed_at.timestamp()
        if iat and float(iat) < pwd_changed_ts:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session révoquée : le mot de passe a été modifié.",
            )

    # Réémission d'un jeton d'accès court
    new_data = {
        "sub": user.id,
        "email": user.email,
        "org_id": decoded.get("org_id"),
        "role": decoded.get("role", "viewer"),
    }
    new_access_token = create_access_token(new_data)
    _set_auth_cookies(response, new_access_token)

    return {
        "access_token": new_access_token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post("/logout")
def logout(response: Response):
    """Déconnecte l'utilisateur et détruit les cookies de session."""
    _clear_auth_cookies(response)
    return {"status": "ok", "message": "Déconnexion réussie."}



# ── Façade de compatibilité : endpoints profil & clés API déplacés ──────────
# dans api/routes/auth_profile.py (découpage règle des 600 lignes). Les tests
# et imports historiques depuis api.routes.auth continuent de fonctionner.
from api.routes.auth_profile import (  # noqa: E402,F401
    change_user_password,
    create_new_api_key,
    get_current_user_profile,
    list_api_keys,
    revoke_api_key,
    update_user_profile,
)

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-13
Objet : Logique d'authentification, hachage de mots de passe et gestion des tokens
================================================================================
"""

import hashlib
import hmac
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Dict, Optional, Tuple

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from config.settings import env, is_test_runtime, settings
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models import ApiKey, Membership, Organization, Project, User

logger = logging.getLogger(__name__)

# Détection de l'environnement de test pour accélérer Argon2id (P1-67 :
# APP_ENV=test via Settings — plus d'introspection pytest dans le code).
_is_test = is_test_runtime()

# Hasher Argon2id configuré selon la RFC 9106 (profil recommandé)
_ph = PasswordHasher(
    time_cost=1 if _is_test else 2,
    memory_cost=2048 if _is_test else 19456,  # 2 Mio en test, 19 Mio en production
    parallelism=1,
    hash_len=32,
    salt_len=16,
)

# Configuration JWT — P0-01 : aucun secret par défaut codé en dur.
# Production : JWT_SECRET_KEY obligatoire (>= 32 caractères), sinon échec
# au démarrage. Hors production : secret éphémère aléatoire (les sessions
# sont invalidées à chaque redémarrage — comportement voulu).
# Lecture dynamique (env) : le secret peut être rechargé par importlib.reload
# dans les tests et fournie via JWT_SECRET_KEY_FILE en production (.env est
# déjà injecté dans os.environ par load_dotenv au démarrage).
_APP_ENV = env("APP_ENV", "development").strip().lower()
_JWT_SECRET = env("JWT_SECRET_KEY", "").strip()
if _JWT_SECRET:
    if len(_JWT_SECRET) < 32:
        raise RuntimeError(
            "[P0-01] JWT_SECRET_KEY trop court : 32 caractères minimum requis."
        )
    JWT_SECRET_KEY = _JWT_SECRET
elif _APP_ENV == "production":
    raise RuntimeError(
        "[P0-01] JWT_SECRET_KEY absent : obligatoire en production "
        "(générer avec `openssl rand -hex 32`)."
    )
else:
    JWT_SECRET_KEY = secrets.token_urlsafe(48)
    logger.warning(
        "[P0-01] JWT_SECRET_KEY absent : secret éphémère généré (%s) — "
        "les sessions seront invalidées à chaque redémarrage.",
        _APP_ENV,
    )
JWT_ALGORITHM = "HS256"
# P0-08 : durées de session configurables par environnement
ACCESS_TOKEN_EXPIRE_MINUTES = settings.jwt_access_token_ttl_minutes
REFRESH_TOKEN_EXPIRE_DAYS = settings.jwt_refresh_token_ttl_days

# P0-08 : politique de mots de passe — longueur minimale configurable
# (défaut 10) et refus des mots de passe courants.
PASSWORD_MIN_LENGTH = settings.password_min_length

COMMON_PASSWORDS = frozenset({
    "12345678", "123456789", "1234567890", "password", "password1", "password12",
    "password123", "passw0rd", "p@ssw0rd", "azerty123", "azertyuiop", "qwerty123",
    "qwertyuiop", "letmein", "welcome1", "admin1234", "iloveyou", "dragon123",
    "monkey123", "shadow123", "master123", "hello1234", "freedom1", "whatever1",
    "trustno1", "starwars", "football", "baseball", "sunshine1", "princess1",
    "motdepasse", "motdepasse1", "soleil123", "algerie123", "dz12345678",
    "assainissement", "swmm2026", "drainpilot", "swmm_password",
})


def validate_password_strength(password: str) -> None:
    """Applique la politique P0-08. Leve ValueError si le mot de passe est refusé."""
    if not password or len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Le mot de passe doit comporter au moins {PASSWORD_MIN_LENGTH} caractères."
        )
    if password.strip().lower() in COMMON_PASSWORDS:
        raise ValueError(
            "Ce mot de passe est trop courant : choisissez-en un plus robuste."
        )


def hash_password(password: str) -> str:
    """Hache un mot de passe en clair avec Argon2id."""
    if not password:
        raise ValueError("Le mot de passe ne peut pas être vide.")
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Vérifie un mot de passe en clair contre son empreinte Argon2id."""
    if not password_hash or not password:
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Indique si l'empreinte nécessite une mise à jour selon les paramètres actuels."""
    try:
        return _ph.check_needs_rehash(password_hash)
    except Exception:
        return True


def slugify(text: str) -> str:
    """Génère un slug URL-safe propre à partir d'un nom d'organisation."""
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_-]+', '-', text)
    slug = text.strip('-')
    return slug or f"org-{secrets.token_hex(4)}"


def is_academic_email(email: str) -> bool:
    """
    Vérifie si une adresse e-mail appartient à un domaine académique ou universitaire reconnu.
    Interdit formellement les webmails grand public pour l'offre éducation.
    """
    if not email or "@" not in email:
        return False
    domain = email.strip().lower().split("@")[1]

    generic_domains = (
        "gmail.com", "yahoo.com", "yahoo.fr", "hotmail.com", "hotmail.fr",
        "outlook.com", "outlook.fr", "live.com", "live.fr", "icloud.com",
        "proton.me", "protonmail.com", "yandex.com", "mail.ru", "gmx.com",
        "zoho.com", "aol.com", "free.fr", "orange.fr", "sfr.fr"
    )
    if domain in generic_domains:
        return False

    academic_extensions = (
        ".edu", ".edu.dz", ".ac.dz", ".univ.dz", ".ac.uk", ".edu.fr",
        ".ac.fr", ".edu.ma", ".edu.tn"
    )
    if any(domain.endswith(ext) for ext in academic_extensions):
        return True

    academic_keywords = (
        "univ-", "univ.", "ens-", "ens.", "esi-", "esi.", "polytech", "usthb", "enp-", "enp.",
        "cerist", "cder", "recherche", "algeria-edu"
    )
    return any(kw in domain for kw in academic_keywords)


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Génère un jeton JWT d'accès court (60 min par défaut)."""
    to_encode = data.copy()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now, "type": "access"})
    return jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def create_refresh_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Génère un jeton JWT de rafraîchissement long (30 jours par défaut)."""
    to_encode = data.copy()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS))
    to_encode.update({"exp": expire, "iat": now, "type": "refresh"})
    return jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def hacher_code_verification(code: str) -> str:
    """Empreinte HMAC-SHA256 du code d'activation (P0-05).

    Le code n'est jamais stocké en clair : la clé dérive du secret JWT,
    donc non pré-calculable hors serveur. `verification_code` conserve
    l'empreinte (64 car.).
    """
    return hmac.new(
        JWT_SECRET_KEY.encode("utf-8"),
        code.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def code_verification_valide(code_stocke: Optional[str], code_saisi: str) -> bool:
    """Comparaison à temps constant entre l'empreinte stockée et le code saisi."""
    if not code_stocke or not code_saisi:
        return False
    return hmac.compare_digest(code_stocke, hacher_code_verification(code_saisi))


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    """Décode et valide la signature et l'expiration d'un jeton JWT."""
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.PyJWTError as e:
        logger.warning(f"Jeton JWT invalide ou expiré : {e}")
        return None


def generate_api_key(prefix_label: str = "sp_live") -> Tuple[str, str, str]:
    """
    Génère une clé d'API machine-to-machine.
    Retourne (full_key, prefix, key_hash).
    """
    token = secrets.token_urlsafe(32).replace('-', '').replace('_', '')[:32]
    full_key = f"{prefix_label}_{token}"
    prefix = full_key[:16]
    key_hash = hash_api_key(full_key)
    return full_key, prefix, key_hash


def hash_api_key(raw_key: str) -> str:
    """Calcule l'empreinte SHA-256 d'une clé d'API pour stockage sécurisé."""
    return hashlib.sha256(raw_key.strip().encode('utf-8')).hexdigest()


def authenticate_api_key(session: Session, raw_key: str) -> Optional[Tuple[ApiKey, Organization]]:
    """Authentifie une clé d'API brute et retourne l'entité ApiKey et son Organisation."""
    if not raw_key or not raw_key.startswith("sp_live_"):
        return None
    key_hash = hash_api_key(raw_key)
    stmt = (
        select(ApiKey, Organization)
        .join(Organization, ApiKey.org_id == Organization.id)
        .where(ApiKey.key_hash == key_hash, Organization.is_active.is_(True))
    )
    result = session.execute(stmt).first()
    if not result:
        return None
    api_key, org = result
    api_key.last_used_at = datetime.now(UTC)
    session.commit()
    return api_key, org


def create_user_with_org(
    session: Session,
    email: str,
    password: str,
    full_name: str = "",
    org_name: str = "",
    org_slug: Optional[str] = None,
    role: str = "owner",
    billing_plan: str = "demo",
    org_type: str = "bet",
    is_active: bool = True,
    email_verified: bool = True,
    is_superadmin: bool = False,
) -> Tuple[User, Organization, Membership]:
    """
    Crée atomiquement un nouvel utilisateur, son organisation et son adhésion (Membership).
    """
    email_clean = email.strip().lower()
    if not email_clean or "@" not in email_clean:
        raise ValueError("Adresse email invalide.")

    # Vérification d'unicité email
    existing = session.execute(select(User).where(User.email == email_clean)).scalar_one_or_none()
    if existing:
        raise ValueError(f"Un compte existe déjà pour l'adresse {email_clean}.")

    # Nom d'organisation par défaut
    if not org_name:
        org_name = f"Workspace {full_name or email_clean.split('@')[0]}"

    slug_base = slugify(org_slug or org_name)
    slug_candidate = slug_base
    counter = 1
    while session.execute(select(Organization).where(Organization.slug == slug_candidate)).scalar_one_or_none():
        slug_candidate = f"{slug_base}-{counter}"
        counter += 1

    # Deux inscriptions simultanées peuvent choisir le même slug libre (lecture
    # puis écriture non atomiques) : l'insertion se fait dans un savepoint et,
    # en cas de collision sur la contrainte d'unicité, on retente avec un
    # suffixe aléatoire au lieu de renvoyer une erreur 500.
    org = None
    for tentative in range(5):
        candidat = slug_candidate if tentative == 0 else f"{slug_base}-{secrets.token_hex(3)}"
        org = Organization(
            name=org_name,
            slug=candidat,
            billing_plan=billing_plan,
            org_type=org_type or "bet",
        )
        try:
            with session.begin_nested():
                session.add(org)
                session.flush()
            break
        except IntegrityError:
            logger.info("Slug d'organisation déjà pris (%s), nouvel essai", candidat)
    else:
        raise ValueError("Impossible d'attribuer un identifiant d'organisation unique, réessayez.")

    # P0-08 : politique de mot de passe avant hachage
    validate_password_strength(password)
    pwd_hash = hash_password(password)
    user = User(
        email=email_clean,
        password_hash=pwd_hash,
        full_name=full_name.strip(),
        is_active=is_active,
        email_verified=email_verified,
        is_superadmin=is_superadmin,
    )
    session.add(user)
    session.flush()

    membership = Membership(
        org_id=org.id,
        user_id=user.id,
        role=role,
    )
    session.add(membership)

    # Provisioning automatique du projet initial hermétique propre à l'organisation
    initial_project = Project(
        org_id=org.id,
        name="Réseau Pilote - Démonstration",
        description="Espace d'ingénierie et modèle initial préconfiguré pour votre organisation.",
    )
    session.add(initial_project)
    session.commit()

    # P6-07 : en mode Démo, le projet initial reçoit le réseau d'exemple.
    if settings.est_mode_demo:
        from api.services.projet_exemple_service import attacher_reseau_exemple
        attacher_reseau_exemple(session, initial_project, user.id)

    logger.info("Utilisateur créé : id=%s email=%s org_id=%s slug=%s role=%s", user.id, user.email, org.id, org.slug, role)
    return user, org, membership


def check_user_credentials(session: Session, email: str, password: str) -> Tuple[Optional[User], str]:
    """
    Vérifie les identifiants d'un utilisateur.
    Retourne (user, status) où status vaut :
    - 'ok' : connexion réussie
    - 'not_found' : utilisateur inexistant
    - 'invalid_password' : mot de passe incorrect
    - 'inactive' : compte désactivé
    """
    email_clean = email.strip().lower()
    user = session.execute(select(User).where(User.email == email_clean)).scalar_one_or_none()
    if not user:
        return None, "not_found"

    if not user.is_active:
        return None, "inactive"

    if not verify_password(user.password_hash, password):
        return None, "invalid_password"

    # Mise à niveau transparente de l'empreinte Argon2 si les paramètres ont évolué
    if needs_rehash(user.password_hash):
        try:
            user.password_hash = hash_password(password)
            session.commit()
        except Exception as e:
            logger.warning(f"Échec de mise à jour de l'empreinte Argon2 : {e}")

    return user, "ok"

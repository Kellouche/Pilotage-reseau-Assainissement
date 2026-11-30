"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Premier démarrage guidé — super-admin, bucket S3, données de démo.
        Idempotent : rejouable sans effet de bord.
================================================================================
"""

import os
import sys

from sqlalchemy import select

from api.core.auth import create_user_with_org, validate_password_strength
from api.database import SessionLocal
from api.models import User


def assurer_superadmin(session, email: str, password: str, full_name: str) -> str:
    """Crée le super-administrateur s'il n'existe pas. Retourne 'créé'|'existant'."""
    user = session.execute(select(User).where(User.email == email.lower())).scalar_one_or_none()
    if user:
        if not user.is_superadmin:
            user.is_superadmin = True
            session.commit()
            return "promu-superadmin"
        return "existant"
    create_user_with_org(
        session=session,
        email=email,
        password=password,
        full_name=full_name,
        org_name="DrainPilot Opérations",
        role="owner",
        billing_plan="exploitation",
        is_superadmin=True,
        email_verified=True,
    )
    return "créé"


def assurer_bucket() -> str:
    """Crée le bucket S3/MinIO s'il n'existe pas (no-op en storage local)."""
    backend = os.environ.get("STORAGE_BACKEND", "local").lower()
    if backend != "s3":
        return "ignoré (STORAGE_BACKEND != s3)"
    try:
        import boto3
        from botocore.exceptions import ClientError

        s3 = boto3.client(
            "s3",
            endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
            region_name=os.environ.get("S3_REGION_NAME", "eu-west-3"),
            aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID") or None,
            aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY") or None,
        )
        bucket = os.environ.get("S3_BUCKET_NAME", "swmm-platform-artifacts")
        try:
            s3.head_bucket(Bucket=bucket)
            return f"existant ({bucket})"
        except ClientError:
            s3.create_bucket(Bucket=bucket)
            return f"créé ({bucket})"
    except Exception as exc:  # noqa: BLE001 — rapport explicite, pas de crash
        return f"erreur: {exc}"


def main() -> int:
    email = os.environ.get("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    full_name = os.environ.get("BOOTSTRAP_ADMIN_NAME", "Administrateur DrainPilot")

    if not email or not password:
        print(
            "[bootstrap] BOOTSTRAP_ADMIN_EMAIL et BOOTSTRAP_ADMIN_PASSWORD requis.\n"
            "  Exemple : BOOTSTRAP_ADMIN_EMAIL=admin@exemple.dz "
            "BOOTSTRAP_ADMIN_PASSWORD='MotDePasse!Fort' python scripts/bootstrap.py",
            file=sys.stderr,
        )
        return 2

    try:
        validate_password_strength(password)
    except ValueError as exc:
        print(f"[bootstrap] Mot de passe refusé : {exc}", file=sys.stderr)
        return 2

    session = SessionLocal()
    try:
        action = assurer_superadmin(session, email, password, full_name)
        print(f"[bootstrap] Super-admin {email} : {action}")
    finally:
        session.close()

    print(f"[bootstrap] Bucket : {assurer_bucket()}")
    print("[bootstrap] Terminé — connectez-vous sur /login avec le compte ci-dessus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

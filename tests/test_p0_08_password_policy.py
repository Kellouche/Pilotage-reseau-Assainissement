# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-08 — politique de mots de passe (longueur min configurable,
        refus des mots de passe courants), révocation des refresh tokens au
        changement de mot de passe, durées de session configurables.
================================================================================
"""

import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import Base
from api.models import Organization, User
from api.core.auth import (
    PASSWORD_MIN_LENGTH,
    create_refresh_token,
    create_user_with_org,
    validate_password_strength,
)
from api.core.security import TenantContext
from api.routes.auth import register, refresh_token
from api.routes.auth_profile import change_user_password, PasswordChangeRequest
from api.schemas_auth import RegisterRequest, RefreshTokenRequest


# Base SQLite en mémoire isolée (même motif que test_p0_05_email_code)
test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(
    autocommit=False, autoflush=False, expire_on_commit=False, bind=test_engine)


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


def _user(db: Session, email: str, password: str = "MotDePasseRobuste2026!") -> User:
    user, _org, _m = create_user_with_org(
        session=db, email=email, password=password,
        full_name="Test P0-08", org_name=f"Org {email}",
        billing_plan="demo", email_verified=True,
    )
    return user


def _ctx(db: Session, user: User) -> TenantContext:
    org = db.execute(
        select(Organization).where(Organization.id == user.memberships[0].org_id)
    ).scalar_one()
    return TenantContext(actor=user, org=org, role="owner")


class TestPolitiqueMotDePasse:
    def test_trop_court_refuse(self):
        with pytest.raises(ValueError, match="au moins"):
            validate_password_strength("Ab1!" + "x" * (PASSWORD_MIN_LENGTH - 5))

    @pytest.mark.parametrize("pwd", [
        "password123", "motdepasse1", "Password12",
        "swmm_password", "drainpilot",
    ])
    def test_mot_de_passe_courant_refuse(self, pwd):
        with pytest.raises(ValueError, match="trop courant"):
            validate_password_strength(pwd)

    def test_mot_de_passe_valide_accepte(self):
        validate_password_strength("UnMotDePasseTresRobuste2026!")

    def test_register_mot_de_passe_faible_400(self, db):
        with pytest.raises(HTTPException) as exc:
            register(RegisterRequest(
                email="faible.p008@alger-vrd.dz",
                password="password123",
                full_name="Faible",
                billing_plan="demo",
            ), Response(), db)
        assert exc.value.status_code == 400

    def test_register_mot_de_passe_court_400(self, db):
        with pytest.raises(HTTPException) as exc:
            register(RegisterRequest(
                email="court.p008@alger-vrd.dz",
                password="Ab1!wxyz9",
                full_name="Court",
                billing_plan="demo",
            ), Response(), db)
        assert exc.value.status_code == 400


class TestRevocationRefresh:
    def test_changement_mdp_revoque_anciens_refresh(self, db):
        user = _user(db, "revoke.p008@alger-vrd.dz")
        ancien_refresh = create_refresh_token({"sub": user.id, "email": user.email})

        change_user_password(
            PasswordChangeRequest(
                current_password="MotDePasseRobuste2026!",
                new_password="NouveauMotDePasse2026!",
            ),
            _ctx(db, user), db,
        )

        db.refresh(user)
        assert user.password_changed_at is not None

        # L'ancien refresh token (émis avant) est refusé
        with pytest.raises(HTTPException) as exc:
            refresh_token(None, Response(), RefreshTokenRequest(refresh_token=ancien_refresh), db)
        assert exc.value.status_code == 401

    def test_nouveau_refresh_apres_changement_accepte(self, db):
        user = _user(db, "revoke2.p008@alger-vrd.dz")
        user.password_changed_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()

        refresh = create_refresh_token({"sub": user.id, "email": user.email})
        result = refresh_token(None, Response(), RefreshTokenRequest(refresh_token=refresh), db)
        assert "access_token" in result

    def test_refresh_sans_changement_password_inchange(self, db):
        """Un utilisateur qui n'a jamais changé son mot de passe (NULL) garde
        des refresh tokens valides."""
        user = _user(db, "stable.p008@alger-vrd.dz")
        refresh = create_refresh_token({"sub": user.id, "email": user.email})
        result = refresh_token(None, Response(), RefreshTokenRequest(refresh_token=refresh), db)
        assert "access_token" in result

    def test_change_password_mot_de_passe_faible_400(self, db):
        user = _user(db, "faiblechange.p008@alger-vrd.dz")
        with pytest.raises(HTTPException) as exc:
            change_user_password(
                PasswordChangeRequest(
                    current_password="MotDePasseRobuste2026!",
                    new_password="password123",
                ),
                _ctx(db, user), db,
            )
        assert exc.value.status_code == 400
        db.refresh(user)
        assert user.password_changed_at is None


class TestDureesConfigurables:
    def test_ttl_access_token_env(self):
        code = (
            "import os; os.environ['JWT_ACCESS_TOKEN_TTL_MINUTES']='42';"
            "import api.core.auth as a; print(a.ACCESS_TOKEN_EXPIRE_MINUTES)"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, cwd="."
        )
        assert out.stdout.strip() == "42", out.stderr

    def test_ttl_refresh_token_env(self):
        code = (
            "import os; os.environ['JWT_REFRESH_TOKEN_TTL_DAYS']='7';"
            "import api.core.auth as a; print(a.REFRESH_TOKEN_EXPIRE_DAYS)"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, cwd="."
        )
        assert out.stdout.strip() == "7", out.stderr

    def test_password_min_length_env(self):
        code = (
            "import os; os.environ['PASSWORD_MIN_LENGTH']='14';"
            "import api.core.auth as a; print(a.PASSWORD_MIN_LENGTH)"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, cwd="."
        )
        assert out.stdout.strip() == "14", out.stderr

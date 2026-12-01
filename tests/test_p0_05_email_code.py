"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-05 — code de vérification email durci : empreinte HMAC,
        5 tentatives max puis invalidation, limitation resend-code.
================================================================================
"""

import time
from collections import deque

import pytest
from api.core.auth import hacher_code_verification
from api.database import Base
from api.models import User
from api.routes.auth import (
    _RESEND_HEURE,
    _RESEND_MIN,
    register,
    resend_verification_code,
    verify_email_code,
)


def _reset_limiters_resend():
    _RESEND_MIN.reset_pour_tests()
    _RESEND_HEURE.reset_pour_tests()
from api.schemas_auth import RegisterRequest, ResendCodeRequest, VerifyCodeRequest
from fastapi import HTTPException, Response, status
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Base SQLite en mémoire isolée (même motif que test_auth_multitenant)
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


def _inscrire(db: Session, email: str):
    resp = Response()
    reg = register(RegisterRequest(
        email=email,
        password="SecuredPassword2026!",
        full_name="Test P0-05",
        org_name="Org P0-05",
        billing_plan="demo",
    ), resp, db)
    return reg


def test_code_stocke_sous_forme_empreinte(db):
    """Le code n'est jamais persisté en clair (register / resend / login)."""
    reg = _inscrire(db, "hash.test@alger-vrd.dz")
    user = db.query(User).filter_by(email="hash.test@alger-vrd.dz").first()
    assert user.verification_code == hacher_code_verification(reg.dev_code)
    assert user.verification_code != reg.dev_code
    assert len(user.verification_code) == 64


def test_cinq_echecs_invalident_le_code(db):
    """5 codes erronés -> invalidation ; le bon code est ensuite refusé."""
    _reset_limiters_resend()
    reg = _inscrire(db, "attempts.test@alger-vrd.dz")
    bon_code = reg.dev_code
    email = "attempts.test@alger-vrd.dz"

    for i in range(4):
        with pytest.raises(HTTPException) as exc:
            verify_email_code(
                VerifyCodeRequest(email=email, code=f"{i:06d}"), Response(), db)
        assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
        assert "incorrect" in exc.value.detail.lower()

    # 5e échec -> invalidation explicite
    with pytest.raises(HTTPException) as exc:
        verify_email_code(
            VerifyCodeRequest(email=email, code="999999"), Response(), db)
    assert "invalidé" in exc.value.detail.lower()

    db.refresh(user := db.query(User).filter_by(email=email).first())
    assert user.verification_code is None
    assert user.email_verified is False

    # Le bon code ne passe plus : plus aucun code en cours
    with pytest.raises(HTTPException) as exc:
        verify_email_code(
            VerifyCodeRequest(email=email, code=bon_code), Response(), db)
    assert exc.value.status_code == status.HTTP_400_BAD_REQUEST


def test_nouveau_code_reinitialise_les_tentatives(db):
    """Un resend remet le compteur à zéro et remplace l'empreinte."""
    _reset_limiters_resend()
    _inscrire(db, "reset.test@alger-vrd.dz")
    email = "reset.test@alger-vrd.dz"

    for _ in range(3):
        with pytest.raises(HTTPException):
            verify_email_code(
                VerifyCodeRequest(email=email, code="000001"), Response(), db)

    resend = resend_verification_code(ResendCodeRequest(email=email), db)
    assert resend["status"] == "ok"

    user = db.query(User).filter_by(email=email).first()
    assert user.verification_attempts == 0
    assert user.verification_code == hacher_code_verification(resend["dev_code"])

    # Le nouveau code fonctionne immédiatement
    verify_email_code(
        VerifyCodeRequest(email=email, code=resend["dev_code"]), Response(), db)
    assert user.email_verified is True


def test_resend_limite_une_par_minute(db):
    """Deux resend immédiats -> 429 + Retry-After."""
    _reset_limiters_resend()
    _inscrire(db, "ratelimit.test@alger-vrd.dz")
    email = "ratelimit.test@alger-vrd.dz"

    first = resend_verification_code(ResendCodeRequest(email=email), db)
    assert first["status"] == "ok"

    with pytest.raises(HTTPException) as exc:
        resend_verification_code(ResendCodeRequest(email=email), db)
    assert exc.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert "Retry-After" in (exc.value.headers or {})


def test_dev_code_masque_en_production(db, monkeypatch):
    """En production, le code n'est jamais renvoyé dans la réponse API."""
    monkeypatch.setenv("APP_ENV", "production")
    try:
        reg = _inscrire(db, "prod.test@alger-vrd.dz")
        assert reg.dev_code is None
        resend = resend_verification_code(
            ResendCodeRequest(email="prod.test@alger-vrd.dz"), db)
        assert resend["dev_code"] is None
    finally:
        monkeypatch.delenv("APP_ENV", raising=False)


def test_resend_limite_cinq_par_heure(db):
    """5 envois dans l'heure -> 6e refusé ; fenêtre glissante débloque."""
    _reset_limiters_resend()
    _inscrire(db, "quota.test@alger-vrd.dz")
    email = "quota.test@alger-vrd.dz"

    # Simule 5 envois il y a ~10 min (hors intervalle 1 min, dans l'heure)
    ancien = time.monotonic() - 600
    _RESEND_HEURE._memoire[f"h:{email}"] = deque(
        [ancien - i * 90 for i in range(5)])

    with pytest.raises(HTTPException) as exc:
        resend_verification_code(ResendCodeRequest(email=email), db)
    assert exc.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS

    # Fenêtre écoulée -> autorisé à nouveau
    _RESEND_HEURE._memoire[f"h:{email}"] = deque(
        [time.monotonic() - 3700])
    ok = resend_verification_code(ResendCodeRequest(email=email), db)
    assert ok["status"] == "ok"

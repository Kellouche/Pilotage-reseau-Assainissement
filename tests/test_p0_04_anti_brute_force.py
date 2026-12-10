"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : Tests P0-04 — anti force-brute sur /login : 5 échecs par couple
        (e-mail, IP) puis blocage 15 min (HTTP 429 + Retry-After) ;
        un succès remet le compteur à zéro ; les IP sont isolées.
================================================================================
"""

import pytest
from api.database import Base
from api.routes.auth import (
    _LOGIN_ECHECS,
    login,
    register,
    verify_email_code,
)
from api.schemas_auth import LoginRequest, RegisterRequest, VerifyCodeRequest
from fastapi import HTTPException, Response, status
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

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


class _FauxRequest:
    """Requête minimale : IP de socket, pas d'en-tête X-Forwarded-For."""

    def __init__(self, ip: str):
        self.headers = {}
        self.client = type("_Client", (), {"host": ip})()


_MOT_DE_PASSE = "SecuredPassword2026!"


def _creer_utilisateur_verifie(db: Session, email: str):
    """Inscrit puis valide l'e-mail pour permettre une connexion réelle."""
    reg = register(RegisterRequest(
        email=email,
        password=_MOT_DE_PASSE,
        full_name="Test P0-04",
        org_name="Org P0-04",
        billing_plan="demo",
    ), Response(), db)
    verify_email_code(
        VerifyCodeRequest(email=email, code=reg.dev_code), Response(), db)


def _tenter_login(db: Session, email: str, mot_de_passe: str, ip: str):
    return login(
        LoginRequest(email=email, password=mot_de_passe),
        Response(),
        db,
        request=_FauxRequest(ip),
    )


def test_cinquieme_echec_puis_blocage_429(db):
    """5 mots de passe erronés -> 401 ; la 6e tentative est bloquée (429)."""
    _LOGIN_ECHECS.reset_pour_tests()
    email = "brute.test@alger-vrd.dz"
    _creer_utilisateur_verifie(db, email)

    for _ in range(5):
        with pytest.raises(HTTPException) as exc:
            _tenter_login(db, email, "MauvaisMotDePasse!", "10.0.0.1")
        assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED

    # 6e tentative — même avec le BON mot de passe, l'accès est bloqué.
    with pytest.raises(HTTPException) as exc:
        _tenter_login(db, email, _MOT_DE_PASSE, "10.0.0.1")
    assert exc.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert "Retry-After" in (exc.value.headers or {})
    assert int(exc.value.headers["Retry-After"]) > 0


def test_succes_reinitialise_le_compteur(db):
    """Un login réussi remet le compteur d'échecs à zéro."""
    _LOGIN_ECHECS.reset_pour_tests()
    email = "reset.brute@alger-vrd.dz"
    _creer_utilisateur_verifie(db, email)

    for _ in range(4):
        with pytest.raises(HTTPException):
            _tenter_login(db, email, "MauvaisMotDePasse!", "10.0.0.2")

    # Connexion réussie -> compteur remis à zéro
    res = _tenter_login(db, email, _MOT_DE_PASSE, "10.0.0.2")
    assert res.access_token

    # Un nouvel échec ne doit PAS déclencher de blocage (compteur = 1)
    with pytest.raises(HTTPException) as exc:
        _tenter_login(db, email, "MauvaisMotDePasse!", "10.0.0.2")
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


def test_blocage_isole_par_ip(db):
    """Les échecs d'une IP ne bloquent pas une autre IP (clé email+IP)."""
    _LOGIN_ECHECS.reset_pour_tests()
    email = "ip.test@alger-vrd.dz"
    _creer_utilisateur_verifie(db, email)

    for _ in range(5):
        with pytest.raises(HTTPException):
            _tenter_login(db, email, "MauvaisMotDePasse!", "192.168.0.10")

    # IP bloquée
    with pytest.raises(HTTPException) as exc:
        _tenter_login(db, email, _MOT_DE_PASSE, "192.168.0.10")
    assert exc.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS

    # Autre IP : non bloquée, connexion réussie
    res = _tenter_login(db, email, _MOT_DE_PASSE, "192.168.0.20")
    assert res.access_token

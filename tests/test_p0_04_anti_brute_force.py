"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P0-04 — anti-force-brute de la connexion : 5 échecs par couple
        (e-mail, IP) → 6e tentative HTTP 429 + Retry-After, blocage progressif,
        message neutre (compte existant ou non), isolation par IP, remise à
        zéro après succès, trace dans le journal d'audit.
================================================================================
"""

import uuid

import pytest
from api.core import anti_brute_force as abf
from api.database import Base
from api.models import AuditLog, User
from api.routes.auth import _LOGIN, login, register
from api.schemas_auth import LoginRequest, RegisterRequest
from fastapi import HTTPException, Response, status
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

MDP = "Password12345!"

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


@pytest.fixture(autouse=True)
def _compteurs_vierges(monkeypatch):
    """Compteurs en mémoire, vides à chaque test (Redis jamais sollicité)."""
    monkeypatch.setattr(abf, "_redis", None)
    monkeypatch.setattr(abf, "_redis_tente", True)
    abf.reinitialiser_pour_tests()
    _LOGIN.reset_pour_tests()
    yield
    abf.reinitialiser_pour_tests()
    _LOGIN.reset_pour_tests()


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def utilisateur(db):
    sfx = uuid.uuid4().hex[:8]
    email = f"abf_{sfx}@bet-conseil.dz"
    register(RegisterRequest(email=email, password=MDP, full_name="Test ABF",
                             org_name=f"Org ABF {sfx}", billing_plan="bet",
                             org_type="bet"), Response(), db)
    user = db.query(User).filter_by(email=email).first()
    user.email_verified = True
    db.commit()
    return user


def _requete(ip: str = "198.51.100.7") -> Request:
    return Request({"type": "http", "method": "POST", "path": "/api/v1/auth/login",
                    "headers": [], "query_string": b"", "client": (ip, 40000)})


def _tenter(db, email, mdp, ip="198.51.100.7"):
    return login(LoginRequest(email=email, password=mdp), Response(), db, _requete(ip))


def _echouer(db, email, n, ip="198.51.100.7"):
    for _ in range(n):
        with pytest.raises(HTTPException) as exc:
            _tenter(db, email, "MauvaisMotDePasse1!", ip)
        assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


def test_sixieme_tentative_erronee_renvoie_429_avec_retry_after(db, utilisateur):
    _echouer(db, utilisateur.email, 5)
    with pytest.raises(HTTPException) as exc:
        _tenter(db, utilisateur.email, "MauvaisMotDePasse1!")
    assert exc.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    retry = int(exc.value.headers["Retry-After"])
    assert 0 < retry <= abf.BLOCAGE_BASE_S


def test_bon_mot_de_passe_refuse_pendant_le_blocage(db, utilisateur):
    _echouer(db, utilisateur.email, 5)
    with pytest.raises(HTTPException) as exc:
        _tenter(db, utilisateur.email, MDP)
    assert exc.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS


def test_message_neutre_compte_inexistant(db, utilisateur):
    """Même réponse pour un e-mail inconnu : pas d'énumération de comptes."""
    inconnu = f"inconnu_{uuid.uuid4().hex[:8]}@exemple.dz"
    _echouer(db, inconnu, 5)
    _echouer(db, utilisateur.email, 5)
    reponses = []
    for email in (inconnu, utilisateur.email):
        with pytest.raises(HTTPException) as exc:
            _tenter(db, email, "MauvaisMotDePasse1!")
        reponses.append((exc.value.status_code, exc.value.detail))
    assert reponses[0] == reponses[1]


def test_autre_ip_non_bloquee(db, utilisateur):
    _echouer(db, utilisateur.email, 5, ip="198.51.100.7")
    res = _tenter(db, utilisateur.email, MDP, ip="203.0.113.9")
    assert res.access_token


def test_succes_remet_le_compteur_a_zero(db, utilisateur):
    _echouer(db, utilisateur.email, 4)
    assert _tenter(db, utilisateur.email, MDP).access_token
    _echouer(db, utilisateur.email, 4)  # 4 nouveaux échecs : toujours 401
    assert _tenter(db, utilisateur.email, MDP).access_token


def test_blocage_progressif_double_la_duree():
    email, ip = "progressif@exemple.dz", "192.0.2.1"
    durees = []
    for _ in range(3):
        for _ in range(abf.SEUIL_ECHECS - 1):
            assert abf.enregistrer_echec(email, ip) == 0
        durees.append(abf.enregistrer_echec(email, ip))
    assert durees == [abf.BLOCAGE_BASE_S, 2 * abf.BLOCAGE_BASE_S, 4 * abf.BLOCAGE_BASE_S]
    assert abf.secondes_de_blocage(email, ip) > 0


def test_blocage_plafonne_a_24h():
    email, ip = "plafond@exemple.dz", "192.0.2.2"
    durees = [abf.enregistrer_echec(email, ip) for _ in range(10 * abf.SEUIL_ECHECS)]
    blocages = [d for d in durees if d]
    assert len(blocages) == 10
    assert blocages[-1] == abf.BLOCAGE_MAX_S
    assert max(blocages) == abf.BLOCAGE_MAX_S


def test_blocage_journalise_dans_l_audit(db, utilisateur):
    _echouer(db, utilisateur.email, 5)
    trace = db.query(AuditLog).filter_by(action="auth.login_bloque",
                                         user_id=utilisateur.id).one()
    assert trace.org_id == utilisateur.memberships[0].org_id
    assert trace.details["duree_blocage_s"] == abf.BLOCAGE_BASE_S
    assert trace.details["ip"] == "198.51.100.7"


def test_cles_sans_email_en_clair():
    assert "@" not in abf._empreinte("secret@exemple.dz", "192.0.2.3")

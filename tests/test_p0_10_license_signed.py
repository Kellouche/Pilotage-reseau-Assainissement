# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-10 — licences signées Ed25519 : émission, vérification
        hors-ligne, expiration, nominativité organisation, révocation,
        rétrocompatibilité des jetons hérités SP-LIC-.
================================================================================
"""

import base64
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import Base
from api.models import Organization, PurchaseOrder, LicenseRevocation
from api.core.license_token import (
    PREFIXE_JETON,
    generer_jeton_signee,
    verifier_jeton_signee,
    claims_depuis_jeton,
    hash_jeton,
)
from api.core.licensing import (
    activate_license_token,
    approve_purchase_order,
    revoquer_jeton,
    submit_purchase_order,
)


# Base SQLite en mémoire isolée (même motif que test_p0_09_quotas)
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


@pytest.fixture
def bi_cles(monkeypatch):
    """Paire Ed25519 jetable injectée dans l'environnement du module."""
    cle = Ed25519PrivateKey.generate()
    priv = cle.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())
    pub = cle.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setenv("LICENSE_PRIVATE_KEY_B64", base64.b64encode(priv).decode())
    monkeypatch.setenv("LICENSE_PUBLIC_KEY_B64", base64.b64encode(pub).decode())
    return cle


def _org(db: Session, slug: str, plan: str = "demo") -> Organization:
    org = Organization(name=f"Org {slug}", slug=slug, billing_plan=plan,
                       billing_status="trial")
    db.add(org)
    db.commit()
    return org


# ---------------------------------------------------------------------------
# Signature & vérification hors-ligne
# ---------------------------------------------------------------------------

def test_jeton_signee_valide(bi_cles):
    token = generer_jeton_signee("org-1", "bet", 365)
    assert token.startswith(PREFIXE_JETON)
    ok, claims, motif = verifier_jeton_signee(token)
    assert ok is True, motif
    assert claims["org"] == "org-1"
    assert claims["plan"] == "bet"
    assert claims["jti"]


def test_jeton_modifie_refuse(bi_cles):
    """CA : un jeton modifié d'un caractère est refusé hors-ligne."""
    token = generer_jeton_signee("org-1", "bet", 365)
    # Altère un caractère significatif de la signature (pas le dernier :
    # ses bits de padding base64url ne changent pas toujours les octets)
    pos = len(token) - 10
    altéré = token[:pos] + ("A" if token[pos] != "A" else "B") + token[pos + 1:]
    ok, _, motif = verifier_jeton_signee(altéré)
    assert ok is False
    assert "Signature" in motif

    # Payload modifié (plan bet -> demo) puis ré-encodé SANS re-signer :
    # la signature ne correspond plus au contenu.
    corps_b64, sig_b64 = token[len(PREFIXE_JETON):].split(".")
    pad = "=" * (-len(corps_b64) % 4)
    payload = __import__("json").loads(
        base64.urlsafe_b64decode(corps_b64 + pad).decode("utf-8"))
    payload["plan"] = "demo"
    nouveau_corps = base64.urlsafe_b64encode(
        __import__("json").dumps(payload, separators=(",", ":")).encode()
    ).rstrip(b"=").decode()
    ok2, _, motif2 = verifier_jeton_signee(f"{PREFIXE_JETON}{nouveau_corps}.{sig_b64}")
    assert ok2 is False
    assert "Signature" in motif2


def test_jeton_expire_refuse(bi_cles):
    """CA : un jeton expiré est refusé."""
    token = generer_jeton_signee("org-1", "bet", -1)  # expiré hier
    ok, _, motif = verifier_jeton_signee(token)
    assert ok is False
    assert "expiré" in motif.lower()


def test_jeton_sans_cle_privee_retourne_none(monkeypatch):
    monkeypatch.delenv("LICENSE_PRIVATE_KEY_B64", raising=False)
    assert generer_jeton_signee("org-1", "bet", 30) is None


def test_mauvaise_cle_publique_refuse(bi_cles, monkeypatch):
    """Un jeton signé par une autre clé est refusé par la clé embarquée."""
    autre = Ed25519PrivateKey.generate()
    priv2 = autre.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())
    monkeypatch.setenv("LICENSE_PRIVATE_KEY_B64", base64.b64encode(priv2).decode())
    token = generer_jeton_signee("org-1", "bet", 365)  # signé par cle2
    # vérification avec la clé publique d'origine (bi_cles fixture en a fixé une)
    # on repasse la publique de bi_cles : le jeton ne correspond plus
    ok, _, motif = verifier_jeton_signee(token)
    assert ok is False


# ---------------------------------------------------------------------------
# Activation en base
# ---------------------------------------------------------------------------

def test_activation_jeton_signee(db, bi_cles):
    org = _org(db, "lic-activation", "demo")
    token = generer_jeton_signee(org.id, "bet", 365)
    ok, msg, valid_until = activate_license_token(db, org.id, token)
    assert ok is True, msg
    assert "BET" in msg
    db.refresh(org)
    assert org.billing_plan == "bet"
    assert org.billing_status == "active"
    assert org.license_valid_until is not None
    assert valid_until is not None


def test_activation_refusee_mauvaise_org(db, bi_cles):
    """Le jeton est nominatif : refusé sur une autre organisation."""
    org_a = _org(db, "lic-org-a", "demo")
    org_b = _org(db, "lic-org-b", "demo")
    token = generer_jeton_signee(org_a.id, "bet", 365)
    ok, msg, _ = activate_license_token(db, org_b.id, token)
    assert ok is False
    assert "autre organisation" in msg


def test_activation_refusee_jeton_revoque(db, bi_cles):
    org = _org(db, "lic-revoked", "demo")
    token = generer_jeton_signee(org.id, "bet", 365)
    rev = revoquer_jeton(db, token, reason="test révocation", org_id=org.id)
    db.commit()
    assert isinstance(rev, LicenseRevocation)
    ok, msg, _ = activate_license_token(db, org.id, token)
    assert ok is False
    assert "révoqué" in msg.lower()


def test_revocation_idempotente_et_par_jti(db, bi_cles):
    """Révoquer deux fois le même jti ne duplique pas ; un autre jeton du
    même jti (impossible en pratique) serait aussi bloqué — ici on vérifie
    l'idempotence sur token_hash."""
    org = _org(db, "lic-idem", "demo")
    token = generer_jeton_signee(org.id, "bet", 365)
    r1 = revoquer_jeton(db, token, reason="premier")
    db.commit()
    r2 = revoquer_jeton(db, token, reason="second")
    db.commit()
    assert r1.id == r2.id
    nb = db.query(LicenseRevocation).filter(
        LicenseRevocation.token_hash == hash_jeton(token)).count()
    assert nb == 1


def test_approve_purchase_order_emet_jeton_signe(db, bi_cles):
    """L'approbation d'un bon de commande émet un jeton SP-LIC2 quand la
    clé privée est configurée."""
    org = _org(db, "lic-po", "demo")
    order = submit_purchase_order(
        session=db, org_id=org.id, order_ref="BC-TEST-001",
        client_type="bet", entity_name="BET Test", contact_name="X",
        contact_email="x@x.dz", contact_phone="0", target_plan="bet",
        duration_months=12,
    )
    approuve = approve_purchase_order(db, order.id, validator_id=None)
    db.commit()
    assert approuve.license_token.startswith(PREFIXE_JETON)
    # Et le jeton s'active sur la bonne org
    db.refresh(org)
    ok, msg, _ = activate_license_token(db, org.id, approuve.license_token)
    assert ok is True, msg


def test_jeton_herite_reste_fonctionnel(db):
    """Rétrocompatibilité : les anciens jetons SP-LIC- aléatoires restent
    validés par la base (PurchaseOrder)."""
    org = _org(db, "lic-legacy", "demo")
    order = submit_purchase_order(
        session=db, org_id=org.id, order_ref="BC-TEST-LEGACY",
        client_type="bet", entity_name="BET Legacy", contact_name="X",
        contact_email="x@x.dz", contact_phone="0", target_plan="education",
        duration_months=12,
    )
    approuve = approve_purchase_order(db, order.id)
    # Force le format hérité pour simuler une licence pré-P0-10
    approuve.license_token = "SP-LIC-EDUCATION-2026-ABCD1234"
    db.commit()
    ok, msg, _ = activate_license_token(db, org.id, approuve.license_token)
    assert ok is True, msg
    db.refresh(org)
    assert org.billing_plan == "education"


def test_claims_depuis_jeton_sans_verification(bi_cles):
    token = generer_jeton_signee("org-x", "exploitation", 30)
    claims = claims_depuis_jeton(token)
    assert claims["org"] == "org-x"
    assert claims_depuis_jeton("SP-LIC-ANCIEN-FORMAT") is None

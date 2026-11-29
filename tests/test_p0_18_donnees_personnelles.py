# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-18 — données personnelles : export du compte (GET /auth/me/export),
        suppression de compte (DELETE /auth/me) avec garde-fou dernier owner,
        anonymisation des journaux d'audit et fiches terrain.
================================================================================
"""

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import Base
from api.models import ApiKey, AuditLog, Membership, Organization, User
from api.models_simulation import Incident, Inspection
from api.core.auth import create_user_with_org
from api.core.security import TenantContext
from api.routes.auth_profile import (
    AccountDeletionRequest,
    delete_my_account,
    export_personal_data,
)


# Base SQLite en mémoire isolée (même motif que test_p0_08_password_policy)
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


def _user(db: Session, email: str, password: str = "MotDePasseRobuste2026!"):
    user, org, membership = create_user_with_org(
        session=db, email=email, password=password,
        full_name=f"Test {email}", org_name=f"Org {email}",
        billing_plan="demo", email_verified=True,
    )
    return user, org, membership


def _ctx(db: Session, user: User) -> TenantContext:
    org = db.execute(
        select(Organization).where(Organization.id == user.memberships[0].org_id)
    ).scalar_one()
    return TenantContext(actor=user, org=org, role="owner")


def _seed_personal_data(db: Session, user: User, org: Organization):
    """Crée des données personnelles rattachées au compte."""
    db.add(AuditLog(org_id=org.id, user_id=user.id, action="user.login",
                    ip_address="127.0.0.1", details={}))
    db.add(ApiKey(org_id=org.id, user_id=user.id, key_hash=user.id.replace("-", "") + "0" * 32,
                  prefix="sp_live_test", label="Clé test", scopes="read"))
    db.add(Inspection(org_id=org.id, object_type="regard", object_id="R1",
                      inspecteur=user.id, commentaires="test"))
    db.add(Incident(org_id=org.id, type_incident="fuite", longitude=3.0,
                    latitude=36.7, signale_par=user.email))
    db.commit()


class TestExportDonneesPersonnelles:
    def test_export_contient_profil_et_adhesions(self, db):
        user, org, _ = _user(db, "export1@test.dev")
        ctx = _ctx(db, user)

        data = export_personal_data(ctx=ctx, db=db)

        assert data["profile"]["email"] == "export1@test.dev"
        assert data["profile"]["id"] == user.id
        assert data["memberships"][0]["org_id"] == org.id
        assert data["memberships"][0]["role"] == "owner"

    def test_export_inclut_audit_cles_et_fiches_terrain(self, db):
        user, org, _ = _user(db, "export2@test.dev")
        _seed_personal_data(db, user, org)
        ctx = _ctx(db, user)

        data = export_personal_data(ctx=ctx, db=db)

        assert any(a["action"] == "user.login" for a in data["audit_logs"])
        assert len(data["api_keys"]) == 1
        assert data["api_keys"][0]["prefix"] == "sp_live_test"
        # Jamais le hash ni le secret dans l'export
        assert "key_hash" not in data["api_keys"][0]
        assert len(data["field_records"]["inspections"]) == 1
        assert len(data["field_records"]["incidents"]) == 1

    def test_export_sans_user_refuse(self, db):
        with pytest.raises(HTTPException) as exc:
            export_personal_data(ctx=TenantContext(actor=None, org=None, role=None), db=db)
        assert exc.value.status_code == 401


class TestSuppressionCompte:
    def test_mauvais_mot_de_passe_refuse(self, db):
        user, org, _ = _user(db, "del1@test.dev")
        ctx = _ctx(db, user)

        with pytest.raises(HTTPException) as exc:
            delete_my_account(
                payload=AccountDeletionRequest(current_password="mauvais"),
                ctx=ctx, db=db)
        assert exc.value.status_code == 400
        assert db.get(User, user.id) is not None

    def test_dernier_owner_refuse(self, db):
        user, org, _ = _user(db, "del2@test.dev")
        ctx = _ctx(db, user)

        with pytest.raises(HTTPException) as exc:
            delete_my_account(
                payload=AccountDeletionRequest(
                    current_password="MotDePasseRobuste2026!"),
                ctx=ctx, db=db)
        assert exc.value.status_code == 409
        assert "propriétaire" in exc.value.detail
        assert db.get(User, user.id) is not None

    def test_suppression_membre_anonymise_et_supprime(self, db):
        # owner1 garde la propriété, user2 devient ingénieur puis est supprimé
        owner, org, _ = _user(db, "del-owner@test.dev")
        user, _, membership = _user(db, "del3@test.dev")
        _seed_personal_data(db, user, org)

        # user2 devient ingénieur de sa propre org, et owner1 devient co-owner
        own_org = db.get(Organization, membership.org_id)
        membership.role = "engineer"
        db.add(Membership(org_id=own_org.id, user_id=owner.id, role="owner"))
        db.commit()

        ctx = TenantContext(actor=user, org=own_org, role="engineer")
        delete_my_account(
            payload=AccountDeletionRequest(
                current_password="MotDePasseRobuste2026!"),
            ctx=ctx, db=db)

        # Utilisateur et adhésions supprimés
        assert db.get(User, user.id) is None
        assert db.execute(
            select(Membership).where(Membership.user_id == user.id)
        ).scalars().all() == []

        # Journaux d'audit anonymisés (conservés pour la sécurité)
        logs_restants = db.execute(
            select(AuditLog).where(AuditLog.user_id == user.id)
        ).scalars().all()
        assert logs_restants == []
        logs_anon = db.execute(
            select(AuditLog).where(AuditLog.user_id.is_(None))
        ).scalars().all()
        assert logs_anon

        # Fiches terrain anonymisées
        insp = db.execute(
            select(Inspection).where(Inspection.inspecteur == "[compte supprimé]")
        ).scalars().first()
        assert insp is not None
        inc = db.execute(
            select(Incident).where(Incident.signale_par == "[compte supprimé]")
        ).scalars().first()
        assert inc is not None

        # Clé API détachée (org conservée)
        key = db.execute(
            select(ApiKey).where(ApiKey.user_id.is_(None))
        ).scalars().first()
        assert key is not None

    def test_suppression_proprietaire_avec_autre_owner_ok(self, db):
        # Deux owners dans la même org → chacun peut partir
        u1, org1, _ = _user(db, "co1@test.dev")
        u2, _, _ = _user(db, "co2@test.dev")
        org2 = db.get(Organization, u2.memberships[0].org_id)
        db.add(Membership(org_id=org2.id, user_id=u1.id, role="owner"))
        db.commit()

        ctx = TenantContext(actor=u2, org=org2, role="owner")
        delete_my_account(
            payload=AccountDeletionRequest(
                current_password="MotDePasseRobuste2026!"),
            ctx=ctx, db=db)
        assert db.get(User, u2.id) is None
        # L'org et son autre owner survivent
        assert db.get(Organization, org2.id) is not None

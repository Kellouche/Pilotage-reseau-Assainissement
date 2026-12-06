"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Objet : P2-23 — Tests du journal d'audit infalsifiable : chaînage SHA-256,
        détection de rupture, endpoints de vérification et d'export.
================================================================================
"""
import os

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("APP_ENV", "test")

from api.core.auth import create_access_token, hash_password
from api.crud import log_audit
from api.database import Base, SessionLocal, engine
from api.main import app
from api.models import AuditLog, Membership, Organization, User
from api.services.audit_chain import (
    GENESIS_HASH,
    chainer_entree_audit,
    verifier_chaine_audit,
)
from starlette.testclient import TestClient


@pytest.fixture
def db_session():
    """Session SQLite en mémoire avec le schéma complet."""
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng)
    db = Session()
    try:
        yield db
    finally:
        db.close()
        eng.dispose()


def _chaine(db, org="org_test", n=3):
    for i in range(n):
        log_audit(db, action=f"test.action.{i}", org_id=org,
                  details={"i": i})


# ============================================================
# 1. CHAÎNAGE À L'ÉCRITURE
# ============================================================

def test_chaine_seq_et_empreintes(db_session):
    """Chaque entrée reçoit seq croissante, prev_hash chaîné, entry_hash SHA-256."""
    _chaine(db_session, n=3)
    logs = db_session.query(AuditLog).order_by(AuditLog.chain_seq).all()
    assert [l.chain_seq for l in logs] == [1, 2, 3]
    assert logs[0].prev_hash == GENESIS_HASH
    assert logs[1].prev_hash == logs[0].entry_hash
    assert logs[2].prev_hash == logs[1].entry_hash
    for l in logs:
        assert l.entry_hash and len(l.entry_hash) == 64


def test_chaines_independantes_par_org(db_session):
    """Deux organisations ont chacune leur propre chaîne démarrant à 1."""
    _chaine(db_session, org="org_a", n=2)
    _chaine(db_session, org="org_b", n=2)
    res = verifier_chaine_audit(db_session)
    assert res["ok"] is True
    assert res["organisations"]["org_a"]["entrees"] == 2
    assert res["organisations"]["org_b"]["entrees"] == 2


def test_entree_non_chainee_comptabilisee(db_session):
    """Une ligne insérée hors chainer_entree_audit est signalée, sans rupture."""
    _chaine(db_session, n=2)
    db_session.add(AuditLog(org_id="org_test", action="direct.insert",
                            details={}))
    db_session.commit()
    res = verifier_chaine_audit(db_session, "org_test")
    assert res["ok"] is True
    assert res["non_chaines"] == 1
    assert res["entrees_verifiees"] == 2


# ============================================================
# 2. DÉTECTION DE RUPTURE
# ============================================================

def test_rupture_contenu_altere(db_session):
    """Modifier un champ haché est détecté à l'empreinte recalculée."""
    _chaine(db_session, n=3)
    cible = db_session.query(AuditLog).filter_by(chain_seq=2).one()
    db_session.execute(
        update(AuditLog).where(AuditLog.id == cible.id)
        .values(details={"i": "falsifie"})
    )
    db_session.commit()
    res = verifier_chaine_audit(db_session, "org_test")
    assert res["ok"] is False
    assert res["premiere_rupture"]["chain_seq"] == 2
    assert "empreinte" in res["premiere_rupture"]["raison"]


def test_rupture_suppression(db_session):
    """Supprimer une entrée intermédiaire crée un saut de séquence."""
    _chaine(db_session, n=3)
    db_session.query(AuditLog).filter_by(chain_seq=2).delete()
    db_session.commit()
    res = verifier_chaine_audit(db_session, "org_test")
    assert res["ok"] is False
    assert res["premiere_rupture"]["chain_seq"] == 3
    assert "séquence" in res["premiere_rupture"]["raison"]


def test_rupture_prev_hash(db_session):
    """Altérer prev_hash est détecté au lien avec l'entrée précédente."""
    _chaine(db_session, n=2)
    db_session.execute(
        update(AuditLog).where(AuditLog.chain_seq == 2)
        .values(prev_hash="f" * 64)
    )
    db_session.commit()
    res = verifier_chaine_audit(db_session, "org_test")
    assert res["ok"] is False
    assert res["premiere_rupture"]["chain_seq"] == 2
    assert "prev_hash" in res["premiere_rupture"]["raison"]


def test_rechainage_apres_anonymisation(db_session):
    """rechainera_org recalcule les empreintes après mutation légitime."""
    from api.services.audit_chain import rechainera_org

    _chaine(db_session, n=3)
    db_session.execute(
        update(AuditLog).where(AuditLog.org_id == "org_test")
        .values(user_id=None)
    )
    n = rechainera_org(db_session, "org_test")
    db_session.commit()
    assert n == 3
    assert verifier_chaine_audit(db_session, "org_test")["ok"] is True


# ============================================================
# 3. ENDPOINTS (HTTP)
# ============================================================

@pytest.fixture(scope="module", autouse=True)
def init_db_schema():
    # init_db() crée les tables ET applique les migrations douces
    # (colonnes audit chain_seq/prev_hash/entry_hash sur base existante).
    from api.database import init_db
    init_db()


@pytest.fixture
def ctx_chain():
    """Organisation avec admin + quelques entrées chaînées."""
    db = SessionLocal()
    org_id = "p223_org_admin"
    user_id = "p223_u_admin"
    db.query(AuditLog).filter(AuditLog.org_id == org_id).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id == org_id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id == org_id).delete(synchronize_session=False)
    db.commit()

    db.add(Organization(id=org_id, name="Org P223", slug="p223-org", is_active=True))
    db.add(User(id=user_id, email="p223@admin.dz",
                password_hash=hash_password("Secret123!"),
                full_name="Admin P223", is_active=True,
                email_verified=True, is_superadmin=False))
    db.commit()
    db.add(Membership(id="p223_m_admin", org_id=org_id, user_id=user_id,
                      role="admin"))
    for i in range(3):
        chainer_entree_audit(db, AuditLog(
            org_id=org_id, user_id=user_id, action=f"p223.action.{i}",
            details={"i": i}))
    db.commit()
    db.close()
    return {"org_id": org_id, "token": create_access_token({"sub": user_id, "type": "access"})}


def test_endpoint_verify_ok(ctx_chain):
    client = TestClient(app)
    res = client.get("/api/v1/audit/chain/verify",
                     headers={"Authorization": f"Bearer {ctx_chain['token']}"})
    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["entrees_verifiees"] >= 3


def test_endpoint_export_json_et_csv(ctx_chain):
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {ctx_chain['token']}"}

    res_json = client.get("/api/v1/audit/export?format=json", headers=headers)
    assert res_json.status_code == 200
    data = res_json.json()
    assert data["count"] >= 3
    assert all("entry_hash" in l for l in data["logs"])

    res_csv = client.get("/api/v1/audit/export?format=csv", headers=headers)
    assert res_csv.status_code == 200
    assert "text/csv" in res_csv.headers["content-type"]
    assert "entry_hash" in res_csv.text.splitlines()[0]
    assert "p223.action.0" in res_csv.text


def test_endpoint_verify_anonyme_401():
    client = TestClient(app)
    assert client.get("/api/v1/audit/chain/verify").status_code == 401
    assert client.get("/api/v1/audit/export").status_code == 401

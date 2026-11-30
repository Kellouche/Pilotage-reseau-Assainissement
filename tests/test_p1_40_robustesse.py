"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Objet : Tests P1-40 — robustesse Celery (acks_late, réconciliation orphelins,
        idempotence Simulation, quotas de concurrence).
================================================================================
"""

from datetime import UTC, datetime, timedelta

import pytest
from api.core.auth import hash_password
from api.core.jobs import create_job, reconcilier_jobs_orphelins, update_job
from api.database import Base, SessionLocal, engine
from api.models import Job, Membership, Organization, Simulation, User


@pytest.fixture(scope="module", autouse=True)
def init_db_schema():
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        Base.metadata.drop_all(bind=conn)
        Base.metadata.create_all(bind=conn)
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def org(db):
    org = db.query(Organization).filter_by(slug="org-p140").one_or_none()
    if org is None:
        org = Organization(id="org_p140", name="Org P1-40", slug="org-p140")
        user = User(
            id="user_p140",
            email="p140@test.dz",
            password_hash=hash_password("x" * 12),
            full_name="Test P140",
        )
        db.add_all([org, user])
        db.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
        db.commit()
    return org


def test_conf_celery_robustesse():
    """P1-40 — acquittement tardif + rejet à la perte du worker."""
    from workers.celery_app import celery_app

    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert celery_app.conf.task_time_limit == 1800
    assert celery_app.conf.task_soft_time_limit == 1500


def test_reconcilier_jobs_orphelins(db, org):
    """Un job 'running' périmé et sa Simulation sont soldés FAILED."""
    job = create_job(db, org.id, "simulation_swmm", payload={"x": 1})
    sim = Simulation(id=job.id, org_id=org.id, status="running",
                     scenario_pluie="pluie_decennale", duree_heures=24.0)
    db.add(sim)
    db.commit()

    update_job(db, job.id, status="running", progress=45)
    # Vieillit artificiellement le job au-delà du seuil (35 min)
    job.updated_at = datetime.now(UTC) - timedelta(seconds=2200)
    db.commit()

    n = reconcilier_jobs_orphelins(db)
    assert n == 1

    db.refresh(job)
    assert job.status == "failed"
    assert "Worker interrompu" in (job.error_message or "")

    db.refresh(sim)
    assert sim.status == "failed"


def test_reconcilier_ignore_recents_et_pending(db, org):
    """Jobs récents 'running', 'pending' et 'completed' ne sont pas touchés."""
    running_recent = create_job(db, org.id, "simulation_swmm")
    update_job(db, running_recent.id, status="running", progress=10)
    pending = create_job(db, org.id, "simulation_swmm")
    done = create_job(db, org.id, "simulation_swmm")
    update_job(db, done.id, status="completed", progress=100)

    assert reconcilier_jobs_orphelins(db) == 0
    for j in (running_recent, pending, done):
        db.refresh(j)
        assert j.status in ("running", "pending", "completed")

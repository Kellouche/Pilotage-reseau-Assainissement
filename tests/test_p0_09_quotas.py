# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-09 — quotas de plan branchés : taille réseau, nombre de
        projets, calculs simultanés, volume mensuel (demo/education/bet/
        exploitation).
================================================================================
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from api.database import Base
from api.models import Organization, Project, Job, Simulation
from api.core.quotas import (
    check_network_size_quota,
    check_projects_count_quota,
    check_concurrent_simulations_quota,
    check_simulations_per_month_quota,
)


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


def _org(db: Session, slug: str, plan: str, status: str = "active") -> Organization:
    org = Organization(
        name=f"Org {slug}", slug=slug, billing_plan=plan, billing_status=status,
    )
    db.add(org)
    db.commit()
    return org


def _projet(db: Session, org: Organization, nom: str = "P", archived: bool = False) -> Project:
    p = Project(org_id=org.id, name=nom, is_archived=archived)
    db.add(p)
    db.commit()
    return p


def _job(db: Session, org: Organization, status_job: str = "pending",
         job_type: str = "simulation_swmm") -> Job:
    j = Job(org_id=org.id, job_type=job_type, status=status_job)
    db.add(j)
    db.commit()
    return j


def _sim(db: Session, org: Organization, quand: Optional[datetime] = None) -> Simulation:
    s = Simulation(org_id=org.id, created_at=quand or datetime.now(timezone.utc))
    db.add(s)
    db.commit()
    return s


# ---------------------------------------------------------------------------
# 1. Quota taille réseau (max_nodes)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("plan,max_nodes", [
    ("demo", 2000),
    ("education", 500),
    ("bet", 15000),
])
def test_network_size_quota_limite_par_plan(db, plan, max_nodes):
    org = _org(db, f"taille-{plan}", plan)
    ok, _ = check_network_size_quota(org, max_nodes)
    assert ok is True
    ok, motif = check_network_size_quota(org, max_nodes + 1)
    assert ok is False
    assert "Quota" in motif


def test_network_size_quota_exploitation_illimite(db):
    org = _org(db, "taille-expo", "exploitation")
    ok, _ = check_network_size_quota(org, 10_000_000)
    assert ok is True


def test_network_size_quota_essai_expire(db):
    org = _org(db, "taille-expire", "demo", status="trial")
    org.license_valid_until = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    ok, motif = check_network_size_quota(org, 10)
    assert ok is False
    assert "essai" in motif.lower()


# ---------------------------------------------------------------------------
# 2. Quota nombre de projets (max_projects, hors archives)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("plan,max_projects", [
    ("demo", 3),
    ("education", 3),
    ("bet", 25),
])
def test_projects_count_quota_limite_par_plan(db, plan, max_projects):
    org = _org(db, f"proj-{plan}", plan)
    for i in range(max_projects):
        _projet(db, org, f"P{i}")
    ok, motif = check_projects_count_quota(db, org)
    assert ok is False
    assert "atteint" in motif.lower()


def test_projects_count_quota_sous_la_limite(db):
    org = _org(db, "proj-sous", "demo")
    _projet(db, org, "P1")
    ok, _ = check_projects_count_quota(db, org)
    assert ok is True


def test_projects_count_quota_archives_non_comptes(db):
    org = _org(db, "proj-arch", "demo")
    for i in range(3):
        _projet(db, org, f"P{i}", archived=True)
    _projet(db, org, "Actif")
    ok, _ = check_projects_count_quota(db, org)
    assert ok is True


def test_projects_count_quota_exploitation_illimite(db):
    org = _org(db, "proj-expo", "exploitation")
    for i in range(5):
        _projet(db, org, f"P{i}")
    ok, _ = check_projects_count_quota(db, org)
    assert ok is True


# ---------------------------------------------------------------------------
# 3. Quota calculs simultanés (pending/queued/running, jobs simulation_swmm)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("plan,max_concurrent", [
    ("demo", 1),
    ("education", 1),
    ("bet", 3),
    ("exploitation", 10),
])
def test_concurrent_simulations_quota_limite_par_plan(db, plan, max_concurrent):
    org = _org(db, f"conc-{plan}", plan)
    for i in range(max_concurrent):
        _job(db, org, status_job="pending")
    ok, motif = check_concurrent_simulations_quota(db, org)
    assert ok is False
    assert "simultanés" in motif


def test_concurrent_simulations_quota_sous_la_limite(db):
    org = _org(db, "conc-sous", "demo")
    ok, _ = check_concurrent_simulations_quota(db, org)
    assert ok is True


def test_concurrent_simulations_quota_statuts_et_types(db):
    org = _org(db, "conc-statuts", "demo")  # max 1
    _job(db, org, status_job="completed")   # terminé : ne compte pas
    _job(db, org, status_job="pending", job_type="analyse_mnt")  # autre type : ne compte pas
    ok, _ = check_concurrent_simulations_quota(db, org)
    assert ok is True
    _job(db, org, status_job="running")     # 1 seul job sim actif = à la limite
    ok, _ = check_concurrent_simulations_quota(db, org)
    assert ok is False


# ---------------------------------------------------------------------------
# 4. Quota simulations par mois (mois calendaire UTC)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("plan,max_monthly", [
    ("demo", 50),
    ("education", 50),
    ("bet", 300),
])
def test_simulations_per_month_quota_limite_par_plan(db, plan, max_monthly):
    org = _org(db, f"mensuel-{plan}", plan)
    for _ in range(max_monthly):
        _sim(db, org)
    ok, motif = check_simulations_per_month_quota(db, org)
    assert ok is False
    assert "mensuel" in motif.lower()


def test_simulations_per_month_quota_sous_la_limite(db):
    org = _org(db, "mensuel-sous", "demo")
    for _ in range(10):
        _sim(db, org)
    ok, _ = check_simulations_per_month_quota(db, org)
    assert ok is True


def test_simulations_per_month_quota_mois_precedent_ignore(db):
    org = _org(db, "mensuel-ancien", "demo")
    ancien = datetime.now(timezone.utc).replace(day=1) - timedelta(days=1)
    for _ in range(60):
        _sim(db, org, quand=ancien)
    ok, _ = check_simulations_per_month_quota(db, org)
    assert ok is True


def test_simulations_per_month_quota_exploitation_illimite(db):
    org = _org(db, "mensuel-expo", "exploitation")
    for _ in range(20):
        _sim(db, org)
    ok, _ = check_simulations_per_month_quota(db, org)
    assert ok is True

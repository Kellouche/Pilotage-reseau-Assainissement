"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-07 — la purge supprime les données d'une organisation Démo à J+14
        et épargne les essais en cours, les autres plans, l'identité et
        l'audit. Chaque appel est borné aux organisations du test (org_ids) :
        aucune autre donnée de la base n'est jamais visée.
================================================================================
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from api.database import SessionLocal
from api.models import Job, Membership, Organization, Project, User
from api.services.purge_demo_service import (
    organisations_a_purger,
    purger_organisations_demo_expirees,
)


class _StoreFactice:
    def __init__(self):
        self.prefixes = []

    def delete_prefix(self, prefix):
        self.prefixes.append(prefix)
        return 3


@pytest.fixture
def db():
    session = SessionLocal()
    ids = []
    yield session, ids
    session.rollback()
    for oid in ids:
        uids = [m.user_id for m in session.query(Membership).filter(Membership.org_id == oid)]
        session.query(Job).filter(Job.org_id == oid).delete(synchronize_session=False)
        session.query(Membership).filter(Membership.org_id == oid).delete(synchronize_session=False)
        session.query(Project).filter(Project.org_id == oid).delete(synchronize_session=False)
        if uids:
            session.query(User).filter(User.id.in_(uids)).delete(synchronize_session=False)
        session.query(Organization).filter(Organization.id == oid).delete(synchronize_session=False)
    session.commit()
    session.close()


def _org(session, ids, plan, age_jours):
    sfx = uuid.uuid4().hex[:10]
    oid = f"p7o_{sfx}"
    ids.append(oid)
    session.add(Organization(
        id=oid, name=f"Org P7 {sfx}", slug=f"p7-{sfx}", billing_plan=plan,
        billing_status="trial", created_at=datetime.now(UTC) - timedelta(days=age_jours),
    ))
    session.add(User(id=f"p7u_{sfx}", email=f"p7u_{sfx}@test.dz", password_hash="x",
                     full_name="P7", email_verified=True))
    session.flush()
    session.add(Membership(org_id=oid, user_id=f"p7u_{sfx}", role="owner"))
    session.add(Project(id=f"p7p_{sfx}", org_id=oid, name="Projet", slug=f"p7p-{sfx}",
                        is_archived=False, source_gpkg_key=""))
    session.add(Job(id=f"p7j_{sfx}", org_id=oid, job_type="simulation_swmm", status="completed"))
    session.commit()
    return oid


def _nb(session, modele, oid):
    session.expire_all()
    return session.query(modele).filter(modele.org_id == oid).count()


def test_essai_echu_est_purge_et_identite_conservee(db):
    session, ids = db
    expiree = _org(session, ids, "demo", 15)
    store = _StoreFactice()

    rapport = purger_organisations_demo_expirees(store, org_ids=ids)

    assert expiree in rapport
    assert _nb(session, Project, expiree) == 0
    assert _nb(session, Job, expiree) == 0
    assert _nb(session, Membership, expiree) == 1
    assert session.query(Organization).filter(Organization.id == expiree).count() == 1
    assert store.prefixes == [f"{expiree}/"]


def test_essai_en_cours_et_autres_plans_epargnes(db):
    session, ids = db
    en_cours = _org(session, ids, "demo", 5)
    autre_plan = _org(session, ids, "exploitation", 40)
    store = _StoreFactice()

    assert organisations_a_purger(session, ids) == []
    assert purger_organisations_demo_expirees(store, org_ids=ids) == {}

    assert _nb(session, Project, en_cours) == 1
    assert _nb(session, Project, autre_plan) == 1
    assert store.prefixes == []


def test_purge_idempotente(db):
    session, ids = db
    _org(session, ids, "demo", 20)
    purger_organisations_demo_expirees(_StoreFactice(), org_ids=ids)
    assert purger_organisations_demo_expirees(_StoreFactice(), org_ids=ids) == {}

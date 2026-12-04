"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Objet : Historique des simulations — isolement par version GPKG courante

Régression : la vue GLOBALE de l'historique (`/simulations/bassin/tous/
historique`) ajoutait toutes les simulations du projet sans garde-fou de
version — les réseaux successivement importés (.inp, .gpkg, datasets)
mélangeaient leurs historiques. Désormais la vue globale applique le même
filtre `simulation_compatible_version_projet` que la vue par bassin.
================================================================================
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from api.core.auth import create_access_token, hash_password
from api.database import Base, SessionLocal, engine
from api.main import app
from api.models import Membership, Organization, Project, Simulation, User
from api.models_simulation import GpkgVersion


@pytest.fixture(scope="module", autouse=True)
def init_db_schema():
    Base.metadata.create_all(bind=engine)


@pytest.fixture
def ctx_historique():
    """Un projet avec DEUX versions GPKG : V1 (ancienne, remplacée) et
    V2 (courante). Sims estampillées V1, V2, et non estampillées
    (antérieure vs postérieure à V2)."""
    db = SessionLocal()
    prefix = "hist"
    org = Organization(id=f"{prefix}_org", name="Org Hist", slug="org-hist")
    user = User(id=f"{prefix}_u", email="hist@test.dz",
                password_hash=hash_password("HistPass2026!"),
                full_name="User Hist", email_verified=True)
    db.add_all([org, user])
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="admin"))

    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    proj = Project(id=f"{prefix}_proj", org_id=org.id, name="Projet Hist",
                   slug="projet-hist", is_archived=False)
    db.add(proj)
    db.flush()

    v1 = GpkgVersion(id=str(uuid.uuid4()), org_id=org.id, project_id=proj.id,
                     sha256="a" * 64, size_bytes=1,
                     storage_kind="ARTIFACT_STORE", storage_ref="k1",
                     created_at=t0)
    v2 = GpkgVersion(id=str(uuid.uuid4()), org_id=org.id, project_id=proj.id,
                     sha256="b" * 64, size_bytes=1,
                     storage_kind="ARTIFACT_STORE", storage_ref="k2",
                     created_at=t0 + timedelta(days=10))
    proj.gpkg_version_id = v2.id  # V2 = version COURANTE
    db.add_all([v1, v2])
    db.flush()

    def _sim(nom, vid, created, status="completed", cid="7"):
        return Simulation(
            id=str(uuid.uuid4()), org_id=org.id, project_id=proj.id,
            name=nom, status=status,
            summary_kpis={"cluster_id": cid, "parameters": {"cluster_id": cid}},
            gpkg_version_id=vid,
            created_at=created,
        )

    sims = [
        _sim("sim_v1", v1.id, t0 + timedelta(days=5)),
        _sim("sim_v2", v2.id, t0 + timedelta(days=11)),
        _sim("sim_v2_b", v2.id, t0 + timedelta(days=12)),
        # Non estampillée ANTERIEURE à V2 → exclue (autre état réseau)
        _sim("sim_legacy_old", None, t0 + timedelta(days=9)),
        # Non estampillée POSTÉRIEURE à V2 → tolérée (fallback temporel)
        _sim("sim_legacy_new", None, t0 + timedelta(days=13)),
    ]
    db.add_all(sims)
    db.commit()

    ctx = {
        "db": db, "org": org, "user": user, "proj": proj,
        "v1": v1, "v2": v2, "sims": sims,
        "token": create_access_token(
            {"sub": user.id, "org_id": org.id, "role": "admin"}),
    }
    yield ctx

    for s in sims:
        db.delete(s)
    db.delete(v1)
    db.delete(v2)
    db.delete(proj)
    for m in db.query(Membership).filter(Membership.user_id == user.id):
        db.delete(m)
    db.delete(user)
    db.delete(org)
    db.commit()
    db.close()


def test_historique_global_filtre_par_version_courante(ctx_historique):
    """GET /simulations/bassin/tous/historique ne retourne QUE les sims de
    la version GPKG courante (+ legacy tolérées par date)."""
    client = TestClient(app)
    resp = client.get(
        "/api/v1/simulations/bassin/tous/historique",
        headers={"Authorization": f"Bearer {ctx_historique['token']}"})
    assert resp.status_code == 200
    data = resp.json()
    noms = sorted(s["name"] for s in data["simulations"])
    assert noms == ["sim_legacy_new", "sim_v2", "sim_v2_b"]


def test_historique_bassin_filtre_par_version_courante(ctx_historique):
    """La vue par bassin applique le même garde-fou (non-régression)."""
    client = TestClient(app)
    resp = client.get(
        "/api/v1/simulations/bassin/7/historique",
        headers={"Authorization": f"Bearer {ctx_historique['token']}"})
    assert resp.status_code == 200
    data = resp.json()
    noms = sorted(s["name"] for s in data["simulations"])
    assert noms == ["sim_legacy_new", "sim_v2", "sim_v2_b"]

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Tests P1-48 — rétention des artefacts de simulation par plan
================================================================================
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest


@pytest.fixture
def db():
    from api.database import SessionLocal
    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


def _uid() -> str:
    return uuid.uuid4().hex[:10]


def test_purge_resultats_expires_par_plan(db, tmp_path, monkeypatch):
    """Les artefacts plus vieux que retention_days sont purgés ; les récents conservés."""
    monkeypatch.setenv("STORAGE_LOCAL_ROOT", str(tmp_path / "artifacts"))

    from api.core.storage import get_storage
    from api.models import Organization, Project, Simulation
    from workers.tasks.maintenance_tasks import purger_resultats_expires

    suffixe = _uid()
    org = Organization(id=f"org_ret_{suffixe}", name="Org Rétention",
                       slug=f"org-ret-{suffixe}", billing_plan="demo")  # 14 jours
    autre_org = Organization(id=f"org_ret2_{suffixe}", name="Org BET",
                             slug=f"org-ret2-{suffixe}", billing_plan="bet")  # 365 jours
    db.add_all([org, autre_org])
    db.flush()
    proj = Project(id=f"proj_ret_{suffixe}", org_id=org.id, name="Projet R",
                   source_gpkg_key="")
    proj2 = Project(id=f"proj_ret2_{suffixe}", org_id=autre_org.id, name="Projet B",
                    source_gpkg_key="")
    db.add_all([proj, proj2])
    db.flush()

    maintenant = datetime.now(UTC)
    vieille = Simulation(id=f"sim_old_{suffixe}", org_id=org.id, project_id=proj.id,
                         status="completed",
                         created_at=maintenant - timedelta(days=30))
    recente = Simulation(id=f"sim_new_{suffixe}", org_id=org.id, project_id=proj.id,
                         status="completed",
                         created_at=maintenant - timedelta(days=1))
    # Plan BET : même âge (30 j) mais sous le seuil 365 j → conservée
    bet_vieille = Simulation(id=f"sim_bet_{suffixe}", org_id=autre_org.id,
                             project_id=proj2.id, status="completed",
                             created_at=maintenant - timedelta(days=30))
    # Statut non terminal → jamais purgée même si vieille
    en_cours = Simulation(id=f"sim_run_{suffixe}", org_id=org.id, project_id=proj.id,
                          status="running",
                          created_at=maintenant - timedelta(days=60))
    db.add_all([vieille, recente, bet_vieille, en_cours])
    db.commit()

    store = get_storage()
    for sim in (vieille, recente, bet_vieille, en_cours):
        store.put_bytes(
            f"{org.id if sim.org_id == org.id else autre_org.id}/"
            f"{proj.id if sim.org_id == org.id else proj2.id}/"
            f"simulations/{sim.id}/result.json", b"{}")

    rapport = purger_resultats_expires()
    entree = rapport["organisations"][org.id]
    assert entree["retention_days"] == 14
    assert entree["simulations_exposees"] == 1  # seule 'vieille' (running exclue)
    assert entree["artefacts_purges"] >= 1

    assert not store.exists(f"{org.id}/{proj.id}/simulations/{vieille.id}/result.json")
    assert store.exists(f"{org.id}/{proj.id}/simulations/{recente.id}/result.json")
    assert store.exists(f"{org.id}/{proj.id}/simulations/{en_cours.id}/result.json")
    assert store.exists(f"{autre_org.id}/{proj2.id}/simulations/{bet_vieille.id}/result.json")

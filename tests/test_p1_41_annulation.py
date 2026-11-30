"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-11-30
Objet : Tests LOT P1-41 — annulation de simulation (endpoint /jobs/{id}/cancel,
        solveur coopératif, état CANCELLED, délai maximal par plan).
================================================================================
"""

import pytest
from api.core.jobs import controler_interruption, create_job, update_job
from api.database import SessionLocal
from api.models import Job, Simulation
from api.routes.jobs import cancel_job
from fastapi import HTTPException
from src.domain.moteur_swmm import execution_solver
from src.domain.moteur_swmm.execution_solver import (
    SimulationInterrompue,
    executer_solver_swmm,
)

from tests.async_jobs_support import (  # noqa: F401
    _construire_tenant,
    init_db_schema,
    test_setup,
)


def _job_running(db, setup):
    job = create_job(db, setup["org_a_id"], "simulation_swmm")
    sim = Simulation(id=job.id, org_id=setup["org_a_id"], status="running",
                     scenario_pluie="pluie_decennale", duree_heures=24.0)
    db.add(sim)
    update_job(db, job.id, status="running", progress=65)
    db.commit()
    return job, sim


def test_cancel_job_solde_job_et_simulation(test_setup):
    """POST /jobs/{id}/cancel → Job + Simulation 'cancelled', idempotent."""
    db = SessionLocal()
    try:
        job, sim = _job_running(db, test_setup)
        tenant = _construire_tenant(db, test_setup["org_a_id"],
                                    "ingenieur@regie-alpha.dz")

        res = cancel_job(job_id=job.id, tenant=tenant, db=db)
        assert res["status"] == "cancelled"

        db.refresh(job)
        db.refresh(sim)
        assert job.status == "cancelled"
        assert sim.status == "cancelled"

        # Idempotent : second appel ne change rien
        res2 = cancel_job(job_id=job.id, tenant=tenant, db=db)
        assert res2["status"] == "cancelled"
    finally:
        db.close()


def test_cancel_job_stealth_404(test_setup):
    """Un job d'une autre organisation est invisible (404)."""
    db = SessionLocal()
    try:
        job, _ = _job_running(db, test_setup)
        tenant_b = _construire_tenant(db, test_setup["org_b_id"],
                                      "ingenieur@dir-beta.dz")
        with pytest.raises(HTTPException) as exc:
            cancel_job(job_id=job.id, tenant=tenant_b, db=db)
        assert exc.value.status_code == 404
    finally:
        db.close()


def test_controler_interruption_cancelled(test_setup):
    """Le callable retourne 'cancelled' quand le Job est annulé en base."""
    db = SessionLocal()
    try:
        job, _ = _job_running(db, test_setup)
        # Premier check : job 'running' → None (et initialise le throttle)
        assert controler_interruption(job.id)() is None
        job.status = "cancelled"
        db.commit()
        # Nouveau callable : premier check lit la base → 'cancelled'
        assert controler_interruption(job.id)() == "cancelled"
    finally:
        db.close()


def test_controler_interruption_timeout():
    """timeout_s=0 → 'timeout' dès le premier appel."""
    check = controler_interruption("job-inexistant", timeout_s=-1)
    assert check() == "timeout"


def test_solveur_interrompu_par_controle(monkeypatch):
    """Le solveur pyswmm itère pas à pas et lève SimulationInterrompue."""

    class _FakeSimulation:
        def __init__(self, _path):
            self._pas = 0

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def __iter__(self):
            for _ in range(50):
                self._pas += 1
                yield self._pas

    monkeypatch.setattr(execution_solver, "Simulation", _FakeSimulation)

    appels = {"n": 0}

    def controle():
        appels["n"] += 1
        return "cancelled" if appels["n"] >= 3 else None

    with pytest.raises(SimulationInterrompue) as exc:
        executer_solver_swmm(";; fake inp", controle_interruption=controle)
    assert exc.value.motif == "cancelled"


def test_mnt_task_abandonne_si_annule(test_setup):
    """P1-42 — la tâche MNT sort immédiatement sur un job 'cancelled'."""
    from workers.tasks.mnt_tasks import run_mnt_extraction_task

    db = SessionLocal()
    try:
        job = create_job(db, test_setup["org_a_id"], "analyse_mnt",
                         network_id=test_setup["proj_a_id"])
        update_job(db, job.id, status="cancelled")
        res = run_mnt_extraction_task(
            job_id=job.id, org_id=test_setup["org_a_id"],
            network_id=test_setup["proj_a_id"])
        assert res["status"] == "cancelled"
        db.refresh(job)
        assert job.status == "cancelled"
    finally:
        db.close()


def test_solveur_sans_controle_execute_classique(monkeypatch):
    """Sans controle_interruption, sim.execute() est utilisé (régression)."""
    execute_appeles = {"n": 0}

    class _FakeSimulation:
        def __init__(self, _path):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self):
            execute_appeles["n"] += 1

        def __iter__(self):
            return iter(())

    monkeypatch.setattr(execution_solver, "Simulation", _FakeSimulation)
    rpt, _inp = executer_solver_swmm(";; fake inp")
    assert execute_appeles["n"] == 1
    assert rpt == ""

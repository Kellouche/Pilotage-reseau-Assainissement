"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Tests LOT P1-38 — POST /simulations/run asynchrone (202 + job_id Celery).

Couvre : bifurcation SIM_SYNC_FOR_TESTS, validations conservées (projet,
quotas, bassin, stealth 404, broker 503), transmission des identités
ORM/moteur au worker, et parité d'empreinte de cache.
================================================================================
"""

import pytest
import workers.tasks.swmm_tasks as swmm_tasks_module
from api.core.jobs import create_job
from api.database import SessionLocal
from api.models import Job, Simulation
from api.routes.simulations_run import SimulationRunRequest, run_native_swmm_simulation
from fastapi import HTTPException

from tests.async_jobs_support import (  # noqa: F401
    _construire_tenant,
    init_db_schema,
    test_setup,
)


class _FakeTacheCelery:
    """Substitut de tâche Celery : capture les arguments de .delay()/apply_async()."""

    def __init__(self, erreur=None):
        self.appels = []
        self.task_ids = []
        self.erreur = erreur

    def delay(self, **kwargs):
        if self.erreur is not None:
            raise self.erreur
        self.appels.append(kwargs)
        return "fake-task-id"

    def apply_async(self, kwargs=None, task_id=None, **_kw):
        if self.erreur is not None:
            raise self.erreur
        self.appels.append(dict(kwargs or {}))
        self.task_ids.append(task_id)
        return "fake-task-id"


def _patch_tache(monkeypatch, fake):
    monkeypatch.setattr(swmm_tasks_module, "run_swmm_simulation_task", fake)


def _payload(**kw):
    base = {"cluster_id": 101, "scenario_key": "pluie_decennale"}
    base.update(kw)
    return SimulationRunRequest(**base)


def _tenant(db, setup):
    return _construire_tenant(db, setup["org_a_id"], "ingenieur@regie-alpha.dz")


def test_run_async_202_job_et_simulation(test_setup, monkeypatch):
    """Défaut async : 202 + job_id, Job pending, Simulation créée, tâche publiée."""
    monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "false")
    fake = _FakeTacheCelery()
    _patch_tache(monkeypatch, fake)
    db = SessionLocal()
    tenant = _tenant(db, test_setup)

    resp = run_native_swmm_simulation(payload=_payload(), db=db, tenant=tenant)
    assert resp.status_code == 202
    body = resp.body and __import__("json").loads(resp.body)
    assert body["status"] == "queued"
    assert body["job_id"]
    assert body["simulation_id"] == body["job_id"]

    job = db.query(Job).filter_by(id=body["job_id"]).first()
    assert job is not None and job.status == "pending"
    assert job.job_type == "simulation_swmm"

    sim = db.query(Simulation).filter_by(id=body["job_id"]).first()
    assert sim is not None and sim.status == "pending"
    assert sim.project_id == test_setup["proj_a_id"]

    assert len(fake.appels) == 1
    appel = fake.appels[0]
    assert appel["job_id"] == body["job_id"]
    assert appel["org_id"] == test_setup["org_a_id"]
    assert appel["network_id"] == test_setup["proj_a_id"]
    params = appel["parameters"]
    assert params["cluster_id"] == test_setup["cluster_a_id"]
    assert params["cluster_id_brut"] == 101
    assert params["project_id"] == test_setup["proj_a_id"]
    assert params["simulation_id"] == body["job_id"]
    db.close()


def test_run_async_bassin_manquant_400(test_setup, monkeypatch):
    """Sans cluster_id ni bassin_ref : 400 (règle sectorisation) conservée."""
    monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "false")
    fake = _FakeTacheCelery()
    _patch_tache(monkeypatch, fake)
    db = SessionLocal()
    tenant = _tenant(db, test_setup)

    with pytest.raises(HTTPException) as exc:
        run_native_swmm_simulation(
            payload=SimulationRunRequest(cluster_id=None), db=db, tenant=tenant)
    assert exc.value.status_code == 400
    assert fake.appels == []
    db.close()


def test_run_async_cluster_autre_org_404(test_setup, monkeypatch):
    """Cluster d'une autre organisation : stealth 404, aucune publication."""
    monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "false")
    fake = _FakeTacheCelery()
    _patch_tache(monkeypatch, fake)
    db = SessionLocal()
    from api.models import Cluster, Project
    proj_b = Project(id="proj_beta_run", org_id=test_setup["org_b_id"],
                     name="Réseau Beta", slug="net-beta-run")
    db.add(proj_b)
    db.flush()
    cluster_b = Cluster(id=505, org_id=test_setup["org_b_id"],
                        network_id=proj_b.id, nom="Bassin Beta")
    db.add(cluster_b)
    db.commit()

    tenant = _tenant(db, test_setup)
    with pytest.raises(HTTPException) as exc:
        run_native_swmm_simulation(payload=_payload(cluster_id=505),
                                   db=db, tenant=tenant)
    assert exc.value.status_code == 404
    assert fake.appels == []
    db.delete(cluster_b)
    db.delete(proj_b)
    db.commit()
    db.close()


def test_run_async_broker_indisponible_503(test_setup, monkeypatch):
    """Broker Celery en échec : 503, job et simulation FAILED (pas d'orphelin)."""
    monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "false")
    fake = _FakeTacheCelery(erreur=ConnectionError("broker Redis injoignable"))
    _patch_tache(monkeypatch, fake)
    db = SessionLocal()
    tenant = _tenant(db, test_setup)

    with pytest.raises(HTTPException) as exc:
        run_native_swmm_simulation(payload=_payload(), db=db, tenant=tenant)
    assert exc.value.status_code == 503

    jobs = (db.query(Job)
            .filter_by(org_id=test_setup["org_a_id"],
                       job_type="simulation_swmm").all())
    assert jobs and jobs[-1].status == "failed"
    assert "Broker Celery indisponible" in (jobs[-1].error_message or "")
    sim = db.query(Simulation).filter_by(id=jobs[-1].id).first()
    assert sim is not None and sim.status == "failed"
    db.close()


def test_run_async_drapeau_sync_conserve_chemin_synchrone(test_setup, monkeypatch):
    """SIM_SYNC_FOR_TESTS=true : la route n'emprunte PAS le lanceur async
    (le moteur synchrone est tenté — ici il échoue sur le GPKG factice,
    ce qui prouve que le chemin synchrone est bien emprunté)."""
    monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "true")
    fake = _FakeTacheCelery()
    _patch_tache(monkeypatch, fake)
    db = SessionLocal()
    tenant = _tenant(db, test_setup)

    with pytest.raises(HTTPException) as exc:
        run_native_swmm_simulation(payload=_payload(), db=db, tenant=tenant)
    # Le chemin synchrone tente le moteur (GPKG factice → erreur 500),
    # jamais une publication Celery.
    assert exc.value.status_code in (400, 422, 500)
    assert fake.appels == []
    db.close()


# ============================================================
# Service : identité moteur + cache async (executer_en_async)
# ============================================================

def _patch_moteur_et_apports(monkeypatch, capture):
    """Neutralise les étapes coûteuses : apports DWF et moteur SWMM."""
    import api.services.apports_dwf_service as apports_mod
    import api.services.simulation_service as svc

    monkeypatch.setattr(
        apports_mod, "preparer_apports_pour_simulation",
        lambda *a, **k: ([], {}))

    def _fake_moteur(gpkg_path, params_exec, **kwargs):
        capture.append(dict(params_exec))
        return {
            "node_results": {"N1": {"head": 1.0}},
            "conduit_results": {"C1": {"flow": 0.5}},
            "meta": {"conduits_count": 1, "junctions_count": 1,
                     "bassin_nom": "Test"},
            "peak_outflow_m3s": 0.5,
        }
    monkeypatch.setattr(svc, "executer_moteur_swmm", _fake_moteur)


def test_async_moteur_cluster_id_et_cache(test_setup, monkeypatch, tmp_path):
    """executer_en_async : `moteur_cluster_id` pilote le moteur et le nom
    du fichier de cache ; `cluster_id` ORM reste l'identité de validation.
    Un second appel identique est servi par le cache (moteur non rappelé)."""
    import api.services.simulation_service as svc

    monkeypatch.setenv("STORAGE_LOCAL_ROOT", str(tmp_path / "storage"))
    capture = []
    _patch_moteur_et_apports(monkeypatch, capture)

    db = SessionLocal()
    org_id = test_setup["org_a_id"]
    proj_id = test_setup["proj_a_id"]

    params = {
        "scenario_key": "pluie_decennale",
        "duree_heures": 24.0,
        "cluster_id": test_setup["cluster_a_id"],
        "cluster_id_brut": test_setup["cluster_a_id"],
        "moteur_cluster_id": "EXUTOIRE_TEST_1",
        "project_id": proj_id,
    }
    res1 = svc.executer_en_async(
        db, org_id=org_id, project_id=proj_id,
        cluster_id=test_setup["cluster_a_id"], parameters=params)
    assert res1["param_hash"]
    assert len(capture) == 1
    # Le moteur reçoit l'identité MOTEUR, pas la PK ORM.
    assert capture[0]["cluster_id"] == "EXUTOIRE_TEST_1"
    # Les clés de transport nefuient pas vers le moteur.
    assert "moteur_cluster_id" not in capture[0]
    assert "cluster_id_brut" not in capture[0]

    # Second appel identique → cache-hit : le moteur n'est PAS rappelé.
    res2 = svc.executer_en_async(
        db, org_id=org_id, project_id=proj_id,
        cluster_id=test_setup["cluster_a_id"], parameters=params)
    assert res2["param_hash"] == res1["param_hash"]
    assert len(capture) == 1
    db.close()


def test_async_sans_moteur_cluster_id_comportement_historique(
        test_setup, monkeypatch, tmp_path):
    """Sans `moteur_cluster_id`, cluster_id ORM sert d'identité moteur
    (compatibilité avec POST /simulations existant)."""
    import api.services.simulation_service as svc

    monkeypatch.setenv("STORAGE_LOCAL_ROOT", str(tmp_path / "storage"))
    capture = []
    _patch_moteur_et_apports(monkeypatch, capture)

    db = SessionLocal()
    params = {
        "scenario_pluie": "pluie_decennale",
        "duree_heures": 24.0,
        "cluster_id": test_setup["cluster_a_id"],
        "project_id": test_setup["proj_a_id"],
    }
    svc.executer_en_async(
        db, org_id=test_setup["org_a_id"],
        project_id=test_setup["proj_a_id"],
        cluster_id=test_setup["cluster_a_id"], parameters=params)
    assert capture[0]["cluster_id"] == test_setup["cluster_a_id"]
    db.close()

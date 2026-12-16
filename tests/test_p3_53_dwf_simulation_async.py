"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : Tests P3-53, simulation asynchrone et apports DWF.

Constat du propriétaire : la simulation par défaut d'un bassin échouait
sans rien afficher. Un apport DWF hérité du réseau précédent (nœud absent
du réseau réimporté) faisait échouer le job asynchrone, qui validait tous
les apports du projet alors que le chemin synchrone les filtre par bassin.

Couvre :
  - le job asynchrone transmet le bassin au filtrage des apports ;
  - un apport hors du bassin n'empêche plus la simulation du bassin ;
  - la route asynchrone refuse un apport non réconcilié du bassin par le
    même 422 détaillé que le chemin synchrone, sans créer de job ;
  - dwf_actif=False reste une désactivation explicite (202).
================================================================================
"""

import pytest
import workers.tasks.swmm_tasks as swmm_tasks_module
from api.models import ApportDwf, Job, Simulation
from api.services import apports_dwf_service
from api.services.apports_dwf_service import (
    ApportsDwfIncompatiblesError,
    preparer_apports_pour_simulation,
)
from starlette.testclient import TestClient

from tests.test_apports_dwf_versions import META_LEGACY, _h, app, ctx_p14  # noqa: F401


class _FausseTache:
    """Substitut de tâche Celery : enregistre les lancements."""

    def __init__(self):
        self.appels = []

    def apply_async(self, kwargs=None, task_id=None, **_kw):
        self.appels.append(dict(kwargs or {}))
        return "fausse-tache"

    def delay(self, **kwargs):
        self.appels.append(kwargs)
        return "fausse-tache"


def _ajouter_apport_non_estampille(ctx, id_apport, noeud):
    """Apport actif sans estampille de version : toujours incompatible."""
    db = ctx["db"]
    a = ApportDwf(id=id_apport, org_id=ctx["proj"].org_id,
                  project_id=ctx["proj"].id, node_id=noeud, nature="autre",
                  mode_determination="debit", debit_moyen_m3s=0.001,
                  profile_key="constant", actif=True)
    db.add(a)
    db.commit()
    return a


def _bassin_limite_a(monkeypatch, noeuds):
    """Le bassin ne contient que `noeuds` (résolution spatiale simulée)."""
    import api.routes.apports as routes_apports
    monkeypatch.setattr(routes_apports, "_noeuds_cluster_gpkg",
                        lambda *_a, **_k: set(noeuds))


def test_apport_hors_bassin_ignore(ctx_p14, monkeypatch):
    """Cas du propriétaire : l'apport porte sur un nœud hors du bassin
    simulé, il ne doit pas faire échouer la simulation de ce bassin."""
    _bassin_limite_a(monkeypatch, {"REG_B2"})
    _ajouter_apport_non_estampille(ctx_p14, "p353_hors", "2557")
    apports, info = preparer_apports_pour_simulation(
        ctx_p14["db"], ctx_p14["proj"], dwf_actif=None,
        version_meta=META_LEGACY, gpkg_path=ctx_p14["gpkg"],
        cluster_id=ctx_p14["cluster"].id)
    assert apports == []
    assert info["apports_dwf_count"] == 0


def test_apport_du_bassin_toujours_refuse(ctx_p14, monkeypatch):
    """Le filtre ne relâche pas la règle : un apport non réconcilié du
    bassin reste refusé."""
    _bassin_limite_a(monkeypatch, {"REG_B1"})
    _ajouter_apport_non_estampille(ctx_p14, "p353_dedans", "REG_B1")
    with pytest.raises(ApportsDwfIncompatiblesError) as exc:
        preparer_apports_pour_simulation(
            ctx_p14["db"], ctx_p14["proj"], dwf_actif=None,
            version_meta=META_LEGACY, gpkg_path=ctx_p14["gpkg"],
            cluster_id=ctx_p14["cluster"].id)
    assert exc.value.details[0]["node_id"] == "REG_B1"


def test_job_async_transmet_le_bassin(ctx_p14, monkeypatch):
    """executer_en_async passe le bassin au filtrage des apports, comme le
    chemin synchrone (parité)."""
    from api.services.simulation_service import executer_en_async

    capture = {}

    class _Arret(Exception):
        pass

    def _espion(*_a, **kw):
        capture.update(kw)
        raise _Arret()

    monkeypatch.setattr(apports_dwf_service,
                        "preparer_apports_pour_simulation", _espion)
    with pytest.raises(_Arret):
        executer_en_async(
            db=ctx_p14["db"], org_id=ctx_p14["proj"].org_id,
            project_id=ctx_p14["proj"].id,
            cluster_id=ctx_p14["cluster"].id,
            parameters={"scenario_pluie": "temps_sec_pur",
                        "duree_heures": 2.0},
            simulation_id=None)
    assert capture.get("cluster_id") == ctx_p14["cluster"].id
    _nettoyer_jobs(ctx_p14["db"], ctx_p14["proj"].id)


def _lancer_async(ctx, monkeypatch, **extra):
    monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "false")
    tache = _FausseTache()
    monkeypatch.setattr(swmm_tasks_module, "run_swmm_simulation_task", tache)
    corps = {"cluster_id": ctx["cluster"].id,
             "scenario_key": "temps_sec_pur", "duree_heures": 2.0,
             "project_id": ctx["proj"].id}
    corps.update(extra)
    r = TestClient(app).post("/api/v1/simulations/run", json=corps,
                             headers=_h(ctx["token"]))
    return r, tache


def _nettoyer_jobs(db, project_id):
    for sim in db.query(Simulation).filter(Simulation.project_id == project_id):
        db.delete(sim)
    for job in db.query(Job).filter(Job.network_id == project_id):
        db.delete(job)
    db.commit()


def test_route_async_refuse_avant_le_job(ctx_p14, monkeypatch):
    """Apport non réconcilié du bassin : 422 détaillé immédiat, aucun job
    créé ni tâche publiée."""
    _ajouter_apport_non_estampille(ctx_p14, "p353_route", "REG_B1")
    r, tache = _lancer_async(ctx_p14, monkeypatch)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail["apports_incompatibles"][0]["node_id"] == "REG_B1"
    assert tache.appels == []
    db = ctx_p14["db"]
    db.expire_all()
    assert db.query(Job).filter(
        Job.network_id == ctx_p14["proj"].id).count() == 0


def test_route_async_dwf_desactive_lance(ctx_p14, monkeypatch):
    """dwf_actif=False : aucune validation DWF, la simulation est lancée."""
    _ajouter_apport_non_estampille(ctx_p14, "p353_off", "REG_B1")
    r, tache = _lancer_async(ctx_p14, monkeypatch, dwf_actif=False)
    assert r.status_code == 202, r.text
    assert len(tache.appels) == 1
    _nettoyer_jobs(ctx_p14["db"], ctx_p14["proj"].id)

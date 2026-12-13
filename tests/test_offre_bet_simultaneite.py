"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Tests D-02 et D-03 (audit offre BET) — plafond de 3 calculs SWMM
        simultanés en voie asynchrone (production) : 3 acceptés, le 4e refusé
        (403) ; puis course entre deux requêtes parallèles quand 2 calculs
        sont déjà actifs.
================================================================================
"""

import json
import threading

import api.core.quotas as quotas_module
import pytest
import workers.tasks.swmm_tasks as swmm_tasks_module
from api.database import SessionLocal
from api.models import Job, Organization
from api.routes.simulations_run import SimulationRunRequest, run_native_swmm_simulation
from fastapi import HTTPException

from tests.async_jobs_support import (  # noqa: F401
    _construire_tenant,
    init_db_schema,
    test_setup,
)
from tests.test_p1_38_run_async import _FakeTacheCelery, _payload


@pytest.fixture
def bet_async(test_setup, monkeypatch):
    """Organisation Alpha passée en plan BET actif, voie asynchrone, Celery factice."""
    monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "false")
    fake = _FakeTacheCelery()
    monkeypatch.setattr(swmm_tasks_module, "run_swmm_simulation_task", fake)
    db = SessionLocal()
    org = db.query(Organization).filter_by(id=test_setup["org_a_id"]).first()
    org.billing_plan = "bet"
    org.billing_status = "active"
    db.commit()
    db.close()
    return {"setup": test_setup, "fake": fake}


def _tenant(db, setup):
    return _construire_tenant(db, setup["org_a_id"], "ingenieur@regie-alpha.dz")


def _jobs_actifs(db, org_id):
    return (db.query(Job)
            .filter(Job.org_id == org_id, Job.job_type == "simulation_swmm",
                    Job.status.in_(["pending", "queued", "running"]))
            .count())


def test_bet_trois_calculs_acceptes_quatrieme_refuse(bet_async):
    """D-02 : 3 POST /simulations/run acceptés (202), le 4e refusé (403) avec
    le message de quota simultané du plan BET."""
    setup = bet_async["setup"]
    db = SessionLocal()
    tenant = _tenant(db, setup)

    for _ in range(3):
        resp = run_native_swmm_simulation(payload=_payload(), db=db, tenant=tenant)
        assert resp.status_code == 202
        assert json.loads(resp.body)["job_id"]
    assert _jobs_actifs(db, setup["org_a_id"]) == 3

    with pytest.raises(HTTPException) as exc:
        run_native_swmm_simulation(payload=_payload(), db=db, tenant=tenant)
    assert exc.value.status_code == 403
    assert "calculs SWMM simultanés" in exc.value.detail
    assert "Bureau d'Études (BET)" in exc.value.detail
    assert "(3/3)" in exc.value.detail
    assert _jobs_actifs(db, setup["org_a_id"]) == 3
    assert len(bet_async["fake"].appels) == 3
    db.close()


def _lancer_en_parallele(setup, nb_fils, barriere_apres_comptage, monkeypatch):
    """Lance `nb_fils` requêtes /run simultanées (une session par fil).
    Si `barriere_apres_comptage`, force les fils à avoir tous fini le comptage
    des calculs actifs avant que l'un d'eux ne crée son Job."""
    resultats = []
    verrou = threading.Lock()
    depart = threading.Barrier(nb_fils)
    apres_comptage = threading.Barrier(nb_fils, timeout=20)
    original = quotas_module.check_concurrent_simulations_quota

    def _controle(session, org):
        verdict = original(session, org)
        if barriere_apres_comptage:
            apres_comptage.wait()
        return verdict

    monkeypatch.setattr(quotas_module, "check_concurrent_simulations_quota", _controle)

    def _fil():
        s = SessionLocal()
        try:
            tenant = _tenant(s, setup)
            depart.wait()
            r = run_native_swmm_simulation(payload=_payload(), db=s, tenant=tenant)
            with verrou:
                resultats.append(r.status_code)
        except HTTPException as e:
            with verrou:
                resultats.append(e.status_code)
        except Exception as e:  # noqa: BLE001 — consigné tel quel
            with verrou:
                resultats.append(f"{type(e).__name__}: {e}")
        finally:
            s.close()

    fils = [threading.Thread(target=_fil) for _ in range(nb_fils)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=60)
    return resultats


def _preparer_deux_actifs(setup):
    db = SessionLocal()
    tenant = _tenant(db, setup)
    for _ in range(2):
        assert run_native_swmm_simulation(
            payload=_payload(), db=db, tenant=tenant).status_code == 202
    assert _jobs_actifs(db, setup["org_a_id"]) == 2
    db.close()


@pytest.mark.xfail(
    strict=True,
    reason="D-03 : contrôle « compter puis créer » non atomique — quand deux "
           "requêtes ont toutes deux compté 2 calculs actifs avant que l'une "
           "crée son Job, les deux sont acceptées (4 calculs actifs pour un "
           "plafond BET de 3).")
def test_course_deux_requetes_avec_deux_actifs_entrelacement_force(bet_async, monkeypatch):
    """D-03 (entrelacement forcé par barrière après le comptage) : au plus 3
    calculs actifs doivent subsister."""
    setup = bet_async["setup"]
    _preparer_deux_actifs(setup)
    resultats = _lancer_en_parallele(setup, 2, True, monkeypatch)
    db = SessionLocal()
    actifs = _jobs_actifs(db, setup["org_a_id"])
    db.close()
    print(f"D-03 entrelacement forcé : réponses={resultats} ; actifs={actifs}")
    assert actifs <= 3, f"plafond BET dépassé : {actifs} calculs actifs, réponses={resultats}"


def test_course_deux_requetes_avec_deux_actifs_sans_forcage(bet_async, monkeypatch):
    """D-03 (sans barrière, fenêtre de course naturelle, 15 essais) : résultat
    mesuré, consigné dans la sortie (`pytest -s`). Aucune hypothèse sur le
    dépassement : l'assertion ne porte que sur l'intégrité (aucune exception
    inattendue hors 202/403)."""
    setup = bet_async["setup"]
    maxi_actifs = 0
    depassements = 0
    autres = []
    for _essai in range(15):
        db = SessionLocal()
        db.query(Job).filter(Job.org_id == setup["org_a_id"]).delete()
        db.commit()
        db.close()
        _preparer_deux_actifs(setup)
        resultats = _lancer_en_parallele(setup, 2, False, monkeypatch)
        db = SessionLocal()
        actifs = _jobs_actifs(db, setup["org_a_id"])
        db.close()
        maxi_actifs = max(maxi_actifs, actifs)
        depassements += 1 if actifs > 3 else 0
        autres += [r for r in resultats if r not in (202, 403)]
        monkeypatch.undo()
        monkeypatch.setenv("SIM_SYNC_FOR_TESTS", "false")
        monkeypatch.setattr(swmm_tasks_module, "run_swmm_simulation_task",
                            bet_async["fake"])
    print(f"D-03 sans forçage : 15 essais, dépassements={depassements}, "
          f"max actifs={maxi_actifs}, réponses inattendues={autres}")
    assert not autres

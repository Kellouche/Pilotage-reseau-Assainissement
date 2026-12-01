"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Non-régression — la suppression d'une simulation ne doit JAMAIS
        effacer un fichier cache de calcul partagé avec une autre
        simulation (référence pendante → repli silencieux sur une sim
        plus ancienne : cotes synthétiques, mauvais bassin).
================================================================================
"""

import json
from pathlib import Path

from api.database import SessionLocal
from api.models_simulation import Simulation
from api.services.simulation_execution_service import supprimer_simulation

from tests.async_jobs_support import test_setup  # noqa: F401


def _sim_minimal(db, sim_id, org_id, proj_id, cle):
    sim = Simulation(
        id=sim_id, org_id=org_id, project_id=proj_id,
        name=f"Sim {sim_id}", status="completed",
        results_s3_key=cle, summary_kpis={},
    )
    db.add(sim)
    db.commit()
    return sim


def test_suppression_conserve_cache_partage(test_setup, tmp_path):
    """Deux simulations pointant le même cache : la 1re suppression conserve
    le fichier, la 2e (plus aucune référence) le supprime."""
    db = SessionLocal()
    org_id = test_setup["org_a_id"]
    proj_id = test_setup["proj_a_id"]

    cache = tmp_path / "sim_partage.json"
    cache.write_text(json.dumps({"meta": {}, "node_results": {}}), encoding="utf-8")
    cle = str(cache)

    sim1 = _sim_minimal(db, "sim_partage_1", org_id, proj_id, cle)
    sim2 = _sim_minimal(db, "sim_partage_2", org_id, proj_id, cle)

    # 1. Suppression de la première : le fichier DOIT survivre
    statut1 = supprimer_simulation(sim1, db)
    assert statut1["db"] is True
    assert statut1["cache"] == "partage"
    assert cache.is_file(), "Cache partagé effacé alors que sim_partage_2 y pointe encore !"

    # 2. Suppression de la seconde : plus aucune référence → fichier supprimé
    statut2 = supprimer_simulation(sim2, db)
    assert statut2["db"] is True
    assert statut2["cache"] is True
    assert not cache.exists(), "Cache orphelin non supprimé après la dernière référence."

    db.close()


def test_suppression_cache_exclusif_supprime_fichier(test_setup, tmp_path):
    """Un cache référencé par UNE SEULE simulation est supprimé normalement."""
    db = SessionLocal()
    org_id = test_setup["org_a_id"]
    proj_id = test_setup["proj_a_id"]

    cache = tmp_path / "sim_exclusif.json"
    cache.write_text(json.dumps({"meta": {}}), encoding="utf-8")

    sim = _sim_minimal(db, "sim_exclusif_1", org_id, proj_id, str(cache))
    statut = supprimer_simulation(sim, db)

    assert statut["db"] is True
    assert statut["cache"] is True
    assert not cache.exists()
    db.close()


def test_suppression_cache_partage_normalisation_chemins(test_setup, tmp_path):
    """La détection de partage tolère les variantes de séparateurs
    (barre oblique vs antislash Windows) et le relatif/absolu exact."""
    db = SessionLocal()
    org_id = test_setup["org_a_id"]
    proj_id = test_setup["proj_a_id"]

    cache = tmp_path / "sim_norm.json"
    cache.write_text("{}", encoding="utf-8")
    # Variante avec séparateurs inversés (Windows accepte les deux)
    cle_variante = str(cache).replace("\\", "/")

    sim1 = _sim_minimal(db, "sim_norm_1", org_id, proj_id, str(cache))
    _sim_minimal(db, "sim_norm_2", org_id, proj_id, cle_variante)

    statut = supprimer_simulation(sim1, db)
    assert statut["cache"] == "partage"
    assert cache.is_file()
    db.close()

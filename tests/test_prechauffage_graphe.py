"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P3-31 — préchauffage du graphe sur les GPKG effectifs des projets
        actifs (plus jamais la clé « default » inutilisée)
================================================================================
"""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import api.routes.clusters as clusters
import api.services.prechauffage_graphe_service as prechauffage
import api.services.simulation_cache_service as cache_service
import pytest
from api.database import SessionLocal
from api.models import Organization, Project, Simulation


@pytest.fixture
def projets_dates():
    """Trois projets simulés « dans le futur » (en tête de classement quel que
    soit le contenu partagé de la base de test), dont un archivé."""
    db = SessionLocal()
    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"org_pre_{sfx}", name="Org préchauffage", slug=f"org-pre-{sfx}")
    base = datetime(2099, 1, 1, tzinfo=UTC)
    ancien = Project(id=f"p_ancien_{sfx}", org_id=org.id, name="ancien", is_archived=False)
    recent = Project(id=f"p_recent_{sfx}", org_id=org.id, name="récent", is_archived=False)
    archive = Project(id=f"p_archive_{sfx}", org_id=org.id, name="archivé", is_archived=True)
    db.add_all([org, ancien, recent, archive])
    db.flush()
    sims = [
        Simulation(id=f"s1_{sfx}", org_id=org.id, project_id=ancien.id, created_at=base),
        Simulation(id=f"s2_{sfx}", org_id=org.id, project_id=recent.id,
                   created_at=base + timedelta(days=1)),
        Simulation(id=f"s3_{sfx}", org_id=org.id, project_id=archive.id,
                   created_at=base + timedelta(days=2)),
    ]
    db.add_all(sims)
    db.commit()
    yield db, {"ancien": ancien.id, "recent": recent.id, "archive": archive.id}
    for obj in sims + [ancien, recent, archive, org]:
        db.delete(obj)
    db.commit()
    db.close()


def test_projets_classes_par_derniere_simulation_hors_archives(projets_dates):
    db, ids = projets_dates
    assert prechauffage.projets_a_prechauffer(db, 2) == [ids["recent"], ids["ancien"]]


def test_limite_nulle_desactive_le_prechauffage(projets_dates):
    db, _ids = projets_dates
    assert prechauffage.projets_a_prechauffer(db, 0) == []
    assert prechauffage.prechauffer_graphes(limite=0) == []


def test_prechauffe_les_chemins_effectifs_sans_doublon_et_tolere_les_echecs(monkeypatch):
    """Chaque GPKG effectif est préchauffé une fois via _get_graph (même
    chaîne de chemin que le moteur) ; un échec n'interrompt pas les autres."""
    chemins = {"p1": Path("data/.gpkg_cache/a.gpkg"), "p2": Path("data/.gpkg_cache/a.gpkg"),
               "p3": None, "p4": Path("data/.gpkg_cache/b.gpkg"), "p5": Path("data/.gpkg_cache/c.gpkg")}
    monkeypatch.setattr(prechauffage, "projets_a_prechauffer", lambda db, limite: list(chemins))
    monkeypatch.setattr(cache_service, "resoudre_gpkg_effectif_pour_projet",
                        lambda db, proj: chemins[proj.id])

    class _Projet:
        def __init__(self, pid):
            self.id = pid

    class _Session:
        def get(self, _modele, pid):
            return _Projet(pid)

        def close(self):
            pass

    import api.database as database
    monkeypatch.setattr(database, "SessionLocal", _Session)
    appels = []

    def _faux_graphe(chemin):
        appels.append(chemin)
        if chemin.endswith("b.gpkg"):
            raise RuntimeError("GPKG illisible")
        return object()

    monkeypatch.setattr(clusters, "_get_graph", _faux_graphe)
    prets = prechauffage.prechauffer_graphes(limite=5)
    attendus = [str(Path("data/.gpkg_cache/a.gpkg")), str(Path("data/.gpkg_cache/b.gpkg")),
                str(Path("data/.gpkg_cache/c.gpkg"))]
    assert appels == attendus
    assert prets == [attendus[0], attendus[2]]
    assert "default" not in appels


def test_warm_graph_cache_passe_par_get_graph(monkeypatch):
    """/graph/rebuild : le préchauffage alimente la clé lue par les simulations."""
    import api.routes.clusters_calcul as calcul
    appels = []
    monkeypatch.setattr(calcul, "_get_graph", lambda chemin: appels.append(chemin))
    calcul._warm_graph_cache(Path("data/.gpkg_cache/x.gpkg"))
    assert appels == [str(Path("data/.gpkg_cache/x.gpkg"))]

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-14
Date de modification : 2026-12-14
Objet : Tests P6-10 — les jeux EPA du catalogue sont des réseaux SANS
        projection : aucun CRS déclaré dans les GeoPackage, version chargée
        en mode local (grille X/Y, pas de fond OpenStreetMap), coordonnées
        servies telles quelles ; le réseau témoin (projeté) reste sur la carte.
================================================================================
"""

import uuid
from pathlib import Path

import geopandas as gpd
import pytest
from api.core.auth import create_access_token, hash_password
from api.database import SessionLocal, init_db
from api.main import app
from api.models import GpkgVersion, Membership, Organization, Project, User
from api.routes.network_datasets import CHEMINS_DATASETS
from api.services.gpkg_versions_crs import detecter_crs_gpkg
from starlette.testclient import TestClient

JEUX_EPA = ["epa_example1", "epa_example3", "epa_example4", "epa_example5", "epa_example6"]


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def ctx(db):
    init_db()
    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"epo_{sfx}", name="Org EPA", slug=f"org-epo-{sfx}",
                       billing_plan="demo")
    user = User(id=f"epu_{sfx}", email=f"epo_{sfx}@test.dz",
                password_hash=hash_password("EpoPass2026!"),
                full_name="Admin EPA", email_verified=True)
    mem = Membership(org_id=org.id, user_id=user.id, role="admin")
    db.add_all([org, user, mem])
    db.commit()
    org_id, user_id = org.id, user.id
    token = create_access_token({"sub": user_id, "org_id": org_id, "role": "admin"})
    yield {"headers": {"Authorization": f"Bearer {token}"}}
    db.rollback()
    projets = [p.id for p in db.query(Project).filter(Project.org_id == org_id)]
    db.query(GpkgVersion).filter(GpkgVersion.project_id.in_(projets)).delete(
        synchronize_session=False)
    db.query(Project).filter(Project.org_id == org_id).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id == org_id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id == org_id).delete(synchronize_session=False)
    db.commit()


@pytest.mark.parametrize("jeu", JEUX_EPA)
def test_gpkg_epa_sans_projection_declaree(jeu):
    """Aucun GeoPackage EPA ne déclare de projection (l'UTM 31N d'origine
    était fictive : les exemples EPA sont en coordonnées d'ingénierie)."""
    chemin = Path(CHEMINS_DATASETS[jeu])
    assert chemin.exists(), chemin
    assert detecter_crs_gpkg(chemin) is None


@pytest.mark.parametrize("jeu", JEUX_EPA)
def test_jeu_epa_charge_en_mode_local(ctx, jeu):
    """Chargé depuis le catalogue, un jeu EPA est servi en mode local avec
    ses coordonnées brutes (aucune reprojection vers WGS84)."""
    client = TestClient(app)
    r = client.post(f"/api/v1/network/load-dataset/{jeu}", headers=ctx["headers"])
    assert r.status_code == 200, r.text

    r = client.get("/api/v1/layers", headers=ctx["headers"])
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["mode_local"] is True
    assert corps["crs_source"] == "local"
    assert corps["snapshot"]["crs_source"] == "local"

    brut = gpd.read_file(CHEMINS_DATASETS[jeu], layer="regards")
    attendus = {(round(p.x, 3), round(p.y, 3)) for p in brut.geometry}
    servis = {
        (round(f["geometry"]["coordinates"][0], 3), round(f["geometry"]["coordinates"][1], 3))
        for f in corps["couches"]["regards"]["features"]
    }
    assert servis and servis <= attendus


def test_reseau_temoin_reste_projete(ctx):
    """Le réseau témoin (UTM 31N réel) garde le fond de carte."""
    client = TestClient(app)
    r = client.post("/api/v1/network/load-dataset/demo_temoin", headers=ctx["headers"])
    assert r.status_code == 200, r.text
    corps = client.get("/api/v1/layers", headers=ctx["headers"]).json()
    assert corps["mode_local"] is False


@pytest.mark.parametrize("jeu", JEUX_EPA)
def test_graphe_complet_sans_projection(jeu):
    """Sans projection, le graphe garde toutes les conduites (avant P6-10 :
    reprojection UTM 31 forcée → regards perdus, 0 tronçon connecté)."""
    from src.domain.graphe_reseau import construire_graphe
    chemin = CHEMINS_DATASETS[jeu]
    G = construire_graphe(chemin)
    assert G.graph.get("crs") is None
    assert G.number_of_edges() == len(gpd.read_file(chemin, layer="canalisations"))


def _coordonnees(geom, acc):
    if geom and isinstance(geom[0], int | float):
        acc.append((geom[0], geom[1]))
        return
    for g in geom:
        _coordonnees(g, acc)


@pytest.mark.parametrize("jeu", ["epa_example1", "epa_example6"])
def test_bassins_dans_les_coordonnees_du_fichier(tmp_path, db, jeu):
    """Bassins et exutoires sont servis dans les unités du fichier, jamais
    convertis en degrés via un UTM 31 supposé (sinon le réseau s'écrase en
    un point près de l'origine de la grille)."""
    import shutil

    from api.routes.clusters_calcul import _calculate_clusters
    chemin = tmp_path / Path(CHEMINS_DATASETS[jeu]).name
    shutil.copy(CHEMINS_DATASETS[jeu], chemin)
    xmin, ymin, xmax, ymax = gpd.read_file(chemin, layer="regards").total_bounds
    marge = max(xmax - xmin, ymax - ymin)

    res = _calculate_clusters(db, persist=False, chemin_gpkg=str(chemin))
    assert res["clusters_crees"] == 1
    acc = []
    for f in res["bassins_geojson"]["features"] + res["resultats"][0]["geojson"]["features"]:
        if f.get("geometry"):
            _coordonnees(f["geometry"]["coordinates"], acc)
    assert acc
    for x, y in acc:
        assert xmin - marge <= x <= xmax + marge and ymin - marge <= y <= ymax + marge, (x, y)

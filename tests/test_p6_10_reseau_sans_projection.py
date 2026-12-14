"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-14
Date de modification : 2026-12-14
Objet : Tests P6-10 — un réseau SANS projection n'en reçoit jamais une par
        défaut (ni UTM 31, ni WGS84) : graphe complet, bassins et exutoires
        dans les unités du fichier, import servi en mode local (grille X/Y) ;
        le réseau témoin (projeté) garde le fond de carte ; le catalogue ne
        référence que des fichiers présents.
================================================================================
"""

import shutil
import uuid
from pathlib import Path

import geopandas as gpd
import pytest
from api.core.auth import create_access_token, hash_password
from api.database import SessionLocal, init_db
from api.main import app
from api.models import GpkgVersion, Membership, Organization, Project, User
from api.routes.network_datasets import AVAILABLE_DATASETS, CHEMINS_DATASETS
from api.services.gpkg_versions_crs import detecter_crs_gpkg
from shapely.geometry import LineString, Point
from starlette.testclient import TestClient

# Réseau d'ingénierie local (unités du fichier, < 200 km : mode local sûr) :
# 5 regards en chaîne + 1 exutoire, pente régulière.
_NOEUDS = [("R1", 100.0, 900.0), ("R2", 180.0, 760.0), ("R3", 260.0, 620.0),
           ("R4", 340.0, 480.0), ("R5", 420.0, 340.0)]
_EXUTOIRE = ("O1", 500.0, 200.0)


def _ecrire_reseau_local(chemin: Path) -> Path:
    """GeoPackage sans CRS (GDAL écrit « Undefined SRS »)."""
    regards = gpd.GeoDataFrame(
        {"Code": [n for n, _, _ in _NOEUDS], "ID": [n for n, _, _ in _NOEUDS],
         "COTETN": [30.0 - 2 * i for i in range(5)], "COTRAD": [28.0 - 2 * i for i in range(5)],
         "Profondeur": [2.0] * 5},
        geometry=[Point(x, y) for _, x, y in _NOEUDS], crs=None)
    rejets = gpd.GeoDataFrame(
        {"CODE": [_EXUTOIRE[0]], "id": [_EXUTOIRE[0]], "NOM": ["Exutoire O1"],
         "COTETN": [19.0], "TYPE_EXUTOIRE": ["FREE"]},
        geometry=[Point(_EXUTOIRE[1], _EXUTOIRE[2])], crs=None)
    chaine = _NOEUDS + [_EXUTOIRE]
    canalisations = gpd.GeoDataFrame(
        {"ID": [f"C{i + 1}" for i in range(5)],
         "ID_AMONT": [chaine[i][0] for i in range(5)],
         "ID_AVAL": [chaine[i + 1][0] for i in range(5)],
         "DIAMETRE": [400.0] * 5, "HAUTEUR": [400.0] * 5, "FORMESECT": ["CIRCULAR"] * 5,
         "LONGUEUR": [161.2] * 5, "RUGOSITE": [0.013] * 5, "MATERIAU": ["PVC/PEHD"] * 5},
        geometry=[LineString([chaine[i][1:], chaine[i + 1][1:]]) for i in range(5)], crs=None)
    regards.to_file(chemin, layer="regards", driver="GPKG")
    rejets.to_file(chemin, layer="rejets", driver="GPKG")
    canalisations.to_file(chemin, layer="canalisations", driver="GPKG")
    return chemin


@pytest.fixture
def reseau_local(tmp_path):
    return _ecrire_reseau_local(tmp_path / "reseau_local.gpkg")


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def ctx(db):
    init_db()
    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"rlo_{sfx}", name="Org Local", slug=f"org-rlo-{sfx}",
                       billing_plan="demo")
    user = User(id=f"rlu_{sfx}", email=f"rlo_{sfx}@test.dz",
                password_hash=hash_password("RloPass2026!"),
                full_name="Admin Local", email_verified=True)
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
    up = Path("uploads") / org_id
    if up.exists():
        shutil.rmtree(up, ignore_errors=True)


def test_fixture_sans_projection(reseau_local):
    assert detecter_crs_gpkg(reseau_local) is None


def test_graphe_complet_sans_projection(reseau_local):
    """Sans projection, le graphe garde toutes les conduites (avant P6-10 :
    reprojection UTM 31 forcée → regards perdus, 0 tronçon connecté)."""
    from src.domain.graphe_reseau import construire_graphe
    G = construire_graphe(str(reseau_local))
    assert G.graph.get("crs") is None
    assert G.number_of_edges() == 5
    assert G.number_of_nodes() == 6


def _coordonnees(geom, acc):
    if geom and isinstance(geom[0], int | float):
        acc.append((geom[0], geom[1]))
        return
    for g in geom:
        _coordonnees(g, acc)


def test_bassins_dans_les_coordonnees_du_fichier(reseau_local, db):
    """Bassins et exutoires restent dans les unités du fichier, jamais
    convertis en degrés via un UTM 31 supposé (sinon tout le réseau
    s'écrase en un point près de l'origine de la grille)."""
    from api.routes.clusters_calcul import _calculate_clusters
    res = _calculate_clusters(db, persist=False, chemin_gpkg=str(reseau_local))
    assert res["clusters_crees"] == 1
    assert res["troncons_connectes"] == 5
    acc = []
    for f in res["bassins_geojson"]["features"] + res["resultats"][0]["geojson"]["features"]:
        if f.get("geometry"):
            _coordonnees(f["geometry"]["coordinates"], acc)
    assert acc
    for x, y in acc:
        assert -500 <= x <= 1100 and -500 <= y <= 1500, (x, y)


def test_import_sans_projection_servi_en_mode_local(ctx, reseau_local):
    """Importé sans projection, le réseau est servi en mode local, avec ses
    coordonnées brutes (aucune reprojection)."""
    client = TestClient(app)
    with open(reseau_local, "rb") as f:
        r = client.post("/api/v1/network/upload",
                        files={"file": ("reseau_local.gpkg", f.read(), "application/octet-stream")},
                        headers=ctx["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["mode_local"] is True

    corps = client.get("/api/v1/layers", headers=ctx["headers"]).json()
    assert corps["mode_local"] is True
    assert corps["crs_source"] == "local"
    attendus = {(x, y) for _, x, y in _NOEUDS}
    servis = {tuple(round(c, 3) for c in f["geometry"]["coordinates"][:2])
              for f in corps["couches"]["regards"]["features"]}
    assert servis and servis <= attendus


def test_reseau_temoin_reste_projete(ctx):
    """Le réseau témoin (UTM 31N réel) garde le fond de carte."""
    client = TestClient(app)
    r = client.post("/api/v1/network/load-dataset/demo_temoin", headers=ctx["headers"])
    assert r.status_code == 200, r.text
    corps = client.get("/api/v1/layers", headers=ctx["headers"]).json()
    assert corps["mode_local"] is False


def test_catalogue_ne_reference_que_des_fichiers_presents():
    """Chaque jeu du catalogue a un fichier versionné (hors réseau réel de la
    ville, non versionné) — plus de faux « exemples EPA » (P6-10)."""
    for ds in AVAILABLE_DATASETS:
        assert ds["id"] in CHEMINS_DATASETS, ds["id"]
        if ds["id"] != "ville_complete":
            assert Path(CHEMINS_DATASETS[ds["id"]]).exists(), ds["id"]
    assert not any(k.startswith("epa_example") for k in CHEMINS_DATASETS)

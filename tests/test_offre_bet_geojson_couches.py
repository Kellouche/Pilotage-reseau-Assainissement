"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-15
Objet : Test F-03 - export GeoJSON du réseau quand les couches du GPKG ne
        s'appellent pas exactement « regards » / « canalisations » :
        résultat mesuré sur GET /api/v1/network/export/geojson.
================================================================================
"""
import uuid
from pathlib import Path

import geopandas as gpd
import pytest
from api.core.auth import create_access_token, hash_password
from api.database import SessionLocal, init_db
from api.main import app
from api.models import Membership, Organization, Project, User
from fastapi.testclient import TestClient
from shapely.geometry import LineString, Point

URL = "/api/v1/network/export/geojson"


@pytest.fixture
def contexte_bet(tmp_path, monkeypatch):
    """Org BET active + projet dont le GPKG a des couches nommées autrement."""
    init_db()
    gpkg = tmp_path / "reseau_renomme.gpkg"
    gpd.GeoDataFrame(
        {"code": ["N1", "N2"]},
        geometry=[Point(3.0, 36.0), Point(3.001, 36.0)],
        crs="EPSG:4326").to_file(gpkg, layer="noeuds", driver="GPKG")
    gpd.GeoDataFrame(
        {"code": ["T1"]},
        geometry=[LineString([(3.0, 36.0), (3.001, 36.0)])],
        crs="EPSG:4326").to_file(gpkg, layer="troncons", driver="GPKG")

    monkeypatch.setattr(
        "api.services.simulation_service.resoudre_gpkg_effectif_pour_projet",
        lambda _db, _projet: gpkg)

    db = SessionLocal()
    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"f03_org_{sfx}", name="Org F-03",
                       slug=f"f03-org-{sfx}", billing_plan="bet",
                       billing_status="active", is_active=True)
    user = User(id=f"f03_user_{sfx}", email=f"f03_{sfx}@test.dz",
                password_hash=hash_password("F03Pass2026!"),
                full_name="User F-03", email_verified=True)
    db.add_all([org, user])
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="viewer"))
    db.add(Project(id=f"f03_proj_{sfx}", org_id=org.id, name="Réseau renommé",
                   slug=f"f03-proj-{sfx}", is_archived=False))
    db.commit()
    jeton = create_access_token({"sub": user.id, "org_id": org.id,
                                 "role": "viewer"})
    try:
        yield {"token": jeton, "gpkg": gpkg}
    finally:
        db.rollback()
        db.query(Project).filter(Project.org_id == org.id).delete(
            synchronize_session=False)
        db.query(Membership).filter(Membership.org_id == org.id).delete(
            synchronize_session=False)
        db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
        db.query(Organization).filter(Organization.id == org.id).delete(
            synchronize_session=False)
        db.commit()
        db.close()


def _get(jeton: str):
    return TestClient(app).get(
        URL, headers={"Authorization": f"Bearer {jeton}"})


@pytest.mark.xfail(
    strict=True,
    reason="F-03 : sans configuration des couches validée, un GPKG aux couches "
           "« noeuds » / « troncons » n'est pas exportable — depuis P2-44 (M5b) "
           "la route renvoie 409 couches_a_configurer (auparavant 200 avec 0 "
           "entité). Avec une configuration validée, l'export est complet : "
           "tests/test_couches_m5b.py::test_export_geojson_selon_configuration.")
def test_export_gpkg_couches_renommees_non_vide(contexte_bet):
    """Un GPKG dont les couches s'appellent « noeuds » / « troncons » doit
    encore exporter le réseau (le fichier contient bien des entités)."""
    r = _get(contexte_bet["token"])
    assert r.status_code == 200, r.text
    features = r.json()["features"]
    print(f"F-03 : {len(features)} entité(s) exportée(s) "
          f"pour un GPKG de {len(gpd.list_layers(contexte_bet['gpkg']))} couches")
    assert len(features) == 3, (
        "le réseau existe (2 nœuds + 1 tronçon) mais l'export renvoie "
        f"{len(features)} entité(s) : noms de couches non reconnus")


def test_export_gpkg_couches_standards_reference(tmp_path, contexte_bet):
    """Référence : les mêmes données nommées « regards »/« canalisations »
    sont exportées (3 entités) - l'écart du test précédent vient du nommage."""
    gpkg = contexte_bet["gpkg"]
    gpd.GeoDataFrame(
        {"code": ["N1", "N2"]},
        geometry=[Point(3.0, 36.0), Point(3.001, 36.0)],
        crs="EPSG:4326").to_file(gpkg, layer="regards", driver="GPKG")
    gpd.GeoDataFrame(
        {"code": ["T1"]},
        geometry=[LineString([(3.0, 36.0), (3.001, 36.0)])],
        crs="EPSG:4326").to_file(gpkg, layer="canalisations", driver="GPKG")
    r = _get(contexte_bet["token"])
    assert r.status_code == 200, r.text
    assert len(r.json()["features"]) == 3

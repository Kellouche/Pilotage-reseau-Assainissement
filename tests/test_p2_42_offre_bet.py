"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Tests P2-42 — essai restreint au périmètre Démo (BET/Régies en essai) et
        export GeoJSON du réseau réservé aux plans BET/Régies hors essai.
================================================================================
"""

import geopandas as gpd
import pytest
from api.core.auth import create_access_token
from api.core.quotas import check_network_size_quota, get_organization_features, plan_effectif
from api.core.watermark import watermark_label
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from fastapi.testclient import TestClient
from shapely.geometry import LineString, Point

URL = "/api/v1/network/export/geojson"


def _org(plan: str, statut: str) -> Organization:
    return Organization(name="o", slug=f"o-{plan}-{statut}", billing_plan=plan, billing_status=statut)


@pytest.mark.parametrize("plan", ["bet", "exploitation"])
def test_essai_borne_au_perimetre_demo(plan):
    org = _org(plan, "trial")
    assert plan_effectif(org)["max_nodes"] == 2000
    assert watermark_label(org) is not None
    assert get_organization_features(org)["has_custom_reports"] is False
    assert check_network_size_quota(org, 2001)[0] is False
    assert check_network_size_quota(org, 2000)[0] is True


def test_bet_active_garde_le_profil_complet():
    org = _org("bet", "active")
    assert plan_effectif(org)["max_nodes"] == 15000
    assert watermark_label(org) is None
    assert check_network_size_quota(org, 15000)[0] is True
    assert check_network_size_quota(org, 15001)[0] is False


@pytest.fixture
def reseau_geojson(tmp_path, monkeypatch):
    gpkg = tmp_path / "reseau.gpkg"
    gpd.GeoDataFrame({"code": ["R1", "R2"]}, geometry=[Point(3.0, 36.0), Point(3.001, 36.0)],
                     crs="EPSG:4326").to_file(gpkg, layer="regards", driver="GPKG")
    gpd.GeoDataFrame({"code": ["C1"]}, geometry=[LineString([(3.0, 36.0), (3.001, 36.0)])],
                     crs="EPSG:4326").to_file(gpkg, layer="canalisations", driver="GPKG")
    monkeypatch.setattr("api.services.simulation_service.resoudre_gpkg_effectif_pour_projet",
                        lambda _db, _projet: gpkg)
    ids = {"bet_actif": ("bet", "active"), "bet_essai": ("bet", "trial"), "education": ("education", "active")}
    db = SessionLocal()
    jetons = {}
    try:
        for cle, (plan, statut) in ids.items():
            oid, uid = f"org_p242_{cle}", f"user_p242_{cle}"
            db.query(Membership).filter(Membership.org_id == oid).delete()
            db.query(Project).filter(Project.org_id == oid).delete()
            db.query(User).filter(User.id == uid).delete()
            db.query(Organization).filter(Organization.id == oid).delete()
            db.commit()
            db.add(Organization(id=oid, name=oid, slug=oid.replace("_", "-"), billing_plan=plan,
                                billing_status=statut, is_active=True))
            db.add(User(id=uid, email=f"{uid}@example.com", is_active=True, email_verified=True,
                        password_hash="x"))
            db.commit()
            db.add(Membership(user_id=uid, org_id=oid, role="viewer"))
            db.add(Project(org_id=oid, name="Réseau test"))
            db.commit()
            jetons[cle] = create_access_token({"sub": uid, "type": "access"})
        yield jetons
    finally:
        for cle in ids:
            oid, uid = f"org_p242_{cle}", f"user_p242_{cle}"
            db.query(Membership).filter(Membership.org_id == oid).delete()
            db.query(Project).filter(Project.org_id == oid).delete()
            db.query(User).filter(User.id == uid).delete()
            db.query(Organization).filter(Organization.id == oid).delete()
        db.commit()
        db.close()


def _get(jeton):
    return TestClient(app).get(URL, headers={"Authorization": f"Bearer {jeton}"})


def test_geojson_bet_actif_renvoie_regards_et_canalisations(reseau_geojson):
    r = _get(reseau_geojson["bet_actif"])
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/geo+json")
    types = [f["properties"]["type_objet"] for f in r.json()["features"]]
    assert types.count("regard") == 2 and types.count("canalisation") == 1


@pytest.mark.parametrize("cle", ["bet_essai", "education"])
def test_geojson_masque_hors_plan(reseau_geojson, cle):
    assert _get(reseau_geojson[cle]).status_code == 404


def test_geojson_anonyme_rejete():
    assert TestClient(app).get(URL).status_code in (401, 403)

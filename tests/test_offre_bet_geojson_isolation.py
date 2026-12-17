"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Test E-01 - isolation multi-tenant de l'export GeoJSON du réseau
        (/api/v1/network/export/geojson) : chaque organisation BET active ne
        reçoit que son propre réseau, un rôle viewer suffit, une requête
        anonyme est rejetée.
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


def _ecrire_gpkg(chemin: Path, prefixe: str) -> Path:
    """GPKG WGS84 avec 2 regards et 1 canalisation préfixés (ex. A1)."""
    regards = gpd.GeoDataFrame(
        {"code": [f"{prefixe}R1", f"{prefixe}R2"]},
        geometry=[Point(3.0, 36.0), Point(3.001, 36.0)],
        crs="EPSG:4326")
    canalisations = gpd.GeoDataFrame(
        {"code": [f"{prefixe}C1"]},
        geometry=[LineString([(3.0, 36.0), (3.001, 36.0)])],
        crs="EPSG:4326")
    regards.to_file(chemin, layer="regards", driver="GPKG")
    canalisations.to_file(chemin, layer="canalisations", driver="GPKG")
    return chemin


@pytest.fixture
def deux_organisations_bet(tmp_path, monkeypatch):
    """Deux orgs BET actives A et B, chacune avec son projet et son GPKG."""
    init_db()
    gpkg_source = {
        "A": _ecrire_gpkg(tmp_path / "reseau_a.gpkg", "A"),
        "B": _ecrire_gpkg(tmp_path / "reseau_b.gpkg", "B"),
    }
    gpkg_par_org: dict = {}
    monkeypatch.setattr(
        "api.services.simulation_service.resoudre_gpkg_effectif_pour_projet",
        lambda _db, projet: gpkg_par_org.get(projet.org_id))

    db = SessionLocal()
    sfx = uuid.uuid4().hex[:8]
    jetons, orgs = {}, {}
    try:
        for cle in ("A", "B"):
            org = Organization(
                id=f"e01_org_{cle}_{sfx}", name=f"Org {cle}",
                slug=f"e01-org-{cle}-{sfx}", billing_plan="bet",
                billing_status="active", is_active=True)
            user = User(id=f"e01_user_{cle}_{sfx}",
                        email=f"e01_{cle}_{sfx}@test.dz",
                        password_hash=hash_password("Iso2026!"),
                        full_name=f"User {cle}", email_verified=True)
            db.add_all([org, user])
            db.flush()
            db.add(Membership(org_id=org.id, user_id=user.id, role="viewer"))
            db.add(Project(id=f"e01_proj_{cle}_{sfx}", org_id=org.id,
                           name=f"Projet {cle}", slug=f"e01-proj-{cle}-{sfx}",
                           is_archived=False))
            db.commit()
            orgs[cle] = org.id
            gpkg_par_org[org.id] = gpkg_source[cle]
            jetons[cle] = create_access_token(
                {"sub": user.id, "org_id": org.id, "role": "viewer"})
        yield jetons, orgs
    finally:
        db.rollback()
        for cle in ("A", "B"):
            oid = orgs.get(cle) or f"e01_org_{cle}_{sfx}"
            db.query(Project).filter(Project.org_id == oid).delete(
                synchronize_session=False)
            db.query(Membership).filter(Membership.org_id == oid).delete(
                synchronize_session=False)
            db.query(User).filter(User.id == f"e01_user_{cle}_{sfx}").delete(
                synchronize_session=False)
            db.query(Organization).filter(Organization.id == oid).delete(
                synchronize_session=False)
        db.commit()
        db.close()


def _codes(reponse) -> set:
    return {str(f["properties"].get("code")) for f in reponse.json()["features"]}


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def test_chaque_organisation_ne_voit_que_son_reseau(deux_organisations_bet):
    """Le jeton de A ne reçoit que les entités de A, celui de B que celles de B."""
    jetons, _ = deux_organisations_bet
    client = TestClient(app)

    r_a = client.get(URL, headers=_entetes(jetons["A"]))
    r_b = client.get(URL, headers=_entetes(jetons["B"]))
    assert r_a.status_code == 200, r_a.text
    assert r_b.status_code == 200, r_b.text

    codes_a, codes_b = _codes(r_a), _codes(r_b)
    assert codes_a == {"AR1", "AR2", "AC1"}, codes_a
    assert codes_b == {"BR1", "BR2", "BC1"}, codes_b
    # Aucun code de l'autre organisation ne fuit.
    assert not (codes_a & codes_b), codes_a & codes_b
    assert not any(c.startswith("B") for c in codes_a), codes_a
    assert not any(c.startswith("A") for c in codes_b), codes_b


def test_role_viewer_suffit(deux_organisations_bet):
    """Les membres créés ont le rôle viewer : l'export leur est ouvert."""
    jetons, _ = deux_organisations_bet
    r = TestClient(app).get(URL, headers=_entetes(jetons["A"]))
    assert r.status_code == 200, r.text
    assert len(r.json()["features"]) == 3


def test_requete_anonyme_rejetee():
    r = TestClient(app).get(URL)
    assert r.status_code in (401, 403), r.status_code

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-16
Objet : Test E-02 - limites de l'export GeoJSON du réseau
        (/api/v1/network/export/geojson) : absence de projet, projet archivé,
        GPKG introuvable, GPKG à une seule couche, reprojection WGS84 et nom
        de fichier ASCII sûr.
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


def _regards(chemin: Path, crs: str = "EPSG:4326",
             points=None) -> None:
    points = points or [Point(3.0, 36.0), Point(3.001, 36.0)]
    gpd.GeoDataFrame({"code": [f"R{i + 1}" for i in range(len(points))]},
                     geometry=points, crs=crs).to_file(
        chemin, layer="regards", driver="GPKG")


def _canalisations(chemin: Path, crs: str = "EPSG:4326",
                   ligne=None) -> None:
    ligne = ligne or LineString([(3.0, 36.0), (3.001, 36.0)])
    gpd.GeoDataFrame({"code": ["C1"]}, geometry=[ligne], crs=crs).to_file(
        chemin, layer="canalisations", driver="GPKG")


def _gpkg_complet(chemin: Path, crs: str = "EPSG:4326") -> Path:
    if crs == "EPSG:4326":
        _regards(chemin, crs)
        _canalisations(chemin, crs)
    else:
        _regards(chemin, crs, points=[Point(500000.0, 4000000.0)])
        _canalisations(chemin, crs,
                       ligne=LineString([(500000.0, 4000000.0),
                                         (500040.0, 4000000.0)]))
    return chemin


def _servir_gpkg(monkeypatch, chemin) -> None:
    monkeypatch.setattr(
        "api.services.simulation_service.resoudre_gpkg_effectif_pour_projet",
        lambda _db, _projet: chemin)


@pytest.fixture
def usine_org_bet():
    """Usine : crée une org BET active + un viewer + (option) un projet."""
    init_db()
    db = SessionLocal()
    creees = []
    sfx = uuid.uuid4().hex[:8]

    def _creer(nom_projet: str = "Réseau test", archive: bool = False,
               avec_projet: bool = True) -> dict:
        org = Organization(id=f"e02_org_{sfx}_{len(creees)}", name="Org E-02",
                           slug=f"e02-org-{sfx}-{len(creees)}",
                           billing_plan="bet", billing_status="active",
                           is_active=True)
        user = User(id=f"e02_user_{sfx}_{len(creees)}",
                    email=f"e02_{sfx}_{len(creees)}@test.dz",
                    password_hash=hash_password("Lim2026!"),
                    full_name="User E-02", email_verified=True)
        db.add_all([org, user])
        db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role="viewer"))
        projet = None
        if avec_projet:
            projet = Project(id=f"e02_proj_{sfx}_{len(creees)}",
                             org_id=org.id, name=nom_projet,
                             slug=f"e02-proj-{sfx}-{len(creees)}",
                             is_archived=archive)
            db.add(projet)
        db.commit()
        creees.append((org.id, user.id))
        return {"token": create_access_token(
                    {"sub": user.id, "org_id": org.id, "role": "viewer"}),
                "org_id": org.id,
                "projet_id": projet.id if projet else None}

    yield _creer
    for org_id, user_id in creees:
        db.rollback()
        db.query(Project).filter(Project.org_id == org_id).delete(
            synchronize_session=False)
        db.query(Membership).filter(Membership.org_id == org_id).delete(
            synchronize_session=False)
        db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
        db.query(Organization).filter(Organization.id == org_id).delete(
            synchronize_session=False)
    db.commit()
    db.close()


def _get(jeton: str):
    return TestClient(app).get(
        URL, headers={"Authorization": f"Bearer {jeton}"})


def test_aucun_projet_404(usine_org_bet, monkeypatch, tmp_path):
    ctx = usine_org_bet(avec_projet=False)
    _servir_gpkg(monkeypatch, _gpkg_complet(tmp_path / "r.gpkg"))
    r = _get(ctx["token"])
    assert r.status_code == 404
    assert r.json()["detail"] == "Ressource introuvable"


def test_projet_archive_seul_404(usine_org_bet, monkeypatch, tmp_path):
    ctx = usine_org_bet(archive=True)
    _servir_gpkg(monkeypatch, _gpkg_complet(tmp_path / "r.gpkg"))
    assert _get(ctx["token"]).status_code == 404


def test_gpkg_introuvable_404(usine_org_bet, monkeypatch, tmp_path):
    ctx = usine_org_bet()
    _servir_gpkg(monkeypatch, tmp_path / "absent.gpkg")
    assert _get(ctx["token"]).status_code == 404


def test_gpkg_une_seule_couche_regards(usine_org_bet, monkeypatch, tmp_path):
    """P2-44 (M5b, décision du propriétaire du 2026-12-16) : sans configuration
    validée, l'export exige regards ET canalisations (règle M5 (a), contrôle
    par opération du lot 1) ; un GPKG à la seule couche « regards » → 409
    couches_a_configurer (auparavant 200 avec les regards seuls)."""
    ctx = usine_org_bet()
    gpkg = tmp_path / "regards_seuls.gpkg"
    _regards(gpkg)
    _servir_gpkg(monkeypatch, gpkg)
    r = _get(ctx["token"])
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "couches_a_configurer"


def test_gpkg_crs_projete_reprojete_en_wgs84(usine_org_bet, monkeypatch,
                                             tmp_path):
    ctx = usine_org_bet()
    gpkg = _gpkg_complet(tmp_path / "utm.gpkg", crs="EPSG:32631")
    _servir_gpkg(monkeypatch, gpkg)
    r = _get(ctx["token"])
    assert r.status_code == 200, r.text
    coords = r.json()["features"][0]["geometry"]["coordinates"]
    # UTM 31N (500000, 4000000) -> WGS84 (3.0, 36.145) ; jamais les mètres.
    assert coords == pytest.approx([3.0, 36.1447], abs=1e-3), coords


def test_content_disposition_ascii_sur(usine_org_bet, monkeypatch, tmp_path):
    ctx = usine_org_bet(nom_projet="Réseau d'essai – Hamiz 2026")
    _servir_gpkg(monkeypatch, _gpkg_complet(tmp_path / "r.gpkg"))
    r = _get(ctx["token"])
    assert r.status_code == 200, r.text
    entete = r.headers["content-disposition"]
    assert entete.startswith('attachment; filename="')
    nom = entete.split('filename="', 1)[1].rstrip('"')
    assert nom.endswith(".geojson"), nom
    assert nom.isascii(), nom
    assert " " not in nom and "é" not in nom and "–" not in nom, nom
    entete.encode("ascii")  # ne doit pas lever

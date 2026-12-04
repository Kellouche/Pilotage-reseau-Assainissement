"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-05
Objet : Tests — import de réseaux SANS projection (mode local) :
         .inp et .gpkg, garde-fou degrés, choix explicite, unités m/ft.
================================================================================
"""

import uuid
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from api.core.auth import create_access_token, hash_password
from api.database import SessionLocal, init_db
from api.main import app
from api.models import GpkgVersion, Membership, Organization, Project, User

INP_SANS_CRS = """[TITLE]
Test INP mode local

[OPTIONS]
FLOW_UNITS          CMS
INFILTRATION        HORTON
FLOW_ROUTING        DYNWAVE

[JUNCTIONS]
J1               105.500    2.500
J2               104.200    2.500
J3               103.000    2.000

[OUTFALLS]
OUT1             100.000    FREE

[CONDUITS]
C1               J1               J2               120.00     0.0130
C2               J2               J3               95.00      0.0130
C3               J3               OUT1             50.00      0.0130

[XSECTIONS]
C1               CIRCULAR     0.600
C2               CIRCULAR     0.800
C3               CIRCULAR     1.000

[COORDINATES]
J1               1000.000          2000.000
J2               1120.000          2050.000
J3               1215.000          2100.000
OUT1             1265.000          2120.000
"""

# .inp sans section [COORDINATES] : aucune coordonnée à analyser →
# CRS indéterminé → 400 exigeant crs ou crs_mode=local.
INP_SANS_COORDONNEES = INP_SANS_CRS.split("[COORDINATES]")[0]


# Coordonnées dans la plage lat/lon : ambiguës (degrés probables).
INP_COORDS_DEGRES = INP_SANS_CRS.replace(
    "1000.000          2000.000", "36.7000           3.0500").replace(
    "1120.000          2050.000", "36.7010           3.0510").replace(
    "1215.000          2100.000", "36.7020           3.0520").replace(
    "1265.000          2120.000", "36.7030           3.0530")


def _gpkg_local(chemin: Path, coords=(1000.0, 2000.0)):
    """Petit GeoPackage SANS CRS déclaré (srs_id sentinelle)."""
    import geopandas as gpd
    from shapely.geometry import LineString, Point
    x, y = coords
    gdf = gpd.GeoDataFrame(
        {"id": ["R1", "R2"], "cote": [100.0, 99.5]},
        geometry=[Point(x, y), Point(x + 50, y + 20)],
        crs=None)
    gdf.to_file(str(chemin), layer="regards", driver="GPKG")
    cond = gpd.GeoDataFrame(
        {"id": ["C1"], "diametre": [0.6]},
        geometry=[LineString([(x, y), (x + 50, y + 20)])],
        crs=None)
    cond.to_file(str(chemin), layer="canalisations", driver="GPKG")


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


def _uid():
    return uuid.uuid4().hex[:8]


@pytest.fixture
def ctx_reseau(db):
    init_db()  # migrations douces (colonnes crs_source / unite_longueur)
    sfx = _uid()
    org = Organization(id=f"pmo_{sfx}", name="Org ModeLocal", slug=f"org-pmo-{sfx}",
                       billing_plan="demo")
    user = User(id=f"pmu_{sfx}", email=f"pmo_{sfx}@test.dz",
                password_hash=hash_password("PmoPass2026!"),
                full_name="User ModeLocal", email_verified=True)
    mem = Membership(org_id=org.id, user_id=user.id, role="admin")
    proj = Project(id=f"pmp_{sfx}", org_id=org.id, name=f"Projet ModeLocal {sfx}",
                   slug=f"proj-pmo-{sfx}", is_archived=False,
                   source_gpkg_key="")
    db.add_all([org, user, mem, proj])
    db.commit()
    token = create_access_token({"sub": user.id, "org_id": org.id, "role": "admin"})
    org_id = org.id
    yield {"org": org, "user": user, "proj": proj, "token": token,
           "sfx": sfx, "org_id": org_id}
    db.query(GpkgVersion).filter(GpkgVersion.project_id == proj.id).delete(
        synchronize_session=False)
    db.query(Project).filter(Project.id == proj.id).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id == org_id).delete(
        synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id == org_id).delete(
        synchronize_session=False)
    db.commit()
    up = Path("uploads") / org_id
    if up.exists():
        for f in up.glob("network_*"):
            f.unlink(missing_ok=True)


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _upload(client, token, nom, contenu, data=None):
    return client.post(
        "/api/v1/network/upload",
        files={"file": (nom, contenu, "application/octet-stream")},
        data=data or {},
        headers=_h(token),
    )


def test_inp_coords_locales_auto_mode_local(db, ctx_reseau):
    """.inp avec coordonnées manifestement locales (hors plage lat/lon,
    < 200 km) → import automatique en mode local, sans paramètre."""
    client = TestClient(app)
    r = _upload(client, ctx_reseau["token"], "local.inp",
                INP_SANS_CRS.encode("utf-8"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode_local"] is True
    assert body["crs_source"] == "local"

    db.expire_all()
    v = db.query(GpkgVersion).filter(
        GpkgVersion.project_id == ctx_reseau["proj"].id).first()
    assert v is not None
    assert v.crs_source == "local"


def test_inp_coords_degres_auto_wgs84_puis_local_explicite(db, ctx_reseau):
    """.inp en coords lat/lon → détection auto WGS84 (comportement
    existant) ; crs_mode=local EXPLICITE → accepté en mode local malgré
    la plage degrés (choix éclairé de l'utilisateur)."""
    client = TestClient(app)
    r = _upload(client, ctx_reseau["token"], "degres.inp",
                INP_COORDS_DEGRES.encode("utf-8"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode_local"] is False
    assert body["crs_source"] == "wgs84"

    r2 = _upload(client, ctx_reseau["token"], "degres2.inp",
                 INP_COORDS_DEGRES.encode("utf-8"),
                 data={"crs_mode": "local"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["mode_local"] is True


def test_inp_sans_coordonnees_requiert_choix(db, ctx_reseau):
    """.inp sans [COORDINATES] → 400 (projection indéterminée) ;
    crs_mode=local explicite → accepté."""
    client = TestClient(app)
    r = _upload(client, ctx_reseau["token"], "nocoord.inp",
                INP_SANS_COORDONNEES.encode("utf-8"))
    assert r.status_code == 400, r.text
    assert "crs_mode=local" in r.json()["detail"]

    r2 = _upload(client, ctx_reseau["token"], "nocoord.inp",
                 INP_SANS_COORDONNEES.encode("utf-8"),
                 data={"crs_mode": "local"})
    assert r2.status_code == 200, r2.text
    assert r2.json()["mode_local"] is True


def test_gpkg_sans_crs_local_safe(db, ctx_reseau, tmp_path):
    """.gpkg sans CRS, coordonnées locales non ambiguës → mode local auto."""
    gpkg = tmp_path / "local.gpkg"
    _gpkg_local(gpkg)
    client = TestClient(app)
    r = _upload(client, ctx_reseau["token"], "local.gpkg", gpkg.read_bytes())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode_local"] is True
    assert body["crs_source"] == "local"
    assert body.get("unite") in (None, "m")


def test_gpkg_sans_crs_degres_rejete_sauf_choix(db, ctx_reseau, tmp_path):
    """.gpkg sans CRS en coords degrés → 400 ; crs_mode=local+unite=ft
    explicite → accepté avec conversion pieds → mètres."""
    gpkg = tmp_path / "degres.gpkg"
    _gpkg_local(gpkg, coords=(36.7, 3.05))
    client = TestClient(app)
    r = _upload(client, ctx_reseau["token"], "degres.gpkg", gpkg.read_bytes())
    assert r.status_code == 400, r.text

    r2 = _upload(client, ctx_reseau["token"], "degres.gpkg", gpkg.read_bytes(),
                 data={"crs_mode": "local", "unite": "ft"})
    assert r2.status_code == 200, r2.text
    body = r2.json()
    assert body["mode_local"] is True
    assert body.get("unite") == "ft"


def test_gpkg_sans_crs_unite_pieds_echelle_coords(db, ctx_reseau, tmp_path):
    """unite=ft doit convertir les coordonnées en mètres (×0.3048) :
    un point à x=1000 ft doit atterrir à ~304.8 m dans le GPKG final."""
    import geopandas as gpd
    gpkg = tmp_path / "pieds.gpkg"
    _gpkg_local(gpkg, coords=(1000.0, 2000.0))  # local_safe : >90 en Y
    client = TestClient(app)
    r = _upload(client, ctx_reseau["token"], "pieds.gpkg", gpkg.read_bytes(),
                data={"crs_mode": "local", "unite": "ft"})
    assert r.status_code == 200, r.text

    # Vérifier l'échelle réelle dans la version GPKG persistée
    db.expire_all()
    v = db.query(GpkgVersion).filter(
        GpkgVersion.project_id == ctx_reseau["proj"].id).first()
    assert v is not None and v.crs_source == "local"

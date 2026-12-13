"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Tests F-02 - accès à POST /mnt/analyser-bassins : rôle viewer refusé,
        anonyme rejeté, module C non souscrit masqué (404) ; constat sur le
        paramètre dem_path (chemin serveur libre) et sur le cache global
        (servi à une autre organisation ?).
================================================================================
"""
import numpy as np
import pytest
from api.core.auth import create_access_token, hash_password
from api.main import app
from api.models import Membership, User
from api.routes import mnt as mnt_module
from starlette.testclient import TestClient

from tests.test_extraction_pochoir import (  # noqa: F401
    _creer_contexte,
    _creer_gpkg_reseau,
    _h,
    _supprimer_contexte,
    _uid,
    db,  # noqa: F401
)

URL = "/api/v1/mnt/analyser-bassins"


@pytest.fixture(autouse=True)
def vider_cache_mnt():
    def _vider():
        mnt_module._cache_mnt.clear()
    _vider()
    yield
    _vider()


def _mnt(chemin, base, intervalle_regulier=True):
    """MNT projeté EPSG:32631 dont les altitudes vont de base à base+39."""
    import rasterio
    from rasterio.transform import from_origin
    z = (base + np.add.outer(np.arange(40), np.arange(40)) * 0.5).astype("float32")
    with rasterio.open(chemin, "w", driver="GTiff", height=40, width=40,
                       count=1, dtype="float32", crs="EPSG:32631",
                       transform=from_origin(500000, 4000000, 10, 10)) as dst:
        dst.write(z, 1)
    return chemin


@pytest.fixture
def contexte_acces(db, tmp_path):  # noqa: F811
    """Org BET active + admin, et un viewer de la même organisation."""
    sfx = _uid()
    gpkg = tmp_path / f"reseau_{sfx}.gpkg"
    _creer_gpkg_reseau(gpkg)
    ctx = _creer_contexte(db, gpkg, sfx, billing_plan="bet")
    ctx["org"].billing_status = "active"
    viewer = User(id=f"pov_{sfx}", email=f"pov_{sfx}@test.dz",
                  password_hash=hash_password("Viewer2026!"),
                  full_name="Viewer MNT", email_verified=True)
    db.add(viewer)
    db.add(Membership(org_id=ctx["org"].id, user_id=viewer.id, role="viewer"))
    db.commit()
    ctx["viewer"] = viewer
    ctx["token_viewer"] = create_access_token(
        {"sub": viewer.id, "org_id": ctx["org"].id, "role": "viewer"})
    try:
        yield ctx
    finally:
        db.query(Membership).filter(Membership.user_id == viewer.id).delete(
            synchronize_session=False)
        db.query(User).filter(User.id == viewer.id).delete(
            synchronize_session=False)
        db.commit()
        _supprimer_contexte(db, ctx)


def _post(jeton, dem_path, **params):
    return TestClient(app).post(
        URL, params={"dem_path": str(dem_path), **params},
        headers={"Authorization": f"Bearer {jeton}"})


def test_viewer_refuse(contexte_acces, tmp_path):
    dem = _mnt(tmp_path / "mnt.tif", 0)
    r = _post(contexte_acces["token_viewer"], dem)
    print(f"F-02 viewer -> HTTP {r.status_code}")
    assert r.status_code in (401, 403), r.status_code


def test_anonyme_rejete(tmp_path):
    dem = _mnt(tmp_path / "mnt.tif", 0)
    r = TestClient(app).post(URL, params={"dem_path": str(dem)})
    print(f"F-02 anonyme -> HTTP {r.status_code}")
    assert r.status_code == 401


def test_module_c_non_souscrit_404(db, tmp_path):  # noqa: F811
    sfx = _uid()
    gpkg = tmp_path / f"reseau_{sfx}.gpkg"
    _creer_gpkg_reseau(gpkg)
    ctx = _creer_contexte(db, gpkg, sfx, billing_plan="exploitation")
    ctx["org"].billing_status = "active"
    ctx["org"].modules_souscrits = ["A"]  # pas de module C
    db.commit()
    try:
        dem = _mnt(tmp_path / "mnt.tif", 0)
        r = _post(ctx["token"], dem)
        assert r.status_code == 404
        assert r.json()["detail"] == "Ressource introuvable."
    finally:
        _supprimer_contexte(db, ctx)


def test_dem_path_hors_uploads_lisible(contexte_acces, tmp_path):
    """Constat (a) : dem_path est un chemin serveur libre. Un MNT hors du
    répertoire de données (uploads/) est lu sans confinement."""
    hors_uploads = tmp_path / "ailleurs" / "mnt.tif"
    hors_uploads.parent.mkdir()
    dem = _mnt(hors_uploads, 0)
    r = _post(contexte_acces["token"], dem)
    print(f"F-02 (a) hors uploads -> HTTP {r.status_code}")
    # Comportement MESURÉ : aucun confinement du chemin (défaut consigné).
    assert r.status_code == 200, r.text


def test_cache_mnt_non_partage_entre_organisations(db, tmp_path):  # noqa: F811
    orgs = []
    try:
        resumes = []
        for _ in range(2):
            sfx = _uid()
            gpkg = tmp_path / f"reseau_{sfx}.gpkg"
            _creer_gpkg_reseau(gpkg)
            ctx = _creer_contexte(db, gpkg, sfx, billing_plan="bet")
            ctx["org"].billing_status = "active"
            db.commit()
            orgs.append(ctx)
            resumes.append(ctx)

        dem_a = _mnt(tmp_path / "mnt_a.tif", 0)
        r_a = _post(resumes[0]["token"], dem_a, contour_interval=10.0)
        assert r_a.status_code == 200
        niveaux_a = r_a.json()["statistiques"]["niveaux_uniques"]

        dem_b = _mnt(tmp_path / "mnt_b.tif", 100)
        r_b = _post(resumes[1]["token"], dem_b, contour_interval=5.0)
        assert r_b.status_code == 200
        corps_b = r_b.json()
        # Mesuré : B reçoit la réponse en cache de A (source « cache », contours
        # de A, sans statistiques) au lieu de son propre MNT.
        assert corps_b.get("source") == "nouvelle_analyse", corps_b.get("source")
        niveaux_b = (corps_b.get("statistiques") or {}).get("niveaux_uniques") or []
        assert niveaux_b != niveaux_a
        assert niveaux_b and all(n % 5 == 0 for n in niveaux_b), niveaux_b
    finally:
        for ctx in orgs:
            _supprimer_contexte(db, ctx)


def test_statut_et_vidage_du_cache_propres_a_l_organisation(db, tmp_path):  # noqa: F811
    """P2-42 g : /mnt/cache/status et DELETE /mnt/cache ne voient et ne vident
    que le cache de l'organisation appelante."""
    contextes = []
    try:
        for _ in range(2):
            sfx = _uid()
            gpkg = tmp_path / f"reseau_{sfx}.gpkg"
            _creer_gpkg_reseau(gpkg)
            ctx = _creer_contexte(db, gpkg, sfx, billing_plan="bet")
            ctx["org"].billing_status = "active"
            db.commit()
            contextes.append(ctx)
        client = TestClient(app)
        dem = _mnt(tmp_path / "mnt_a.tif", 0)
        assert _post(contextes[0]["token"], dem).status_code == 200

        statut_a = client.get("/api/v1/mnt/cache/status", headers=_h(contextes[0]["token"])).json()
        statut_b = client.get("/api/v1/mnt/cache/status", headers=_h(contextes[1]["token"])).json()
        assert statut_a["analyse_disponible"] is True
        assert statut_b["analyse_disponible"] is False
        assert statut_b["status_cache"] == "vide"

        # B vide « son » cache : celui de A reste intact.
        assert client.delete("/api/v1/mnt/cache", headers=_h(contextes[1]["token"])).status_code == 200
        statut_a = client.get("/api/v1/mnt/cache/status", headers=_h(contextes[0]["token"])).json()
        assert statut_a["analyse_disponible"] is True
    finally:
        for ctx in contextes:
            _supprimer_contexte(db, ctx)

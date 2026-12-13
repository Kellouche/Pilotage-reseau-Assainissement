"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Tests F-01 - non-régression de POST /mnt/analyser-bassins : analyse
        d'un MNT valide (200 + contours), fichier absent (404), raster sans
        CRS (400), intervalle de contours, cache et force_refresh.
================================================================================
"""
import numpy as np
import pytest
from api.main import app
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
    """Le cache MNT est global au module : remis à zéro avant et après."""
    def _vider():
        mnt_module._cache_mnt["contours"] = None
        mnt_module._cache_mnt["aire_etude"] = None
        mnt_module._cache_mnt["timestamp"] = None
    _vider()
    yield
    _vider()


@pytest.fixture
def mnt_valide(tmp_path):
    """MNT projeté EPSG:32631, altitudes 0 à 39 m (gradient régulier)."""
    import rasterio
    from rasterio.transform import from_origin
    chemin = tmp_path / "mnt_valide.tif"
    z = (np.add.outer(np.arange(40), np.arange(40)) * 0.5).astype("float32")
    with rasterio.open(chemin, "w", driver="GTiff", height=40, width=40,
                      count=1, dtype="float32", crs="EPSG:32631",
                      transform=from_origin(500000, 4000000, 10, 10)) as dst:
        dst.write(z, 1)
    return chemin


@pytest.fixture
def client_mnt(db, tmp_path):  # noqa: F811
    """Contexte organisation BET active + admin (module C actif)."""
    sfx = _uid()
    gpkg = tmp_path / f"reseau_{sfx}.gpkg"
    _creer_gpkg_reseau(gpkg)
    ctx = _creer_contexte(db, gpkg, sfx, billing_plan="bet")
    ctx["org"].billing_status = "active"
    db.commit()
    ctx["client"] = TestClient(app)
    try:
        yield ctx
    finally:
        _supprimer_contexte(db, ctx)


def _analyser(client_mnt, dem_path, **params):
    return client_mnt["client"].post(
        URL, params={"dem_path": str(dem_path), **params},
        headers=_h(client_mnt["token"]))


def test_mnt_valide_200_contours_et_statistiques(client_mnt, mnt_valide):
    r = _analyser(client_mnt, mnt_valide)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["source"] == "nouvelle_analyse"
    assert data["contours"]["type"] == "FeatureCollection"
    assert data["contours"]["features"], "aucun contour généré"

    stats = data["statistiques"]
    niveaux = stats["niveaux_uniques"]
    assert niveaux, "aucun niveau de contour"
    assert stats["nb_contours"] == len(data["contours"]["features"])
    # Le MNT de test couvre 0 à 39 m : niveaux multiples de 10, dans l'emprise.
    assert all(n % 10 == 0 for n in niveaux), niveaux
    assert all(0 <= n <= 39 for n in niveaux), niveaux
    assert stats["altitude_min"] == min(niveaux)
    assert stats["altitude_max"] == max(niveaux)


def test_dem_path_absent_404(client_mnt, tmp_path):
    r = _analyser(client_mnt, tmp_path / "absent.tif")
    assert r.status_code == 404
    assert "introuvable" in r.json()["detail"].lower()


def test_raster_sans_crs_400(client_mnt, tmp_path):
    import rasterio
    from rasterio.transform import from_origin
    chemin = tmp_path / "sans_crs.tif"
    with rasterio.open(chemin, "w", driver="GTiff", height=10, width=10,
                       count=1, dtype="float32",
                       transform=from_origin(0, 0, 1, 1)) as dst:
        dst.write(np.ones((10, 10), dtype="float32"), 1)
    r = _analyser(client_mnt, chemin)
    assert r.status_code == 400
    assert "projection" in r.json()["detail"].lower()


def test_contour_interval_change_le_nombre_de_niveaux(client_mnt, mnt_valide):
    r5 = _analyser(client_mnt, mnt_valide, contour_interval=5.0)
    assert r5.status_code == 200, r5.text
    mnt_module._cache_mnt["contours"] = None  # sinon le 2e appel lit le cache
    mnt_module._cache_mnt["timestamp"] = None
    r20 = _analyser(client_mnt, mnt_valide, contour_interval=20.0)
    assert r20.status_code == 200, r20.text

    niveaux5 = r5.json()["statistiques"]["niveaux_uniques"]
    niveaux20 = r20.json()["statistiques"]["niveaux_uniques"]
    assert len(niveaux5) > len(niveaux20), (niveaux5, niveaux20)


def test_deuxieme_appel_sans_force_refresh_sert_le_cache(client_mnt, mnt_valide):
    assert _analyser(client_mnt, mnt_valide).json()["source"] == "nouvelle_analyse"
    r2 = _analyser(client_mnt, mnt_valide)
    assert r2.status_code == 200
    assert r2.json()["source"] == "cache"


def test_force_refresh_recalcule(client_mnt, mnt_valide):
    _analyser(client_mnt, mnt_valide)
    r2 = _analyser(client_mnt, mnt_valide, force_refresh="true")
    assert r2.status_code == 200
    assert r2.json()["source"] == "nouvelle_analyse"

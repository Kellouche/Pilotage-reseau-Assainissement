"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Test D-06 (audit offre BET) — gating du plan Académique sur l'analyse
        MNT : `has_mnt_analysis=False` pour le plan education, donc
        POST /mnt/analyser-bassins devrait être masqué (404 « Ressource
        introuvable. »). Un MNT valide est fourni pour distinguer le refus de
        plan d'un simple « fichier introuvable ».
================================================================================
"""

import numpy as np
import pytest
from api.core.quotas import get_organization_features
from api.main import app
from starlette.testclient import TestClient

from tests.test_extraction_pochoir import (  # noqa: F401
    _creer_contexte,
    _creer_gpkg_reseau,
    _h,
    _supprimer_contexte,
    _uid,
    db,  # noqa: F401
)


@pytest.fixture
def mnt_valide(tmp_path):
    """Petit MNT GeoTIFF avec projection (EPSG:32631)."""
    import rasterio
    from rasterio.transform import from_origin
    chemin = tmp_path / "mnt_test.tif"
    z = (100 + np.add.outer(np.arange(40), np.arange(40)) * 0.5).astype("float32")
    with rasterio.open(
            chemin, "w", driver="GTiff", height=40, width=40, count=1,
            dtype="float32", crs="EPSG:32631",
            transform=from_origin(500000, 4000000, 10, 10)) as dst:
        dst.write(z, 1)
    return chemin


def _appeler(db, tmp_path, plan, dem):  # noqa: F811
    sfx = _uid()
    gpkg = tmp_path / f"reseau_{sfx}.gpkg"
    _creer_gpkg_reseau(gpkg)
    ctx = _creer_contexte(db, gpkg, sfx, billing_plan=plan)
    ctx["org"].billing_status = "active"
    db.commit()
    try:
        drapeau = get_organization_features(ctx["org"])["has_mnt_analysis"]
        r = TestClient(app).post(
            "/api/v1/mnt/analyser-bassins",
            params={"dem_path": str(dem), "force_refresh": "true"},
            headers=_h(ctx["token"]))
        return drapeau, r
    finally:
        _supprimer_contexte(db, ctx)


def test_temoin_bet_n_est_pas_masque(db, tmp_path, mnt_valide):  # noqa: F811
    """Témoin : le BET n'est pas masqué (le refus de plan serait un 404
    « Ressource introuvable. »)."""
    drapeau, r = _appeler(db, tmp_path, "bet", mnt_valide)
    assert drapeau is True
    assert r.json().get("detail") != "Ressource introuvable."


@pytest.mark.xfail(
    strict=True,
    reason="D-06b (défaut annexe) : la route appelle extract_contours_from_dem("
           "output_format='geojson'), qui renvoie un dict ; clipper_contours "
           "échoue ensuite (« 'dict' object has no attribute 'empty' ») : 500 "
           "pour tout plan sur un MNT valide.")
def test_temoin_bet_analyse_mnt_aboutit(db, tmp_path, mnt_valide):  # noqa: F811
    _, r = _appeler(db, tmp_path, "bet", mnt_valide)
    assert r.status_code == 200, f"{r.status_code} {r.text[:200]}"


@pytest.mark.xfail(
    strict=True,
    reason="D-06 : le drapeau has_mnt_analysis (False pour le plan Académique) "
           "n'est appliqué par aucune route ; /mnt/analyser-bassins n'est protégée "
           "que par require_module('C'), vrai pour tout plan non modulaire.")
def test_academique_analyse_mnt_masquee_404(db, tmp_path, mnt_valide):  # noqa: F811
    drapeau, r = _appeler(db, tmp_path, "education", mnt_valide)
    assert drapeau is False  # le plan déclare bien ne pas inclure l'analyse MNT
    assert r.status_code == 404, f"statut mesuré : {r.status_code}"
    assert r.json()["detail"] == "Ressource introuvable."

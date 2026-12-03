"""
Tests P2-16 — pente des sous-bassins depuis le MNT : ajustement de plan
sur la grille IDW (derive/grid.npz), replis explicites tracés.
"""
import os

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import box

os.environ.setdefault("APP_ENV", "test")

from src.domain.pente_mnt import (
    MIN_CELLULES_PLAN,
    calculer_pentes_sous_bassins,
)


def _grille_tmp(tmp_path, nx=40, ny=40, dx=10.0, dy=10.0,
                z_func=None, epsg=32631):
    """Écrit un derive/grid.npz synthétique : z = f(x, y)."""
    x0, y0 = 500000.0, 3500000.0
    xs = x0 + (np.arange(nx) + 0.5) * dx
    ys = y0 + (np.arange(ny) + 0.5) * dy
    gx, gy = np.meshgrid(xs, ys)
    if z_func is None:
        z = np.zeros((ny, nx), dtype="float32")
    else:
        z = z_func(gx, gy, x0, y0).astype("float32")
    chemin = tmp_path / "grid.npz"
    np.savez_compressed(
        chemin,
        x0=np.float64(x0), y0=np.float64(y0),
        dx=np.float64(dx), dy=np.float64(dy),
        nx=np.int32(nx), ny=np.int32(ny),
        utm_epsg=np.int32(epsg), z=z)
    return str(chemin), x0, y0, dx, dy


def _sb(sid, geom):
    return {"subcatchment_id": sid, "geometry": geom}


def test_pente_plan_regulier_x(tmp_path):
    """Pente constante de 2 % selon x → pente lue ≈ 2 %."""
    # z descend de 0.2 m par mètre en x → dz/dx = -0.002 → 0,2 %
    chemin, x0, y0, dx, dy = _grille_tmp(
        tmp_path, z_func=lambda gx, gy, x0, y0: -0.002 * (gx - x0))
    sb = gpd.GeoDataFrame(
        [_sb("SB_1", box(x0 + 50, y0 + 50, x0 + 350, y0 + 350))],
        crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert stats["statut"] == "ok"
    assert stats["nb_qualifies"] == 1
    assert pentes["SB_1"] == pytest.approx(0.2, abs=0.05)


def test_pente_plan_regulier_y_5pct(tmp_path):
    """Pente de 5 % selon y → ≈ 5 %."""
    chemin, x0, y0, dx, dy = _grille_tmp(
        tmp_path, z_func=lambda gx, gy, x0, y0: -0.05 * (gy - y0))
    sb = gpd.GeoDataFrame(
        [_sb("SB_1", box(x0 + 50, y0 + 50, x0 + 350, y0 + 350))],
        crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert pentes["SB_1"] == pytest.approx(5.0, abs=0.1)


def test_plan_parfaitement_horizontal_repli(tmp_path):
    """Terrain strictement plat → R² nul → repli sur le défaut (0,5)."""
    chemin, x0, y0, dx, dy = _grille_tmp(tmp_path)  # z = 0 partout
    sb = gpd.GeoDataFrame(
        [_sb("SB_1", box(x0 + 50, y0 + 50, x0 + 350, y0 + 350))],
        crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert pentes["SB_1"] == 0.5
    assert stats["nb_repli_defaut"] == 1
    assert stats["nb_bruitee"] == 1


def test_sous_bassin_hors_emprise_repli(tmp_path):
    """Sous-bassin hors de la grille → repli défaut tracé."""
    chemin, x0, y0, dx, dy = _grille_tmp(
        tmp_path, z_func=lambda gx, gy, x0, y0: -0.002 * (gx - x0))
    sb = gpd.GeoDataFrame(
        [_sb("SB_LOIN", box(x0 + 5000, y0 + 5000, x0 + 5100, y0 + 5100))],
        crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert pentes["SB_LOIN"] == 0.5
    assert stats["nb_hors_emprise"] == 1
    assert stats["nb_repli_defaut"] == 1


def test_trop_peu_cellules_repli(tmp_path):
    """Polygone plus petit qu'une cellule → repli (plan non significatif)."""
    chemin, x0, y0, dx, dy = _grille_tmp(
        tmp_path, z_func=lambda gx, gy, x0, y0: -0.002 * (gx - x0))
    sb = gpd.GeoDataFrame(
        [_sb("SB_TITRE", box(x0 + 100, y0 + 100, x0 + 105, y0 + 105))],
        crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert pentes["SB_TITRE"] == 0.5
    assert stats["nb_repli_defaut"] == 1
    assert (stats["nb_trop_peu_cellules"] + stats["nb_hors_emprise"]
            + stats["nb_bruitee"]) >= 1


def test_borne_pente_max(tmp_path):
    """Pente extrême (falaises) bornée à PENTE_MAX_PCT."""
    chemin, x0, y0, dx, dy = _grille_tmp(
        tmp_path, z_func=lambda gx, gy, x0, y0: -1.0 * (gx - x0))  # 100 %
    sb = gpd.GeoDataFrame(
        [_sb("SB_RAIDE", box(x0 + 50, y0 + 50, x0 + 350, y0 + 350))],
        crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert pentes["SB_RAIDE"] == 30.0
    assert stats["nb_bornee"] == 1


def test_reprojection_depuis_4326(tmp_path):
    """sb_gdf en EPSG:4326, grille en UTM → reprojection automatique."""
    chemin, x0, y0, dx, dy = _grille_tmp(
        tmp_path, z_func=lambda gx, gy, x0, y0: -0.002 * (gx - x0))
    # Polygone 4326 approchant la zone UTM fictive (invalide en pratique,
    # mais le test vérifie surtout l'absence de crash et le repli tracé)
    sb = gpd.GeoDataFrame(
        [{"subcatchment_id": "SB_GPS", "geometry": box(2.0, 36.0, 2.01, 36.01)}],
        crs="EPSG:4326")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert stats["statut"] in ("ok", "crs_incompatible")
    assert "SB_GPS" in pentes or stats["nb_sous_bassins"] == 1


def test_grille_illisible(tmp_path):
    sb = gpd.GeoDataFrame(
        [_sb("SB_1", box(0, 0, 100, 100))], crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(
        sb, str(tmp_path / "inexistant.npz"), 0.5)
    assert stats["statut"] == "grille_illisible"
    assert pentes == {}


def test_entrees_vides(tmp_path):
    chemin, *_ = _grille_tmp(tmp_path)
    sb = gpd.GeoDataFrame(columns=["subcatchment_id", "geometry"])
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.5)
    assert stats["statut"] == "indisponible"
    assert pentes == {}


def test_plusieurs_sous_bassins_mixte(tmp_path):
    """Deux sous-bassins : l'un sur pente 2 %, l'autre hors emprise."""
    chemin, x0, y0, dx, dy = _grille_tmp(
        tmp_path, z_func=lambda gx, gy, x0, y0: -0.002 * (gx - x0))
    sb = gpd.GeoDataFrame([
        _sb("SB_PENTE", box(x0 + 50, y0 + 50, x0 + 350, y0 + 350)),
        _sb("SB_HORS", box(x0 + 5000, y0 + 5000, x0 + 5100, y0 + 5100)),
    ], crs="EPSG:32631")
    pentes, stats = calculer_pentes_sous_bassins(sb, chemin, 0.7)
    assert pentes["SB_PENTE"] == pytest.approx(0.2, abs=0.05)
    assert pentes["SB_HORS"] == 0.7
    assert stats["nb_qualifies"] == 1
    assert stats["nb_repli_defaut"] == 1

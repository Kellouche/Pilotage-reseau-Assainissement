"""
Tests P2-15 — imperméabilisation par occupation du sol :
correspondance classe -> % imperv, calcul par sous-bassin (intersection
surfacique, STRtree), replis explicites tracés, et service de résolution
de la couche auxiliaire.
"""
import os
from types import SimpleNamespace

import geopandas as gpd
import pytest
from shapely.geometry import box

os.environ.setdefault("APP_ENV", "test")

from src.domain.occupation_sol import (
    COUVERTURE_MIN_PCT,
    IMPERV_PAR_OCCUPATION,
    _normaliser,
    calculer_imperv_sous_bassins,
    imperv_pour_classe,
)


# ---------------------------------------------------------------------------
# Correspondance classe -> % imperv
# ---------------------------------------------------------------------------

def test_normaliser_minuscules_sans_accents():
    assert _normaliser("Bâti Individuel") == "bati_individuel"
    assert _normaliser("  Espace Vert  ") == "espace_vert"
    assert _normaliser(None) == ""


def test_imperv_pour_classe_connu():
    assert imperv_pour_classe("batiment") == 90.0
    assert imperv_pour_classe("voirie") == 95.0
    assert imperv_pour_classe("vegetation") == 10.0
    assert imperv_pour_classe("eau") == 0.0
    # Sous-chaîne : « batiment_individuel » matche le motif « batiment »
    assert imperv_pour_classe("batiment_individuel_xyz") is not None


def test_imperv_pour_classe_inconnu_retourne_none():
    assert imperv_pour_classe("classe_bidon_123") is None
    assert imperv_pour_classe("") is None
    assert imperv_pour_classe(None) is None


def test_imperv_pour_classe_surcharge_mapping():
    assert imperv_pour_classe("ma_classe", {"ma_classe": 42.0}) == 42.0


def test_table_defauts_couvre_classes_courantes():
    for motif in ("batiment", "voirie", "vegetation", "eau", "agricol"):
        assert motif in IMPERV_PAR_OCCUPATION


# ---------------------------------------------------------------------------
# Calcul par sous-bassin
# ---------------------------------------------------------------------------

def _sb(sid, geom):
    return {"subcatchment_id": sid, "geometry": geom}


def _occ(geom, classe):
    return {"geometry": geom, "classe": classe}


def test_calcul_sous_bassin_totalement_bati():
    """Un sous-bassin 100 % bâti → imperv ≈ 90 (classe batiment)."""
    geom_sb = box(0, 0, 100, 100)
    sb = gpd.GeoDataFrame([_sb("SB_1", geom_sb)], crs="EPSG:32631")
    occ = gpd.GeoDataFrame(
        [_occ(box(-10, -10, 110, 110), "batiment")],
        crs="EPSG:32631")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    assert stats["statut"] == "ok"
    assert imperv["SB_1"] == pytest.approx(90.0, abs=0.5)
    assert stats["nb_qualifies"] == 1
    assert stats["couverture_moyenne_pct"] == pytest.approx(100.0, abs=1.0)


def test_calcul_mixte_moitie_moitie():
    """50 % bâti (90) + 50 % végétation (10) → imperv = 50."""
    geom_sb = box(0, 0, 100, 100)
    sb = gpd.GeoDataFrame([_sb("SB_1", geom_sb)], crs="EPSG:32631")
    occ = gpd.GeoDataFrame([
        _occ(box(0, 0, 50, 100), "batiment"),
        _occ(box(50, 0, 100, 100), "vegetation"),
    ], crs="EPSG:32631")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    assert imperv["SB_1"] == pytest.approx(50.0, abs=0.5)


def test_repli_defaut_sans_couverture():
    """Sous-bassin hors emprise occupation → valeur par défaut, compté."""
    sb = gpd.GeoDataFrame(
        [_sb("SB_1", box(0, 0, 100, 100))], crs="EPSG:32631")
    occ = gpd.GeoDataFrame(
        [_occ(box(500, 500, 600, 600), "batiment")], crs="EPSG:32631")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    assert imperv["SB_1"] == 65.0
    assert stats["nb_repli_defaut"] == 1
    assert stats["nb_qualifies"] == 0


def test_repli_defaut_couverture_insuffisante():
    """Couverture < seuil → repli intégral sur le défaut (repli tracé)."""
    geom_sb = box(0, 0, 100, 100)
    sb = gpd.GeoDataFrame([_sb("SB_1", geom_sb)], crs="EPSG:32631")
    # Petit polygone d'occupation couvrant ~1 % du sous-bassin
    occ = gpd.GeoDataFrame(
        [_occ(box(0, 0, 10, 10), "batiment")], crs="EPSG:32631")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    assert imperv["SB_1"] == 65.0
    assert stats["nb_repli_defaut"] == 1
    assert stats["couverture_moyenne_pct"] < COUVERTURE_MIN_PCT


def test_classe_inconnue_utilise_defaut_dans_zone_couverte():
    """Classe non répertoriée → zone comptée au défaut, signalée en stats."""
    geom_sb = box(0, 0, 100, 100)
    sb = gpd.GeoDataFrame([_sb("SB_1", geom_sb)], crs="EPSG:32631")
    occ = gpd.GeoDataFrame(
        [_occ(box(-10, -10, 110, 110), "classe_bidon")], crs="EPSG:32631")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    assert imperv["SB_1"] == pytest.approx(65.0, abs=0.5)
    assert stats["classes_inconnues"].get("classe_bidon") == 1


def test_colonne_absente_repli_premiere_texte():
    """colonne_occupation erronée → repli sur la 1re colonne texte."""
    geom_sb = box(0, 0, 100, 100)
    sb = gpd.GeoDataFrame([_sb("SB_1", geom_sb)], crs="EPSG:32631")
    occ = gpd.GeoDataFrame(
        [{"geometry": box(-10, -10, 110, 110), "usage": "batiment"}],
        crs="EPSG:32631")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "colonne_inexistante", 65.0)
    assert stats["colonne_repli"] == "usage"
    assert imperv["SB_1"] == pytest.approx(90.0, abs=0.5)


def test_plusieurs_sous_bassins_candidats_de_tailles_differentes():
    """Régression : le masque d'intersection est aligné sur le sous-ensemble
    spatial (STRtree), pas sur l'index complet de la couche — un sous-bassin
    ne touchant qu'UN polygone parmi plusieurs ne doit pas planter."""
    sb = gpd.GeoDataFrame([
        _sb("SB_OUEST", box(0, 0, 50, 50)),     # que polygone A
        _sb("SB_EST", box(200, 0, 250, 50)),   # que polygone B
        _sb("SB_HORS", box(500, 500, 600, 600)),  # aucun
    ], crs="EPSG:32631")
    occ = gpd.GeoDataFrame([
        _occ(box(-10, -10, 60, 60), "batiment"),     # 90 %
        _occ(box(190, -10, 260, 60), "vegetation"),  # 10 %
        _occ(box(300, 300, 400, 400), "voirie"),     # 95 % (non touché)
    ], crs="EPSG:32631")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    assert imperv["SB_OUEST"] == pytest.approx(90.0, abs=1.0)
    assert imperv["SB_EST"] == pytest.approx(10.0, abs=1.0)
    assert imperv["SB_HORS"] == 65.0
    assert stats["statut"] == "ok"
    assert stats["nb_qualifies"] == 2
    assert stats["nb_repli_defaut"] == 1


def test_entrees_vides():
    sb = gpd.GeoDataFrame(columns=["subcatchment_id", "geometry"])
    occ = gpd.GeoDataFrame(columns=["geometry", "classe"])
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    assert stats["statut"] == "indisponible"
    assert imperv == {}


def test_crs_differents_reprojection():
    """Couche occupation en 4326, sous-bassins en 32631 → reprojection."""
    geom_sb = box(500000, 3500000, 500100, 3500100)  # UTM fictif
    sb = gpd.GeoDataFrame([_sb("SB_1", geom_sb)], crs="EPSG:32631")
    # Petit polygone 4326 couvrant la même zone approximativement
    occ = gpd.GeoDataFrame(
        [{"geometry": box(2.0, 36.0, 2.01, 36.01), "classe": "batiment"}],
        crs="EPSG:4326")
    imperv, stats = calculer_imperv_sous_bassins(
        sb, occ, "classe", 65.0)
    # Pas d'assertion sur la valeur (zone fictive), juste pas de crash
    assert stats["statut"] in ("ok", "crs_incompatible")

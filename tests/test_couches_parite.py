"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M2) — parité : resolution_historique(profil) désigne
        exactement les couches que chaque module lit aujourd'hui (moteur,
        graphe, qualité, import, carte, export, sous-bassins), sur les GPKG
        réels du dépôt et sur des cas piégeux (ordre, couche produite).
        Les couches lues sont capturées en interceptant geopandas.read_file.
================================================================================
"""
import ast
import sqlite3
from pathlib import Path
from typing import Dict, List

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point
from src.domain.couches.resolution import noms_couches, resolution_historique
from src.domain.couches.roles import PROFILS_HISTORIQUES, noeuds_annexes_qualite_historiques

RACINE = Path(__file__).resolve().parents[1]
GPKG_REELS = [p for p in (
    RACINE / "tests/data/golden_dataset/golden_network.gpkg",
    RACINE / "tests/data/network_Assainissement_Ville.gpkg",
    RACINE / "tests/data/network_HAY_GAZ_HASSANIA.gpkg",
    RACINE / "data/demo_reseau.gpkg",
) if p.exists()]
CRS = "EPSG:32631"


def _piege(tmp_path: Path, nom: str, couches: List[str]) -> Path:
    """GPKG synthétique : points pour les noms sans 'cana/conduit', lignes sinon."""
    p = tmp_path / f"{nom}.gpkg"
    for c in couches:
        if any(k in c.lower() for k in ("canalis", "conduit", "pipe")):
            gdf = gpd.GeoDataFrame({"ID_AMONT": ["R1"], "ID_AVAL": ["R2"]},
                                   geometry=[LineString([(0, 0), (1, 0)])], crs=CRS)
        else:
            gdf = gpd.GeoDataFrame({"Code": ["R1"]}, geometry=[Point(0, 0)], crs=CRS)
        gdf.to_file(p, layer=c, driver="GPKG")
    return p


@pytest.fixture(params=["reels", "orphelins_en_tete", "desaffectees_en_tete", "anglais"])
def gpkgs(request, tmp_path) -> List[Path]:
    if request.param == "reels":
        return GPKG_REELS
    if request.param == "orphelins_en_tete":
        return [_piege(tmp_path, "orph", ["elements_orphelins_regards", "regards", "canalisations", "rejets"])]
    if request.param == "desaffectees_en_tete":
        return [_piege(tmp_path, "desaf", ["canalisations_desaffectees", "Conduites_EP", "regards",
                                           "station_pompage", "STEP_ville", "ouvrages_speciaux"])]
    return [_piege(tmp_path, "en", ["junctions", "pipes", "outfalls", "pumps"])]


class _Enregistreur:
    """Remplace geopandas.read_file : note la couche lue, rend un GDF vide marqué."""

    def __init__(self):
        self.lues: List[str] = []

    def __call__(self, *args, layer=None, **kwargs):
        self.lues.append(layer)
        gdf = gpd.GeoDataFrame()
        gdf.attrs["couche"] = layer
        return gdf


@pytest.fixture
def enregistreur(monkeypatch):
    e = _Enregistreur()
    monkeypatch.setattr(gpd, "read_file", e)
    return e


def _attendus(gpkg: Path, profil: str, couches=None) -> Dict[str, str]:
    res = resolution_historique(gpkg, profil, couches)
    return {r: res.nom(r) for r in PROFILS_HISTORIQUES[profil] if res.nom(r)}


def test_parite_moteur(gpkgs, enregistreur):
    from src.domain.moteur_swmm.sous_bassins_voronoi_bassin import lire_couches_reseau
    for p in gpkgs:
        attendus = _attendus(p, "moteur")
        try:
            lues = {r: g.attrs.get("couche") for r, g in lire_couches_reseau(p).items() if g.attrs.get("couche")}
        except ValueError:  # regards ou canalisations introuvables : même verdict attendu
            assert not ({"regards", "canalisations"} <= attendus.keys()), p
            continue
        assert lues == attendus, p.name


def test_parite_graphe(gpkgs, enregistreur):
    from src.domain.graphe_reseau import construire_graphe
    for p in gpkgs:
        enregistreur.lues.clear()
        try:
            construire_graphe(str(p))
        except Exception:
            pass  # GDF vides : seule la liste des couches ouvertes nous importe
        assert set(enregistreur.lues) == set(_attendus(p, "graphe").values()), p.name


def test_parite_qualite(gpkgs, enregistreur):
    from src.analyse_qualite_gpkg import analyser_qualite_gpkg
    for p in gpkgs:
        enregistreur.lues.clear()
        try:
            analyser_qualite_gpkg(p)
        except Exception:
            pass
        annexes = noeuds_annexes_qualite_historiques(noms_couches(p))
        assert set(enregistreur.lues) == set(_attendus(p, "qualite").values()) | set(annexes), p.name


def test_parite_import(gpkgs):
    from api.services import gpkg_versions as gv
    for p in gpkgs:
        with sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True) as conn:
            ordre_sql = [r[0] for r in conn.execute(
                "SELECT table_name FROM gpkg_contents WHERE data_type='features'")]
        actuel = {
            "regards": gv._trouver_couche(ordre_sql, gv._MOTS_CLES_REGARDS),
            "canalisations": gv._trouver_couche(ordre_sql, gv._MOTS_CLES_CANALISATIONS, gv._EXCLUSIONS_CANALISATIONS),
            "rejets": gv._trouver_couche(ordre_sql, gv._MOTS_CLES_REJETS),
        }
        assert {r: n for r, n in actuel.items() if n} == _attendus(p, "import", ordre_sql), p.name


def test_parite_sous_bassins(gpkgs, enregistreur):
    from src.domain.moteur_swmm.sous_bassins_gpkg import couche_sous_bassins_presente, emprise_pochoir
    for p in gpkgs:
        attendus = _attendus(p, "sous_bassins")
        assert couche_sous_bassins_presente(p) == ("sous_bassins" in attendus), p.name
        enregistreur.lues.clear()
        emprise_pochoir(p, CRS)
        assert enregistreur.lues == ([attendus["pochoir"]] if "pochoir" in attendus else []), p.name


def test_parite_carte_regles_identiques_au_code():
    """La carte (api/routes/layers.py) cherche par sous-chaînes longues dans un
    dictionnaire local : les fragments du profil 'carte' doivent être les siens."""
    arbre = ast.parse((RACINE / "api/routes/layers.py").read_text(encoding="utf-8"))
    keywords = next(ast.literal_eval(n.value) for n in ast.walk(arbre)
                    if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "KEYWORDS" for t in n.targets))
    vers_role = {"conduites": "canalisations", "regards": "regards", "stations": "stations_relevage",
                 "step": "step", "ouvrages": "ouvrages_speciaux", "rejets": "rejets"}
    profil = PROFILS_HISTORIQUES["carte"]
    assert {vers_role[k]: (v,) for k, v in keywords.items()} == {r: g.fragments for r, g in profil.items()}
    assert not any(g.exclusions or g.exact for g in profil.values())


def test_parite_export_noms_exacts():
    from api.routes.network_export_geojson import _COUCHES_RESEAU
    profil = PROFILS_HISTORIQUES["export"]
    assert {nom for nom, _type in _COUCHES_RESEAU} == {g.fragments[0] for g in profil.values()}
    assert all(g.exact for g in profil.values())

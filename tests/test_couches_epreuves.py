"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : P2-44, correctifs issus des épreuves du fichier ville.
        D1 : canalisations sans colonne d'extrémité lue par le découpage en
        bassins, avertissement explicite, simulation refusée avec ce motif,
        carte, qualité et graphe conservés.
        D2 : un nom qui ne contient qu'un mot-clé générique (« Station Nord »)
        ne fonde plus une détection certaine ni une affectation d'office.
================================================================================
"""
from pathlib import Path
from types import SimpleNamespace

import geopandas as gpd
import pytest
from api.services.couches_operation import CouchesNonConfigurees, resolution_pour_operation
from shapely.geometry import LineString, Point
from src.domain.couches.detection import CERTAINE, detecter, score_nom
from src.domain.couches.inventaire import inventorier
from src.domain.couches.roles import ROLES_PAR_CODE
from src.domain.couches.validation import valider

CRS = "EPSG:32631"


def _regards() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"Code": ["R1", "R2", "R3", "R4"]},
                            geometry=[Point(i * 10, 0) for i in range(4)], crs=CRS)


def _canalisations(amont: str = "ID_AMONT", aval: str = "ID_AVAL") -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({amont: ["R1", "R2", "R3"], aval: ["R2", "R3", "R4"], "DIAMETRE": [300, 300, 400]},
                            geometry=[LineString([(i * 10, 0), (i * 10 + 10, 0)]) for i in range(3)], crs=CRS)


def _points(n: int, x0: float = 500.0) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"CODE": [f"P{i}" for i in range(n)]},
                            geometry=[Point(x0 + i * 5, 50) for i in range(n)], crs=CRS)


def _ecrire(chemin: Path, couches) -> Path:
    for nom, gdf in couches:
        gdf.to_file(chemin, layer=nom, driver="GPKG")
    return chemin


def _affectations(canalisations: str = "canalisations"):
    return {"regards": {"couche": "regards"}, "canalisations": {"couche": canalisations}}


# ---------------------------------------------------------------------------
# D2 : mot-clé générique
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("nom, attendu", [
    ("Station Nord", 0.5),
    ("stations", 0.5),
    ("Station_de_relevage", 1.0),
    ("SR_pompage", 1.0),
    ("Station d'épuration", 0.0),
    ("Calque_P4", 0.0),
])
def test_score_nom_station_seule_ne_vaut_qu_un_demi_point(nom, attendu):
    assert score_nom(nom, ROLES_PAR_CODE["stations_relevage"]) == attendu


def test_station_nord_jamais_affectee_d_office(tmp_path):
    p = _ecrire(tmp_path / "b.gpkg", [("regards", _regards()), ("canalisations", _canalisations()),
                                       ("Station Nord", _points(28))])
    d = detecter(p)["stations_relevage"]
    assert d.couche == "Station Nord"  # reste proposée en tête
    assert d.niveau != CERTAINE and not d.affectable_auto


def test_station_de_relevage_reste_certaine(tmp_path):
    p = _ecrire(tmp_path / "r.gpkg", [("regards", _regards()), ("canalisations", _canalisations()),
                                       ("Station_de_relevage", _points(2))])
    d = detecter(p)["stations_relevage"]
    assert d.niveau == CERTAINE and d.affectable_auto and d.couche == "Station_de_relevage"


# ---------------------------------------------------------------------------
# D1 : colonnes d'extrémités
# ---------------------------------------------------------------------------

def test_extremites_renommees_avertissement_et_simulation_refusee(tmp_path):
    p = _ecrire(tmp_path / "b.gpkg", [("regards", _regards()), ("canalisations", _canalisations("N_DEB", "N_FIN"))])
    rapport = valider(_affectations(), inventorier(p))
    assert rapport.valide  # la configuration reste validable : la carte en dépend
    constat = next(a for a in rapport.avertissements if a.code == "extremites_non_lues")
    assert constat.role == "canalisations" and not constat.bloquant
    assert "ID_AMONT / ID_AVAL" in constat.message and "aucun bassin" in constat.message
    assert rapport.operations["simulation"] is False
    assert rapport.operations["carte"] and rapport.operations["qualite"] and rapport.operations["graphe"]


@pytest.mark.parametrize("amont, aval", [("ID_AMONT", "ID_AVAL"), ("amont", "aval"), ("noeud_amont", "noeud_aval")])
def test_extremites_lues_par_le_moteur_sans_avertissement(tmp_path, amont, aval):
    p = _ecrire(tmp_path / "ok.gpkg", [("regards", _regards()), ("canalisations", _canalisations(amont, aval))])
    rapport = valider(_affectations(), inventorier(p))
    assert not [a for a in rapport.avertissements if a.code == "extremites_non_lues"]
    assert rapport.operations["simulation"] is True


def test_seule_l_extremite_aval_manquante_est_nommee(tmp_path):
    p = _ecrire(tmp_path / "av.gpkg", [("regards", _regards()), ("canalisations", _canalisations("ID_AMONT", "N_FIN"))])
    constat = next(a for a in valider(_affectations(), inventorier(p)).avertissements
                   if a.code == "extremites_non_lues")
    assert "aucune colonne ID_AVAL." in constat.message


def test_refus_simulation_porte_le_motif_des_extremites(tmp_path):
    p = _ecrire(tmp_path / "b.gpkg", [("regards", _regards()), ("canalisations", _canalisations("N_DEB", "N_FIN"))])
    projet = SimpleNamespace(couches_config={"statut": "valide", "roles": _affectations()})
    with pytest.raises(CouchesNonConfigurees) as e:
        resolution_pour_operation(None, projet, p, "simulation")
    assert "ID_AMONT / ID_AVAL" in e.value.message and "Configurez" not in e.value.message
    couches, _info = resolution_pour_operation(None, projet, p, "graphe")
    assert couches is not None and couches.nom("canalisations") == "canalisations"

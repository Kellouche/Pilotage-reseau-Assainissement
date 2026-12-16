"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : P2-44, correctifs D3 et D4 issus des épreuves du fichier ville.
        D3 : une colonne ne porte qu'un thème (« Code » n'est plus aussi la
        cote radier) ; l'inclusion exige 3 caractères des deux côtés (« id »
        n'est plus « id_amont ») ; N_DEB et N_FIN sont reconnus.
        D4 : une couche de rejets nommée comme telle et portant une colonne
        lue par le moteur (CODE, NOM) est certaine malgré des colonnes
        d'identifiant rivales ; une couche anonyme n'en tire aucun point.
================================================================================
"""
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point
from src.domain.colonnes_semantiques import proposer_mapping_couche
from src.domain.couches.detection import CERTAINE, detecter

CRS = "EPSG:32631"
GOLDEN = Path("tests/data/golden_dataset/golden_network.gpkg")


# ---------------------------------------------------------------------------
# D3 : mapping des colonnes
# ---------------------------------------------------------------------------

def test_code_reste_l_identifiant_et_n_est_plus_la_cote_radier():
    p = proposer_mapping_couche("regards", "Point", ["Code", "PROFRADI", "COTTN"])
    assert p["id"]["colonne"] == "Code"
    assert p["cote_radier_ngf"]["colonne"] is None


def test_colonne_id_n_est_plus_l_extremite_amont():
    p = proposer_mapping_couche("troncons", "MultiLineString", ["id", "N_DEB", "N_FIN", "ENTRE_REAL"])
    assert p["id"]["colonne"] == "id"
    assert p["id_amont"]["colonne"] == "N_DEB" and p["id_amont"]["confiance"] == "haute"
    assert p["id_aval"]["colonne"] == "N_FIN" and p["id_aval"]["confiance"] == "haute"


@pytest.mark.parametrize("geom, colonnes", [
    ("Point", ["NOM"]),
    ("Point", ["Code", "NOM", "id", "PROFRADI", "COTRAD", "DIAMETRE"]),
    ("MultiLineString", ["id", "ID_AMONT", "ID_AVAL", "DIAMETRE", "Longeur", "MATERIAU", "PROF_FE_AM"]),
])
def test_une_colonne_ne_porte_qu_un_theme(geom, colonnes):
    p = proposer_mapping_couche("couche", geom, colonnes)
    retenues = [v["colonne"] for v in p.values() if v["colonne"]]
    assert len(retenues) == len(set(retenues))


def test_proposition_classique_inchangee():
    p = proposer_mapping_couche("canalisations", "MultiLineString",
                                ["ID_AMONT", "ID_AVAL", "DIAMETRE", "Longeur", "MATERIAU"])
    assert (p["id_amont"]["colonne"], p["id_aval"]["colonne"]) == ("ID_AMONT", "ID_AVAL")
    assert (p["diametre"]["colonne"], p["longueur"]["colonne"], p["materiau"]["colonne"]) == (
        "DIAMETRE", "Longeur", "MATERIAU")


# ---------------------------------------------------------------------------
# D4 : rejets confirmés par une colonne lue par le moteur
# ---------------------------------------------------------------------------

def _reseau(chemin: Path, nom_rejets: str) -> Path:
    regards = gpd.GeoDataFrame({"Code": ["R1", "R2", "R3", "R4"]},
                               geometry=[Point(i * 10, 0) for i in range(4)], crs=CRS)
    cana = gpd.GeoDataFrame({"ID_AMONT": ["R1", "R2", "R3"], "ID_AVAL": ["R2", "R3", "R4"]},
                            geometry=[LineString([(i * 10, 0), (i * 10 + 10, 0)]) for i in range(3)], crs=CRS)
    # Trois colonnes d'identifiant rivales, comme la couche Rejets du fichier ville.
    rejets = gpd.GeoDataFrame({"id": ["a", "b"], "CODE": ["O1", "O2"], "NOM": ["Oued", "Chaabat"]},
                              geometry=[Point(100, 0), Point(200, 0)], crs=CRS)
    for nom, gdf in (("regards", regards), ("canalisations", cana), (nom_rejets, rejets)):
        gdf.to_file(chemin, layer=nom, driver="GPKG")
    return chemin


def test_rejets_nommes_avec_colonne_moteur_certains(tmp_path):
    d = detecter(_reseau(tmp_path / "r.gpkg", "Rejets"))["rejets"]
    assert d.niveau == CERTAINE and d.affectable_auto and d.couche == "Rejets"
    assert d.candidats[0].criteres["champs"] == 1.0


def test_couche_anonyme_ne_gagne_rien_de_la_colonne_moteur(tmp_path):
    d = detecter(_reseau(tmp_path / "a.gpkg", "Calque_P2"))["rejets"]
    cand = next(k for k in d.candidats if k.couche == "Calque_P2")
    assert cand.criteres["nom"] == 0.0 and cand.criteres["champs"] == 0.5
    assert not d.affectable_auto


def test_golden_reste_certain():
    d = detecter(GOLDEN)
    for role in ("regards", "canalisations", "rejets"):
        assert d[role].niveau == CERTAINE, role

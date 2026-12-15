"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : Tests P6-10 (contrôle qualité) — sur un réseau SANS projection, les
        regards isolés et nœuds orphelins gardent les coordonnées du fichier
        (affichées sur la grille X/Y de la carte qualité) au lieu d'être
        servis sans position ; un réseau projeté reste converti en WGS84.
================================================================================
"""

import geopandas as gpd
import pytest
from api.main import app
from shapely.geometry import Point
from src.domain.qualite_regards_isoles import (
    convertisseur_wgs84,
    detecter_regards_isoles,
    noeuds_regards_depuis_graphe,
)
from starlette.testclient import TestClient

from tests.test_p6_10_reseau_sans_projection import (  # noqa: F401 (fixtures)
    _ecrire_reseau_local,
    ctx,
    db,
)

# Regard sans aucune conduite raccordée, dans les unités du fichier.
_ISOLE = ("R_ISOLE", 700.0, 300.0)


@pytest.fixture
def reseau_local_avec_isole(tmp_path):
    chemin = _ecrire_reseau_local(tmp_path / "reseau_local_isole.gpkg")
    regards = gpd.read_file(chemin, layer="regards")
    ajout = gpd.GeoDataFrame(
        {"Code": [_ISOLE[0]], "ID": [_ISOLE[0]], "COTETN": [20.0], "COTRAD": [18.0],
         "Profondeur": [2.0]},
        geometry=[Point(_ISOLE[1], _ISOLE[2])], crs=None)
    complet = gpd.GeoDataFrame(
        gpd.pd.concat([regards, ajout], ignore_index=True), geometry="geometry", crs=None)
    complet.to_file(chemin, layer="regards", driver="GPKG")
    return chemin


def test_convertisseur_sans_projection_garde_les_coordonnees_du_fichier():
    conv = convertisseur_wgs84(None)
    assert conv is not None
    assert conv(348585.299, 4003029.605) == (4003029.605, 348585.299)


def test_convertisseur_reseau_projete_reste_en_wgs84():
    lat, lon = convertisseur_wgs84("EPSG:32631")(348585.299, 4003029.605)
    assert 35.0 < lat < 37.0 and 0.5 < lon < 2.0  # Chlef, UTM 31N
    assert convertisseur_wgs84("EPSG:4326")(1.33, 36.16) == (36.16, 1.33)


def test_regard_isole_positionne_sans_projection(reseau_local_avec_isole):
    from src.domain.graphe_reseau import construire_graphe
    G = construire_graphe(str(reseau_local_avec_isole))
    assert G.graph.get("crs") is None
    isoles = detecter_regards_isoles(
        noeuds_regards_depuis_graphe(G, convertisseur_wgs84(G.graph.get("crs"))))
    assert [a["id_regard"] for a in isoles] == [_ISOLE[0]]
    assert (isoles[0]["latitude"], isoles[0]["longitude"]) == (_ISOLE[2], _ISOLE[1])


def test_orphelins_servis_avec_position_sans_projection(ctx, reseau_local_avec_isole):
    """/network/orphelins (file de la carte qualité) : le regard isolé est
    servi avec sa position — avant, il était compté « sans géométrie » et
    n'apparaissait jamais sur la carte."""
    client = TestClient(app)
    with open(reseau_local_avec_isole, "rb") as f:
        r = client.post("/api/v1/network/upload",
                        files={"file": ("reseau_local_isole.gpkg", f.read(),
                                        "application/octet-stream")},
                        headers=ctx["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["mode_local"] is True

    corps = client.get("/api/v1/network/orphelins", headers=ctx["headers"]).json()
    assert corps["stats"]["noeuds_orphelins_sans_geometrie"] == 0
    servis = {n["id"]: (n["lat"], n["lng"]) for n in corps["noeuds_orphelins"]}
    assert servis.get(_ISOLE[0]) == (_ISOLE[2], _ISOLE[1])


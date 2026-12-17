"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M5a) — transmission explicite des couches aux modules :
        invariant §13.J (GPKG du Golden Master aux couches renommées + mappage
        → .inp identique), règle de repli (historique si utilisable, sinon
        409), contrôle par opération (§13.B), configuration qui fait foi
        (rôle non affecté jamais lu), sous-bassins par rôle, clés de cache
        du graphe par mappage, isolation entre organisations.
================================================================================
"""
import shutil
from pathlib import Path

import geopandas as gpd
import pytest
from api.main import app
from api.routes.clusters import _get_graph
from api.services.couches_operation import (
    CouchesNonConfigurees,
    resolution_pour_operation,
)
from config.settings import settings
from fastapi.testclient import TestClient
from shapely.geometry import Polygon
from src.domain.couches.inventaire import inventorier
from src.domain.couches.resolution import (
    VALIDE,
    AffectationRole,
    ResolutionCouches,
    resolution_depuis_transmission,
)
from src.domain.moteur_swmm import MoteurSWMM
from src.domain.moteur_swmm.sous_bassins_gpkg import couche_sous_bassins_presente
from src.domain.moteur_swmm.sous_bassins_voronoi_bassin import lire_couches_reseau

from tests.test_couches_config_api import _gpkg, _organisation

GOLDEN = Path("tests/data/golden_dataset/golden_network.gpkg")
ORIGINE = ("regards", "canalisations", "rejets")


def _reecrire(source: Path, cible: Path, noms) -> Path:
    """Réécrit les couches du GPKG source sous d'autres noms (même contenu)."""
    cible.parent.mkdir(parents=True, exist_ok=True)
    for ancien, nouveau in zip(ORIGINE, noms, strict=True):
        gpd.read_file(source, layer=ancien).to_file(cible, layer=nouveau, driver="GPKG")
    return cible


def _resolution(gpkg: Path, noms) -> ResolutionCouches:
    return ResolutionCouches(gpkg, [AffectationRole(role=r, couche=n) for r, n in zip(ORIGINE, noms, strict=True)],
                             VALIDE)


class _Projet:
    def __init__(self, cfg=None):
        self.couches_config = cfg


def _config_valide(gpkg: Path, roles: dict) -> dict:
    from api.services.couches_config_service import signature_schema
    return {"statut": VALIDE, "signature_schema": signature_schema(inventorier(gpkg)),
            "roles": {r: {"couche": c} for r, c in roles.items()}}


# ---------------------------------------------------------------------------
# Invariant §13.J : renommage + mappage → modèle identique
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("noms", [("junctions", "conduits", "outfalls"), ("layer_0", "layer_1", "layer_2")])
def test_inp_identique_apres_renommage_et_mappage(tmp_path, noms):
    reference = _reecrire(GOLDEN, tmp_path / "a" / "reseau.gpkg", ORIGINE)
    renomme = _reecrire(GOLDEN, tmp_path / "b" / "reseau.gpkg", noms)
    inp_ref, _ = MoteurSWMM().assembler_modele_inp(gpkg_path=reference, pente_moyenne_pct=1.0)
    inp_map, _ = MoteurSWMM().assembler_modele_inp(gpkg_path=renomme, pente_moyenne_pct=1.0,
                                                   couches=_resolution(renomme, noms))
    assert inp_map == inp_ref


def test_sans_mappage_le_gpkg_renomme_est_illisible(tmp_path):
    renomme = _reecrire(GOLDEN, tmp_path / "r.gpkg", ("layer_0", "layer_1", "layer_2"))
    with pytest.raises(ValueError):
        lire_couches_reseau(renomme)


def test_transmission_serialisable_et_verifiee(tmp_path):
    renomme = _reecrire(GOLDEN, tmp_path / "r.gpkg", ("junctions", "conduits", "outfalls"))
    res = _resolution(renomme, ("junctions", "conduits", "outfalls"))
    copie = resolution_depuis_transmission(renomme, res.en_dict())
    assert copie.empreinte == res.empreinte and copie.nom("rejets") == "outfalls"
    assert resolution_depuis_transmission(renomme, None) is None
    altere = res.en_dict()
    altere["roles"]["regards"]["couche"] = "conduits"
    with pytest.raises(ValueError):
        resolution_depuis_transmission(renomme, altere)


# ---------------------------------------------------------------------------
# Règle de repli et contrôle par opération
# ---------------------------------------------------------------------------

def test_sans_configuration_historique_inchange(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "g.gpkg", ORIGINE)
    couches, info = resolution_pour_operation(None, _Projet(), gpkg, "simulation")
    assert couches is None and info["avertissement"] == "configuration_a_valider"


def test_configuration_a_valider_sur_gpkg_renomme_bloque(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", ("layer_0", "layer_1", "layer_2"))
    cfg = {"statut": "a_valider", "roles": {"regards": {"couche": "layer_0"}}}
    with pytest.raises(CouchesNonConfigurees) as e:
        resolution_pour_operation(None, _Projet(cfg), gpkg, "simulation")
    assert e.value.en_detail()["code"] == "couches_a_configurer"


def test_configuration_valide_fait_foi(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", ("layer_0", "layer_1", "layer_2"))
    cfg = _config_valide(gpkg, {"regards": "layer_0", "canalisations": "layer_1"})
    couches, _ = resolution_pour_operation(None, _Projet(cfg), gpkg, "simulation")
    assert couches.nom("regards") == "layer_0"
    assert couches.nom("rejets") is None  # rôle non affecté : jamais complété
    assert lire_couches_reseau(gpkg, couches)["rejets"].empty


def test_configuration_perimee_traitee_comme_absente(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "g.gpkg", ORIGINE)
    cfg = {"statut": VALIDE, "signature_schema": "autre", "roles": {"regards": {"couche": "rejets"}}}
    couches, info = resolution_pour_operation(None, _Projet(cfg), gpkg, "simulation")
    assert couches is None and info["statut"] == "perimee"


def test_controle_par_operation(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", ("layer_0", "layer_1", "layer_2"))
    cfg = _config_valide(gpkg, {"regards": "layer_0"})
    with pytest.raises(CouchesNonConfigurees):
        resolution_pour_operation(None, _Projet(cfg), gpkg, "simulation")
    couches, _ = resolution_pour_operation(None, _Projet(cfg), gpkg, "carte")
    assert couches.nom("regards") == "layer_0"


# ---------------------------------------------------------------------------
# Sous-bassins et graphe
# ---------------------------------------------------------------------------

def test_sous_bassins_par_role(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "g.gpkg", ORIGINE)
    regards = gpd.read_file(gpkg, layer="regards")
    x, y = regards.geometry.iloc[0].x, regards.geometry.iloc[0].y
    zone = gpd.GeoDataFrame({"Code": ["SB1"]}, geometry=[Polygon([(x, y), (x + 5, y), (x + 5, y + 5)])],
                            crs=regards.crs)
    zone.to_file(gpkg, layer="sous_bassins", driver="GPKG")
    zone.to_file(gpkg, layer="zones_bv", driver="GPKG")
    sans_role = ResolutionCouches(gpkg, [AffectationRole("regards", "regards"),
                                         AffectationRole("canalisations", "canalisations")], VALIDE)
    avec_role = ResolutionCouches(gpkg, [AffectationRole("regards", "regards"),
                                         AffectationRole("canalisations", "canalisations"),
                                         AffectationRole("sous_bassins", "zones_bv")], VALIDE)
    assert couche_sous_bassins_presente(gpkg) is True            # historique : nom exact
    assert couche_sous_bassins_presente(gpkg, sans_role) is False  # configuration : rôle non affecté
    assert couche_sous_bassins_presente(gpkg, avec_role) is True


def test_graphe_une_cle_par_mappage(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "g.gpkg", ORIGINE)
    historique = _get_graph(str(gpkg))
    configure = _get_graph(str(gpkg), _resolution(gpkg, ORIGINE))
    assert configure is not historique
    assert set(configure.nodes) == set(historique.nodes)


# ---------------------------------------------------------------------------
# Routes : blocage 409 et isolation
# ---------------------------------------------------------------------------

def test_route_sous_bassins_409_si_couches_a_configurer(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "couches_import_non_bloquant", True)
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", ("layer_0", "layer_1", "layer_2"))
    h, _ = _organisation(gpkg)
    r = TestClient(app).get("/api/v1/network/subcatchments", headers=h)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "couches_a_configurer"


def test_meme_fichier_deux_organisations_couches_independantes(tmp_path):
    a = _gpkg(tmp_path / "a.gpkg")
    b = tmp_path / "b.gpkg"
    shutil.copyfile(a, b)
    ha, _ = _organisation(a)
    hb, _ = _organisation(b)
    client = TestClient(app)
    corps = {"roles": {"regards": {"couche": "layer_0"}, "canalisations": {"couche": "canalisations"}}}
    assert client.put("/api/v1/network/couches-config", json=corps, headers=ha).status_code == 200
    assert client.post("/api/v1/network/couches-config/valider", headers=ha).status_code == 200
    ra = client.get("/api/v1/network/subcatchments", headers=ha)
    rb = client.get("/api/v1/network/subcatchments", headers=hb)
    assert ra.status_code == 200 and rb.status_code == 200
    # B n'hérite jamais du mappage de A : sa trace reste celle de sa propre résolution.
    assert rb.json().get("subcatchments_source") == ra.json().get("subcatchments_source")

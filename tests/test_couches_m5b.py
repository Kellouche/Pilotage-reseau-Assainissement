"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M5b) — carte, audit qualité et export GeoJSON branchés sur la
        configuration des couches :
        - audit : même rapport sur le GPKG du Golden Master renommé + mappage
          qu'en historique ; une couche par rôle (deux candidates → seule la
          couche désignée est lue) ; annexe non affectée jamais lue ;
        - carte : jamais bloquée (200 + couches_config), une couche par rôle,
          clés de cache par mappage, isolation entre organisations ;
        - qualité et export : 409 couches_a_configurer sans voie utilisable ;
          export complet avec une configuration validée.
================================================================================
"""
import shutil
from pathlib import Path

import geopandas as gpd
import pytest
from api.database import SessionLocal
from api.main import app
from api.models import Organization
from api.services.qualite_cache_service import _cache_qualite, rapport_en_cache_pour
from config.settings import settings
from fastapi.testclient import TestClient
from src.analyse_qualite_couches import annexes_historiques, couches_audit
from src.analyse_qualite_gpkg import analyser_qualite_gpkg
from src.domain.couches.resolution import VALIDE, AffectationRole, ResolutionCouches

from tests.test_couches_config_api import _gpkg, _organisation
from tests.test_couches_operations import GOLDEN, ORIGINE, _reecrire, _resolution

COUCHES = ("layer_0", "layer_1", "layer_2")


def _configurer(client, h, roles: dict) -> None:
    corps = {"roles": {r: {"couche": c} for r, c in roles.items()}}
    assert client.put("/api/v1/network/couches-config", json=corps, headers=h).status_code == 200
    r = client.post("/api/v1/network/couches-config/valider", headers=h)
    assert r.status_code == 200, r.text


def _plan_bet(org_id: str) -> None:
    db = SessionLocal()
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        org.billing_plan, org.billing_status = "bet", "active"
        db.commit()
    finally:
        db.close()


@pytest.fixture
def non_bloquant(monkeypatch):
    """Versionne un GPKG aux noms non reconnus (réglage d'import M4)."""
    monkeypatch.setattr(settings, "couches_import_non_bloquant", True)


# ---------------------------------------------------------------------------
# Audit qualité : une couche par rôle, historique inchangé
# ---------------------------------------------------------------------------

def test_couches_audit_historique_et_configuration(tmp_path):
    layers = ["regards", "regards_2024", "canalisations", "rejets", "station_a", "station_b", "step"]
    assert couches_audit(layers) == ("regards", "canalisations", "rejets", ["station_a", "station_b", "step"])
    assert annexes_historiques(layers) == ["station_a", "station_b", "step"]
    res = ResolutionCouches(tmp_path / "x.gpkg", [AffectationRole("regards", "regards_2024"),
                                                  AffectationRole("canalisations", "canalisations"),
                                                  AffectationRole("stations_relevage", "station_b")], VALIDE)
    # Rôles non affectés (rejets, step, ouvrages) : jamais lus, même si une couche porte leur nom.
    assert couches_audit(layers, res) == ("regards_2024", "canalisations", None, ["station_b"])


def _resume(rapport: dict) -> dict:
    """Contenu comparable : sans chemin du fichier ni horodatage de découverte."""
    stats = {k: v for k, v in rapport["statistiques_globales"].items() if k != "gpkg_path"}
    conventions = (stats.get("connectivite") or {}).get("conventions")
    if conventions:
        stats["connectivite"] = {**stats["connectivite"],
                                 "conventions": {k: v for k, v in conventions.items() if k != "decouvert_le"}}
    return {"scores": rapport["scores_qualite"], "stats": stats,
            "anomalies": {k: len(v) for k, v in rapport["anomalies"].items()}}


def test_audit_identique_apres_renommage_et_mappage(tmp_path):
    noms = ("junctions", "conduits", "outfalls")
    reference = _reecrire(GOLDEN, tmp_path / "a" / "reseau.gpkg", ORIGINE)
    renomme = _reecrire(GOLDEN, tmp_path / "b" / "reseau.gpkg", noms)
    attendu = analyser_qualite_gpkg(reference, "P")
    obtenu = analyser_qualite_gpkg(renomme, "P", couches=_resolution(renomme, noms))
    assert _resume(obtenu) == _resume(attendu)
    assert attendu["statistiques_globales"]["nb_regards"] > 0


def test_audit_deux_candidates_seule_la_couche_designee(tmp_path):
    gpkg = _reecrire(GOLDEN, tmp_path / "g.gpkg", ORIGINE)
    regards = gpd.read_file(gpkg, layer="regards")
    regards.head(3).to_file(gpkg, layer="regards_2024", driver="GPKG")
    res = ResolutionCouches(gpkg, [AffectationRole("regards", "regards_2024"),
                                   AffectationRole("canalisations", "canalisations")], VALIDE)
    rapport = analyser_qualite_gpkg(gpkg, "P", couches=res)
    assert rapport["statistiques_globales"]["nb_regards"] == 3
    assert rapport["statistiques_globales"]["nb_rejets"] == 0  # rôle non affecté
    assert analyser_qualite_gpkg(gpkg, "P")["statistiques_globales"]["nb_regards"] == len(regards)


def test_cache_memoire_qualite_par_mappage(tmp_path, monkeypatch):
    gpkg = tmp_path / "g.gpkg"
    monkeypatch.setitem(_cache_qualite, "gpkg_path", str(gpkg))
    monkeypatch.setitem(_cache_qualite, "rapport", {"_empreinte_couches": "historique"})
    assert rapport_en_cache_pour(gpkg) is not None
    assert rapport_en_cache_pour(gpkg, "historique") is not None
    assert rapport_en_cache_pour(gpkg, "abc") is None


# ---------------------------------------------------------------------------
# Carte : jamais bloquée, une couche par rôle, isolation
# ---------------------------------------------------------------------------

def test_carte_configuration_et_isolation(tmp_path):
    a = _gpkg(tmp_path / "a.gpkg")
    b = tmp_path / "b.gpkg"
    shutil.copyfile(a, b)  # même contenu (même SHA) dans deux organisations
    ha, _ = _organisation(a)
    hb, _ = _organisation(b)
    client = TestClient(app)
    _configurer(client, ha, {"regards": "layer_0", "canalisations": "canalisations"})
    ra, rb = client.get("/api/v1/layers", headers=ha), client.get("/api/v1/layers", headers=hb)
    assert ra.status_code == 200 and rb.status_code == 200
    ja, jb = ra.json(), rb.json()
    assert ja["couches_config"]["statut"] == VALIDE
    assert ja["compteurs"]["regards"] == 3 and ja["compteurs"]["conduites"] == 2
    assert ja["compteurs"]["rejets"] == 0  # rôle non affecté : la couche « rejets » n'est pas lue
    # B (sans configuration) reste historique : rejets lus, avertissement « à valider ».
    assert jb["compteurs"]["rejets"] == 1
    assert jb["couches_config"]["avertissement"] == "configuration_a_valider"


def test_carte_jamais_bloquee_sans_configuration(tmp_path, non_bloquant):
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", COUCHES)
    h, _ = _organisation(gpkg)
    r = TestClient(app).get("/api/v1/layers", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["couches_config"]["code"] == "couches_a_configurer"
    assert r.json()["compteurs"]["regards"] == 0


def test_carte_configuree_sur_couches_renommees(tmp_path, non_bloquant):
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", COUCHES)
    h, _ = _organisation(gpkg)
    client = TestClient(app)
    _configurer(client, h, {"regards": "layer_0", "canalisations": "layer_1", "rejets": "layer_2"})
    j = client.get("/api/v1/layers", headers=h).json()
    assert j["compteurs"]["regards"] == len(gpd.read_file(gpkg, layer="layer_0"))
    assert j["compteurs"]["conduites"] == len(gpd.read_file(gpkg, layer="layer_1"))
    assert j["compteurs"]["rejets"] == len(gpd.read_file(gpkg, layer="layer_2"))


# ---------------------------------------------------------------------------
# Qualité et export : 409 sans voie utilisable, export configuré complet
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["/api/v1/qualite/scores", "/api/v1/qualite/synthese"])
def test_qualite_409_si_couches_a_configurer(tmp_path, non_bloquant, url):
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", COUCHES)
    h, _ = _organisation(gpkg)
    r = TestClient(app).get(url, headers=h)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "couches_a_configurer"


def test_export_geojson_selon_configuration(tmp_path, non_bloquant):
    gpkg = _reecrire(GOLDEN, tmp_path / "r.gpkg", COUCHES)
    h, ids = _organisation(gpkg)
    _plan_bet(ids["org"])
    client = TestClient(app)
    r = client.get("/api/v1/network/export/geojson", headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "couches_a_configurer"
    _configurer(client, h, {"regards": "layer_0", "canalisations": "layer_1"})
    r = client.get("/api/v1/network/export/geojson", headers=h)
    assert r.status_code == 200, r.text
    attendu = len(gpd.read_file(gpkg, layer="layer_0")) + len(gpd.read_file(gpkg, layer="layer_1"))
    types = {f["properties"]["type_objet"] for f in r.json()["features"]}
    assert len(r.json()["features"]) == attendu and types == {"regard", "canalisation"}


def test_export_geojson_historique_inchange(tmp_path):
    gpkg = _gpkg(tmp_path / "h.gpkg")
    h, ids = _organisation(gpkg)
    _plan_bet(ids["org"])
    r = TestClient(app).get("/api/v1/network/export/geojson", headers=h)
    assert r.status_code == 200, r.text
    assert len(r.json()["features"]) == 5  # 3 regards + 2 canalisations (noms exacts)

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-16
Objet : P2-44 (M4) — cycle de vie de la configuration des couches :
        import non bloquant (réglage désactivé : refus inchangé ; activé, défaut depuis M6 :
        accepté « à valider »), quota jamais contourné par un renommage,
        report sur une version au schéma identique, invalidation tracée sur
        schéma modifié, producteurs à noms fixes (.inp, démo) → valide,
        migration paresseuse des anciens projets (certaine uniquement) et
        cycles de vie indépendants entre organisations (même SHA-256).
================================================================================
"""
import shutil
from pathlib import Path

import geopandas as gpd
import pytest
from api.database import SessionLocal
from api.main import app
from api.models import Project
from api.models_simulation import GpkgVersion
from api.services.couches_config_cycle import configuration_nouvelle_version
from config.settings import settings
from fastapi.testclient import TestClient
from shapely.geometry import LineString, Point

from tests.test_couches_config_api import URL, _gpkg, _organisation

CRS = "EPSG:32631"
UPLOAD = "/api/v1/network/upload"

INP = """[TITLE]
Cycle de vie P2-44

[OPTIONS]
FLOW_UNITS          CMS
FLOW_ROUTING        DYNWAVE

[JUNCTIONS]
;;Name           Elevation  MaxDepth
J1               105.500    2.500
J2               104.200    2.500

[OUTFALLS]
;;Name           Elevation  Type
OUT1             100.000    FREE

[CONDUITS]
;;Name           From Node        To Node          Length     Roughness
C1               J1               J2               120.00     0.0130
C2               J2               OUT1             95.00      0.0130

[XSECTIONS]
;;Link           Shape        Geom1
C1               CIRCULAR     0.600
C2               CIRCULAR     0.800

[COORDINATES]
;;Node           X-Coord            Y-Coord
J1               554000.000         4006000.000
J2               554100.000         4006050.000
OUT1             554220.000         4006120.000
"""


def _reseau(chemin: Path, noeuds: str, conduites: str, codes=("R1", "R2", "R3"), extra=False) -> Path:
    """GPKG à deux couches de noms libres (points + lignes reliés)."""
    pts = gpd.GeoDataFrame({"Code": list(codes)}, geometry=[Point(0, 0), Point(10, 0), Point(20, 0)], crs=CRS)
    if extra:
        pts["Commentaire"] = "x"
    lignes = gpd.GeoDataFrame({"ID_AMONT": [codes[0], codes[1]], "ID_AVAL": [codes[1], codes[2]]},
                              geometry=[LineString([(0, 0), (10, 0)]), LineString([(10, 0), (20, 0)])], crs=CRS)
    pts.to_file(chemin, layer=noeuds, driver="GPKG")
    lignes.to_file(chemin, layer=conduites, driver="GPKG")
    return chemin


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def non_bloquant(monkeypatch):
    monkeypatch.setattr(settings, "couches_import_non_bloquant", True)


@pytest.fixture
def org(tmp_path):
    """Organisation avec un projet sans version (prêt pour un import)."""
    h, ids = _organisation(_gpkg(tmp_path / "amorce.gpkg"), versionner=False)
    yield h, ids
    shutil.rmtree(Path("uploads") / ids["org"], ignore_errors=True)


def _envoyer(client, h, chemin: Path, nom=None):
    return client.post(UPLOAD, files={"file": (nom or chemin.name, chemin.read_bytes(),
                                               "application/octet-stream")}, headers=h)


def _projet(ids):
    db = SessionLocal()
    try:
        proj = db.get(Project, ids["projet"])
        version = db.get(GpkgVersion, proj.gpkg_version_id) if proj.gpkg_version_id else None
        return proj.couches_config, (version.couches_config if version else None)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Import : réglage désactivé (défaut) / activé
# ---------------------------------------------------------------------------

def test_reglage_desactive_refus_inchange(client, org, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "couches_import_non_bloquant", False)  # défaut True depuis M6
    h, _ = org
    r = _envoyer(client, h, _reseau(tmp_path / "eng.gpkg", "junctions", "pipes"))
    assert r.status_code == 400
    assert "Aucune couche de regards" in r.json()["detail"]


def test_import_classique_migre_et_trace(client, org, tmp_path):
    h, ids = org
    r = _envoyer(client, h, _gpkg(tmp_path / "fr.gpkg"))
    assert r.status_code == 200, r.text
    resume = r.json()["inventaire"]["couches_config"]
    assert resume == {"statut": "migre_auto", "motif": "migration_automatique", "persistee": True}
    cfg, cfg_version = _projet(ids)
    assert cfg["roles"]["regards"]["couche"] == "regards" and cfg["migre_le"]
    assert cfg_version["statut"] == "migre_auto" and cfg_version["signature_schema"] == cfg["signature_schema"]


def test_reglage_active_noms_anglais_acceptes_a_valider(client, org, tmp_path, non_bloquant):
    h, ids = org
    r = _envoyer(client, h, _reseau(tmp_path / "eng.gpkg", "junctions", "pipes"))
    assert r.status_code == 200, r.text
    inv = r.json()["inventaire"]
    assert inv["couche_regards"] == "junctions" and inv["couche_canalisations"] == "pipes"
    assert inv["nb_regards"] == 3
    # Détection certaine mais différente du choix historique (aucun) : à confirmer.
    assert inv["couches_config"]["statut"] == "a_valider"
    assert inv["couches_config"]["persistee"] is False
    assert _projet(ids)[0] is None


def test_reglage_active_layer_n_quota_jamais_a_zero(client, org, tmp_path, non_bloquant):
    h, _ = org
    r = _envoyer(client, h, _reseau(tmp_path / "anonyme.gpkg", "layer_0", "layer_1"))
    assert r.status_code == 200, r.text
    inv = r.json()["inventaire"]
    assert inv["couches_config"]["statut"] == "a_valider"
    assert inv["nb_regards"] == 3  # repli : plus grande couche de points


def test_reglage_active_sans_couche_de_points_incomplet(client, org, tmp_path, non_bloquant):
    h, _ = org
    chemin = tmp_path / "lignes.gpkg"
    gpd.GeoDataFrame({"a": [1]}, geometry=[LineString([(0, 0), (1, 1)])], crs=CRS).to_file(
        chemin, layer="layer_1", driver="GPKG")
    r = _envoyer(client, h, chemin)
    assert r.status_code == 200, r.text
    assert r.json()["inventaire"]["couches_config"]["statut"] == "incomplet"


def test_structure_invalide_toujours_refusee(client, org, tmp_path, non_bloquant):
    h, _ = org
    faux = tmp_path / "faux.gpkg"
    faux.write_bytes(b"pas un geopackage")
    assert _envoyer(client, h, faux).status_code == 400


# ---------------------------------------------------------------------------
# Nouvelles versions : report / invalidation
# ---------------------------------------------------------------------------

def _valider(client, h):
    r = client.put(URL, json={"roles": {"regards": {"couche": "regards"},
                                        "canalisations": {"couche": "canalisations"}}}, headers=h)
    assert r.status_code == 200, r.text
    assert client.post(f"{URL}/valider", headers=h).json()["configuration"]["statut"] == "valide"


def test_meme_schema_configuration_reportee(client, org, tmp_path):
    h, ids = org
    assert _envoyer(client, h, _reseau(tmp_path / "v1.gpkg", "regards", "canalisations")).status_code == 200
    _valider(client, h)
    v1 = _projet(ids)[0]["gpkg_version_id"]
    r = _envoyer(client, h, _reseau(tmp_path / "v2.gpkg", "regards", "canalisations", codes=("A", "B", "C")))
    assert r.status_code == 200, r.text
    assert r.json()["inventaire"]["couches_config"]["statut"] == "valide"
    cfg, cfg_version = _projet(ids)
    assert cfg["motif"] == "report_version" and cfg["reportee_depuis"] == v1
    assert cfg["gpkg_version_id"] != v1 and cfg_version["statut"] == "valide"


def test_schema_modifie_invalide_et_archive(client, org, tmp_path):
    h, ids = org
    assert _envoyer(client, h, _reseau(tmp_path / "v1.gpkg", "regards", "canalisations")).status_code == 200
    _valider(client, h)
    r = _envoyer(client, h, _reseau(tmp_path / "v2.gpkg", "regards", "canalisations", extra=True))
    assert r.status_code == 200, r.text
    cfg, _ = _projet(ids)
    assert cfg["statut"] != "valide"  # jamais de « valide » hérité d'un autre schéma
    assert cfg["motif"] == "signature_modifiee" and cfg["precedente"]["statut"] == "valide"
    data = client.get(URL, headers=h).json()
    assert data["configuration"]["motif"] == "signature_modifiee"
    assert data["configuration"]["precedente_statut"] == "valide"


def test_get_ne_sert_pas_une_configuration_perimee(client, tmp_path):
    h, ids = _organisation(_gpkg(tmp_path / "r.gpkg"))
    db = SessionLocal()
    try:
        proj = db.get(Project, ids["projet"])
        proj.couches_config = {"version_schema": 1, "statut": "valide", "signature_schema": "autre",
                               "roles": {"regards": {"couche": "layer_0"},
                                         "canalisations": {"couche": "canalisations"}}}
        db.commit()
    finally:
        db.close()
    data = client.get(URL, headers=h).json()
    assert data["configuration"]["persistee"] is False
    assert data["configuration"]["statut"] != "valide"
    assert data["configuration"]["motif"] == "signature_modifiee"
    assert next(r for r in data["roles"] if r["role"] == "regards")["couche"] == "regards"


# ---------------------------------------------------------------------------
# Producteurs à noms fixes
# ---------------------------------------------------------------------------

def test_import_inp_producteur_valide(client, org):
    h, ids = org
    r = client.post(UPLOAD, files={"file": ("modele.inp", INP.encode(), "text/plain")},
                    data={"crs": CRS}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["inventaire"]["couches_config"]["statut"] == "valide"
    cfg, _ = _projet(ids)
    assert cfg["provenance"] == {"source": "producteur", "producteur": "inp"}


@pytest.mark.skipif(not Path("data/demo_reseau.gpkg").exists(), reason="jeu démo absent")
def test_chargement_demo_producteur_valide(client, org):
    h, ids = org
    assert client.post("/api/v1/network/load-demo", headers=h).status_code == 200
    cfg, cfg_version = _projet(ids)
    assert cfg["statut"] == "valide" and cfg["provenance"]["producteur"] == "demo"
    assert cfg_version["statut"] == "valide"


def test_producteur_incoherent_non_valide(tmp_path):
    chemin = _reseau(tmp_path / "anonyme.gpkg", "layer_0", "layer_1")

    class _P:
        couches_config = None

    class _V:
        id, sha256 = "v", "s"

    cfg, persister = configuration_nouvelle_version(_P(), _V(), chemin, producteur="inp")
    assert cfg["statut"] != "valide" and persister is False


# ---------------------------------------------------------------------------
# Migration paresseuse et isolation
# ---------------------------------------------------------------------------

def test_migration_paresseuse_uniquement_si_certaine(client, tmp_path, non_bloquant):
    h, ids = _organisation(_gpkg(tmp_path / "ancien.gpkg"))
    data = client.get(URL, headers=h).json()
    assert data["configuration"]["persistee"] is True
    assert data["configuration"]["motif"] == "migration_automatique"
    assert _projet(ids)[0]["statut"] == "migre_auto"

    h2, ids2 = _organisation(_reseau(tmp_path / "flou.gpkg", "layer_0", "layer_1"))
    data = client.get(URL, headers=h2).json()
    assert data["configuration"]["persistee"] is False
    assert _projet(ids2)[0] is None  # rien n'est écrit sans certitude


def test_meme_fichier_deux_organisations_cycles_independants(client, tmp_path):
    a = _reseau(tmp_path / "a.gpkg", "regards", "canalisations")
    b = tmp_path / "b.gpkg"
    shutil.copyfile(a, b)
    ha, ids_a = _organisation(_gpkg(tmp_path / "amorce_a.gpkg"), versionner=False)
    hb, ids_b = _organisation(_gpkg(tmp_path / "amorce_b.gpkg"), versionner=False)
    try:
        assert _envoyer(client, ha, a, "reseau.gpkg").status_code == 200
        _valider(client, ha)
        assert _envoyer(client, hb, b, "reseau.gpkg").status_code == 200
        cfg_a, cfg_b = _projet(ids_a)[0], _projet(ids_b)[0]
        assert cfg_a["statut"] == "valide"
        assert cfg_b["statut"] == "migre_auto" and "reportee_depuis" not in cfg_b
        assert cfg_a["gpkg_sha256"] == cfg_b["gpkg_sha256"]
        assert cfg_a["gpkg_version_id"] != cfg_b["gpkg_version_id"]
    finally:
        for ids in (ids_a, ids_b):
            shutil.rmtree(Path("uploads") / ids["org"], ignore_errors=True)

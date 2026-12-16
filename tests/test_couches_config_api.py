"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M3, M4) — routes /api/v1/network/couches-config : proposition,
        enregistrement, validation, refus (422), droits (viewer), copie dans
        la version GPKG, réouverture, et isolation multi-tenant : deux
        organisations important le MÊME fichier (même SHA-256, même GPKG
        matérialisé) gardent des configurations indépendantes (§13.A).
================================================================================
"""
import uuid
from pathlib import Path

import geopandas as gpd
import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from api.models_simulation import GpkgVersion
from api.services.couches_config_service import resolution_projet
from api.services.gpkg_versions import enregistrer_version_gpkg
from fastapi.testclient import TestClient
from shapely.geometry import LineString, Point

URL = "/api/v1/network/couches-config"
CRS = "EPSG:32631"


def _gpkg(chemin: Path) -> Path:
    """Réseau minimal : regards, canalisations, rejets + une couche ambiguë."""
    regards = gpd.GeoDataFrame({"Code": ["R1", "R2", "R3"]},
                               geometry=[Point(0, 0), Point(10, 0), Point(20, 0)], crs=CRS)
    cana = gpd.GeoDataFrame({"ID_AMONT": ["R1", "R2"], "ID_AVAL": ["R2", "R3"]},
                            geometry=[LineString([(0, 0), (10, 0)]), LineString([(10, 0), (20, 0)])], crs=CRS)
    rejets = gpd.GeoDataFrame({"Code": ["O1"]}, geometry=[Point(30, 0)], crs=CRS)
    for nom, gdf in (("regards", regards), ("canalisations", cana), ("rejets", rejets), ("layer_0", regards)):
        gdf.to_file(chemin, layer=nom, driver="GPKG")
    return chemin


def _organisation(gpkg: Path, role: str = "engineer", versionner: bool = True):
    """Crée org + utilisateur + projet (+ version GPKG) ; renvoie (en-têtes, ids)."""
    suffixe = uuid.uuid4().hex[:10]
    org_id, user_id, proj_id = f"org_cc_{suffixe}", f"user_cc_{suffixe}", f"proj_cc_{suffixe}"
    db = SessionLocal()
    try:
        db.add(Organization(id=org_id, name=f"Org {suffixe}", slug=f"org-cc-{suffixe}",
                            billing_plan="pro", is_active=True))
        db.add(User(id=user_id, email=f"cc_{suffixe}@example.com", is_active=True,
                    email_verified=True, password_hash="dummy"))
        db.commit()
        db.add(Membership(user_id=user_id, org_id=org_id, role=role))
        proj = Project(id=proj_id, org_id=org_id, name="Projet couches", source_gpkg_key=str(gpkg),
                       is_archived=False)
        db.add(proj)
        db.commit()
        if versionner:
            enregistrer_version_gpkg(db, proj, gpkg)
            db.commit()
    finally:
        db.close()
    jeton = create_access_token({"sub": user_id, "type": "access"})
    return {"Authorization": f"Bearer {jeton}"}, {"org": org_id, "projet": proj_id}


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def gpkg(tmp_path) -> Path:
    return _gpkg(tmp_path / "reseau.gpkg")


def _role(payload, code):
    return next(r for r in payload["roles"] if r["role"] == code)


def test_get_propose_et_migre_si_certain(client, gpkg):
    h, _ = _organisation(gpkg)
    data = client.get(URL, headers=h).json()
    assert data["statut"] == "ok"
    # M4 : correspondance certaine → migration automatique persistée et tracée.
    assert data["configuration"]["persistee"] is True
    assert data["configuration"]["statut"] == "migre_auto"
    assert data["configuration"]["motif"] == "migration_automatique"
    assert _role(data, "regards")["couche"] == "regards"
    assert _role(data, "canalisations")["couche"] == "canalisations"
    assert data["validation"]["operations"]["simulation"] is True
    assert {c["nom"] for c in data["inventaire"]} >= {"regards", "canalisations", "rejets", "layer_0"}


def test_put_puis_valider_puis_reouverture(client, gpkg):
    h, ids = _organisation(gpkg)
    corps = {"roles": {"regards": {"couche": "regards", "champs": {"id": "Code"}},
                       "canalisations": {"couche": "canalisations"}}}
    r = client.put(URL, json=corps, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["configuration"]["persistee"] is True
    assert r.json()["configuration"]["statut"] == "a_valider"

    r = client.post(f"{URL}/valider", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["configuration"]["statut"] == "valide"

    # Réouverture : la configuration est restaurée telle qu'enregistrée.
    data = client.get(URL, headers=h).json()
    assert data["configuration"]["statut"] == "valide" and data["configuration"]["valide_le"]
    assert _role(data, "regards")["champs"]["id"]["colonne"] == "Code"
    assert _role(data, "rejets")["couche"] is None  # retiré : jamais remplacé d'office

    db = SessionLocal()
    try:
        proj = db.get(Project, ids["projet"])
        version = db.get(GpkgVersion, proj.gpkg_version_id)
        assert version.couches_config["roles"] == proj.couches_config["roles"]
        assert version.couches_config["statut"] == "valide"
        res = resolution_projet(db, proj, Path(gpkg))
        assert res.provenance == "valide" and res.nom("canalisations") == "canalisations"
        assert res.nom("rejets") is None
    finally:
        db.close()


def test_configuration_manuelle_layer_0(client, gpkg):
    h, _ = _organisation(gpkg)
    r = client.put(URL, json={"roles": {"regards": {"couche": "layer_0"},
                                        "canalisations": {"couche": "canalisations"}}}, headers=h)
    assert r.status_code == 200
    assert _role(r.json(), "regards")["couche"] == "layer_0"


def test_put_refuse_role_ou_couche_inconnus(client, gpkg):
    h, _ = _organisation(gpkg)
    assert client.put(URL, json={"roles": {"inconnu": {"couche": "regards"}}}, headers=h).status_code == 422
    assert client.put(URL, json={"roles": {"regards": {"couche": "absente"}}}, headers=h).status_code == 422
    assert client.put(URL, json={"pas_de_roles": 1}, headers=h).status_code == 422


def test_incomplet_ne_peut_pas_etre_valide(client, gpkg):
    h, _ = _organisation(gpkg)
    r = client.put(URL, json={"roles": {"regards": {"couche": "regards"}}}, headers=h)
    assert r.json()["configuration"]["statut"] == "incomplet"
    assert r.json()["validation"]["operations"] == {**r.json()["validation"]["operations"],
                                                     "simulation": False, "carte": True}
    r = client.post(f"{URL}/valider", headers=h)
    assert r.status_code == 422
    codes = {a["code"] for a in r.json()["detail"]["validation"]["anomalies"]}
    assert "obligatoire_absent" in codes


def test_viewer_lit_mais_ne_modifie_pas(client, gpkg):
    h, _ = _organisation(gpkg, role="viewer")
    assert client.get(URL, headers=h).status_code == 200
    assert client.put(URL, json={"roles": {}}, headers=h).status_code in (401, 403)
    assert client.post(f"{URL}/valider", headers=h).status_code in (401, 403)


def test_sans_jeton_refuse(client):
    assert client.get(URL).status_code in (401, 403)


def test_meme_fichier_deux_organisations_configurations_independantes(client, tmp_path):
    # Même contenu -> même SHA-256 -> même GPKG matérialisé dans le cache partagé.
    a = _gpkg(tmp_path / "a.gpkg")
    b = tmp_path / "b.gpkg"
    b.write_bytes(a.read_bytes())
    ha, ids_a = _organisation(a)
    hb, ids_b = _organisation(b)
    db = SessionLocal()
    try:
        va = db.get(GpkgVersion, db.get(Project, ids_a["projet"]).gpkg_version_id)
        vb = db.get(GpkgVersion, db.get(Project, ids_b["projet"]).gpkg_version_id)
        assert va.sha256 == vb.sha256 and va.org_id != vb.org_id
    finally:
        db.close()

    r = client.put(URL, json={"roles": {"regards": {"couche": "layer_0"},
                                        "canalisations": {"couche": "canalisations"}}}, headers=ha)
    assert r.status_code == 200
    db = SessionLocal()
    try:  # rien ne fuit de A vers B avant toute lecture par B
        assert db.get(Project, ids_b["projet"]).couches_config is None
        vb = db.get(GpkgVersion, db.get(Project, ids_b["projet"]).gpkg_version_id)
        assert vb.couches_config is None
        assert resolution_projet(db, db.get(Project, ids_b["projet"]), Path(b)).provenance == "historique"
    finally:
        db.close()
    data_b = client.get(URL, headers=hb).json()
    # B obtient SA propre migration (regards), jamais le choix manuel de A (layer_0).
    assert data_b["configuration"]["statut"] == "migre_auto"
    assert _role(data_b, "regards")["couche"] == "regards"


def test_sans_projet_reponse_absente(client):
    suffixe = uuid.uuid4().hex[:10]
    db = SessionLocal()
    try:
        db.add(Organization(id=f"org_vide_{suffixe}", name="Vide", slug=f"org-vide-{suffixe}",
                            billing_plan="pro", is_active=True))
        db.add(User(id=f"user_vide_{suffixe}", email=f"vide_{suffixe}@example.com", is_active=True,
                    email_verified=True, password_hash="dummy"))
        db.commit()
        db.add(Membership(user_id=f"user_vide_{suffixe}", org_id=f"org_vide_{suffixe}", role="engineer"))
        db.commit()
    finally:
        db.close()
    h = {"Authorization": f"Bearer {create_access_token({'sub': f'user_vide_{suffixe}', 'type': 'access'})}"}
    assert client.get(URL, headers=h).json()["statut"] == "absent"
    assert client.put(URL, json={"roles": {}}, headers=h).json()["statut"] == "absent"

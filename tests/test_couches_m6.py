"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : P2-44 (M6) : import non bloquant activé par défaut et parcours
        complet côté API de la fenêtre « Configuration des couches GPKG » :
        un GPKG aux couches anonymes (layer_0, layer_1) est accepté « à
        valider », les opérations qui exigent regards et canalisations sont
        refusées (409 couches_a_configurer), la carte reste consultable ;
        après affectation et validation, la configuration est restaurée à la
        réouverture et la carte lit les couches choisies. Le chemin « réglage
        désactivé » reste couvert par test_couches_cycle_vie.
================================================================================
"""
import shutil
from pathlib import Path

import pytest
from api.main import app
from config.settings import Settings
from fastapi.testclient import TestClient

from tests.test_couches_config_api import URL, _gpkg, _organisation
from tests.test_couches_cycle_vie import _envoyer, _reseau


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def org(tmp_path):
    h, ids = _organisation(_gpkg(tmp_path / "amorce.gpkg"), versionner=False)
    yield h, ids
    shutil.rmtree(Path("uploads") / ids["org"], ignore_errors=True)


def test_import_non_bloquant_actif_par_defaut():
    assert Settings.model_fields["couches_import_non_bloquant"].default is True


def test_parcours_couches_anonymes(client, org, tmp_path):
    h, _ = org
    # 1. Import accepté sans renommage (réglage par défaut, aucun monkeypatch).
    r = _envoyer(client, h, _reseau(tmp_path / "anonyme.gpkg", "layer_0", "layer_1"))
    assert r.status_code == 200, r.text
    assert r.json()["inventaire"]["couches_config"]["statut"] == "a_valider"

    # 2. La fenêtre reçoit une proposition non enregistrée, sans affectation présumée.
    g = client.get(URL, headers=h).json()
    assert g["statut"] == "ok" and g["configuration"]["persistee"] is False
    roles = {x["role"]: x for x in g["roles"]}
    assert roles["regards"]["obligatoire"] and roles["canalisations"]["obligatoire"]
    assert {c["nom"] for c in g["inventaire"]} >= {"layer_0", "layer_1"}

    # 3. Opérations dépendantes bloquées ; carte consultable (jamais de 409).
    q = client.get("/api/v1/qualite/scores", headers=h)
    assert q.status_code == 409 and q.json()["detail"]["code"] == "couches_a_configurer"
    carte = client.get("/api/v1/layers", headers=h)
    assert carte.status_code == 200 and carte.json()["couches_config"]["code"] == "couches_a_configurer"

    # 4. Affectation puis validation (corps envoyé par la fenêtre).
    corps = {"roles": {"regards": {"couche": "layer_0"}, "canalisations": {"couche": "layer_1"}}}
    assert client.put(URL, json=corps, headers=h).json()["configuration"]["statut"] == "a_valider"
    v = client.post(f"{URL}/valider", headers=h)
    assert v.status_code == 200, v.text
    assert v.json()["configuration"]["statut"] == "valide"

    # 5. Réouverture : configuration restaurée ; la carte lit les couches choisies.
    g2 = client.get(URL, headers=h).json()
    assert g2["configuration"]["persistee"] is True and g2["configuration"]["statut"] == "valide"
    assert {x["role"]: x["couche"] for x in g2["roles"]}["regards"] == "layer_0"
    j = client.get("/api/v1/layers", headers=h).json()
    assert j["couches_config"]["statut"] == "valide"
    assert j["compteurs"]["regards"] == 3 and j["compteurs"]["conduites"] == 2
    assert client.get("/api/v1/qualite/scores", headers=h).status_code != 409


def test_validation_refusee_sans_regards(client, org, tmp_path):
    h, _ = org
    assert _envoyer(client, h, _reseau(tmp_path / "anonyme.gpkg", "layer_0", "layer_1")).status_code == 200
    corps = {"roles": {"canalisations": {"couche": "layer_1"}}}
    assert client.put(URL, json=corps, headers=h).json()["configuration"]["statut"] == "incomplet"
    v = client.post(f"{URL}/valider", headers=h)
    assert v.status_code == 422
    assert v.json()["detail"]["validation"]["anomalies"]

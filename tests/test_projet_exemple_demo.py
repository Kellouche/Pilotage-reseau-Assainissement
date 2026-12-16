"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-07 — en mode Démo, l'inscription attache le réseau d'exemple au
        projet initial ; hors mode Démo, le projet reste vide.
================================================================================
"""

import uuid

import pytest
from api.core.storage import get_storage
from api.database import SessionLocal
from api.main import app
from api.models import GpkgVersion, Job, Membership, Organization, Project, User
from config.settings import settings
from starlette.testclient import TestClient


def _inscrire(mode: str, monkeypatch):
    monkeypatch.setattr(settings, "app_mode", mode)
    sfx = uuid.uuid4().hex[:10]
    r = TestClient(app).post("/api/v1/auth/register", json={
        "email": f"p7ex_{sfx}@test.dz", "password": "ExempleP7Pass2026!",
        "full_name": "Exemple P7", "org_name": f"Org Exemple {sfx}",
        "billing_plan": "demo", "org_type": "bet",
    })
    assert r.status_code == 201, r.text[:300]
    return r.json()


def _nettoyer(corps):
    oid, uid = corps["organization"]["id"], corps["user"]["id"]
    db = SessionLocal()
    try:
        for modele in (GpkgVersion, Job, Membership, Project):
            db.query(modele).filter(modele.org_id == oid).delete(synchronize_session=False)
        db.query(User).filter(User.id == uid).delete(synchronize_session=False)
        db.query(Organization).filter(Organization.id == oid).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()
    get_storage().delete_prefix(f"{oid}/")


@pytest.mark.parametrize("mode,attendu", [("demo", True), ("full", False)])
def test_reseau_exemple_selon_le_mode(monkeypatch, mode, attendu):
    corps = _inscrire(mode, monkeypatch)
    try:
        db = SessionLocal()
        try:
            projet = db.query(Project).filter(Project.org_id == corps["organization"]["id"]).one()
            assert (projet.gpkg_version_id is not None) is attendu
            assert (bool(projet.nodes_count) and projet.nodes_count > 0) is attendu
        finally:
            db.close()
    finally:
        _nettoyer(corps)


def test_reseau_exemple_ignore_gpkg_path(monkeypatch, tmp_path):
    """Un GPKG_PATH pointant vers des données réelles ne doit jamais être servi."""
    from api.services.projet_exemple_service import chemin_reseau_exemple

    monkeypatch.setattr(settings, "gpkg_path", tmp_path / "patrimoine_reel.gpkg")
    assert chemin_reseau_exemple().name == "demo_reseau.gpkg"
    assert chemin_reseau_exemple().parent.name == "data"

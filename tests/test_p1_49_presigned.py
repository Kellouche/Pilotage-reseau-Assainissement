"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Tests P1-49 — URLs pré-signées : durée 15 min, cloisonnement org_id
================================================================================
"""

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException


@pytest.fixture
def db():
    from api.database import SessionLocal
    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


def _ctx(org_id: str):
    from api.core.security import TenantContext
    org = MagicMock()
    org.id = org_id
    return TenantContext(actor=None, org=org, role="admin")


def test_presigned_url_duree_15_minutes(db, monkeypatch):
    """L'endpoint S3 émet une URL pré-signée à expires_in=900 (15 min)."""
    from api.core.storage import S3Store
    from api.routes import artifacts as artifacts_module

    store_mock = MagicMock(spec=S3Store)
    store_mock.exists.return_value = True
    store_mock.generate_presigned_url.return_value = "https://s3.example/sig?X-Amz-Expires=900"
    monkeypatch.setattr(artifacts_module, "get_storage", lambda: store_mock)

    org = f"org_p149_{uuid.uuid4().hex[:8]}"
    # Segment « proj_x » n'est pas un Project existant → clé non-project-scopée,
    # soumise au seul contrôle d'organisation (comportement legacy documenté).
    key = f"{org}/licences/rapport.pdf"

    resp = artifacts_module.download_artifact(
        key=key, project_id=None, tenant=_ctx(org), db=db)

    assert resp.status_code == 307
    assert "sig?" in resp.headers["location"]
    _, kwargs = store_mock.generate_presigned_url.call_args
    assert kwargs["expires_in"] == 900


def test_download_refuse_cle_autre_organisation(db):
    """Stealth 404 : une clé préfixée par une autre org est invisible."""
    from api.routes import artifacts as artifacts_module

    org = f"org_p149_{uuid.uuid4().hex[:8]}"
    cle_etrangere = f"org_autre_{uuid.uuid4().hex[:8]}/proj_x/fichier.bin"

    with pytest.raises(HTTPException) as exc:
        artifacts_module.download_artifact(
            key=cle_etrangere, project_id=None, tenant=_ctx(org), db=db)
    assert exc.value.status_code == 404


def test_download_projet_exige_project_id(db):
    """Si le segment projet de la clé est un vrai projet, project_id est obligatoire."""
    from api.models import Organization, Project
    from api.routes import artifacts as artifacts_module

    suffixe = uuid.uuid4().hex[:8]
    org = Organization(id=f"org_p149_{suffixe}", name="Org", slug=f"org-p149-{suffixe}")
    db.add(org)
    db.flush()
    proj = Project(id=f"proj_p149_{suffixe}", org_id=org.id, name="P", source_gpkg_key="")
    db.add(proj)
    db.commit()

    # project_id absent → 404 même pour sa propre organisation
    with pytest.raises(HTTPException) as exc:
        artifacts_module.download_artifact(
            key=f"{org.id}/{proj.id}/result.json", project_id=None,
            tenant=_ctx(org.id), db=db)
    assert exc.value.status_code == 404

    # project_id d'un AUTRE projet → 404
    with pytest.raises(HTTPException) as exc2:
        artifacts_module.download_artifact(
            key=f"{org.id}/{proj.id}/result.json", project_id="proj_inexistant",
            tenant=_ctx(org.id), db=db)
    assert exc2.value.status_code == 404

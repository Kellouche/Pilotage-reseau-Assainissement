"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-04
Objet : Tests d'intégration — import .inp : [INFLOWS] → ApportDwf (phase 2)
================================================================================
"""

import uuid
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from api.core.auth import create_access_token, hash_password
from api.database import SessionLocal
from api.main import app
from api.models import ApportDwf, GpkgVersion, Membership, Organization, Project, User

INP_AVEC_INFLOWS = """[TITLE]
Test INP avec apports DWF

[OPTIONS]
FLOW_UNITS          CMS
INFILTRATION        HORTON
FLOW_ROUTING        DYNWAVE

[JUNCTIONS]
;;Name           Elevation  MaxDepth
J1               105.500    2.500
J2               104.200    2.500
J3               103.000    2.000

[OUTFALLS]
;;Name           Elevation  Type
OUT1             100.000    FREE

[CONDUITS]
;;Name           From Node        To Node          Length     Roughness
C1               J1               J2               120.00     0.0130
C2               J2               J3               95.00      0.0130
C3               J3               OUT1             50.00      0.0130

[XSECTIONS]
;;Link           Shape        Geom1
C1               CIRCULAR     0.600
C2               CIRCULAR     0.800
C3               CIRCULAR     1.000

[COORDINATES]
;;Node           X-Coord            Y-Coord
J1               554000.000         4006000.000
J2               554100.000         4006050.000
J3               554180.000         4006100.000
OUT1             554220.000         4006120.000

[INFLOWS]
;;Node           Constituent   TimeSeries    BaseFlow   Pattern
J1               DOMESTIC      NONE          0.005      DWF1
J2               INDUSTRIAL    NONE          0.0025     DWF1
J3               DOMESTIC      TS_VAR        0.001      DWF1
GHOST            DOMESTIC      NONE          0.009      DWF1
"""


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


def _uid():
    return uuid.uuid4().hex[:8]


@pytest.fixture
def ctx_inp(db):
    """Org + admin + projet vide prêt à recevoir un upload .inp."""
    sfx = _uid()
    org = Organization(id=f"pio_{sfx}", name="Org INP", slug=f"org-pio-{sfx}",
                       billing_plan="demo")
    user = User(id=f"piu_{sfx}", email=f"pio_{sfx}@test.dz",
                password_hash=hash_password("PioPass2026!"),
                full_name="User INP", email_verified=True)
    mem = Membership(org_id=org.id, user_id=user.id, role="admin")
    proj = Project(id=f"pip_{sfx}", org_id=org.id, name=f"Projet INP {sfx}",
                   slug=f"proj-pio-{sfx}", is_archived=False,
                   source_gpkg_key="")
    db.add_all([org, user, mem, proj])
    db.commit()
    token = create_access_token({"sub": user.id, "org_id": org.id, "role": "admin"})
    org_id = org.id
    yield {"org": org, "user": user, "proj": proj, "token": token,
           "sfx": sfx, "org_id": org_id}
    # Nettoyage
    db.query(ApportDwf).filter(ApportDwf.project_id == proj.id).delete(
        synchronize_session=False)
    db.query(GpkgVersion).filter(GpkgVersion.project_id == proj.id).delete(
        synchronize_session=False)
    db.query(Project).filter(Project.id == proj.id).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id == org_id).delete(
        synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id == org_id).delete(
        synchronize_session=False)
    db.commit()
    # Fichiers uploadés par la route
    up = Path("uploads") / org_id
    if up.exists():
        for f in up.glob("network_*"):
            f.unlink(missing_ok=True)


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_upload_inp_cree_apports_dwf(db, ctx_inp):
    """POST /network/upload .inp → ApportDwf pour chaque [INFLOWS] constant
    sur un nœud existant ; nœud fantôme et timeseries variable ignorés."""
    client = TestClient(app)
    r = client.post(
        "/api/v1/network/upload",
        files={"file": ("modele.inp", INP_AVEC_INFLOWS.encode("utf-8"),
                        "text/plain")},
        data={"crs": "EPSG:32631"},
        headers=_h(ctx_inp["token"]),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"

    db.expire_all()
    apports = db.query(ApportDwf).filter(
        ApportDwf.project_id == ctx_inp["proj"].id).all()
    par_noeud = {a.node_id: a for a in apports}

    # J1 + J2 uniquement : J3 (timeseries variable) et GHOST (absent du
    # réseau) ne doivent pas produire d'apport.
    assert set(par_noeud) == {"J1", "J2"}

    a1 = par_noeud["J1"]
    assert a1.mode_determination == "debit"
    assert a1.debit_moyen_m3s == pytest.approx(0.005)
    assert a1.profile_key == "constant"
    assert a1.actif is True
    assert "INFLOWS" in (a1.source or "")
    # Estampillage P1.4 : la version GPKG doit être référencée.
    assert a1.gpkg_version_id is not None
    assert a1.gpkg_sha256 and len(a1.gpkg_sha256) == 64

    a2 = par_noeud["J2"]
    assert a2.debit_moyen_m3s == pytest.approx(0.0025)


def test_upload_inp_apport_doublon_non_recree(db, ctx_inp):
    """Un second upload du même .inp ne duplique pas les apports."""
    client = TestClient(app)
    for _ in range(2):
        r = client.post(
            "/api/v1/network/upload",
            files={"file": ("modele.inp", INP_AVEC_INFLOWS.encode("utf-8"),
                            "text/plain")},
            data={"crs": "EPSG:32631"},
            headers=_h(ctx_inp["token"]),
        )
        assert r.status_code == 200, r.text

    db.expire_all()
    apports = db.query(ApportDwf).filter(
        ApportDwf.project_id == ctx_inp["proj"].id).all()
    assert len(apports) == 2

    # Ré-estampillage P1.4 : les apports CRÉÉS par l'import suivent la
    # version GPKG fraîche — sinon ils seraient rejetés « version
    # différente » à la simulation après chaque ré-import .inp.
    derniere_version = db.query(GpkgVersion).filter(
        GpkgVersion.project_id == ctx_inp["proj"].id
    ).order_by(GpkgVersion.created_at.desc()).first()
    assert derniere_version is not None
    for a in apports:
        assert a.gpkg_version_id == derniere_version.id
        assert a.gpkg_sha256 == derniere_version.sha256

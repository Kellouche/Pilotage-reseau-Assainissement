"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Tests D-01 (audit offre BET) — plafond de 15 000 regards sur chaque
        chemin d'import (GPKG, .inp, jeu de données) pour une organisation BET :
        15 000 accepté, 15 001 refusé (403 + message de quota).
================================================================================
"""

import uuid
from pathlib import Path

import pytest
from api.core.auth import create_access_token, hash_password
from api.database import SessionLocal, init_db
from api.main import app
from api.models import GpkgVersion, Membership, Organization, Project, User
from api.routes import network_datasets
from starlette.testclient import TestClient

PLAFOND_BET = 15000


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def ctx_bet(db):
    """Organisation BET active, un administrateur, un projet vide."""
    init_db()
    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"obi_{sfx}", name="Org BET import", slug=f"org-obi-{sfx}",
                       billing_plan="bet", billing_status="active")
    user = User(id=f"obu_{sfx}", email=f"obi_{sfx}@test.dz",
                password_hash=hash_password("ObiPass2026!"),
                full_name="Admin BET", email_verified=True)
    mem = Membership(org_id=org.id, user_id=user.id, role="admin")
    proj = Project(id=f"obp_{sfx}", org_id=org.id, name=f"Projet BET {sfx}",
                   slug=f"proj-obi-{sfx}", is_archived=False, source_gpkg_key="")
    db.add_all([org, user, mem, proj])
    db.commit()
    org_id, proj_id, user_id = org.id, proj.id, user.id
    token = create_access_token({"sub": user_id, "org_id": org_id, "role": "admin"})
    yield {"org_id": org_id, "token": token, "proj_id": proj_id}
    db.rollback()
    db.query(GpkgVersion).filter(GpkgVersion.project_id == proj_id).delete(
        synchronize_session=False)
    db.query(Project).filter(Project.org_id == org_id).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id == org_id).delete(
        synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id == org_id).delete(
        synchronize_session=False)
    db.commit()
    dossier = Path("uploads") / org_id
    if dossier.exists():
        for f in dossier.glob("network_*"):
            f.unlink(missing_ok=True)


def _entetes(token):
    return {"Authorization": f"Bearer {token}"}


def _gpkg_regards(chemin: Path, nb_regards: int):
    """GeoPackage sans CRS (repère local) avec `nb_regards` regards en chaîne."""
    import geopandas as gpd
    from shapely.geometry import LineString, Point
    pas = 10.0
    pts = [Point(1000.0 + (i % 200) * pas, 2000.0 + (i // 200) * pas)
           for i in range(nb_regards)]
    regards = gpd.GeoDataFrame(
        {"id": [f"R{i}" for i in range(nb_regards)],
         "cote": [100.0] * nb_regards}, geometry=pts, crs=None)
    regards.to_file(str(chemin), layer="regards", driver="GPKG")
    lignes = [LineString([pts[i], pts[i + 1]]) for i in range(nb_regards - 1)]
    cond = gpd.GeoDataFrame(
        {"id": [f"C{i}" for i in range(nb_regards - 1)],
         "diametre": [0.6] * (nb_regards - 1)}, geometry=lignes, crs=None)
    cond.to_file(str(chemin), layer="canalisations", driver="GPKG")


def _inp_regards(nb_regards: int) -> str:
    """Fichier .inp avec `nb_regards` regards (JUNCTIONS) + 1 exutoire."""
    pas = 10.0
    lignes = ["[TITLE]", "Test plafond BET", "", "[OPTIONS]",
              "FLOW_UNITS          CMS", "FLOW_ROUTING        DYNWAVE", "",
              "[JUNCTIONS]"]
    for i in range(nb_regards):
        lignes.append(f"J{i:<8} {100.0 - i * 0.001:.3f} 2.500")
    lignes += ["", "[OUTFALLS]", "OUT1 50.000 FREE", "", "[CONDUITS]"]
    noeuds = [f"J{i}" for i in range(nb_regards)] + ["OUT1"]
    for i in range(nb_regards):
        lignes.append(f"C{i:<8} {noeuds[i]} {noeuds[i + 1]} 10.0 0.013")
    lignes += ["", "[XSECTIONS]"]
    for i in range(nb_regards):
        lignes.append(f"C{i:<8} CIRCULAR 0.600")
    lignes += ["", "[COORDINATES]"]
    for i, n in enumerate(noeuds):
        lignes.append(f"{n:<9} {1000.0 + (i % 200) * pas:.3f} {2000.0 + (i // 200) * pas:.3f}")
    return "\n".join(lignes) + "\n"


def _televerser(client, token, nom, contenu):
    return client.post(
        "/api/v1/network/upload",
        files={"file": (nom, contenu, "application/octet-stream")},
        data={"crs_mode": "local"},
        headers=_entetes(token),
    )


def _verifier_refus_quota(r, nb):
    assert r.status_code == 403, r.text
    detail = r.json()["detail"]
    assert "Quota dépassé" in detail
    assert "Bureau d'Études" in detail
    assert f"{nb} regards" in detail
    assert f"{PLAFOND_BET} regards maximum" in detail


# ---------------------------------------------------------------------------
# Chemin 1 : téléversement GeoPackage
# ---------------------------------------------------------------------------

def test_gpkg_15000_regards_accepte(ctx_bet, tmp_path):
    gpkg = tmp_path / "bet_15000.gpkg"
    _gpkg_regards(gpkg, PLAFOND_BET)
    r = _televerser(TestClient(app), ctx_bet["token"], "bet_15000.gpkg", gpkg.read_bytes())
    assert r.status_code == 200, r.text


def test_gpkg_15001_regards_refuse(ctx_bet, tmp_path):
    gpkg = tmp_path / "bet_15001.gpkg"
    _gpkg_regards(gpkg, PLAFOND_BET + 1)
    r = _televerser(TestClient(app), ctx_bet["token"], "bet_15001.gpkg", gpkg.read_bytes())
    _verifier_refus_quota(r, PLAFOND_BET + 1)


# ---------------------------------------------------------------------------
# Chemin 2 : téléversement .inp (converti en GPKG puis même contrôle)
# ---------------------------------------------------------------------------

def test_inp_15000_regards_accepte(ctx_bet):
    r = _televerser(TestClient(app), ctx_bet["token"], "bet_15000.inp",
                    _inp_regards(PLAFOND_BET).encode("utf-8"))
    assert r.status_code == 200, r.text


def test_inp_15001_regards_refuse(ctx_bet):
    r = _televerser(TestClient(app), ctx_bet["token"], "bet_15001.inp",
                    _inp_regards(PLAFOND_BET + 1).encode("utf-8"))
    _verifier_refus_quota(r, PLAFOND_BET + 1)


# ---------------------------------------------------------------------------
# Chemin 3 : jeu de données (/network/load-dataset). Les jeux réels comptent
# au plus 11 000 regards : on substitue le comptage déclaré d'un jeu existant
# (le contrôle lit `nodes_count` du catalogue, pas le fichier).
# ---------------------------------------------------------------------------

@pytest.fixture
def jeu_a_comptage(monkeypatch):
    def _regler(nb):
        catalogue = [dict(d) for d in network_datasets.AVAILABLE_DATASETS]
        for d in catalogue:
            if d["id"] == "epa_example1":
                d["nodes_count"] = nb
        monkeypatch.setattr(network_datasets, "AVAILABLE_DATASETS", catalogue)
    return _regler


def test_jeu_donnees_15000_regards_accepte(ctx_bet, jeu_a_comptage):
    jeu_a_comptage(PLAFOND_BET)
    r = TestClient(app).post("/api/v1/network/load-dataset/epa_example1",
                             headers=_entetes(ctx_bet["token"]))
    assert r.status_code == 200, r.text


def test_jeu_donnees_15001_regards_refuse(ctx_bet, jeu_a_comptage):
    jeu_a_comptage(PLAFOND_BET + 1)
    r = TestClient(app).post("/api/v1/network/load-dataset/epa_example1",
                             headers=_entetes(ctx_bet["token"]))
    _verifier_refus_quota(r, PLAFOND_BET + 1)

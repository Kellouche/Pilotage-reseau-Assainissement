"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : Non-régression des deux HTTP 500 relevés par l'audit exhaustif du
        2026-12-06 : GET /qualite/diagnostic (mauvaise signature _get_graph)
        et POST /corrections/automatique (`is None` sur une colonne
        SQLAlchemy). Vérifie aussi que l'endpoint de correction automatique
        n'invente plus de nœud amont et reste isolé par organisation.
================================================================================
"""

from pathlib import Path

import networkx as nx
import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Canalisation, Membership, Organization, User
from fastapi.testclient import TestClient

ORGS = ["org_e5_a", "org_e5_b"]
USERS = ["eng_e5_a", "view_e5_a", "eng_e5_b"]
FIDS = [905001, 905002, 905003, 905004]


def _nettoyer(db):
    db.query(Membership).filter(Membership.org_id.in_(ORGS)).delete(synchronize_session=False)
    db.query(Canalisation).filter(Canalisation.fid.in_(FIDS)).delete(synchronize_session=False)
    db.query(User).filter(User.id.in_(USERS)).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id.in_(ORGS)).delete(synchronize_session=False)
    db.commit()


@pytest.fixture
def contexte():
    db = SessionLocal()
    try:
        _nettoyer(db)
        db.add_all([
            Organization(id="org_e5_a", name="Org E5 A", slug="org-e5-a",
                         billing_plan="pro", is_active=True),
            Organization(id="org_e5_b", name="Org E5 B", slug="org-e5-b",
                         billing_plan="pro", is_active=True),
        ])
        db.commit()
        db.add_all([
            User(id=u, email=f"{u}@example.com", is_active=True,
                 email_verified=True, password_hash="dummy")
            for u in USERS
        ])
        db.commit()
        db.add_all([
            Membership(user_id="eng_e5_a", org_id="org_e5_a", role="engineer"),
            Membership(user_id="view_e5_a", org_id="org_e5_a", role="viewer"),
            Membership(user_id="eng_e5_b", org_id="org_e5_b", role="engineer"),
        ])
        # Org A : deux conduites sans amont (NULL et chaîne vide), une saine.
        # Org B : une conduite sans amont — ne doit jamais apparaître pour A.
        db.add_all([
            Canalisation(fid=905001, org_id="org_e5_a", id_amont=None, id_aval="R2"),
            Canalisation(fid=905002, org_id="org_e5_a", id_amont="", id_aval="R3"),
            Canalisation(fid=905003, org_id="org_e5_a", id_amont="R1", id_aval="R2"),
            Canalisation(fid=905004, org_id="org_e5_b", id_amont=None, id_aval="R9"),
        ])
        db.commit()
        yield {
            "eng_a": {"Authorization": "Bearer " + create_access_token(
                {"sub": "eng_e5_a", "type": "access"})},
            "view_a": {"Authorization": "Bearer " + create_access_token(
                {"sub": "view_e5_a", "type": "access"})},
        }
    finally:
        _nettoyer(db)
        db.close()


# --------------------------------------------------- /corrections/automatique

def test_correction_automatique_ne_plante_plus_et_reste_isolee(contexte):
    resp = TestClient(app).post("/api/v1/corrections/automatique",
                                headers=contexte["eng_a"])
    assert resp.status_code == 200, resp.text
    corps = resp.json()
    assert corps["corrections_appliquees"] == 0
    assert corps["nb_sans_amont"] == 2
    # Les fid sont des entiers en base ; la conduite de l'org B n'apparaît pas.
    assert sorted(int(f) for f in corps["conduites_sans_amont"]) == [905001, 905002]


def test_correction_automatique_n_invente_pas_de_noeud(contexte):
    TestClient(app).post("/api/v1/corrections/automatique", headers=contexte["eng_a"])
    db = SessionLocal()
    try:
        amonts = {c.fid: c.id_amont for c in db.query(Canalisation)
                  .filter(Canalisation.fid.in_(FIDS))}
    finally:
        db.close()
    assert "FIX_AUTO_AMONT" not in amonts.values()
    assert amonts[905001] is None and amonts[905002] == ""
    assert amonts[905004] is None  # org B jamais touchée


def test_correction_automatique_refusee_au_viewer(contexte):
    resp = TestClient(app).post("/api/v1/corrections/automatique",
                                headers=contexte["view_a"])
    assert resp.status_code == 403


# ------------------------------------------------------- /qualite/diagnostic

def test_diagnostic_sans_reseau_actif_renvoie_un_resume_vide(contexte, monkeypatch):
    import api.routes.qualite as qualite
    monkeypatch.setattr(qualite, "get_active_project_and_gpkg",
                        lambda db, ctx: (None, "Aucun réseau"))
    resp = TestClient(app).get("/api/v1/qualite/diagnostic", headers=contexte["view_a"])
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"anomalies_count": 0, "orphelins_count": 0, "anomalies": []}


def test_diagnostic_lit_le_graphe_du_gpkg_actif(contexte, monkeypatch, tmp_path):
    import api.routes.clusters as clusters
    import api.routes.qualite as qualite

    gpkg = Path(tmp_path) / "reseau.gpkg"
    gpkg.write_bytes(b"factice")
    monkeypatch.setattr(qualite, "get_active_project_and_gpkg",
                        lambda db, ctx: (gpkg, "Projet E5"))

    appels = []
    G = nx.DiGraph()
    G.add_edge("R1", "R2")  # un graphe sans nœud serait « faux » (len == 0)
    G.graph["anomalies_topologiques"] = [
        {"type": "noeud_orphelin", "troncon_id": "T1", "detail": "isolé"},
        {"type": "inversion_sens", "troncon_id": "T2"},
    ]

    def faux_get_graph(chemin_gpkg=None):
        appels.append(chemin_gpkg)
        return G

    def reset_interdit():
        raise AssertionError("le diagnostic ne doit pas purger le cache de toutes les orgs")

    monkeypatch.setattr(clusters, "_get_graph", faux_get_graph)
    monkeypatch.setattr(clusters, "_reset_graph_cache", reset_interdit)

    resp = TestClient(app).get("/api/v1/qualite/diagnostic", headers=contexte["view_a"])
    assert resp.status_code == 200, resp.text
    corps = resp.json()
    assert appels == [str(gpkg)]
    assert corps["anomalies_count"] == 2
    assert corps["orphelins_count"] == 1
    assert corps["anomalies"][1] == {"type": "inversion_sens", "troncon_id": "T2", "detail": ""}


def test_diagnostic_erreur_interne_sans_fuite(contexte, monkeypatch, tmp_path):
    import api.routes.clusters as clusters
    import api.routes.qualite as qualite

    gpkg = Path(tmp_path) / "reseau.gpkg"
    gpkg.write_bytes(b"factice")
    monkeypatch.setattr(qualite, "get_active_project_and_gpkg",
                        lambda db, ctx: (gpkg, "Projet E5"))

    def get_graph_en_panne(chemin_gpkg=None):
        raise RuntimeError("secret interne /chemin/serveur")

    monkeypatch.setattr(clusters, "_get_graph", get_graph_en_panne)
    resp = TestClient(app).get("/api/v1/qualite/diagnostic", headers=contexte["view_a"])
    assert resp.status_code == 500
    assert "secret" not in resp.text and "/chemin" not in resp.text

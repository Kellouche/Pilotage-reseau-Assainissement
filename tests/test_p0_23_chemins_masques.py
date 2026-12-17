"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-12
Objet : P0-23 — aucune réponse JSON ne révèle un chemin absolu du serveur
        (constat F-06 de l'audit d'usage : `/network/datasets` renvoyait
        `D:\\IA Water Data Analysis\\...`, les résultats de simulation leur
        `source_gpkg` absolu).
================================================================================
"""

import json
import re
import time

import pytest
from api.core.auth import create_access_token
from api.core.masquage_chemins import MasquageCheminsMiddleware, masquer_chemins_json
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, User
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

CHEMIN_WIN = r"D:\IA Water Data Analysis\Assainissement\Assainissement_Ville.gpkg"
MOTIF_FUITE = re.compile(r'[A-Za-z]:\\\\|[A-Za-z]:/|"/(?:app|home|srv|tmp|var|opt|mnt|root|usr)/')


@pytest.mark.parametrize("entree,attendu", [
    (CHEMIN_WIN, "Assainissement_Ville.gpkg"),
    ("C:/Users/agent/AppData/Local/Temp/swmm/sortie.inp", "sortie.inp"),
    ("/app/uploads/org_1/reseau.gpkg", "reseau.gpkg"),
    ("/tmp/swmm_x/modele.inp", "modele.inp"),
    ("Fichier réseau introuvable : D:\\data\\x.gpkg", "Fichier réseau introuvable : x.gpkg"),
    # Rien à masquer :
    ("data/demo_reseau.gpkg", "data/demo_reseau.gpkg"),
    ("http://127.0.0.1:5002/api/v1/network", "http://127.0.0.1:5002/api/v1/network"),
    ("/api/v1/simulations/run", "/api/v1/simulations/run"),
    ("Ratio 1:2 conforme", "Ratio 1:2 conforme"),
    ("Regard « R-12 » à \"vérifier\"", "Regard « R-12 » à \"vérifier\""),
])
def test_masquage_d_une_chaine(entree, attendu):
    corps = json.dumps({"v": entree, "n": 3}).encode()
    assert json.loads(masquer_chemins_json(corps)) == {"v": attendu, "n": 3}


def _mini_app():
    mini = FastAPI()
    mini.add_middleware(MasquageCheminsMiddleware)

    @mini.get("/json")
    def _json():
        return {"source_gpkg": CHEMIN_WIN, "liste": ["/app/data/a.gpkg", "ok"]}

    @mini.get("/erreur")
    def _erreur():
        raise HTTPException(status_code=500, detail=f"Fichier réseau introuvable : {CHEMIN_WIN}")

    @mini.get("/texte")
    def _texte():
        return PlainTextResponse(CHEMIN_WIN)

    @mini.get("/gros")
    def _gros():
        return {"features": [{"id": i, "nom": f"R{i}", "chemin": CHEMIN_WIN} for i in range(60000)]}

    return TestClient(mini)


def test_middleware_masque_le_json_et_les_messages_d_erreur():
    client = _mini_app()
    rep = client.get("/json")
    assert rep.json() == {"source_gpkg": "Assainissement_Ville.gpkg", "liste": ["a.gpkg", "ok"]}
    assert int(rep.headers["content-length"]) == len(rep.content)
    err = client.get("/erreur")
    assert err.status_code == 500
    assert err.json()["detail"] == "Fichier réseau introuvable : Assainissement_Ville.gpkg"


def test_middleware_laisse_passer_les_reponses_non_json():
    assert _mini_app().get("/texte").text == CHEMIN_WIN


def test_middleware_tient_la_charge_sur_un_gros_geojson(request):
    # Sous mesure de couverture (CI, P2-26), le traçage ralentit d'environ 2x
    # le parcours Python du middleware : seuil élargi, contrôle conservé.
    sous_couverture = bool(getattr(request.config.option, "cov_source", None))
    plafond_s = 30 if sous_couverture else 10
    client = _mini_app()
    debut = time.perf_counter()
    rep = client.get("/gros")
    duree = time.perf_counter() - debut
    assert len(rep.content) > 3_000_000
    assert not MOTIF_FUITE.search(rep.text)
    assert rep.json()["features"][-1] == {"id": 59999, "nom": "R59999", "chemin": "Assainissement_Ville.gpkg"}
    assert duree < plafond_s, f"{duree:.1f} s (plafond {plafond_s} s)"


@pytest.fixture
def jeton():
    db = SessionLocal()
    org, uid = "org_p023", "p023_owner"
    try:
        db.query(Membership).filter(Membership.org_id == org).delete()
        db.query(User).filter(User.id == uid).delete()
        db.query(Organization).filter(Organization.id == org).delete()
        db.commit()
        db.add(Organization(id=org, name="Org P023", slug="org-p023", billing_plan="pro", is_active=True))
        db.add(User(id=uid, email="p023@demo-test.dz", is_active=True, email_verified=True,
                    password_hash="x", is_superadmin=True))
        db.flush()
        db.add(Membership(user_id=uid, org_id=org, role="owner"))
        db.commit()
        yield {"Authorization": f"Bearer {create_access_token({'sub': uid, 'type': 'access'})}"}
    finally:
        db.query(Membership).filter(Membership.org_id == org).delete()
        db.query(User).filter(User.id == uid).delete()
        db.query(Organization).filter(Organization.id == org).delete()
        db.commit()
        db.close()


def test_catalogue_des_reseaux_sans_chemin_serveur(jeton):
    rep = TestClient(app).get("/api/v1/network/datasets", headers=jeton)
    assert rep.status_code == 200, rep.text
    assert "gpkg_path" not in rep.text
    assert not MOTIF_FUITE.search(rep.text), rep.text[:300]

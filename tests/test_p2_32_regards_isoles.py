"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : P2-32 - regards isolés dans le score topologie et le verdict qualité.
        Couvre le module unique (détection, seuil, plafond), le moteur d'audit
        sur GeoPackages synthétiques et la concordance des endpoints
        /network/orphelins, /qualite/synthese et /qualite/resume.
================================================================================
"""
from pathlib import Path

import geopandas as gpd
import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from api.routes.qualite import reinitialiser_cache_qualite
from fastapi.testclient import TestClient
from shapely.geometry import LineString, Point
from src.analyse_qualite_gpkg import analyser_qualite_gpkg
from src.domain.qualite_regards_isoles import (
    CATEGORIE,
    calculer_verdict_qualite,
    detecter_regards_isoles,
    evaluer_regards_isoles,
    plafonner_verdict,
)
from src.qualite_seuils import SEUILS_QUALITE_DEFAUT

CRS_TEST = "EPSG:32631"


def _creer_gpkg(chemin: Path, nb_regards: int = 10, nb_isoles: int = 0) -> Path:
    """GPKG minimal synthétique : regards alignés + conduites en chaîne.

    Les `nb_isoles` derniers regards ne sont extrémité d'aucune conduite.
    """
    nb_connectes = nb_regards - nb_isoles
    regards = gpd.GeoDataFrame(
        {"Code": [f"R{i + 1}" for i in range(nb_regards)]},
        geometry=[Point(1000.0 + 40.0 * i, 2000.0) for i in range(nb_regards)],
        crs=CRS_TEST,
    )
    conduites = []
    for i in range(max(0, nb_connectes - 1)):
        x0, x1 = 1000.0 + 40.0 * i, 1000.0 + 40.0 * (i + 1)
        conduites.append({
            "ID": f"C{i + 1}",
            "ID_AMONT": f"R{i + 1}",
            "ID_AVAL": f"R{i + 2}",
            "DIAMETRE": 300,
            "LONGUEUR": 40.0,
            "MATERIAU": "BETON",
            "PROF_FE_AM": 1.0,
            "PROF_FE_AV": 1.0,
            "geometry": LineString([(x0, 2000.0), (x1, 2000.0)]),
        })
    canal = gpd.GeoDataFrame(conduites, geometry="geometry", crs=CRS_TEST)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    regards.to_file(chemin, layer="Regard", driver="GPKG")
    canal.to_file(chemin, layer="Canalisation", driver="GPKG")
    return chemin


# ---------------------------------------------------------------------------
# Module unique : détection, seuil, plafond
# ---------------------------------------------------------------------------

def _noeud(nid, degre, type_noeud="regard", lat=None, lon=None):
    return {"id": nid, "type_noeud": type_noeud, "degre": degre,
            "latitude": lat, "longitude": lon}


def test_detection_regards_isoles_uniquement():
    noeuds = [
        _noeud("R1", 2, lat=36.1, lon=1.3),
        _noeud("R2", 0, lat=36.2, lon=1.4),
        _noeud("R2", 0),                       # doublon : compté une fois
        _noeud("X1", 0, type_noeud="rejet"),   # rejet isolé : hors périmètre
        _noeud("", 0),                        # identifiant vide : ignoré
    ]
    isoles = detecter_regards_isoles(noeuds)
    assert len(isoles) == 1
    a = isoles[0]
    assert a["id_regard"] == "R2"
    assert a["type"] == "regard_isole"
    assert a["severite"] == "majeure"
    assert a["statut"] == "a_traiter"
    assert (a["latitude"], a["longitude"]) == (36.2, 1.4)


def test_seuil_par_defaut_5_pct():
    # 20 % > 5 % : action requise
    ev = evaluer_regards_isoles(25, 126)
    assert ev["pct"] == pytest.approx(19.84)
    assert ev["seuil_pct"] == SEUILS_QUALITE_DEFAUT["verdict_regards_isoles_max_pct"]
    assert ev["niveau"] == "action_requise"
    # sous le seuil mais au moins un isolé : a surveiller
    assert evaluer_regards_isoles(1, 100)["niveau"] == "a_surveiller"
    # aucun isolé : aucun plafond
    assert evaluer_regards_isoles(0, 100)["niveau"] is None


def test_seuil_configurable_respecte():
    ev = evaluer_regards_isoles(
        20, 100, {"verdict_regards_isoles_max_pct": 25.0})
    assert ev["pct"] == 20.0
    assert ev["seuil_pct"] == 25.0
    assert ev["niveau"] == "a_surveiller"


def test_plafonnement_verdict():
    action = evaluer_regards_isoles(25, 100)
    surveiller = evaluer_regards_isoles(1, 100)
    aucun = evaluer_regards_isoles(0, 100)
    assert plafonner_verdict("conforme", action) == "action_requise"
    assert plafonner_verdict("conforme", surveiller) == "a_surveiller"
    assert plafonner_verdict("a_surveiller", surveiller) == "a_surveiller"
    assert plafonner_verdict("action_requise", surveiller) == "action_requise"
    assert plafonner_verdict("conforme", aucun) == "conforme"


# ---------------------------------------------------------------------------
# Moteur d'audit : score topologie et anomalies
# ---------------------------------------------------------------------------

def test_moteur_regards_isoles_dans_score_et_anomalies(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=2)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    anomalies = rapport["anomalies"]

    assert len(anomalies[CATEGORIE]) == 2
    for a in anomalies[CATEGORIE]:
        assert a["severite"] == "majeure"
        assert a["statut"] == "a_traiter"
        assert a["id_regard"].startswith("R")
        assert a["latitude"] is not None and a["longitude"] is not None

    topo = rapport["scores_qualite"]["topologie"]
    # Dénominateur = nombre de regards (décision P2-32)
    assert topo["elements_evalues"] == 10
    assert topo["elements_penalises"] >= 2
    assert topo["score_qualite"] < 100.0


def test_verdict_action_requise_a_20_pct(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=2)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    res = calculer_verdict_qualite(
        rapport["scores_qualite"], rapport["anomalies"],
        rapport["statistiques_globales"]["nb_regards"],
        rapport["config_qualite"]["seuils"])
    assert res["regards_isoles"]["pct"] == 20.0
    assert res["verdict"] == "action_requise"


def test_verdict_sous_seuil_plafonne_a_surveiller(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=100, nb_isoles=1)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    res = calculer_verdict_qualite(
        rapport["scores_qualite"], rapport["anomalies"],
        rapport["statistiques_globales"]["nb_regards"],
        rapport["config_qualite"]["seuils"])
    assert res["regards_isoles"]["pct"] == 1.0
    assert res["verdict"] in ("a_surveiller", "action_requise")
    if res["score_pire"] is not None and res["score_pire"] >= 95.0:
        assert res["verdict"] == "a_surveiller"


def test_verdict_inchange_sans_regard_isole(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=0)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    res = calculer_verdict_qualite(
        rapport["scores_qualite"], rapport["anomalies"],
        rapport["statistiques_globales"]["nb_regards"],
        rapport["config_qualite"]["seuils"])
    assert res["regards_isoles"]["niveau"] is None
    assert res["verdict"] == (
        "conforme" if res["score_pire"] is not None and res["score_pire"] >= 95.0
        else "a_surveiller" if res["score_pire"] is not None and res["score_pire"] >= 80.0
        else "action_requise" if res["score_pire"] is not None
        else "indetermine")


# ---------------------------------------------------------------------------
# Endpoints : concordance des trois chemins + isolation multi-tenant
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def contexte_endpoints(tmp_path_factory):
    gpkg = _creer_gpkg(
        tmp_path_factory.mktemp("p2_32_gpkg") / "reseau_20pct.gpkg",
        nb_regards=10, nb_isoles=2)
    db = SessionLocal()
    try:
        # Idempotent : la base de test SQLite est persistante d'une
        # exécution à l'autre, on réutilise les lignes existantes.
        if not db.query(Organization).filter(
                Organization.id == "org_p2_32_a").first():
            db.add_all([
                Organization(id="org_p2_32_a", name="Org P2-32 A",
                             slug="org-p2-32-a", billing_plan="pro",
                             is_active=True),
                Organization(id="org_p2_32_b", name="Org P2-32 B",
                             slug="org-p2-32-b", billing_plan="pro",
                             is_active=True),
            ])
        if not db.query(User).filter(User.id == "user_p2_32_a").first():
            db.add_all([
                User(id="user_p2_32_a", email="p2_32_a@example.com",
                     is_active=True, email_verified=True,
                     password_hash="dummy"),
                User(id="user_p2_32_b", email="p2_32_b@example.com",
                     is_active=True, email_verified=True,
                     password_hash="dummy"),
            ])
        if not db.query(Membership).filter(
                Membership.user_id == "user_p2_32_a").first():
            db.add_all([
                Membership(user_id="user_p2_32_a", org_id="org_p2_32_a",
                           role="engineer"),
                Membership(user_id="user_p2_32_b", org_id="org_p2_32_b",
                           role="engineer"),
            ])
        proj = db.query(Project).filter(Project.id == "proj_p2_32_a").first()
        if proj:
            proj.source_gpkg_key = str(gpkg)
            proj.is_archived = False
        else:
            db.add(Project(id="proj_p2_32_a", org_id="org_p2_32_a",
                           name="Projet P2-32 A", source_gpkg_key=str(gpkg),
                           is_archived=False))
        db.commit()
    finally:
        db.close()
    reinitialiser_cache_qualite()
    jetons = {}
    for org, user in (("a", "user_p2_32_a"), ("b", "user_p2_32_b")):
        token = create_access_token({"sub": user, "type": "access"})
        jetons[org] = {"Authorization": f"Bearer {token}"}
    return jetons


def test_trois_chemins_meme_nombre_et_meme_niveau(contexte_endpoints):
    client = TestClient(app)
    headers = contexte_endpoints["a"]

    orphelins = client.get("/api/v1/network/orphelins", headers=headers)
    assert orphelins.status_code == 200
    o = orphelins.json()
    assert o["stats"]["regards_total"] == 10
    assert o["stats"]["regards_isoles"] == 2

    synthese = client.get("/api/v1/qualite/synthese", headers=headers)
    assert synthese.status_code == 200
    s = synthese.json()
    assert s["regards_isoles"]["nb_isoles"] == o["stats"]["regards_isoles"]
    assert s["regards_isoles"]["niveau"] == o["verdict_regards_isoles"]["niveau"]
    assert s["verdict"] == "action_requise"

    resume = client.get("/api/v1/qualite/resume", headers=headers)
    assert resume.status_code == 200
    r = resume.json()
    assert r["regards_isoles"]["nb_isoles"] == o["stats"]["regards_isoles"]
    assert r["regards_isoles"]["niveau"] == o["verdict_regards_isoles"]["niveau"]
    assert r["verdict"] == s["verdict"]

    # La catégorie est visible dans la synthèse et compte dans les actives.
    assert s["anomalies"]["par_categorie"].get(CATEGORIE) == 2
    assert s["anomalies"]["nb_a_traiter"] >= 2


def test_isolation_autre_organisation_404(contexte_endpoints):
    client = TestClient(app)
    headers_b = contexte_endpoints["b"]
    # Le cache d'audit mémoire est global sur master (fuite inter-org connue,
    # lot P0-19) : on le vide avant de vérifier l'isolation base/réseau, sinon
    # l'org B lirait le rapport de A. Hors ce cache, B n'a aucun réseau actif.
    reinitialiser_cache_qualite()
    # L'organisation B n'a aucun réseau actif : rien du réseau de A ne fuit.
    assert client.get("/api/v1/network/orphelins",
                      headers=headers_b).status_code == 404
    assert client.get("/api/v1/qualite/synthese",
                      headers=headers_b).status_code == 404

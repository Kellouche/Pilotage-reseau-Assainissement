"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-07
Date de modification : 2026-12-17
Objet : Tests du mapping sémantique des colonnes GPKG — proposition
        automatique, persistance du choix utilisateur, résolution pour
        les consommateurs (profondeur radier : Profondeur vs PROFRADI).
================================================================================
"""
import shutil
from pathlib import Path

import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from fastapi.testclient import TestClient
from src.domain.colonnes_semantiques import (
    normaliser_nom,
    proposer_mapping_couche,
    themes_pour_couche,
    type_couche,
)

GOLDEN = Path(__file__).parent / "data" / "golden_dataset" / "golden_network.gpkg"


@pytest.fixture
def conventions_restaurees(gpkg_ville):
    """P3-54 : le mapping est rangé en base sous l'empreinte du contenu du
    GPKG, et la base SQLite de test persiste entre exécutions. Un test qui
    enregistre un choix (« non mappé » compris) rétablit donc l'état d'avant,
    sans quoi les copies du même GPKG des tests suivants en hériteraient."""
    from api.models import ConventionReseau
    from sqlalchemy import select
    from src.domain.topologie.decouverte_conventions import _cle_contenu
    cles = [_cle_contenu(GOLDEN), _cle_contenu(gpkg_ville)]

    def _lignes(db):
        return {r.cle: r for r in db.execute(select(ConventionReseau).where(
            ConventionReseau.cle.in_(cles))).scalars()}

    with SessionLocal() as db:
        avant = {cle: dict(r.payload) for cle, r in _lignes(db).items()}
    yield
    with SessionLocal() as db:
        for cle, ligne in _lignes(db).items():
            if cle in avant:
                ligne.payload = avant[cle]
            else:
                db.delete(ligne)
        db.commit()


# ---------------------------------------------------------------------------
# Tests unitaires du moteur de proposition
# ---------------------------------------------------------------------------

def test_normaliser_nom():
    assert normaliser_nom("PROF_FE_AM") == "proffeam"
    assert normaliser_nom("Côte Radier NGF") == "coteradierngf"
    assert normaliser_nom("  ID_AMONT ") == "idamont"
    assert normaliser_nom(None) == ""


def test_type_couche():
    assert type_couche("Regards_x", "Point") == "point"
    assert type_couche("Canalisations", "MultiLineString") == "ligne"
    assert type_couche("log_features", "Point") == "autre"
    assert type_couche("bdd", None) == "autre"


def test_proposition_profondeur_choisit_profradi():
    """Sur le schéma réel du GPKG Ville : PROFRADI (33 % rempli) doit
    être proposé pour profondeur_radier, pas Profondeur (13 %)."""
    colonnes = ["Code", "PROFRADI", "Profondeur", "HFERMSOL", "NOM", "geometry"]
    prop = proposer_mapping_couche("Regards_test", "Point", colonnes)
    assert prop["profondeur_radier"]["colonne"] == "PROFRADI"
    assert prop["id"]["colonne"] == "Code"


def test_proposition_sans_match_reste_vide():
    prop = proposer_mapping_couche("X", "Point", ["foo", "bar", "baz"])
    assert all(v["colonne"] is None for v in prop.values())


def test_themes_pour_couche():
    themes = {t["cle"] for t in themes_pour_couche("Regards", "Point")}
    assert "profondeur_radier" in themes and "cote_radier_ngf" in themes
    assert themes_pour_couche("log_x", "Point") == []


# ---------------------------------------------------------------------------
# Tests d'intégration API (persistance conventions_reseau)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def auth_headers(tmp_path_factory, gpkg_ville):
    gpkg = tmp_path_factory.mktemp("mapping_gpkg") / "reseau.gpkg"
    shutil.copy2(gpkg_ville, gpkg)
    db = SessionLocal()
    try:
        org = db.query(Organization).filter(
            Organization.id == "org_test_mapping").first()
        if not org:
            org = Organization(id="org_test_mapping", name="Org Mapping",
                               slug="org-test-mapping", billing_plan="pro",
                               is_active=True)
            db.add(org)
            db.commit()
        user = db.query(User).filter(User.id == "user_test_mapping").first()
        if not user:
            user = User(id="user_test_mapping",
                        email="test_mapping@example.com", is_active=True,
                        email_verified=True, password_hash="dummy")
            db.add(user)
            db.commit()
        m = db.query(Membership).filter(
            Membership.user_id == "user_test_mapping",
            Membership.org_id == "org_test_mapping").first()
        if not m:
            db.add(Membership(user_id="user_test_mapping",
                              org_id="org_test_mapping", role="engineer"))
            db.commit()
        proj = db.query(Project).filter(
            Project.org_id == "org_test_mapping",
            Project.is_archived.is_(False)).first()
        if not proj:
            proj = Project(id="proj_test_mapping", org_id="org_test_mapping",
                           name="Projet Mapping", source_gpkg_key=str(gpkg),
                           is_archived=False)
            db.add(proj)
            db.commit()
        else:
            proj.source_gpkg_key = str(gpkg)
            db.commit()
        token = create_access_token({"sub": "user_test_mapping",
                                     "type": "access"})
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


def test_mapping_get_propose_champs(auth_headers):
    client = TestClient(app)
    resp = client.get("/api/v1/network/mapping-colonnes", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["statut"] == "ok"
    assert data["couches"], "aucune couche thématique détectée"
    # Au moins une couche de type point avec profondeur proposée
    pts = [c for c in data["couches"] if c["geom"] and "Point" in c["geom"]]
    assert pts, "aucune couche Point dans le GPKG de test"
    themes = pts[0]["themes"]
    assert "profondeur_radier" in themes
    # La proposition doit être non nulle sur un GPKG réel
    assert any(t.get("colonne") for t in themes.values())


def test_mapping_put_puis_relecture(auth_headers):
    client = TestClient(app)
    resp = client.get("/api/v1/network/mapping-colonnes", headers=auth_headers)
    data = resp.json()
    couche = data["couches"][0]
    # Choisir la 1re colonne dispo pour le thème id
    colonnes = couche["colonnes"]
    payload = {
        "couches": {couche["nom"]: {"id": colonnes[0]}},
        "meta": {"projection": data["projection_detectee"], "unite": "m"},
    }
    resp_put = client.put("/api/v1/network/mapping-colonnes",
                          headers=auth_headers, json=payload)
    assert resp_put.status_code == 200
    assert resp_put.json()["statut"] == "ok"

    resp_get = client.get("/api/v1/network/mapping-colonnes",
                          headers=auth_headers)
    data2 = resp_get.json()
    assert data2["mapping_enregistre"] is True
    assert data2["meta"]["unite"] == "m"
    c2 = next(c for c in data2["couches"] if c["nom"] == couche["nom"])
    assert c2["themes"]["id"]["colonne"] == colonnes[0]
    assert c2["themes"]["id"]["choix_utilisateur"] is True


def test_mapping_non_mappe_memorise(auth_headers, conventions_restaurees):
    """P3-54 (retour du propriétaire) : « (non mappé) » choisi pour un champ
    détecté est mémorisé ; la relecture ne reprend pas la proposition."""
    client = TestClient(app)
    data = client.get("/api/v1/network/mapping-colonnes", headers=auth_headers).json()
    # Un champ rempli par la proposition automatique (pas par un choix
    # enregistré plus tôt, ex. ``id`` fixé par test_mapping_put_puis_relecture).
    couche, theme = next((c, cle) for c in data["couches"]
                         for cle, t in c["themes"].items()
                         if t.get("colonne") and not t.get("choix_utilisateur"))
    propose = couche["themes"][theme]["propose"]
    payload = {"couches": {couche["nom"]: {theme: None}},
               "meta": {"projection": data["projection_detectee"], "unite": "m"}}
    put = client.put("/api/v1/network/mapping-colonnes", headers=auth_headers, json=payload)
    assert put.json()["statut"] == "ok"
    data2 = client.get("/api/v1/network/mapping-colonnes", headers=auth_headers).json()
    t2 = next(c for c in data2["couches"] if c["nom"] == couche["nom"])["themes"][theme]
    assert t2["colonne"] is None and t2["choix_utilisateur"] is True
    assert t2["propose"] == propose  # la proposition reste visible


def test_resoudre_colonne_theme_non_mappe(tmp_path, conventions_restaurees):
    """Un « non mappé » enregistré n'alimente aucun calcul, même si une
    proposition sûre existe."""
    from api.services.mapping_colonnes_service import (
        enregistrer_mapping_colonnes,
        resoudre_colonne_theme,
    )
    gpkg = tmp_path / "golden.gpkg"
    shutil.copy2(Path(__file__).parent / "data" / "golden_dataset" / "golden_network.gpkg", gpkg)
    assert resoudre_colonne_theme(str(gpkg), "canalisations", "prof_amont") == "PROF_FE_AM"
    enregistrer_mapping_colonnes(str(gpkg), {"couches": {"canalisations": {"prof_amont": None}},
                                             "meta": {"unite": "m"}})
    assert resoudre_colonne_theme(str(gpkg), "canalisations", "prof_amont") is None


def test_mapping_put_colonne_inexistante_refusee(auth_headers):
    client = TestClient(app)
    data = client.get("/api/v1/network/mapping-colonnes",
                      headers=auth_headers).json()
    couche = data["couches"][0]
    payload = {"couches": {couche["nom"]: {"id": "__colonne_inexistante__"}},
               "meta": {"unite": "m"}}
    resp = client.put("/api/v1/network/mapping-colonnes",
                      headers=auth_headers, json=payload)
    assert resp.status_code == 200
    assert resp.json()["statut"] == "erreur"


def test_resoudre_colonne_theme_priorite_mapping(tmp_path, gpkg_ville):
    """Le mapping persisté prime sur la proposition automatique."""
    from api.services.mapping_colonnes_service import (
        enregistrer_mapping_colonnes,
        resoudre_colonne_theme,
    )
    gpkg = tmp_path / "resol.gpkg"
    shutil.copy2(gpkg_ville, gpkg)
    # Mapping factice : forcer 'Profondeur' pour un nom de couche réel
    import pyogrio
    nom_regards = next(n for n, _ in pyogrio.list_layers(str(gpkg))
                       if "regard" in n.lower())
    enregistrer_mapping_colonnes(str(gpkg), {
        "couches": {nom_regards: {"profondeur_radier": "Profondeur"}},
        "meta": {"unite": "m"},
    })
    assert resoudre_colonne_theme(str(gpkg), nom_regards,
                                  "profondeur_radier") == "Profondeur"


def test_proposition_basse_non_utilisee_dans_les_calculs(tmp_path):
    """Une proposition de confiance « basse » non validée n'alimente aucun calcul
    (golden : ``cote_radier_ngf`` proposé sur ``Code``) ; une proposition sûre si."""
    from api.services.mapping_colonnes_service import resoudre_colonne_theme

    gpkg = tmp_path / "golden.gpkg"
    shutil.copy2(Path(__file__).parent / "data" / "golden_dataset" / "golden_network.gpkg", gpkg)
    assert resoudre_colonne_theme(str(gpkg), "regards", "cote_radier_ngf") is None
    assert resoudre_colonne_theme(str(gpkg), "regards", "profondeur_radier") is None
    assert resoudre_colonne_theme(str(gpkg), "regards", "id") == "Code"
    assert resoudre_colonne_theme(str(gpkg), "canalisations", "prof_amont") == "PROF_FE_AM"

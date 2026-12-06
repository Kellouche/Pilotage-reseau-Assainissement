"""
Validation d'intégration des endpoints Qualité Réseau V2.1.
Spec : docs/05_CONTROLE_QUALITE_V2.md §6/§7/§8.

P1-65 — herméticité : les tests PATCH/POST modifient le GPKG. Ils
travaillent donc sur une COPIE du jeu de test versionné
(tests/data/network_Assainissement_Ville.gpkg), jamais sur un fichier
réel (uploads/ ou chemin absolu).
"""
import shutil
from pathlib import Path

import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from api.routes.qualite import reinitialiser_cache_qualite
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def auth_headers(tmp_path_factory, gpkg_ville):
    # Copie de travail : les PATCH ci-dessous écrivent dedans, pas dans
    # le fichier versionné ni dans un GPKG utilisateur.
    gpkg = tmp_path_factory.mktemp("qualite_v2_gpkg") / "network_Assainissement_Ville.gpkg"
    shutil.copy2(gpkg_ville, gpkg)
    db = SessionLocal()
    try:
        org = db.query(Organization).filter(Organization.id == "org_test_qualite_v2").first()
        if not org:
            org = Organization(
                id="org_test_qualite_v2",
                name="Org Test Qualite V2",
                slug="org-test-qualite-v2",
                billing_plan="pro",
                is_active=True
            )
            db.add(org)
            db.commit()

        user = db.query(User).filter(User.id == "user_test_qualite_v2").first()
        if not user:
            user = User(
                id="user_test_qualite_v2",
                email="test_qualite_v2@example.com",
                is_active=True,
                email_verified=True,
                password_hash="dummy"
            )
            db.add(user)
            db.commit()

        membership = db.query(Membership).filter(
            Membership.user_id == "user_test_qualite_v2",
            Membership.org_id == "org_test_qualite_v2"
        ).first()
        if not membership:
            membership = Membership(
                user_id="user_test_qualite_v2",
                org_id="org_test_qualite_v2",
                role="engineer"
            )
            db.add(membership)
            db.commit()

        proj = db.query(Project).filter(
            Project.org_id == "org_test_qualite_v2",
            Project.is_archived.is_(False)
        ).first()
        if not proj:
            proj = Project(
                id="proj_test_qualite_v2",
                org_id="org_test_qualite_v2",
                name="Projet Test Qualite V2",
                source_gpkg_key=str(gpkg),
                is_archived=False
            )
            db.add(proj)
            db.commit()
        else:
            proj.source_gpkg_key = str(gpkg)
            db.commit()

        reinitialiser_cache_qualite()
        token = create_access_token({"sub": "user_test_qualite_v2", "type": "access"})
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


def test_qualite_cache_status(auth_headers):
    """GET /cache/status renvoie un statut de cache valide."""
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/cache/status", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "status_cache" in data
    assert "analyse_disponible" in data


def test_qualite_synthese(auth_headers):
    """GET /synthese retourne le verdict, les scores et le top 3 actions."""
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/synthese", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()

    # Contrat Spec §7
    assert "verdict" in data
    assert data["verdict"] in ["conforme", "a_surveiller", "action_requise", "indetermine"]
    assert "reseau" in data
    assert data["reseau"]["nb_conduites"] > 0
    assert "scores" in data
    assert "topologie" in data["scores"]
    assert "altimetrie" in data
    assert "couverture_pct" in data["altimetrie"]
    assert "anomalies" in data
    assert "top_actions" in data
    assert isinstance(data["top_actions"], list)


def test_qualite_synthese_force_refresh(auth_headers):
    """GET /synthese?force_refresh=true force le recalcul sans erreur."""
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/synthese?force_refresh=true", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["verdict"] in ["conforme", "a_surveiller", "action_requise", "indetermine"]


def test_qualite_anomalies_geojson(auth_headers):
    """GET /anomalies.geojson retourne une FeatureCollection WGS84 avec cle_anomalie et statut."""
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/anomalies.geojson", headers=auth_headers)
    assert resp.status_code == 200
    fc = resp.json()

    assert fc["type"] == "FeatureCollection"
    assert "features" in fc
    assert isinstance(fc["features"], list)
    assert len(fc["features"]) > 0

    first = fc["features"][0]
    assert first["type"] == "Feature"
    assert first["geometry"]["type"] == "Point"
    coords = first["geometry"]["coordinates"]
    assert len(coords) == 2
    # Longitude, Latitude WGS84 plausibles pour la région d'Alger / Chlef (EPSG:4326)
    assert -5.0 <= coords[0] <= 15.0
    assert 25.0 <= coords[1] <= 45.0

    props = first["properties"]
    assert "cle_anomalie" in props
    assert "statut" in props
    assert props["statut"] in ["a_traiter", "revu", "corrige"]
    assert "severite" in props
    assert "categorie" in props


def test_qualite_anomalies_pagination(auth_headers):
    """GET /anomalies/{type} gère correctement cursor et limit."""
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/anomalies/inversions_sens_ecoulement?cursor=0&limit=10", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()

    assert data["type_anomalie"] == "inversions_sens_ecoulement"
    assert data["cursor"] == 0
    assert data["limit"] == 10
    assert len(data["anomalies"]) <= 10
    assert "total" in data


def test_qualite_anomalie_cycle_de_vie(auth_headers):
    """POST /anomalies/{cle}/statut permet de mettre à jour le statut."""
    client = TestClient(app)
    # Récupérer une anomalie existante
    resp_geo = client.get("/api/v1/qualite/anomalies.geojson", headers=auth_headers)
    assert resp_geo.status_code == 200
    features = resp_geo.json()["features"]
    assert len(features) > 0

    target = features[0]["properties"]
    cle = target["cle_anomalie"]
    assert cle, "cle_anomalie manquante"

    # Marquer comme 'revu'
    resp_post = client.post(
        f"/api/v1/qualite/anomalies/{cle}/statut",
        headers=auth_headers,
        json={"statut": "revu", "commentaire": "Audit contre-expertise"}
    )
    assert resp_post.status_code == 200
    res_data = resp_post.json()
    assert res_data.get("anomalie", {}).get("statut") == "revu" or res_data.get("statut") in ["ok", "revu"]

    # Vérifier que le statut est persisté dans GET /statuts
    resp_statuts = client.get("/api/v1/qualite/statuts", headers=auth_headers)
    assert resp_statuts.status_code == 200
    statuts_data = resp_statuts.json()
    cles_enregistrees = [s["cle_anomalie"] for s in statuts_data.get("statuts", [])]
    assert cle in cles_enregistrees
    assert statuts_data.get("distribution", {}).get("revu") == 1

    # Remettre à 'a_traiter' pour laisser l'état propre
    resp_reset = client.post(
        f"/api/v1/qualite/anomalies/{cle}/statut",
        headers=auth_headers,
        json={"statut": "a_traiter"}
    )
    assert resp_reset.status_code == 200
    res_reset = resp_reset.json()
    assert res_reset.get("anomalie", {}).get("statut") == "a_traiter" or res_reset.get("statut") in ["ok", "a_traiter"]


def test_qualite_modifier_attributs_conduite(auth_headers):
    """PATCH /conduites/{id_conduite} modifie les attributs dans le GPKG et purge le cache."""
    client = TestClient(app)
    resp = client.patch(
        "/api/v1/qualite/conduites/1",
        headers=auth_headers,
        json={"diametre": 800.0, "materiau": "PVC", "commentaire": "Correction test diamètre"}
    )
    print("PATCH RESP:", resp.status_code, resp.text)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert data["id_conduite"] == "1"
    assert "800.0" in str(data["champs_modifies"])
    assert "PVC" in str(data["champs_modifies"])


def test_qualite_inverser_sens_conduite(auth_headers):
    """POST /conduites/{id_conduite}/inverser-sens permute ID_AMONT et ID_AVAL."""
    client = TestClient(app)
    # 1ère inversion
    resp1 = client.post(
        "/api/v1/qualite/conduites/1/inverser-sens",
        headers=auth_headers,
        json={"commentaire": "Test inversion sens écoulement"}
    )
    assert resp1.status_code == 200
    d1 = resp1.json()
    assert d1["status"] == "success"
    amont1 = d1["nouvel_amont"]
    aval1 = d1["nouvel_aval"]
    assert amont1 == d1["ancien_aval"]
    assert aval1 == d1["ancien_amont"]

    # 2ème inversion pour remettre dans l'état initial
    resp2 = client.post(
        "/api/v1/qualite/conduites/1/inverser-sens",
        headers=auth_headers,
        json={"commentaire": "Rétablissement état initial"}
    )
    assert resp2.status_code == 200
    d2 = resp2.json()
    assert d2["nouvel_amont"] == d1["ancien_amont"]
    assert d2["nouvel_aval"] == d1["ancien_aval"]


def test_qualite_noeuds_candidats_conduite(auth_headers):
    """GET /conduites/{id_conduite}/noeuds-candidats détecte les regards les plus proches par analyse spatiale."""
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/conduites/C_1/noeuds-candidats", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert data["id_conduite"] == "C_1"
    assert "amont_proche" in data
    assert "aval_proche" in data
    if data["amont_proche"]:
        assert "id" in data["amont_proche"]
        assert "distance_m" in data["amont_proche"]
        assert isinstance(data["amont_proche"]["distance_m"], int | float)


def test_qualite_raccordement_topologique_patch(auth_headers):
    """PATCH /conduites/{id_conduite} permet de mettre à jour id_amont et id_aval pour résoudre une déconnexion."""
    client = TestClient(app)
    # Raccordement topologique
    resp = client.patch(
        "/api/v1/qualite/conduites/C_1",
        headers=auth_headers,
        json={"id_amont": "R_TEST_AM", "id_aval": "R_TEST_AV", "commentaire": "Raccordement topologique test"}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert any("id_amont" in c.lower() for c in data["champs_modifies"])
    assert any("id_aval" in c.lower() for c in data["champs_modifies"])


def test_qualite_cotes_fil_d_eau_patch(auth_headers):
    """PATCH /conduites/{id_conduite} permet d'ajuster prof_fe_am et prof_fe_av pour corriger la pente."""
    client = TestClient(app)
    resp = client.patch(
        "/api/v1/qualite/conduites/C_1",
        headers=auth_headers,
        json={"prof_fe_am": 1.75, "prof_fe_av": 2.25, "commentaire": "Ajustement cotes fil d'eau"}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert any("prof_fe_am" in c.lower() for c in data["champs_modifies"])
    assert any("prof_fe_av" in c.lower() for c in data["champs_modifies"])


def test_qualite_scores_bassins(auth_headers):
    """GET /scores-bassins : repli cache disque, scores par dimension,
    clés d'anomalies pour le filtrage par bassin."""
    client = TestClient(app)
    # Force un audit pour garantir un rapport en cache
    resp_a = client.get("/api/v1/qualite/analyse?force_refresh=true",
                        headers=auth_headers)
    assert resp_a.status_code == 200

    resp = client.get("/api/v1/qualite/scores-bassins", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()

    assert "nb_bassins" in data
    assert "score_moyen" in data
    assert isinstance(data["bassins"], list)
    for b in data["bassins"]:
        assert "score_qualite" in b
        assert "dimensions" in b
        assert "cles_anomalies" in b
        assert "non_evaluable" in b
        # Les dimensions exposent le détail demandé (topo/alti/…)
        for dim in ("topologie", "altimetrie"):
            assert dim in b["dimensions"]
            assert "score_qualite" in b["dimensions"][dim]


def test_qualite_resume(auth_headers):
    """GET /resume : synthèse légère sans recalcul, filtre par bassin
    (exutoire_id nu ou préfixé) et indicateur d'obsolescence."""
    client = TestClient(app)
    client.get("/api/v1/qualite/analyse?force_refresh=true",
               headers=auth_headers)

    resp = client.get("/api/v1/qualite/resume", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "date_analyse" in data
    assert "obsolete" in data
    assert "global" in data
    assert "bassins" in data
    # Vue globale : tous les bassins retournés
    assert isinstance(data["bassins"], list)

    # Filtre par le premier bassin disponible (par son exutoire_id)
    bassins = data["bassins"]
    if bassins:
        b0 = bassins[0]
        exutoire = b0.get("exutoire_noeud")
        if exutoire is not None:
            resp_f = client.get(
                f"/api/v1/qualite/resume?bassin=exutoire:{exutoire}",
                headers=auth_headers)
            assert resp_f.status_code == 200
            d_f = resp_f.json()
            assert len(d_f["bassins"]) == 1
            assert d_f["bassins"][0]["exutoire_noeud"] == exutoire


def test_qualite_resume_sans_audit(auth_headers):
    """GET /resume sans audit préalable → 404 propre (pas de recalcul)."""
    # Réinitialiser le cache mémoire pour simuler un serveur frais ;
    # le cache disque peut néanmoins répondre — on accepte 200 ou 404.
    reinitialiser_cache_qualite()
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/resume", headers=auth_headers)
    assert resp.status_code in (200, 404)



def test_qualite_export_verite_terrain(auth_headers):
    """P2-01/02 — GET /verite-terrain/export convertit silencieusement
    les statuts cockpit en labels de vérité terrain."""
    client = TestClient(app)
    resp_geo = client.get("/api/v1/qualite/anomalies.geojson", headers=auth_headers)
    assert resp_geo.status_code == 200
    features = resp_geo.json()["features"]
    assert len(features) >= 2

    cle_revu = features[0]["properties"]["cle_anomalie"]
    cle_corrige = features[1]["properties"]["cle_anomalie"]

    # revu -> faux_positif ; corrige -> anomalie_reelle ; a_traiter ignoré
    for cle, statut in ((cle_revu, "revu"), (cle_corrige, "corrige")):
        resp = client.post(
            f"/api/v1/qualite/anomalies/{cle}/statut",
            headers=auth_headers,
            json={"statut": statut, "commentaire": "test export verite"})
        assert resp.status_code == 200

    resp_exp = client.get("/api/v1/qualite/verite-terrain/export",
                          headers=auth_headers)
    assert resp_exp.status_code == 200
    data = resp_exp.json()
    assert "entrees" in data and data["nb_entrees"] >= 2

    par_cle = {e["cle_anomalie"]: e for e in data["entrees"]}
    assert par_cle[cle_revu]["verdict"] == "faux_positif"
    assert par_cle[cle_corrige]["verdict"] == "anomalie_reelle"
    assert par_cle[cle_revu]["source"] == "usage_metier"

    # Nettoyage : remettre les deux anomalies à a_traiter
    for cle in (cle_revu, cle_corrige):
        client.post(
            f"/api/v1/qualite/anomalies/{cle}/statut",
            headers=auth_headers, json={"statut": "a_traiter"})

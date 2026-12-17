"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : P0-19 — non-régression de la fuite inter-organisations du cache qualité.
        Le cache `_cache_qualite` est global au processus : une organisation
        sans réseau actif recevait le dernier rapport calculé (celui d'une
        autre organisation, coordonnées GPS des anomalies comprises) sur
        /qualite/synthese, /resume, /scores-bassins, /anomalies.geojson…
        Constat de l'audit d'usage du 11/12 (docs/AUDIT_USAGE_PERSONAS.md, F-01).
================================================================================
"""

from pathlib import Path

import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from api.services import qualite_cache_service as cache_service
from fastapi.testclient import TestClient

ORG_SANS_RESEAU = "org_p019_sans_reseau"
USER_SANS_RESEAU = "user_p019_sans_reseau"
SENTINELLE = "RESEAU_SECRET_AUTRE_ORG_P019"
CHEMIN_AUTRE_ORG = str(Path("uploads") / "org_p019_autre" / "network_secret.gpkg")

# Rapport plausible d'une autre organisation : assez complet pour que chaque
# endpoint l'aurait servi en 200 avant le correctif.
RAPPORT_AUTRE_ORG = {
    "moteur": "v2.3",
    "date_analyse": "2026-12-11T14:46:25",
    "project_name": SENTINELLE,
    "statistiques_globales": {
        "nb_regards": 126, "nb_conduites": 101, "nb_rejets": 1,
        "longueur_totale_m": 4914.0, "nom_projet": SENTINELLE,
        "gpkg_path": CHEMIN_AUTRE_ORG,
    },
    "anomalies": {
        "pentes_suspectes": [{
            "id_conduite": "C_14", "type": "pente_certifiee",
            "severite": "mineure", "description": SENTINELLE,
            "latitude": 36.141048, "longitude": 1.347909,
            "cle_anomalie": "cle_p019_secrete", "statut": "a_traiter",
        }],
    },
    "scores_qualite": {
        "global": {"score_qualite": 99.6, "total_anomalies": 1},
        "completude": {"score_qualite": 100.0}, "topologie": {"score_qualite": 100.0},
        "geometrie": {"score_qualite": 100.0}, "hydraulique": {"score_qualite": 99.8},
        "altimetrie": {"score_qualite": None},
    },
    "config_qualite": {"seuils": {}, "poids_severite": {}},
}


@pytest.fixture
def org_sans_reseau():
    db = SessionLocal()

    def _nettoyer():
        db.query(Membership).filter(Membership.org_id == ORG_SANS_RESEAU).delete(synchronize_session=False)
        db.query(Project).filter(Project.org_id == ORG_SANS_RESEAU).delete(synchronize_session=False)
        db.query(User).filter(User.id == USER_SANS_RESEAU).delete(synchronize_session=False)
        db.query(Organization).filter(Organization.id == ORG_SANS_RESEAU).delete(synchronize_session=False)
        db.commit()

    try:
        _nettoyer()
        db.add(Organization(id=ORG_SANS_RESEAU, name="Org P0-19 sans réseau",
                            slug="org-p019-sans-reseau", billing_plan="exploitation",
                            is_active=True))
        db.add(User(id=USER_SANS_RESEAU, email="p019@example.com", is_active=True,
                    email_verified=True, password_hash="dummy"))
        db.commit()
        db.add(Membership(user_id=USER_SANS_RESEAU, org_id=ORG_SANS_RESEAU, role="owner"))
        db.commit()
        jeton = create_access_token({"sub": USER_SANS_RESEAU, "type": "access"})
        yield {"Authorization": f"Bearer {jeton}"}
    finally:
        _nettoyer()
        db.close()


@pytest.fixture
def cache_d_une_autre_org():
    """Remplit le cache global comme si une autre organisation venait d'être auditée."""
    cache = cache_service._cache_qualite
    sauvegarde = dict(cache)
    cache.update({
        "rapport": RAPPORT_AUTRE_ORG,
        "gpkg_path": CHEMIN_AUTRE_ORG,
        "gpkg_mtime": None,
        "timestamp": 1_800_000_000.0,
        "empreinte_aux": "",
    })
    try:
        yield
    finally:
        cache.clear()
        cache.update(sauvegarde)


@pytest.mark.parametrize("methode, chemin", [
    ("get", "/api/v1/qualite/synthese"),
    ("get", "/api/v1/qualite/resume"),
    ("get", "/api/v1/qualite/resume?bassin=OUT_55"),
    ("get", "/api/v1/qualite/scores-bassins"),
    ("get", "/api/v1/qualite/anomalies.geojson?inclure_manquants=false"),
    ("get", "/api/v1/qualite/scores"),
    ("get", "/api/v1/qualite/statistiques"),
    ("post", "/api/v1/qualite/export-csv"),
])
def test_organisation_sans_reseau_ne_recoit_pas_le_rapport_d_une_autre(
        org_sans_reseau, cache_d_une_autre_org, methode, chemin):
    client = TestClient(app)
    resp = getattr(client, methode)(chemin, headers=org_sans_reseau)
    assert resp.status_code == 404, f"{chemin} → {resp.status_code} : {resp.text[:200]}"
    assert SENTINELLE not in resp.text
    assert "36.141048" not in resp.text


def test_etat_du_cache_ne_revele_pas_celui_d_une_autre_org(org_sans_reseau, cache_d_une_autre_org):
    client = TestClient(app)
    resp = client.get("/api/v1/qualite/cache/status", headers=org_sans_reseau)
    assert resp.status_code == 200
    corps = resp.json()
    assert corps["analyse_disponible"] is False
    assert corps["status_cache"] == "vide"
    assert corps["derniere_mise_a_jour"] is None


def test_rapport_en_cache_pour_exige_le_meme_gpkg(cache_d_une_autre_org):
    assert cache_service.rapport_en_cache_pour(None) is None
    assert cache_service.rapport_en_cache_pour(Path("uploads/autre/reseau.gpkg")) is None
    assert cache_service.rapport_en_cache_pour(Path(CHEMIN_AUTRE_ORG)) is RAPPORT_AUTRE_ORG


def test_resolution_sans_organisation_ne_retombe_sur_aucun_reseau():
    db = SessionLocal()
    try:
        chemin, nom = cache_service.get_active_project_and_gpkg(db, None)
    finally:
        db.close()
    assert chemin is None
    assert nom == "Aucun réseau"

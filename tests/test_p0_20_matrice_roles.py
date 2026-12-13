"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-13
Objet : P0-20 — matrice rôle × action (constat F-02 de l'audit d'usage).
        Un observateur ne modifie rien ; un agent de terrain déclare incidents
        et inspections et synchronise ; seul un ingénieur (ou plus) remplace le
        réseau, lance ou supprime une simulation, gère les couches auxiliaires.
        Garde-fou : toute route qui modifie des données porte un contrôle de rôle.
================================================================================
"""

import pytest
from api.core.auth import create_access_token
from api.core.security import ROLE_HIERARCHY
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, User
from api.models_terrain import Incident, Inspection
from api.routes.sync import _SYNC_LIMITER
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

ORG_A, ORG_B = "org_p020_a", "org_p020_b"
ROLES = ["viewer", "field_operator", "engineer", "admin", "owner"]
UTILISATEURS = {f"p020_{r}": (ORG_A, r) for r in ROLES} | {"p020_eng_b": (ORG_B, "engineer")}

# Rôle minimal attendu par route modifiante (méthode, chemin complet).
MATRICE = {
    ("POST", "/api/v1/network/upload"): "engineer",
    ("POST", "/api/v1/network/reset"): "engineer",
    ("POST", "/api/v1/network/load-demo"): "engineer",
    ("POST", "/api/v1/network/load-master"): "engineer",
    ("POST", "/api/v1/simulations"): "engineer",
    ("POST", "/api/v1/simulations/run"): "engineer",
    ("POST", "/api/v1/simulations/validate-buffer"): "engineer",
    ("DELETE", "/api/v1/simulations/{simulation_id}"): "engineer",
    ("POST", "/api/v1/jobs/{job_id}/cancel"): "engineer",
    ("POST", "/api/v1/projets/{project_id}/aux-layers"): "engineer",
    ("DELETE", "/api/v1/projets/{project_id}/aux-layers/{layer_id}"): "engineer",
    ("POST", "/api/v1/projets/{project_id}/aux-layers/{layer_id}/regards-terrain/recalculer"): "engineer",
    ("PATCH", "/api/v1/terrain/incidents/{incident_id}"): "engineer",
    ("POST", "/api/v1/terrain/incidents"): "field_operator",
    ("POST", "/api/v1/terrain/inspections"): "field_operator",
    ("POST", "/api/v1/sync/push"): "field_operator",
}

# Routes modifiantes volontairement sans contrôle de rôle : authentification,
# compte personnel, et export en lecture seule par pochoir.
SANS_ROLE_ASSUMEES = {
    ("POST", "/api/v1/auth/register"), ("POST", "/api/v1/auth/verify-email"),
    ("POST", "/api/v1/auth/resend-code"), ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"), ("POST", "/api/v1/auth/logout"),
    ("DELETE", "/api/v1/auth/me"), ("PATCH", "/api/v1/auth/profile"),
    ("POST", "/api/v1/auth/change-password"),
    ("POST", "/api/v1/projets/{project_id}/extraction-pochoir"),
}


def _routes(routes, prefixe=""):
    """Parcourt les routes, y compris celles des routeurs inclus."""
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefixe + r.path, r
            continue
        sous = getattr(r, "router", None) or getattr(r, "original_router", None)
        contexte = getattr(r, "include_context", None)
        prefixe_inclus = getattr(contexte, "prefix", None) or getattr(r, "prefix", "") or ""
        if sous is not None and hasattr(sous, "routes"):
            yield from _routes(sous.routes, prefixe + prefixe_inclus)


def _roles_minimaux(dependant) -> list:
    """Rôles minimaux exigés par les dépendances `require_role` d'une route."""
    trouves = []
    for dep in dependant.dependencies:
        appel = dep.call
        if getattr(appel, "__name__", "") == "role_checker" and appel.__closure__:
            trouves += [c.cell_contents for c in appel.__closure__ if c.cell_contents in ROLE_HIERARCHY]
        if getattr(appel, "__name__", "") == "require_superadmin":
            trouves.append("super_admin")
        trouves += _roles_minimaux(dep)
    return trouves


def _index_routes():
    index = {}
    for chemin, route in _routes(app.routes):
        for methode in route.methods - {"GET", "HEAD", "OPTIONS"}:
            index[(methode, chemin)] = route
    return index


def _nettoyer(db):
    for modele in (Incident, Inspection, Membership):
        db.query(modele).filter(modele.org_id.in_([ORG_A, ORG_B])).delete(synchronize_session=False)
    db.query(User).filter(User.id.in_(list(UTILISATEURS))).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id.in_([ORG_A, ORG_B])).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="module")
def jetons():
    db = SessionLocal()
    try:
        _nettoyer(db)
        db.add_all([
            Organization(id=o, name=f"Org {o}", slug=o.replace("_", "-"), billing_plan="exploitation", billing_status="active", is_active=True)
            for o in (ORG_A, ORG_B)
        ])
        db.commit()
        for uid, (org, role) in UTILISATEURS.items():
            db.add(User(id=uid, email=f"{uid}@demo-test.dz", is_active=True, email_verified=True, password_hash="x"))
            db.flush()
            db.add(Membership(user_id=uid, org_id=org, role=role))
        db.commit()
        yield {uid: {"Authorization": f"Bearer {create_access_token({'sub': uid, 'type': 'access'})}"}
               for uid in UTILISATEURS}
    finally:
        _nettoyer(db)
        db.close()


@pytest.mark.parametrize("cle,role_min", sorted(MATRICE.items()))
def test_route_exige_le_role_minimal_attendu(cle, role_min):
    route = _index_routes().get(cle)
    assert route is not None, f"Route absente : {cle}"
    assert _roles_minimaux(route.dependant) == [role_min], (
        f"{cle} : rôle exigé {_roles_minimaux(route.dependant)}, attendu {role_min}"
    )


def test_toute_route_modifiante_porte_un_controle_de_role():
    sans_controle = sorted(
        cle for cle, route in _index_routes().items()
        if cle[1].startswith("/api/") and not _roles_minimaux(route.dependant)
        and cle not in SANS_ROLE_ASSUMEES
    )
    assert not sans_controle, "Routes modifiantes sans contrôle de rôle :\n" + "\n".join(map(str, sans_controle))


def _url(chemin: str) -> str:
    return (chemin.replace("{simulation_id}", "1").replace("{job_id}", "job-inexistant")
            .replace("{project_id}", "1").replace("{layer_id}", "1").replace("{incident_id}", "1"))


CAS_INSUFFISANTS = [
    (cle, role) for cle, role_min in sorted(MATRICE.items()) for role in ROLES
    if ROLE_HIERARCHY[role] < ROLE_HIERARCHY[role_min]
]


@pytest.mark.parametrize("cle,role", CAS_INSUFFISANTS)
def test_role_insuffisant_refuse_en_403(jetons, cle, role):
    methode, chemin = cle
    _SYNC_LIMITER.reset_pour_tests()
    rep = TestClient(app).request(methode, _url(chemin), headers=jetons[f"p020_{role}"], json={})
    assert rep.status_code == 403, f"{role} sur {cle} : {rep.status_code} {rep.text[:200]}"


@pytest.mark.parametrize("role", ["field_operator", "engineer", "owner"])
def test_agent_de_terrain_et_plus_declarent_un_incident(jetons, role):
    rep = TestClient(app).post("/api/v1/terrain/incidents", headers=jetons[f"p020_{role}"], json={
        "type_incident": "Débordement", "gravite": "Haute", "longitude": 1.33, "latitude": 36.16,
    })
    assert rep.status_code == 201, rep.text


@pytest.mark.parametrize("role", ["field_operator", "engineer"])
def test_agent_de_terrain_et_plus_saisissent_une_inspection(jetons, role):
    rep = TestClient(app).post("/api/v1/terrain/inspections", headers=jetons[f"p020_{role}"], json={
        "object_type": "regard", "object_id": "R_P020", "etat": "Bon",
    })
    assert rep.status_code == 201, rep.text


def test_agent_de_terrain_synchronise(jetons):
    _SYNC_LIMITER.reset_pour_tests()
    rep = TestClient(app).post("/api/v1/sync/push", headers=jetons["p020_field_operator"],
                               json={"device_id": "tablette_p020", "changes": []})
    assert rep.status_code == 200, rep.text


def test_agent_de_terrain_ne_cloture_pas_un_incident(jetons):
    client = TestClient(app)
    cree = client.post("/api/v1/terrain/incidents", headers=jetons["p020_field_operator"], json={
        "type_incident": "Obstruction", "gravite": "Moyenne", "longitude": 1.33, "latitude": 36.16,
    })
    assert cree.status_code == 201, cree.text
    url = f"/api/v1/terrain/incidents/{cree.json()['id']}?statut=Traité"
    assert client.patch(url, headers=jetons["p020_field_operator"]).status_code == 403
    assert client.patch(url, headers=jetons["p020_engineer"]).status_code == 200


def test_ingenieur_d_une_autre_organisation_recoit_404(jetons):
    client = TestClient(app)
    cree = client.post("/api/v1/terrain/incidents", headers=jetons["p020_field_operator"], json={
        "type_incident": "Odeur", "gravite": "Faible", "longitude": 1.33, "latitude": 36.16,
    })
    assert cree.status_code == 201, cree.text
    rep = client.patch(f"/api/v1/terrain/incidents/{cree.json()['id']}?statut=Traité",
                       headers=jetons["p020_eng_b"])
    assert rep.status_code == 404, rep.text

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-13
Objet : P0-22 — modules souscrits du plan exploitation (constat F-05 de l'audit
        d'usage) : sélection A/B/C enregistrée à l'inscription (B exige C),
        routes d'un module non souscrit invisibles (404 strict), modules
        exposés par /auth/me, jalons d'autocurage retirés sans le module B,
        autres plans et organisations existantes inchangés.
================================================================================
"""

import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from api.core.auth import create_access_token, hash_password
from api.core.modules_souscrits import (
    MODULES,
    module_actif,
    modules_actifs,
    valider_modules_inscription,
)
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from fastapi.testclient import TestClient

DOMAINE = "@p022.demo-test.dz"
ORGS = {
    # org : (plan, modules_souscrits)
    "org_p022_a": ("exploitation", ["A"]),
    "org_p022_c": ("exploitation", ["C"]),
    "org_p022_tous": ("exploitation", None),
    "org_p022_bet": ("bet", ["A"]),  # plan non modulaire : la colonne est ignorée
}
client = TestClient(app)

# (méthode, chemin, module, corps invalide → 422 quand la route est accessible)
ROUTES_VERROUILLEES = [
    ("GET", "/api/v1/sync/delta", "A", None),
    ("POST", "/api/v1/sync/push", "A", "x"),
    ("POST", "/api/v1/sync/session", "A", None),
    ("GET", "/api/v1/simulations/agents/interpretation", "B", None),
    ("GET", "/api/v1/simulations/rapport-diagnostic-pdf", "B", None),
    ("POST", "/api/v1/simulations", "C", "x"),
    ("POST", "/api/v1/simulations/run", "C", "x"),
    ("POST", "/api/v1/simulations/validate-buffer", "C", "x"),
    ("POST", "/api/v1/mnt/analyser-bassins", "C", None),
    ("POST", "/api/v1/simulations/pluviometrie/bms-preview", "C", "x"),
    ("PUT", "/api/v1/simulations/hydro-config", "C", "x"),
]


def _nettoyer(db):
    ids_users = [u.id for u in db.query(User).filter(User.email.like(f"%{DOMAINE}")).all()]
    ids_orgs = list(ORGS) + [m.org_id for m in db.query(Membership).filter(Membership.user_id.in_(ids_users)).all()]
    db.query(Membership).filter(Membership.user_id.in_(ids_users)).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id.in_(ids_orgs)).delete(synchronize_session=False)
    db.query(User).filter(User.id.in_(ids_users)).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id.in_(ids_orgs)).delete(synchronize_session=False)
    db.commit()


def _entetes(org):
    uid = f"p022_owner_{org}"
    return {"Authorization": f"Bearer {create_access_token({'sub': uid, 'type': 'access'})}",
            "X-Organization-Id": org}


@pytest.fixture
def orgs():
    db = SessionLocal()
    try:
        _nettoyer(db)
        for org, (plan, modules) in ORGS.items():
            db.add(Organization(id=org, name=f"Organisation {org}", slug=org.replace("_", "-"),
                                billing_plan=plan, billing_status="active", modules_souscrits=modules, is_active=True))
        db.commit()
        for org in ORGS:
            uid = f"p022_owner_{org}"
            db.add(User(id=uid, email=f"{uid}{DOMAINE}", full_name=uid, is_active=True,
                        email_verified=True, password_hash=hash_password("MotDePasseP022!sur")))
            db.flush()
            db.add(Membership(user_id=uid, org_id=org, role="owner"))
        db.commit()
        yield db
    finally:
        db.rollback()
        _nettoyer(db)
        db.close()


def _appeler(methode, chemin, org, corps):
    kw = {"headers": _entetes(org)}
    if corps is not None:
        kw["json"] = corps
    return client.request(methode, chemin, **kw)


def _masquee(resp):
    return resp.status_code == 404 and resp.json().get("detail") == "Ressource introuvable."


# --- Règles pures -------------------------------------------------------------

def test_modules_actifs_regles():
    org = SimpleNamespace
    assert modules_actifs(None) == list(MODULES)
    assert modules_actifs(org(billing_plan="exploitation", modules_souscrits=None)) == ["A", "B", "C"]
    assert modules_actifs(org(billing_plan="exploitation", modules_souscrits=["C", "A"])) == ["A", "C"]
    assert modules_actifs(org(billing_plan="bet", modules_souscrits=["A"])) == ["A", "B", "C"]
    assert modules_actifs(org(billing_plan="regie", modules_souscrits=["A"])) == ["A"]  # alias exploitation
    assert not module_actif(org(billing_plan="exploitation", modules_souscrits=["A"]), "C")


@pytest.mark.parametrize("modules, attendu", [
    (["A"], ["A"]), (["c", "a"], ["A", "C"]), (["B", "C"], ["B", "C"]),
    (["A", "B", "C"], ["A", "B", "C"]), (None, None),
])
def test_validation_inscription_acceptee(modules, attendu):
    assert valider_modules_inscription("exploitation", modules) == attendu


@pytest.mark.parametrize("modules, fragment", [
    ([], "au moins un module"), (["B"], "module C"), (["A", "B"], "module C"), (["D"], "inconnu"),
])
def test_validation_inscription_refusee(modules, fragment):
    with pytest.raises(ValueError, match=fragment):
        valider_modules_inscription("exploitation", modules)


def test_validation_inscription_ignoree_hors_plan_exploitation():
    assert valider_modules_inscription("bet", ["B"]) is None


# --- Routes : 404 strict sans le module, accessible avec ---------------------

@pytest.mark.parametrize("methode, chemin, module, corps", ROUTES_VERROUILLEES)
def test_route_masquee_sans_le_module(orgs, methode, chemin, module, corps):
    org = "org_p022_c" if module in ("A", "B") else "org_p022_a"
    resp = _appeler(methode, chemin, org, corps)
    assert _masquee(resp), (chemin, resp.status_code, resp.text[:200])


@pytest.mark.parametrize("methode, chemin, module, corps", ROUTES_VERROUILLEES)
@pytest.mark.parametrize("org", ["org_p022_tous", "org_p022_bet"])
def test_route_accessible_avec_tous_les_modules(orgs, org, methode, chemin, module, corps):
    if org == "org_p022_bet" and "/sync/" in chemin:
        pytest.skip("plan BET : accès mobile exclu (has_mobile_access), cf. test_demo_promesses")
    resp = _appeler(methode, chemin, org, corps)
    assert not _masquee(resp), (chemin, org, resp.status_code, resp.text[:200])


def test_route_accessible_avec_le_seul_module_souscrit(orgs):
    # org A seule : la synchronisation mobile (A) reste servie (422 = paramètre manquant)
    assert _appeler("GET", "/api/v1/sync/delta", "org_p022_a", None).status_code == 422
    # org C seule : le lancement de simulation (C) reste servi
    assert _appeler("POST", "/api/v1/simulations/run", "org_p022_c", "x").status_code == 422


# --- /auth/me -----------------------------------------------------------------

def test_auth_me_expose_les_modules(orgs):
    f = client.get("/api/v1/auth/me", headers=_entetes("org_p022_a")).json()["features"]
    assert f["modules_souscrits"] == ["A"]
    assert f["has_mobile_access"] is True
    assert f["has_mnt_analysis"] is False
    f = client.get("/api/v1/auth/me", headers=_entetes("org_p022_tous")).json()["features"]
    assert f["modules_souscrits"] == ["A", "B", "C"]
    assert f["has_mnt_analysis"] is True


# --- Inscription --------------------------------------------------------------

def _inscrire(plan, modules):
    email = f"p022_{uuid.uuid4().hex[:8]}{DOMAINE}"
    corps = {"email": email, "password": "MotDePasseP022!sur", "full_name": "Régie P022",
             "org_name": "Régie P022", "billing_plan": plan, "org_type": "regie"}
    if modules is not None:
        corps["modules"] = modules
    return email, client.post("/api/v1/auth/register", json=corps)


def _org_de(db, email):
    user = db.query(User).filter(User.email == email).one()
    m = db.query(Membership).filter(Membership.user_id == user.id).one()
    return db.query(Organization).filter(Organization.id == m.org_id).one()


def test_inscription_enregistre_les_modules(orgs):
    email, resp = _inscrire("exploitation", ["C", "A"])
    assert resp.status_code == 201, resp.text
    orgs.expire_all()
    assert _org_de(orgs, email).modules_souscrits == ["A", "C"]


def test_inscription_refuse_b_sans_c(orgs):
    email, resp = _inscrire("exploitation", ["A", "B"])
    assert resp.status_code == 422
    assert "module C" in resp.json()["detail"]
    assert orgs.query(User).filter(User.email == email).count() == 0


def test_inscription_autre_plan_garde_tous_les_modules(orgs):
    email, resp = _inscrire("bet", ["A"])
    assert resp.status_code == 201, resp.text
    orgs.expire_all()
    assert _org_de(orgs, email).modules_souscrits is None


# --- Profil en long : jalons d'autocurage = module B --------------------------

GPKG_PROFIL = Path(__file__).resolve().parent / "data" / "network_Assainissement_Ville.gpkg"


@pytest.mark.parametrize("modules, autocurage_attendu", [(["C"], False), (["B", "C"], True)])
def test_profil_jalons_autocurage_selon_module_b(monkeypatch, modules, autocurage_attendu):
    if not GPKG_PROFIL.exists():
        pytest.skip("GeoPackage de référence absent")
    from api.routes import simulations_profil

    original = simulations_profil._etape_anomalies_resume

    def avec_jalons_injectes(ctx):
        cible = ctx["segments"][-1]
        ctx["_jalon"](cible, "autocurage_insuffisant", "faible", "test P0-22")
        ctx["_jalon"](cible, "vitesse_autocurage", "fort", "test P0-22")
        ctx["_jalon"](cible, "contre_pente", "moyen", "test P0-22")
        return original(ctx)

    monkeypatch.setattr(simulations_profil, "_etape_anomalies_resume", avec_jalons_injectes)
    db = SessionLocal()
    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"org_p022_profil_{sfx}", name="Org P022", slug=f"org-p022-profil-{sfx}",
                       billing_plan="exploitation", billing_status="active", modules_souscrits=modules)
    proj = Project(id=f"proj_p022_{sfx}", org_id=org.id, name="Projet P022",
                   source_gpkg_key=str(GPKG_PROFIL.resolve()), gpkg_version_id=None, is_archived=False)
    db.add_all([org, proj])
    db.commit()
    try:
        tenant = SimpleNamespace(org_id=org.id, org=org)
        res = simulations_profil.get_profil_en_long(node_amont="2674", node_aval="2672", db=db, tenant=tenant)
        types = {a["type"] for a in res["anomalies"]}
        assert "contre_pente" in types  # jalon de géométrie : toujours présent
        assert ("autocurage_insuffisant" in types) is autocurage_attendu
        assert ("vitesse_autocurage" in types) is autocurage_attendu
        assert res["resume_anomalies"]["total"] == len(res["anomalies"])
    finally:
        db.delete(proj)
        db.delete(org)
        db.commit()
        db.close()

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-13
Objet : P0-21 — collaborateurs (constats F-03 et F-04 de l'audit d'usage) :
        plus de mot de passe par défaut, mot de passe provisoire à changer
        avant tout accès, compte existant invité sans accès avant acceptation,
        rôle inconnu refusé, pas d'attribution d'un rôle supérieur au sien.
================================================================================
"""

from pathlib import Path

import pytest
from api.core.auth import create_access_token, hash_password, validate_password_strength
from api.database import SessionLocal
from api.main import app
from api.models import AuditLog, Membership, Organization, User
from fastapi.testclient import TestClient

ORG_A, ORG_B = "org_p021_a", "org_p021_b"
DOMAINE = "@p021.demo-test.dz"
MDP = "MotDePasseP021!sur"
COMPTES = {
    "p021_owner_a": (ORG_A, "owner"),
    "p021_admin_a": (ORG_A, "admin"),
    "p021_owner_b": (ORG_B, "owner"),
}
client = TestClient(app)


def _nettoyer(db):
    ids = [u.id for u in db.query(User).filter(User.email.like(f"%{DOMAINE}")).all()]
    db.query(Membership).filter(Membership.user_id.in_(ids)).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id.in_([ORG_A, ORG_B])).delete(synchronize_session=False)
    db.query(AuditLog).filter(AuditLog.org_id.in_([ORG_A, ORG_B])).delete(synchronize_session=False)
    db.query(User).filter(User.id.in_(ids)).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id.in_([ORG_A, ORG_B])).delete(synchronize_session=False)
    db.commit()


def _entetes(uid, org=None):
    h = {"Authorization": f"Bearer {create_access_token({'sub': uid, 'type': 'access'})}"}
    if org:
        h["X-Organization-Id"] = org
    return h


@pytest.fixture
def orgs():
    db = SessionLocal()
    try:
        _nettoyer(db)
        db.add_all([
            Organization(id=o, name=f"Organisation {o}", slug=o.replace("_", "-"), billing_plan="exploitation", billing_status="active", is_active=True)
            for o in (ORG_A, ORG_B)
        ])
        db.commit()
        for uid, (org, role) in COMPTES.items():
            db.add(User(id=uid, email=f"{uid}{DOMAINE}", full_name=uid, is_active=True,
                        email_verified=True, password_hash=hash_password(MDP)))
            db.flush()
            db.add(Membership(user_id=uid, org_id=org, role=role))
        db.commit()
        yield db
    finally:
        db.rollback()
        _nettoyer(db)
        db.close()


def _ajouter(acteur, email, role="engineer", **extra):
    return client.post("/api/v1/organization/collaborators", headers=_entetes(acteur),
                       json={"email": email, "full_name": "Collaborateur P021", "role": role, **extra})


def test_plus_aucun_mot_de_passe_par_defaut_dans_le_code():
    racine = Path(__file__).resolve().parents[1] / "api"
    fautifs = [str(f) for f in racine.rglob("*.py") if "SwmmPass2026" in f.read_text(encoding="utf-8")]
    assert not fautifs, fautifs


def test_nouveau_compte_recoit_un_mot_de_passe_aleatoire_unique(orgs):
    r1 = _ajouter("p021_owner_a", f"nouveau1{DOMAINE}")
    r2 = _ajouter("p021_owner_a", f"nouveau2{DOMAINE}")
    assert r1.status_code == 201 and r2.status_code == 201, (r1.text, r2.text)
    m1, m2 = r1.json()["mot_de_passe_temporaire"], r2.json()["mot_de_passe_temporaire"]
    assert m1 and m2 and m1 != m2 and len(m1) >= 16
    validate_password_strength(m1)
    assert r1.json()["statut"] == "actif"
    orgs.expire_all()
    assert orgs.query(User).filter(User.email == f"nouveau1{DOMAINE}").one().mot_de_passe_provisoire is True
    # Le mot de passe n'est jamais réaffiché : la liste des membres ne le contient pas.
    liste = client.get("/api/v1/organization/collaborators", headers=_entetes("p021_owner_a")).json()
    assert all(m["mot_de_passe_temporaire"] is None for m in liste)


def test_mot_de_passe_fourni_n_est_pas_renvoye_mais_reste_provisoire(orgs):
    r = _ajouter("p021_owner_a", f"fourni{DOMAINE}", temp_password="ProvisoireFourni#2026")
    assert r.status_code == 201, r.text
    assert r.json()["mot_de_passe_temporaire"] is None
    orgs.expire_all()
    assert orgs.query(User).filter(User.email == f"fourni{DOMAINE}").one().mot_de_passe_provisoire is True


def test_mot_de_passe_provisoire_bloque_tout_acces_jusqu_au_changement(orgs):
    mdp = _ajouter("p021_owner_a", f"bloque{DOMAINE}", role="viewer").json()["mot_de_passe_temporaire"]
    connexion = client.post("/api/v1/auth/login", json={"email": f"bloque{DOMAINE}", "password": mdp})
    assert connexion.status_code == 200, connexion.text
    assert connexion.json()["user"]["mot_de_passe_provisoire"] is True
    h = {"Authorization": f"Bearer {connexion.json()['access_token']}"}

    me = client.get("/api/v1/auth/me", headers=h)
    assert me.status_code == 200 and me.json()["user"]["mot_de_passe_provisoire"] is True
    bloque = client.get("/api/v1/terrain/incidents", headers=h)
    assert bloque.status_code == 403
    assert bloque.headers.get("X-DrainPilot-Action") == "changer-mot-de-passe"

    change = client.post("/api/v1/auth/change-password", headers=h,
                         json={"current_password": mdp, "new_password": "NouveauSecret#P021x"})
    assert change.status_code == 200, change.text
    assert client.get("/api/v1/terrain/incidents", headers=h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).json()["user"]["mot_de_passe_provisoire"] is False


def test_compte_existant_invite_sans_aucun_acces(orgs):
    r = _ajouter("p021_owner_a", f"p021_owner_b{DOMAINE}", role="engineer")
    assert r.status_code == 201, r.text
    assert r.json()["statut"] == "invitation_en_attente"
    assert r.json()["mot_de_passe_temporaire"] is None

    # Même en demandant explicitement l'organisation A, l'invité reste dans B.
    h = _entetes("p021_owner_b", ORG_A)
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me["active_organization"]["id"] == ORG_B
    assert [i["org_id"] for i in me["invitations_en_attente"]] == [ORG_A]
    assert ORG_A not in [m["org_id"] for m in me["memberships"]]
    membres = client.get("/api/v1/organization/collaborators", headers=h).json()
    assert not any(m["email"] == f"p021_admin_a{DOMAINE}" for m in membres)

    # La connexion ne bascule pas non plus dans A.
    connexion = client.post("/api/v1/auth/login", json={"email": f"p021_owner_b{DOMAINE}", "password": MDP})
    assert connexion.status_code == 200 and connexion.json()["organization"]["id"] == ORG_B


def test_acceptation_ouvre_l_acces_avec_le_role_prevu(orgs):
    _ajouter("p021_owner_a", f"p021_owner_b{DOMAINE}", role="engineer")
    rep = client.post(f"/api/v1/organization/invitations/{ORG_A}/accepter", headers=_entetes("p021_owner_b"))
    assert rep.status_code == 200, rep.text
    me = client.get("/api/v1/auth/me", headers=_entetes("p021_owner_b", ORG_A)).json()
    assert me["active_organization"]["id"] == ORG_A
    assert me["active_organization"]["role"] == "engineer"
    assert me["invitations_en_attente"] == []


def test_refus_supprime_l_invitation(orgs):
    _ajouter("p021_owner_a", f"p021_owner_b{DOMAINE}")
    assert client.post(f"/api/v1/organization/invitations/{ORG_A}/refuser",
                       headers=_entetes("p021_owner_b")).status_code == 200
    assert client.post(f"/api/v1/organization/invitations/{ORG_A}/accepter",
                       headers=_entetes("p021_owner_b")).status_code == 404
    membres = client.get("/api/v1/organization/collaborators", headers=_entetes("p021_owner_a")).json()
    assert not any(m["email"] == f"p021_owner_b{DOMAINE}" for m in membres)


def test_on_n_accepte_que_sa_propre_invitation(orgs):
    # Aucune invitation pour p021_admin_a dans B : 404, sans rattachement.
    assert client.post(f"/api/v1/organization/invitations/{ORG_B}/accepter",
                       headers=_entetes("p021_admin_a")).status_code == 404
    assert client.post("/api/v1/organization/invitations/org_inexistante/accepter",
                       headers=_entetes("p021_admin_a")).status_code == 404


def test_role_inconnu_refuse_en_422(orgs):
    assert _ajouter("p021_owner_a", f"inconnu{DOMAINE}", role="dieu").status_code == 422


def test_admin_n_attribue_pas_un_role_superieur_au_sien(orgs):
    assert _ajouter("p021_admin_a", f"escalade{DOMAINE}", role="owner").status_code == 403
    assert _ajouter("p021_admin_a", f"pair{DOMAINE}", role="admin").status_code == 201
    assert _ajouter("p021_owner_a", f"coproprietaire{DOMAINE}", role="owner").status_code == 201


def test_admin_ne_revoque_pas_un_proprietaire(orgs):
    rep = client.delete("/api/v1/organization/collaborators/p021_owner_a", headers=_entetes("p021_admin_a"))
    assert rep.status_code == 403, rep.text


def test_cotes_suspectes_sans_reseau_renvoie_un_etat_vide(orgs):
    """Nouvelle organisation sans réseau : le badge du cockpit ne doit pas recevoir 404."""
    rep = client.get("/api/v1/simulations/cotes-suspectes?statut=a_valider", headers=_entetes("p021_owner_a"))
    assert rep.status_code == 200, rep.text
    assert rep.json()["total"] == 0 and rep.json()["items"] == []

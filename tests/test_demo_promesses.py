"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : G-03 — contre-lecture des promesses de la Version Démo
        (landing.html §essai + docs/01 §5.2-5.3) : plafond 2 000 regards,
        3 projets, 2 comptes, 1 calcul simultané, durée 5 min, essai
        14 jours, filigrane PDF et .inp, inscription gratuite sans
        paiement, audit topologique accessible.
        Un test par promesse testable ; jamais de test vert artificiel.
        Défauts mesurés puis corrigés : filigrane .inp, fin d'essai
        globale, accès mobile exclu de la Démo.
================================================================================
"""

import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from api.core.auth import create_access_token
from api.core.jobs import controler_interruption
from api.core.quotas import (
    check_concurrent_simulations_quota,
    check_members_count_quota,
    check_network_size_quota,
    check_projects_count_quota,
    check_simulations_per_month_quota,
    get_simulation_timeout_seconds,
    get_trial_status,
)
from api.core.watermark import (
    WATERMARK_EVALUATION,
    apply_texte_watermark,
    needs_watermark,
    watermark_label,
)
from api.database import SessionLocal
from api.main import app
from api.models import Job, Membership, Organization, Project, User
from config.settings import settings
from starlette.testclient import TestClient

from tests.test_extraction_pochoir import (  # noqa: F401
    _creer_contexte,
    _creer_gpkg_reseau,
    _h,
    _supprimer_contexte,
    _uid,
)
from tests.test_extraction_pochoir import (
    db as db_pochoir,
)

# ---------------------------------------------------------------------------
# Fixtures et outils
# ---------------------------------------------------------------------------


def _sfx() -> str:
    return uuid.uuid4().hex[:10]


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def org_demo(db):
    """Organisation en essai Démo, nettoyée de toute trace après le test."""
    sfx = _sfx()
    org = Organization(
        id=f"g3o_{sfx}",
        name="Organisation Démo G-03",
        slug=f"g3o-{sfx}",
        billing_plan="demo",
        billing_status="trial",
        created_at=datetime.now(UTC),
    )
    db.add(org)
    db.commit()
    yield org

    db.rollback()
    uids = [
        m.user_id
        for m in db.query(Membership).filter(Membership.org_id == org.id).all()
    ]
    db.query(Job).filter(Job.org_id == org.id).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id == org.id).delete(
        synchronize_session=False
    )
    db.query(Project).filter(Project.org_id == org.id).delete(
        synchronize_session=False
    )
    if uids:
        db.query(User).filter(User.id.in_(uids)).delete(synchronize_session=False)
    db.delete(org)
    db.commit()


def _creer_membre(db, org, suffixe: str) -> User:
    """Crée un utilisateur et son appartenance à l'organisation."""
    uid = f"g3u_{org.id[4:]}_{suffixe}"
    user = User(
        id=uid,
        email=f"{uid}@test.dz",
        password_hash="x",
        full_name=f"Membre {suffixe}",
        email_verified=True,
    )
    db.add(user)
    db.flush()
    db.add(Membership(org_id=org.id, user_id=uid, role="engineer"))
    db.commit()
    return user


def _creer_projet(db, org, suffixe: str) -> Project:
    projet = Project(
        id=f"g3p_{org.id[4:]}_{suffixe}",
        org_id=org.id,
        name=f"Projet Démo {suffixe}",
        slug=f"g3p-{org.id[4:]}-{suffixe}",
        is_archived=False,
        source_gpkg_key="",
    )
    db.add(projet)
    db.commit()
    return projet


# ---------------------------------------------------------------------------
# Promesse 1 — « Réseaux jusqu'à 2 000 regards » (landing.html:161)
# ---------------------------------------------------------------------------


def test_promesse_reseau_plafonne_a_2000_regards(org_demo):
    assert check_network_size_quota(org_demo, 2000) == (True, None)

    autorise, motif = check_network_size_quota(org_demo, 2001)
    assert autorise is False
    assert "2000 regards" in motif
    assert "2001" in motif


# ---------------------------------------------------------------------------
# Promesse 2 — « 3 projets » (docs/01 §5.3, max_projects)
# ---------------------------------------------------------------------------


def test_promesse_trois_projets_maximum(db, org_demo):
    assert check_projects_count_quota(db, org_demo)[0] is True
    _creer_projet(db, org_demo, "1")
    _creer_projet(db, org_demo, "2")
    # 3e projet : encore autorisé (2 < 3)
    assert check_projects_count_quota(db, org_demo)[0] is True
    _creer_projet(db, org_demo, "3")

    autorise, motif = check_projects_count_quota(db, org_demo)
    assert autorise is False
    assert "3/3" in motif


# ---------------------------------------------------------------------------
# Promesse 3 — « Comptes : 2 » (docs/01 §5.2, max_members)
# ---------------------------------------------------------------------------


def test_promesse_deux_comptes_maximum(db, org_demo):
    _creer_membre(db, org_demo, "1")
    assert check_members_count_quota(db, org_demo)[0] is True
    _creer_membre(db, org_demo, "2")

    autorise, motif = check_members_count_quota(db, org_demo)
    assert autorise is False
    assert "2/2" in motif


# ---------------------------------------------------------------------------
# Promesse 4 — « 1 calcul » simultané (docs/01 §5.2-5.3)
# ---------------------------------------------------------------------------


def test_promesse_un_calcul_simultane(db, org_demo):
    assert check_concurrent_simulations_quota(db, org_demo) == (True, None)
    db.add(
        Job(
            id=f"g3j_{org_demo.id[4:]}",
            org_id=org_demo.id,
            job_type="simulation_swmm",
            status="pending",
        )
    )
    db.commit()

    autorise, motif = check_concurrent_simulations_quota(db, org_demo)
    assert autorise is False
    assert "1/1" in motif


# ---------------------------------------------------------------------------
# Promesse 5 — « Simulations SWMM 5.2 d'initiation » bornées à 5 minutes
# ---------------------------------------------------------------------------


def test_promesse_duree_calcul_limitee_a_cinq_minutes(org_demo):
    assert get_simulation_timeout_seconds(org_demo) == 300

    controle = controler_interruption("job_g3_inexistant", timeout_s=0)
    time.sleep(0.02)  # laisse passer au moins un tick de l'horloge monotone
    assert controle() == "timeout"


# ---------------------------------------------------------------------------
# Promesse 6 — « 14 jours » puis fin de l'essai
# ---------------------------------------------------------------------------


def test_promesse_essai_expire_au_quatorzieme_jour(db, org_demo):
    org_demo.created_at = datetime.now(UTC) - timedelta(days=15)
    db.commit()

    statut = get_trial_status(org_demo)
    assert statut["is_trial"] is True
    assert statut["is_expired"] is True
    assert statut["days_remaining"] == 0

    autorise, motif = check_network_size_quota(org_demo, 10)
    assert autorise is False
    assert "14 jours" in motif


def test_promesse_essai_expire_bloque_toutes_les_creations(db, org_demo):
    """À J+15, projets, comptes et simulations sont fermés."""
    org_demo.created_at = datetime.now(UTC) - timedelta(days=15)
    db.commit()

    assert check_projects_count_quota(db, org_demo)[0] is False
    assert check_members_count_quota(db, org_demo)[0] is False
    assert check_simulations_per_month_quota(db, org_demo)[0] is False


# ---------------------------------------------------------------------------
# Promesse 7 — « Rapports PDF : Aperçu » (filigrane d'évaluation)
# Vérification de la décision de filigrane ; la présence du marqueur dans
# les PDF produits est mesurée par tests/test_offre_bet_filigrane.py.
# ---------------------------------------------------------------------------


def test_promesse_rapport_pdf_apercu_filigrane(org_demo):
    assert needs_watermark(org_demo) is True
    assert watermark_label(org_demo) == WATERMARK_EVALUATION

    contenu = apply_texte_watermark("RAPPORT SWMM DE TEST\n", org_demo)
    assert WATERMARK_EVALUATION in contenu


# ---------------------------------------------------------------------------
# Promesse 8 — « Export .inp : Limité » (filigrane sur l'export réseau)
# ---------------------------------------------------------------------------


def test_promesse_export_inp_reseau_filigrane(db_pochoir, tmp_path):  # noqa: F811
    sfx = _uid()
    gpkg = tmp_path / f"reseau_g3_{sfx}.gpkg"
    _creer_gpkg_reseau(gpkg)
    gpkg.with_suffix(".inp").write_text("[TITLE]\nReseau de test\n", encoding="utf-8")
    ctx = _creer_contexte(db_pochoir, gpkg, f"g3{sfx}", billing_plan="demo")
    try:
        r = TestClient(app).get(
            "/api/v1/network/export/inp", headers=_h(ctx["token"])
        )
        assert r.status_code == 200, r.text[:300]
        assert WATERMARK_EVALUATION in r.text
    finally:
        _supprimer_contexte(db_pochoir, ctx)


# ---------------------------------------------------------------------------
# Promesse 9 — « Accès complet à la carte web » (landing.html:162)
# ---------------------------------------------------------------------------


def test_promesse_carte_web_accessible(db, org_demo):
    user = _creer_membre(db, org_demo, "carte")
    token = create_access_token(
        {"sub": user.id, "org_id": org_demo.id, "role": "engineer"}
    )
    client = TestClient(app)
    client.cookies.set("access_token", token)

    r = client.get("/cockpit", follow_redirects=False)
    assert r.status_code == 200, r.text[:300]
    assert "carte" in r.text.lower()


# ---------------------------------------------------------------------------
# Promesse 10 — « Audit topologique & règles de l'art » accessible en Démo
# ---------------------------------------------------------------------------


def test_promesse_audit_topologique_accessible(db, org_demo):
    user = _creer_membre(db, org_demo, "audit")
    _creer_projet(db, org_demo, "audit")
    token = create_access_token(
        {"sub": user.id, "org_id": org_demo.id, "role": "engineer"}
    )

    r = TestClient(app).get(
        "/api/v1/qualite/diagnostic", headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 200, r.text[:300]
    corps = r.json()
    assert {"anomalies_count", "orphelins_count", "anomalies"} <= set(corps)


# ---------------------------------------------------------------------------
# Promesse 11 — « Sans carte bancaire » : l'inscription en mode Démo force
# le plan gratuit, sans passage par une licence ni un bon de commande.
# ---------------------------------------------------------------------------


def test_promesse_inscription_demo_sans_paiement(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "demo")
    sfx = _sfx()
    email = f"g3ins_{sfx}@test.dz"
    client = TestClient(app)

    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "DemoG3Pass2026!",
            "full_name": "Candidat Démo G-03",
            "org_name": f"Org G3 {sfx}",
            "billing_plan": "bet",
            "org_type": "bet",
        },
    )
    assert r.status_code == 201, r.text[:300]
    corps = r.json()
    assert corps["organization"]["billing_plan"] == "demo"
    assert corps["user"]["email_verified"] is True

    # Nettoyage : le projet initial est provisionné par l'inscription.
    cleanup = SessionLocal()
    try:
        oid = corps["organization"]["id"]
        uid = corps["user"]["id"]
        cleanup.query(Job).filter(Job.org_id == oid).delete(synchronize_session=False)
        cleanup.query(Membership).filter(Membership.org_id == oid).delete(
            synchronize_session=False
        )
        cleanup.query(Project).filter(Project.org_id == oid).delete(
            synchronize_session=False
        )
        cleanup.query(User).filter(User.id == uid).delete(synchronize_session=False)
        cleanup.query(Organization).filter(Organization.id == oid).delete(
            synchronize_session=False
        )
        cleanup.commit()
    finally:
        cleanup.close()


# ---------------------------------------------------------------------------
# Promesse 12 — « has_mobile_access : non » : collecte terrain et synchro
# mobile sont masquées (404 strict) pour une organisation Démo.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "methode,chemin",
    [
        ("get", "/api/v1/terrain/inspections"),
        ("get", "/api/v1/sync/delta"),
        ("get", "/api/v1/simulations/bms/ordre-mission-pdf"),
    ],
)
def test_promesse_acces_mobile_exclu_de_la_demo(db, org_demo, methode, chemin):
    user = _creer_membre(db, org_demo, "mobile")
    token = create_access_token(
        {"sub": user.id, "org_id": org_demo.id, "role": "engineer"}
    )
    r = getattr(TestClient(app), methode)(
        chemin, headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 404, r.text[:300]

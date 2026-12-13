"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Objet : Tests P2-22 — politique de conflits des cotes pour POST /sync/push.
         Un écart de cote > seuil (2 m) est rejeté et consigné avec le statut
         `a_valider_bureau` au lieu du Last-Write-Wins aveugle ; les écarts
         <= seuil et les champs non-altimétriques restent appliqués.
================================================================================
"""

import os

os.environ["APP_ENV"] = "test"

import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import (
    AuditLog,
    Canalisation,
    Membership,
    NodeCoteValidation,
    Organization,
    Project,
    Regard,
    User,
)
from api.routes.sync import _SYNC_LIMITER
from fastapi.testclient import TestClient

ORG_ID = "org_sync_conflit"
USER_ID = "user_sync_conflit"
PROJ_ID = "proj_sync_conflit"


@pytest.fixture
def ctx_sync_conflits():
    """Org + ingénieur + projet + regard/conduite rattachés au projet."""
    db = SessionLocal()
    org = Organization(id=ORG_ID, name="Org Sync Conflits", slug="org-sync-conflits",
                       billing_plan="exploitation", billing_status="active")
    user = User(
        id=USER_ID,
        email="eng@sync-conflits.dz",
        password_hash="hash",
        email_verified=True,
    )
    mem = Membership(org_id=org.id, user_id=user.id, role="engineer")
    proj = Project(
        id=PROJ_ID,
        org_id=org.id,
        name="Projet Sync Conflits",
        slug="proj-sync-conflits",
    )
    regard = Regard(
        code="REG_CONFLIT_01",
        org_id=org.id,
        network_id=proj.id,
        profondeur=2.0,
        nom_voie="Rue des Tests",
    )
    conduite = Canalisation(
        fid=77001,
        org_id=org.id,
        network_id=proj.id,
        longueur=30.0,
        diametre=300,
        prof_fe_am=1.50,
        prof_fe_av=1.20,
        id_amont="REG_CONFLIT_01",
        id_aval="REG_CONFLIT_02",
    )
    db.add_all([org, user, mem, proj, regard, conduite])
    db.commit()

    token = create_access_token(
        {"sub": user.id, "email": user.email, "org_id": org.id, "role": "engineer"}
    )
    headers = {"Authorization": f"Bearer {token}"}

    yield {
        "db": db,
        "org": org,
        "proj": proj,
        "user": user,
        "headers": headers,
        "regard_id": regard.id,
        "conduite_fid": "77001",
    }

    db.query(NodeCoteValidation).filter(NodeCoteValidation.project_id == PROJ_ID).delete()
    db.query(AuditLog).filter(AuditLog.org_id == ORG_ID).delete()
    db.query(Regard).filter(Regard.org_id == ORG_ID).delete()
    db.query(Canalisation).filter(Canalisation.org_id == ORG_ID).delete()
    db.delete(mem)
    db.delete(proj)
    db.delete(user)
    db.delete(org)
    db.commit()
    db.close()


def _push(client, headers, changes):
    """POST /sync/push avec reset du rate-limiter (cooldown 5 s)."""
    _SYNC_LIMITER.reset_pour_tests()
    return client.post(
        "/api/v1/sync/push",
        headers=headers,
        json={"device_id": "test_device", "changes": changes},
    )


def _get_regard(db, regard_id):
    # Le push s'exécute dans une session différente : on invalide le cache
    # de la session fixture pour lire l'état réellement commité.
    db.expire_all()
    return db.query(Regard).filter(Regard.id == regard_id).first()


def _get_conduite(db, fid):
    db.expire_all()
    return db.query(Canalisation).filter(Canalisation.fid == fid).first()


def test_push_cote_dans_seuil_acceptee(ctx_sync_conflits):
    """Écart <= seuil (1,4 m < 2 m) : LWW classique, aucune consignation."""
    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "regards",
            "feature_id": "REG_CONFLIT_01",
            "changes": {"profondeur": 3.4},
        }
    ])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["accepted"] == 1
    assert data["rejected"] == 0
    assert not data.get("conflicts")

    db = ctx_sync_conflits["db"]
    assert _get_regard(db, ctx_sync_conflits["regard_id"]).profondeur == 3.4
    assert db.query(NodeCoteValidation).filter(
        NodeCoteValidation.project_id == PROJ_ID
    ).count() == 0


def test_push_cote_hors_seuil_rejetee(ctx_sync_conflits):
    """Écart > seuil (3,5 m > 2 m) : rejet + statut a_valider_bureau + audit."""
    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "regards",
            "feature_id": "REG_CONFLIT_01",
            "changes": {"profondeur": 5.5},
        }
    ])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["accepted"] == 0
    assert data["rejected"] == 1
    assert len(data["conflicts"]) == 1
    conflit = data["conflicts"][0]
    assert conflit["type"] == "conflit_cote"
    assert conflit["champ"] == "profondeur"
    assert conflit["ancienne_valeur"] == 2.0
    assert conflit["nouvelle_valeur"] == 5.5
    assert conflit["statut"] == "a_valider_bureau"

    db = ctx_sync_conflits["db"]
    # La valeur en base n'a PAS été écrasée
    assert _get_regard(db, ctx_sync_conflits["regard_id"]).profondeur == 2.0

    # Registre : statut a_valider_bureau avec les deux valeurs
    rec = db.query(NodeCoteValidation).filter(
        NodeCoteValidation.project_id == PROJ_ID,
        NodeCoteValidation.node_id == "REG_CONFLIT_01",
        NodeCoteValidation.champ == "profondeur",
    ).first()
    assert rec is not None
    assert rec.statut == "a_valider_bureau"
    assert rec.valeur_brute == 5.5
    assert rec.valeur_suggeree == 2.0

    # Audit immuable
    audit = db.query(AuditLog).filter(
        AuditLog.org_id == ORG_ID,
        AuditLog.action == "terrain.sync.cote_conflit",
    ).first()
    assert audit is not None
    assert audit.details["champ"] == "profondeur"
    assert audit.details["ecart_m"] == pytest.approx(3.5)


def test_push_mixte_champ_conflit_et_champ_ok(ctx_sync_conflits):
    """Poussée mixte : le champ non-cote est appliqué, la cote en conflit rejetée."""
    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "regards",
            "feature_id": "REG_CONFLIT_01",
            "changes": {"profondeur": 9.9, "nom_voie": "Nouvelle rue"},
        }
    ])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["accepted"] == 1
    assert data["rejected"] == 0
    assert len(data["conflicts"]) == 1

    db = ctx_sync_conflits["db"]
    regard = _get_regard(db, ctx_sync_conflits["regard_id"])
    assert regard.profondeur == 2.0          # cote rejetée
    assert regard.nom_voie == "Nouvelle rue"  # champ sain appliqué


def test_push_conduite_prof_fe_conflit(ctx_sync_conflits):
    """prof_fe_am avec écart > seuil : rejeté, consigné sur le nœud amont."""
    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "conduites",
            "feature_id": "77001",
            "changes": {"prof_fe_am": 6.0},
        }
    ])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["rejected"] == 1
    assert data["conflicts"][0]["champ"] == "prof_fe_am"
    assert data["conflicts"][0]["statut"] == "a_valider_bureau"

    db = ctx_sync_conflits["db"]
    assert _get_conduite(db, 77001).prof_fe_am == 1.50

    # Le conflit est rattaché au nœud amont de la cote de fil d'eau
    rec = db.query(NodeCoteValidation).filter(
        NodeCoteValidation.project_id == PROJ_ID,
        NodeCoteValidation.node_id == "REG_CONFLIT_01",
        NodeCoteValidation.champ == "prof_fe_am",
    ).first()
    assert rec is not None
    assert rec.statut == "a_valider_bureau"
    assert rec.valeur_brute == 6.0
    assert rec.valeur_suggeree == 1.50


def test_push_conduite_prof_fe_dans_seuil(ctx_sync_conflits):
    """prof_fe_av avec écart <= seuil : appliqué sans conflit."""
    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "conduites",
            "feature_id": "77001",
            "changes": {"prof_fe_av": 2.50},  # écart 1,3 m < 2 m
        }
    ])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["accepted"] == 1
    assert not data.get("conflicts")
    assert _get_conduite(ctx_sync_conflits["db"], 77001).prof_fe_av == 2.50


def test_push_creation_sans_base_pas_de_conflit(ctx_sync_conflits):
    """Création : pas de valeur en base → pas de base de comparaison → accepté."""
    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "create",
            "layer": "regards",
            "feature_id": "REG_NOUVEAU_01",
            "changes": {"code": "REG_NOUVEAU_01", "profondeur": 45.0},
        }
    ])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["accepted"] == 1
    assert not data.get("conflicts")


def test_seuil_exact_accepté(ctx_sync_conflits):
    """Écart exactement égal au seuil (2,0 m) : accepté (règle = strictement >)."""
    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "regards",
            "feature_id": "REG_CONFLIT_01",
            "changes": {"profondeur": 4.0},  # écart = 2,0 m pile
        }
    ])
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["accepted"] == 1
    assert not data.get("conflicts")
    assert _get_regard(ctx_sync_conflits["db"], ctx_sync_conflits["regard_id"]).profondeur == 4.0


# ============================================================
# Résolution feature_id ambiguë (code métier vs PK numérique)
# ============================================================


def _creer_ambiguite_regard(db, org_id, network_id):
    """Crée deux regards rendant str(id_A) à la fois code de B et PK de A."""
    a = Regard(code="REG_AMB_A", org_id=org_id, network_id=network_id,
               nom_voie="A-PK", profondeur=1.0)
    db.add(a)
    db.flush()
    b = Regard(code=str(a.id), org_id=org_id, network_id=network_id,
               nom_voie="B-CODE", profondeur=1.0)
    db.add(b)
    db.commit()
    return a.id, b.id


def test_resolution_regard_code_metier_prioritaire(ctx_sync_conflits):
    """feature_id numérique ambigu sans 'id' dans le payload → le code gagne."""
    db = ctx_sync_conflits["db"]
    id_a, id_b = _creer_ambiguite_regard(db, ORG_ID, PROJ_ID)
    feature_id = str(id_a)  # = code de B ET PK de A

    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "regards",
            "feature_id": feature_id,
            "changes": {"nom_voie": "WIN-CODE"},  # pas de 'id' → terrain
        }
    ])
    assert resp.status_code == 200, resp.text
    assert resp.json()["accepted"] == 1

    db.expire_all()
    assert db.query(Regard).filter(Regard.id == id_b).first().nom_voie == "WIN-CODE"
    assert db.query(Regard).filter(Regard.id == id_a).first().nom_voie == "A-PK"


def test_resolution_regard_echo_delta_par_id_payload(ctx_sync_conflits):
    """Écho /delta : changes['id'] auto-décrit la PK → elle prime sur le code."""
    db = ctx_sync_conflits["db"]
    id_a, id_b = _creer_ambiguite_regard(db, ORG_ID, PROJ_ID)
    feature_id = str(id_a)

    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "regards",
            "feature_id": feature_id,
            # to_dict complet comme émis par /delta : id + code métier
            "changes": {"id": id_a, "code": "REG_AMB_A", "nom_voie": "WIN-PK"},
        }
    ])
    assert resp.status_code == 200, resp.text
    assert resp.json()["accepted"] == 1

    db.expire_all()
    assert db.query(Regard).filter(Regard.id == id_a).first().nom_voie == "WIN-PK"
    assert db.query(Regard).filter(Regard.id == id_b).first().nom_voie == "B-CODE"


def _creer_ambiguite_conduite(db, org_id, network_id):
    """Crée deux conduites rendant str(id_A) à la fois fid de B et PK de A."""
    a = Canalisation(fid=91001, org_id=org_id, network_id=network_id,
                     longueur=10.0, id_amont="N1", id_aval="N2")
    db.add(a)
    db.flush()
    b = Canalisation(fid=a.id, org_id=org_id, network_id=network_id,
                     longueur=20.0, id_amont="N3", id_aval="N4")
    db.add(b)
    db.commit()
    return a.id, b.id


def test_resolution_conduite_fid_prioritaire(ctx_sync_conflits):
    """feature_id ambigu sans 'id' → le fid métier gagne sur la PK."""
    db = ctx_sync_conflits["db"]
    id_a, id_b = _creer_ambiguite_conduite(db, ORG_ID, PROJ_ID)
    feature_id = str(id_a)  # = fid de B ET PK de A

    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "conduites",
            "feature_id": feature_id,
            "changes": {"longueur": 99.0},
        }
    ])
    assert resp.status_code == 200, resp.text
    assert resp.json()["accepted"] == 1

    db.expire_all()
    assert db.query(Canalisation).filter(Canalisation.id == id_b).first().longueur == 99.0
    assert db.query(Canalisation).filter(Canalisation.id == id_a).first().longueur == 10.0


def test_resolution_conduite_echo_delta_par_id_payload(ctx_sync_conflits):
    """Écho /delta conduite : changes['id'] prime → PK résolue."""
    db = ctx_sync_conflits["db"]
    id_a, id_b = _creer_ambiguite_conduite(db, ORG_ID, PROJ_ID)
    feature_id = str(id_a)

    client = TestClient(app)
    resp = _push(client, ctx_sync_conflits["headers"], [
        {
            "type": "update",
            "layer": "conduites",
            "feature_id": feature_id,
            "changes": {"id": id_a, "fid": 91001, "longueur": 88.0},
        }
    ])
    assert resp.status_code == 200, resp.text
    assert resp.json()["accepted"] == 1

    db.expire_all()
    assert db.query(Canalisation).filter(Canalisation.id == id_a).first().longueur == 88.0
    assert db.query(Canalisation).filter(Canalisation.id == id_b).first().longueur == 20.0

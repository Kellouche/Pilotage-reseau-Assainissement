"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : P2-37 — « Seuils du garde-fou » effectifs :
        - verdict de l'Agent 0 recalculé quand un résultat est restauré
          (cache / déduplication) avec une config différente de la courante ;
        - routes GET / PUT / reaudit : RBAC (viewer → 403), stealth 404
          inter-organisations, ré-audit appliquant la config enregistrée.
================================================================================
"""

import json

import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, Simulation, User
from api.services.garde_fou_restauration import (
    MOTIF_RESTAURATION,
    config_verdict_a_jour,
    rafraichir_verdict_garde_fou,
    synchroniser_verdict_restaure,
)
from api.services.garde_fou_service import config_effective
from fastapi.testclient import TestClient
from src.domain.agents_expertise.agent_hydraulicien_garde_fou import (
    AgentHydraulicienGardeFou,
)

ORGS = ["org_gf37_a", "org_gf37_b"]
USERS = ["eng_gf37_a", "view_gf37_a", "eng_gf37_b"]


def _inp(n=12):
    """Cotes distinctes : seul le bilan de masse peut déclencher."""
    lignes = [f"J{i} {50.0 + i} 2.0 0 0 0" for i in range(n)]
    return "[JUNCTIONS]\n" + "\n".join(lignes) + "\n[CONDUITS]\n"


def _resultat(config_brute=None, continuite=3.0):
    """Résultat simulé avec un verdict calculé sous `config_brute`."""
    data = {"inp_content": _inp(), "rpt_content": "", "meta": {},
            "routing_continuity_error_pct": continuite}
    cfg = config_effective(config_brute) if config_brute else None
    gf = AgentHydraulicienGardeFou().analyser(dict(data), config=cfg)
    data["agents_expertise"] = {"controle_modele_hydraulique": gf}
    return data


def _codes(data):
    gf = data["agents_expertise"]["controle_modele_hydraulique"]
    return {a["code"] for a in gf.get("anomalies") or []}


# ---------------------------------------------------------------------------
# Recalcul à la restauration (sans moteur)
# ---------------------------------------------------------------------------

def test_verdict_defauts_a_jour_sans_config_projet():
    data = _resultat(None)
    assert config_verdict_a_jour(
        data["agents_expertise"]["controle_modele_hydraulique"],
        config_effective(None))
    assert rafraichir_verdict_garde_fou(data, None) is False


def test_seuil_resserre_recalcule_le_verdict_restaure():
    """Continuité 3 % : saine au défaut (5 %), anomalie au préréglage strict (2 %)."""
    data = _resultat(None)
    assert "BILAN_MASSE_DEGRADE" not in _codes(data)
    assert rafraichir_verdict_garde_fou(data, {"preset": "strict"}) is True
    assert "BILAN_MASSE_DEGRADE" in _codes(data)
    gf = data["agents_expertise"]["controle_modele_hydraulique"]
    assert gf["audit_automatique"]["motif"] == MOTIF_RESTAURATION
    assert gf["config_garde_fou"]["seuils"]["continuite_pct"] == 2.0
    # Une seconde restauration avec la même config ne recalcule plus.
    assert rafraichir_verdict_garde_fou(data, {"preset": "strict"}) is False


def test_retour_aux_defauts_n_utilise_pas_l_ancienne_config_meta():
    """Config projet effacée : pas de repli sur meta.garde_fou_config périmée."""
    data = _resultat({"preset": "strict"})
    data["meta"]["garde_fou_config"] = {"preset": "strict"}
    assert "BILAN_MASSE_DEGRADE" in _codes(data)
    assert rafraichir_verdict_garde_fou(data, None) is True
    assert "BILAN_MASSE_DEGRADE" not in _codes(data)
    assert data["meta"]["garde_fou_config"] is None


def test_controle_desactive_recalcule_le_verdict():
    data = _resultat({"preset": "strict"})
    assert "BILAN_MASSE_DEGRADE" in _codes(data)
    cfg = {"preset": "strict", "checks_actives": {"BILAN_MASSE_DEGRADE": False}}
    assert rafraichir_verdict_garde_fou(data, cfg) is True
    assert "BILAN_MASSE_DEGRADE" not in _codes(data)


def test_trace_sans_checks_consideree_perimee():
    """Verdict antérieur à P2-37 (trace sans checks_actives) : recalcul unique."""
    data = _resultat({"preset": "strict"})
    gf = data["agents_expertise"]["controle_modele_hydraulique"]
    del gf["config_garde_fou"]["checks_actives"]
    assert not config_verdict_a_jour(gf, config_effective({"preset": "strict"}))


def test_resultat_sans_agents_ignore():
    assert rafraichir_verdict_garde_fou({"meta": {}}, {"preset": "strict"}) is False


# ---------------------------------------------------------------------------
# Routes et persistance
# ---------------------------------------------------------------------------

def _nettoyer(db):
    db.query(Simulation).filter(Simulation.org_id.in_(ORGS)).delete(synchronize_session=False)
    db.query(Membership).filter(Membership.org_id.in_(ORGS)).delete(synchronize_session=False)
    db.query(Project).filter(Project.org_id.in_(ORGS)).delete(synchronize_session=False)
    db.query(User).filter(User.id.in_(USERS)).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id.in_(ORGS)).delete(synchronize_session=False)
    db.commit()


@pytest.fixture
def contexte(tmp_path):
    db = SessionLocal()
    try:
        _nettoyer(db)
        db.add_all([
            Organization(id=o, name=o, slug=o.replace("_", "-"),
                         billing_plan="pro", is_active=True) for o in ORGS])
        db.commit()
        db.add_all([User(id=u, email=f"{u}@example.com", is_active=True,
                         email_verified=True, password_hash="x") for u in USERS])
        db.commit()
        db.add_all([
            Membership(user_id="eng_gf37_a", org_id="org_gf37_a", role="engineer"),
            Membership(user_id="view_gf37_a", org_id="org_gf37_a", role="viewer"),
            Membership(user_id="eng_gf37_b", org_id="org_gf37_b", role="engineer"),
        ])
        proj = Project(id="proj_gf37_a", org_id="org_gf37_a", name="Projet GF37")
        db.add(proj)
        db.commit()
        fichier = tmp_path / "resultat.json"
        fichier.write_text(json.dumps(_resultat(None)), encoding="utf-8")
        sim = Simulation(org_id="org_gf37_a", project_id=proj.id,
                         name="SWMM_gf37", status="completed",
                         results_s3_key=str(fichier.resolve()),
                         summary_kpis={"fiabilite_modele": "SAIN"})
        db.add(sim)
        db.commit()
        jeton = {u: {"Authorization": "Bearer " + create_access_token(
            {"sub": u, "type": "access"})} for u in USERS}
        yield {"jeton": jeton, "fichier": fichier, "sim_id": sim.id,
               "url": f"/api/v1/projets/{proj.id}/garde-fou"}
    finally:
        _nettoyer(db)
        db.close()


def test_routes_rbac_et_stealth_404(contexte):
    client = TestClient(app)
    url, j = contexte["url"], contexte["jeton"]
    assert client.get(url).status_code == 401
    assert client.get(url, headers=j["view_gf37_a"]).status_code == 200
    corps = {"preset": "strict"}
    assert client.put(url, json=corps, headers=j["view_gf37_a"]).status_code == 403
    assert client.post(url + "/reaudit", json={}, headers=j["view_gf37_a"]).status_code == 403
    for meth, u in (("GET", url), ("PUT", url), ("POST", url + "/reaudit")):
        r = client.request(meth, u, json=corps, headers=j["eng_gf37_b"])
        assert r.status_code == 404, (meth, u, r.status_code)


def test_put_puis_reaudit_applique_la_config_enregistree(contexte):
    client = TestClient(app)
    url, h = contexte["url"], contexte["jeton"]["eng_gf37_a"]
    r = client.put(url, json={"preset": "strict"}, headers=h)
    assert r.status_code == 200
    assert r.json()["config_effective"]["seuils"]["continuite_pct"] == 2.0
    lu = client.get(url, headers=h).json()
    assert lu["config_brute"]["preset"] == "strict"

    r = client.post(url + "/reaudit", json={"appliquer": True}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["modifies"] == 1
    data = json.loads(contexte["fichier"].read_text(encoding="utf-8"))
    assert "BILAN_MASSE_DEGRADE" in _codes(data)


def test_restauration_persiste_le_verdict_et_l_historique(contexte):
    db = SessionLocal()
    try:
        proj = db.get(Project, "proj_gf37_a")
        proj.garde_fou_config = {"preset": "strict"}
        db.commit()
        data = json.loads(contexte["fichier"].read_text(encoding="utf-8"))
        assert synchroniser_verdict_restaure(
            db, proj, data, cache_file=contexte["fichier"]) is True
        relu = json.loads(contexte["fichier"].read_text(encoding="utf-8"))
        assert "BILAN_MASSE_DEGRADE" in _codes(relu)
        db.expire_all()
        sim = db.get(Simulation, contexte["sim_id"])
        assert "BILAN_MASSE_DEGRADE" in sim.summary_kpis["audit_garde_fou"]["anomalies"]
        assert sim.summary_kpis["fiabilite_anomalies"] >= 1
        # Déjà à jour : aucune nouvelle écriture.
        assert synchroniser_verdict_restaure(
            db, proj, relu, cache_file=contexte["fichier"]) is False
    finally:
        db.close()

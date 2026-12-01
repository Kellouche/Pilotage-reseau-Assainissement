"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Tests P1-50/51/52 — logs JSON, X-Request-ID, sondes /health /ready
================================================================================
"""

import json
import logging

import pytest


@pytest.fixture
def db():
    from api.database import SessionLocal
    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


# ---------------------------------------------------------------------------
# P1-50 — journalisation structurée JSON
# ---------------------------------------------------------------------------

def test_json_formatter_produit_ligne_exploitable(capfd, monkeypatch):
    """Une ligne JSON par événement avec ts/niveau/contexte requête."""
    monkeypatch.setenv("LOG_FORMAT", "json")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    from api.core.logging_config import configure_logging
    configure_logging(force=True)

    from api.core.request_context import contexte_requete
    logger = logging.getLogger("test.p150")
    with contexte_requete(request_id="req-test-123", org_id="org_x", user_id="user_y"):
        logger.info("evenement de test", extra={"route": "GET /x", "duration_ms": 12.5})

    out = capfd.readouterr().out
    lignes = [l for l in out.splitlines() if l.strip().startswith("{")]
    assert lignes, f"aucune ligne JSON émise : {out[:500]}"
    payload = json.loads(lignes[-1])
    assert payload["level"] == "INFO"
    assert payload["msg"] == "evenement de test"
    assert payload["request_id"] == "req-test-123"
    assert payload["org_id"] == "org_x"
    assert payload["user_id"] == "user_y"
    assert payload["route"] == "GET /x"
    assert payload["duration_ms"] == 12.5
    assert "ts" in payload


def test_mailer_ne_jamais_logger_code_ni_email(caplog):
    """P1-50 — le code d'activation et l'email ne fuient pas dans les logs."""
    from api.core.mailer import send_activation_email

    email = "quelqun@exemple-secret.dz"
    code = "482913"
    with caplog.at_level(logging.DEBUG):
        assert send_activation_email(email, code, "Test") is True
    texte = caplog.text
    assert code not in texte
    assert email not in texte
    assert "exemple-secret" not in texte


# ---------------------------------------------------------------------------
# P1-51 — X-Request-ID propagé / généré
# ---------------------------------------------------------------------------

def test_request_id_echo_et_generation():
    """Le middleware reprend l'en-tête client ou en génère un ; réponse cohérente."""
    from api.main import app
    from starlette.testclient import TestClient

    client = TestClient(app)
    r = client.get("/health", headers={"X-Request-ID": "req-client-42"})
    assert r.status_code == 200
    assert r.headers.get("x-request-id") == "req-client-42"

    r2 = client.get("/health")
    rid = r2.headers.get("x-request-id")
    assert rid and rid != "-" and len(rid) <= 64


# ---------------------------------------------------------------------------
# P1-52 — sondes /health /ready
# ---------------------------------------------------------------------------

def test_health_check(db):
    from api.main import health_check
    res = health_check(db=db)
    assert res["api"] == "ok"
    assert res["status"] in ("healthy", "degraded")


def test_ready_check_structure(db):
    """/ready retourne les 4 sondes ; base OK en test → jamais unhealthy."""
    from api.main import ready_check
    res = ready_check(db=db)
    assert res["status"] in ("healthy", "degraded")
    for cle in ("database", "redis", "storage", "celery_workers"):
        assert cle in res["checks"]
    assert res["checks"]["database"]["status"] == "ok"


def test_ready_unhealthy_si_db_ko(db, monkeypatch):
    """Base injoignable → status unhealthy (503 au niveau route, dict ici)."""
    class _SessionCasse:
        def execute(self, *a, **k):
            raise RuntimeError("db down")
    import api.main as main_module
    from fastapi import HTTPException
    from fastapi.responses import JSONResponse

    # Simule l'échec DB : ready_check lève via Depends(get_db) — on teste le
    # chemin en appelant avec une session cassée
    res = main_module.ready_check(db=_SessionCasse())
    assert isinstance(res, JSONResponse)
    assert res.status_code == 503

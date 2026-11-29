# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-01/P0-02/P0-03 — secret JWT sans défaut codé en dur,
        cookies Secure/SameSite pilotés par APP_ENV, CORS en liste blanche.
================================================================================
"""

import importlib

import pytest


# ---------------------------------------------------------------------------
# P0-01 — Secret JWT
# ---------------------------------------------------------------------------

def _recharger_auth(monkeypatch, env):
    """Recharge api.core.auth avec un environnement contrôlé."""
    for k in ("JWT_SECRET_KEY", "APP_ENV"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import api.core.auth as auth
    return importlib.reload(auth)


@pytest.fixture
def auth_authentic(monkeypatch):
    """Garantie : le module auth est rechargé avec l'environnement réel en sortie."""
    yield
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    import api.core.auth as auth
    importlib.reload(auth)


def test_jwt_secret_ephemere_hors_production(monkeypatch, auth_authentic):
    """Sans JWT_SECRET_KEY hors production : secret éphémère >= 32 car., tokens valides."""
    auth = _recharger_auth(monkeypatch, {"APP_ENV": "development"})
    assert len(auth.JWT_SECRET_KEY) >= 32
    token = auth.create_access_token({"sub": "test", "org_id": "o1"})
    payload = auth.decode_token(token)
    assert payload["sub"] == "test"


def test_jwt_secret_absent_en_production_refuse(monkeypatch, auth_authentic):
    """APP_ENV=production sans JWT_SECRET_KEY -> RuntimeError au chargement."""
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        _recharger_auth(monkeypatch, {"APP_ENV": "production"})


def test_jwt_secret_trop_court_refuse(monkeypatch, auth_authentic):
    """JWT_SECRET_KEY < 32 caractères -> RuntimeError quel que soit l'env."""
    with pytest.raises(RuntimeError, match="32"):
        _recharger_auth(monkeypatch, {
            "APP_ENV": "development",
            "JWT_SECRET_KEY": "trop-court",
        })


def test_jwt_secret_valide_utilise(monkeypatch, auth_authentic):
    """JWT_SECRET_KEY >= 32 caractères -> utilisée telle quelle."""
    secret = "s" * 48
    auth = _recharger_auth(monkeypatch, {
        "APP_ENV": "production",
        "JWT_SECRET_KEY": secret,
    })
    assert auth.JWT_SECRET_KEY == secret


# ---------------------------------------------------------------------------
# P0-02 — Cookies sécurisés
# ---------------------------------------------------------------------------

def test_cookies_secure_en_production(monkeypatch):
    from api.routes.auth import _parametres_cookies
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("COOKIE_SAMESITE", raising=False)
    secure, samesite = _parametres_cookies()
    assert secure is True and samesite == "lax"


def test_cookies_non_secure_en_dev(monkeypatch):
    from api.routes.auth import _parametres_cookies
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("COOKIE_SAMESITE", raising=False)
    secure, samesite = _parametres_cookies()
    assert secure is False and samesite == "lax"


def test_cookies_samesite_none_impose_secure(monkeypatch):
    from api.routes.auth import _parametres_cookies
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("COOKIE_SAMESITE", "none")
    secure, samesite = _parametres_cookies()
    assert secure is True and samesite == "none"


def test_cookies_samesite_invalide_retombe_sur_lax(monkeypatch):
    from api.routes.auth import _parametres_cookies
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("COOKIE_SAMESITE", "bidon")
    secure, samesite = _parametres_cookies()
    assert samesite == "lax"


# ---------------------------------------------------------------------------
# P0-03 — CORS liste blanche
# ---------------------------------------------------------------------------

def test_cors_origine_non_listee_sans_acao():
    """Une origine absente de la liste blanche ne reçoit pas d'ACAO."""
    from fastapi.testclient import TestClient
    from api.main import app
    client = TestClient(app)
    resp = client.get("/health", headers={"Origin": "http://origine-inconnue.example"})
    assert "access-control-allow-origin" not in resp.headers


def test_cors_origine_whitelist_avec_acoes():
    """Une origine de la liste blanche reçoit l'ACAO écho."""
    from fastapi.testclient import TestClient
    from api.main import app
    client = TestClient(app)
    resp = client.get("/health", headers={"Origin": "http://localhost:5002"})
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5002"

# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-06 — protection CSRF : requête mutante authentifiée par
        cookie sans X-CSRF-Token → 403 ; token conforme → passe ; Bearer
        exempté ; GET non concerné.
================================================================================
"""

import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


URL = "/api/v1/network/reset"  # POST mutant hors /auth/ (exempté)


def test_post_cookie_sans_csrf_refuse(client):
    """CA : POST avec cookie de session mais sans jeton CSRF → 403."""
    r = client.post(URL, cookies={"access_token": "nimporte.quoi"})
    assert r.status_code == 403
    assert "CSRF" in r.json()["detail"]


def test_post_cookie_avec_mauvais_csrf_refuse(client):
    r = client.post(
        URL,
        cookies={"access_token": "x", "csrf_token": "bon-jeton"},
        headers={"X-CSRF-Token": "mauvais-jeton"},
    )
    assert r.status_code == 403


def test_post_cookie_avec_csrf_passe_le_middleware(client):
    """Token conforme → le middleware laisse passer (l'auth rejette ensuite
    le jeton bidon en 401 — ce qui prouve que le 403 CSRF n'est plus là)."""
    r = client.post(
        URL,
        cookies={"access_token": "x", "csrf_token": "bon-jeton"},
        headers={"X-CSRF-Token": "bon-jeton"},
    )
    assert r.status_code != 403


def test_post_bearer_exempt(client):
    """Appel Bearer (mobile/API) : pas de contrôle CSRF même avec cookie."""
    r = client.post(
        URL,
        cookies={"access_token": "cookie-perime", "csrf_token": "abc"},
        headers={"Authorization": "Bearer token.invalide"},
    )
    assert r.status_code != 403


def test_post_auth_endpoints_exempts(client):
    """Les endpoints /auth/ (login, logout…) sont exemptés : ils établissent
    ou gèrent la session — un cookie périmé ne doit pas bloquer la login."""
    r = client.post("/api/v1/auth/logout", cookies={"access_token": "x"})
    assert r.status_code != 403


def test_get_non_concerne(client):
    """Les méthodes sûres ne sont pas soumises au contrôle CSRF."""
    r = client.get("/api/v1/auth/me", cookies={"access_token": "x"})
    assert r.status_code != 403


def test_post_sans_cookie_session_non_concerne(client):
    """Sans cookie access_token (ex. login, register), pas de contrôle."""
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "x@x.dz", "password": "y"},
    )
    assert r.status_code != 403

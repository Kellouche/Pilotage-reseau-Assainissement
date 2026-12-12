"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : Cookies de session (access, refresh, CSRF double-submit) — paramètres
        Secure/SameSite (P0-02, P0-06). Extrait de api/routes/auth.py
        (limite de 600 lignes).
================================================================================
"""

import secrets
from typing import Optional, Tuple

from config.settings import env
from fastapi import Response

from api.core.auth import REFRESH_TOKEN_EXPIRE_DAYS


def _parametres_cookies() -> Tuple[bool, str]:
    """(secure, samesite) — P0-02 : Secure en production, SameSite configurable.

    SameSite=None impose Secure=True (exigence navigateur).
    """
    prod = env("APP_ENV", "development").strip().lower() == "production"
    samesite = env("COOKIE_SAMESITE", "lax").strip().lower()
    if samesite not in ("lax", "strict", "none"):
        samesite = "lax"
    secure = prod or samesite == "none"
    return secure, samesite


def _set_auth_cookies(response: Response, access_token: str, refresh_token: Optional[str] = None):
    """Injecte les cookies de session sécurisés (valides 7 jours)."""
    secure, samesite = _parametres_cookies()
    cookie_max_age = REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600
    response.set_cookie(
        key="access_token",
        value=access_token,
        max_age=cookie_max_age,
        httponly=False,  # Permet la synchronisation avec le JavaScript client
        samesite=samesite,
        secure=secure,
        path="/"
    )
    if refresh_token:
        response.set_cookie(
            key="refresh_token",
            value=refresh_token,
            max_age=cookie_max_age,
            httponly=True,
            samesite=samesite,
            secure=secure,
            path="/"
        )
    # P0-06 — jeton CSRF double-submit : lisible par le JS (httponly=False),
    # renvoyé dans l'en-tête X-CSRF-Token des requêtes mutantes.
    response.set_cookie(
        key="csrf_token",
        value=secrets.token_urlsafe(32),
        max_age=cookie_max_age,
        httponly=False,
        samesite=samesite,
        secure=secure,
        path="/"
    )


def _clear_auth_cookies(response: Response):
    """Supprime les cookies de session."""
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/")
    response.delete_cookie(key="csrf_token", path="/")

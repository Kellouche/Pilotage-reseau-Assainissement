"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Tests P1-54 — suivi d'erreurs externe : filtrage des données
        sensibles et initialisation conditionnée à SENTRY_DSN
================================================================================
"""

import pytest

# ---------------------------------------------------------------------------
# Filtrage avant envoi — aucune donnée sensible ne doit partir
# ---------------------------------------------------------------------------

def _evenement_test():
    return {
        "request": {
            "url": "https://app.example/api/v1/auth/login?next=/cockpit&token=abc123secret",
            "headers": {
                "Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.sig",
                "Cookie": "access_token=tok123; csrf_token=csrf456",
                "X-CSRF-Token": "csrf456",
                "Content-Type": "application/json",
            },
            "cookies": {"access_token": "tok123"},
            "data": {"email": "user@exemple.dz", "password": "s3cret!", "code": "123456"},
        },
        "user": {"id": "u1", "email": "user@exemple.dz"},
        "extra": {"api_key": "AKIASECRETKEY123", "note": "appel user@exemple.dz"},
        "message": "Échec login pour user@exemple.dz bearer abcdef123456",
        "logentry": {"formatted": "mot de passe=supersecret dans le log"},
    }


def test_filtre_masque_tous_les_secrets():
    from api.core.error_tracking import avant_envoi_evenement
    ev = avant_envoi_evenement(_evenement_test())
    assert ev is not None
    import json
    blob = json.dumps(ev)
    for fuite in ("tok123", "csrf456", "s3cret", "123456", "user@exemple.dz",
                  "AKIASECRETKEY123", "eyJhbGciOiJIUzI1NiJ9", "supersecret",
                  "abc123secret", "abcdef123456"):
        assert fuite not in blob, f"fuite: {fuite}"
    # Le contexte non sensible est préservé
    assert ev["user"]["id"] == "u1"
    assert ev["request"]["headers"]["Content-Type"] == "application/json"
    assert "/api/v1/auth/login" in ev["request"]["url"]


def test_filtre_parametres_url_sensibles():
    from api.core.error_tracking import _filtrer_url
    url = _filtrer_url("/api/v1/x?projet=42&token=sekret&ok=1")
    assert "token=" not in url.split("token=")[0] or "sekret" not in url
    assert "sekret" not in url and "projet=42" in url and "ok=1" in url


def test_filtre_evenement_invalide_abandonne():
    """Un événement qui fait échouer le filtrage n'est jamais envoyé."""
    from api.core import error_tracking as et
    class _Cassé(dict):
        def get(self, *a, **k):
            raise RuntimeError("boom")
    assert et.avant_envoi_evenement(_Cassé()) is None


# ---------------------------------------------------------------------------
# Initialisation — strictement conditionnée à SENTRY_DSN
# ---------------------------------------------------------------------------

def test_init_sans_dsn_est_noop(monkeypatch):
    from api.core.error_tracking import initialiser_suivi_erreurs
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert initialiser_suivi_erreurs() is False


def test_init_avec_dsn_active_sentry(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://cle@o0.ingest.sentry.io/0")
    from api.core.error_tracking import initialiser_suivi_erreurs
    # sentry-sdk installé : init réel, retourne True
    assert initialiser_suivi_erreurs() is True
    import sentry_sdk
    assert sentry_sdk.is_initialized()

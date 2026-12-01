"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Suivi d'erreurs externe optionnel (P1-54) — Sentry ou équivalent.
        Initialisation strictement conditionnée à SENTRY_DSN ; filtrage
        systématique des données sensibles (jetons, cookies, mots de passe,
        e-mails, codes d'activation) avant tout envoi.
================================================================================
"""

import logging
import os
import re

logger = logging.getLogger(__name__)

# En-têtes / champs jamais transmis, quelle que soit la casse.
_CHAMPS_SENSIBLES = {
    "authorization", "proxy-authorization", "cookie", "set-cookie",
    "x-csrf-token", "x-api-key", "x-auth-token", "x-access-token",
    "access_token", "refresh_token", "csrf_token", "api_key", "password",
    "passwd", "secret", "token", "code", "activation_code", "session",
}

# Paramètres de requête contenant un secret.
_PARAMS_SENSIBLES = _CHAMPS_SENSIBLES | {
    "key", "apikey", "auth", "signature", "sig", "otp", "pin",
}

_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_BEARER = re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}")
_RE_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}")
_RE_CLE_API = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|passwd|mot de passe|passe)"
    r"[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9._~+/=-]{8,}")
_RE_CODE_ACTIVATION = re.compile(r"(?i)\bcode d'activ\w*\s*[:=]?\s*\d{4,8}\b")

_MASQUE = "[masqué]"


_CHAMPS_SENSIBLES_NORM = {c.replace("-", "_") for c in _CHAMPS_SENSIBLES}


def _est_sensible(cle: str) -> bool:
    return str(cle).lower().replace("-", "_") in _CHAMPS_SENSIBLES_NORM


def _nettoyer_texte(texte):
    """Masque e-mails, jetons Bearer/JWT, clés et codes dans une chaîne."""
    if not isinstance(texte, str):
        return texte
    t = _RE_EMAIL.sub(_MASQUE, texte)
    t = _RE_JWT.sub(_MASQUE, t)
    t = _RE_BEARER.sub("Bearer " + _MASQUE, t)
    t = _RE_CLE_API.sub(lambda m: m.group(1) + "=" + _MASQUE, t)
    t = _RE_CODE_ACTIVATION.sub("code d'activation " + _MASQUE, t)
    return t


def _nettoyer_mapping(d):
    """Nettoie récursivement dict/listes : clés sensibles → masquées."""
    if isinstance(d, dict):
        return {
            k: (_MASQUE if _est_sensible(str(k)) else _nettoyer_mapping(v))
            for k, v in d.items()
        }
    if isinstance(d, list | tuple):
        return [_nettoyer_mapping(v) for v in d]
    return _nettoyer_texte(d)


def _filtrer_url(url):
    """Masque les paramètres de requête sensibles dans une URL."""
    if not isinstance(url, str) or "?" not in url:
        return url
    base, query = url.split("?", 1)
    parts = []
    for segment in query.split("&"):
        nom = segment.split("=", 1)[0]
        try:
            from urllib.parse import unquote_plus
            nom_dec = unquote_plus(nom).lower()
        except Exception:
            nom_dec = nom.lower()
        parts.append(segment.split("=", 1)[0] + "=" + _MASQUE
                     if (nom_dec.replace("-", "_") in
                         {p.replace("-", "_") for p in _PARAMS_SENSIBLES})
                     and "=" in segment
                     else segment)
    return base + "?" + "&".join(parts)


def avant_envoi_evenement(evenement, _hint=None):
    """
    `before_send` Sentry : assainit la charge utile. Retourne l'événement
    nettoyé, ou None pour les événements volontairement abandonnés.
    """
    try:
        # Requête HTTP : en-têtes, cookies, URL
        req = evenement.get("request") or {}
        if req.get("headers"):
            req["headers"] = _nettoyer_mapping(req["headers"])
        if req.get("cookies"):
            req["cookies"] = _MASQUE
        if req.get("url"):
            req["url"] = _filtrer_url(req["url"])
        if req.get("query_string"):
            req["query_string"] = _filtrer_url("?" + str(req["query_string"]))[1:]
        if req.get("data"):
            req["data"] = _nettoyer_mapping(req["data"])

        # Exceptions / messages
        for valeur in (evenement.get("logentry"), evenement.get("message")):
            if isinstance(valeur, dict) and "formatted" in valeur:
                valeur["formatted"] = _nettoyer_texte(valeur["formatted"])
        if isinstance(evenement.get("message"), str):
            evenement["message"] = _nettoyer_texte(evenement["message"])

        # Contexte utilisateur : garder l'id, masquer l'email
        user = evenement.get("user") or {}
        if isinstance(user, dict) and user.get("email"):
            user["email"] = _MASQUE

        # Extras arbitraires
        if evenement.get("extra"):
            evenement["extra"] = _nettoyer_mapping(evenement["extra"])
        if evenement.get("contexts"):
            evenement["contexts"] = _nettoyer_mapping(evenement["contexts"])
        if evenement.get("breadcrumbs"):
            evenement["breadcrumbs"] = _nettoyer_mapping(evenement["breadcrumbs"])
    except Exception:
        # En cas de doute sur le filtrage, on préfère ne rien envoyer.
        logger.warning("Filtrage Sentry impossible — événement abandonné")
        return None
    return evenement


def _dsn() -> str:
    return (os.environ.get("SENTRY_DSN") or "").strip()


def _options_communes():
    return {
        "dsn": _dsn(),
        "environment": os.environ.get("APP_ENV", "development"),
        "send_default_pii": False,
        "before_send": avant_envoi_evenement,
        # Erreurs métier attendues — pas d'alerte externe
        "ignore_errors": [
            KeyboardInterrupt, SystemExit,
        ],
    }


def initialiser_suivi_erreurs() -> bool:
    """
    P1-54 — processus web : initialise Sentry si SENTRY_DSN est défini.
    Retourne True si le suivi est actif. Sans DSN ou sans SDK : no-op.
    """
    if not _dsn():
        return False
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN défini mais sentry-sdk absent — pip install sentry-sdk")
        return False
    try:
        sentry_sdk.init(**_options_communes())
        logger.info("Suivi d'erreurs externe activé (Sentry, DSN configuré)")
        return True
    except Exception as exc:
        logger.error("Initialisation Sentry impossible : %s", exc)
        return False


def initialiser_suivi_erreurs_worker() -> bool:
    """
    P1-54 — processus worker Celery : même initialisation + intégration
    Celery automatique de sentry-sdk (activée dès que celery est importé).
    """
    if not _dsn():
        return False
    try:
        import sentry_sdk  # noqa: F401
        from workers.celery_app import celery_app  # noqa: F401
    except ImportError:
        logger.warning("SENTRY_DSN défini mais sentry-sdk/celery absent")
        return False
    return initialiser_suivi_erreurs()

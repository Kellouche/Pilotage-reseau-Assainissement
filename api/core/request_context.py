"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Contexte de requête propagé par contextvars (request_id, org_id, user_id)

P1-51 — la valeur est posée par le middleware HTTP (en-tête X-Request-ID
reçu ou généré) et lue par le formateur de logs JSON ; côté worker Celery,
les signaux before_task_publish / task_prerun la relaient dans les en-têtes
de message pour corrélation inter-processus.
================================================================================
"""

import contextvars
import uuid
from contextlib import contextmanager
from typing import Iterator, Optional

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-")
org_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "org_id", default="-")
user_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "user_id", default="-")

_REQUEST_ID_HEADER = "X-Request-ID"


def nouveau_request_id() -> str:
    return uuid.uuid4().hex


def request_id_courant() -> str:
    return request_id_ctx.get()


@contextmanager
def contexte_requete(
    request_id: Optional[str] = None,
    org_id: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Iterator[str]:
    """Pose le contexte pour la durée du bloc ; retourne le request_id retenu."""
    rid = (request_id or "").strip() or nouveau_request_id()
    # Borne la taille et le jeu de caractères (anti-injection dans les logs)
    rid = "".join(c for c in rid if c.isalnum() or c in "-_")[:64] or nouveau_request_id()
    tokens = [
        request_id_ctx.set(rid),
        org_id_ctx.set(str(org_id) if org_id else "-"),
        user_id_ctx.set(str(user_id) if user_id else "-"),
    ]
    try:
        yield rid
    finally:
        for var, token in zip(
                (request_id_ctx, org_id_ctx, user_id_ctx), tokens, strict=False):
            var.reset(token)


def request_id_depuis_headers(headers) -> Optional[str]:
    """Extrait X-Request-ID d'un mapping d'en-têtes (ou None)."""
    try:
        return headers.get(_REQUEST_ID_HEADER) or headers.get(_REQUEST_ID_HEADER.lower())
    except Exception:
        return None

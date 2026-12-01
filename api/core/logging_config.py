"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Journalisation structurée JSON + filtre contexte requête (P1-50/P1-51)

- `JsonFormatter` : une ligne JSON par événement (ts UTC ISO, niveau, logger,
  message, request_id/org_id/user_id issus du contexte, extras `route` et
  `duration_ms` quand présents).
- `configure_logging()` : branché au démarrage de run_api.py / workers ;
  `LOG_FORMAT=json|text` (défaut : json en production, text sinon),
  `LOG_LEVEL` (défaut INFO).
- `ContexteLogFilter` : injecte request_id/org_id/user_id dans chaque record.
================================================================================
"""

import json
import logging
import os
import sys
from datetime import UTC, datetime
from typing import Any, Dict

from api.core.request_context import org_id_ctx, request_id_ctx, user_id_ctx


class ContexteLogFilter(logging.Filter):
    """Injecte le contexte de requête (contextvars) dans chaque LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        record.org_id = org_id_ctx.get()
        record.user_id = user_id_ctx.get()
        return True


class JsonFormatter(logging.Formatter):
    """Formate chaque enregistrement en une ligne JSON exploitable."""

    _CHAMPS = ("request_id", "org_id", "user_id", "route", "duration_ms",
               "job_id", "simulation_id")

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC)
            .isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        for champ in self._CHAMPS:
            valeur = getattr(record, champ, None)
            if valeur not in (None, "-"):
                payload[champ] = valeur
        return json.dumps(payload, ensure_ascii=False, default=str)


def _niveau() -> int:
    brut = (os.environ.get("LOG_LEVEL") or "INFO").upper()
    return getattr(logging, brut, logging.INFO)


def configure_logging(force: bool = False) -> None:
    """
    Configure le logging racine. Idempotent : sans `force`, ne refait rien si
    des handlers existent déjà (imports multiples en tests).
    """
    racine = logging.getLogger()
    if racine.handlers and not force:
        return
    for h in list(racine.handlers):
        racine.removeHandler(h)

    handler = logging.StreamHandler(sys.stdout)
    fmt = (os.environ.get("LOG_FORMAT") or "").lower()
    if not fmt:
        fmt = "json" if (os.environ.get("APP_ENV") or "").lower() == "production" else "text"
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(name)s %(message)s"))
    handler.addFilter(ContexteLogFilter())
    racine.addHandler(handler)
    racine.setLevel(_niveau())

    # Les bibliothèques verbeuses sont ramenées à WARNING
    for nom in ("uvicorn.access", "httpx", "urllib3", "boto3", "botocore"):
        logging.getLogger(nom).setLevel(logging.WARNING)

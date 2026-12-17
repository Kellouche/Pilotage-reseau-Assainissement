"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-12-10
Objet : Métriques Prometheus (LOT P1-53) — instrumentation HTTP, sondes
        métier (jobs, simulations par plan) et état Celery collectés à la
        volée. Source unique = base de données + inspect Celery : les
        métriques restent correctes quel que soit le processus qui a
        produit le travail (web, worker, eager).
================================================================================
"""

import logging
from typing import Iterable, Tuple

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily

logger = logging.getLogger(__name__)

registry = CollectorRegistry(auto_describe=True)

# --- HTTP (processus API) -------------------------------------------------
HTTP_REQUESTS = Counter(
    "drainpilot_http_requests_total",
    "Requêtes HTTP par méthode, route et code de statut.",
    ["method", "route", "status"],
    registry=registry,
)
HTTP_DURATION = Histogram(
    "drainpilot_http_request_duration_seconds",
    "Durée des requêtes HTTP par méthode et route.",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 300),
    registry=registry,
)
HTTP_IN_FLIGHT = Gauge(
    "drainpilot_http_requests_in_flight",
    "Requêtes HTTP en cours de traitement.",
    registry=registry,
)


def route_label(path: str) -> str:
    """Normalise un chemin en gabarit de route pour les labels (anti-cardinalité)."""
    if path == "/metrics":
        return "/metrics"
    if not path.startswith("/api/"):
        return "html"
    # /api/v1/<section>/... -> /api/v1/<section>/{id}
    parties = [p for p in path.split("/") if p]
    if len(parties) > 3 and parties[0] == "api" and parties[1] == "v1":
        return "/" + "/".join(parties[:3]) + "/{id}"
    return path


def observer_requete(method: str, route: str, status: int, duree_s: float) -> None:
    """Enregistre une requête terminée (appelé par le middleware)."""
    try:
        HTTP_REQUESTS.labels(method=method, route=route, status=str(status)).inc()
        HTTP_DURATION.labels(method=method, route=route).observe(duree_s)
    except Exception:
        pass


# --- Collecteurs métier (scrape-time, DB = source unique) ------------------
def _collecte_jobs() -> Iterable[Tuple[str, str, int]]:
    """(job_type, status) -> nombre de jobs, tous statuts confondus."""
    from sqlalchemy import func, select

    from api.database import SessionLocal
    from api.models import Job

    db = SessionLocal()
    try:
        rows = db.execute(
            select(Job.job_type, Job.status, func.count())
            .group_by(Job.job_type, Job.status)
        ).all()
        return [(jt, st, n) for jt, st, n in rows]
    finally:
        db.close()


def _collecte_simulations() -> list:
    """(plan, status) -> nombre de simulations."""
    from sqlalchemy import func, select

    from api.database import SessionLocal
    from api.models import Organization, Simulation

    db = SessionLocal()
    try:
        rows = db.execute(
            select(Organization.billing_plan, Simulation.status, func.count())
            .join(Organization, Simulation.org_id == Organization.id)
            .group_by(Organization.billing_plan, Simulation.status)
        ).all()
        return [(plan or "inconnu", st, n) for plan, st, n in rows]
    finally:
        db.close()


def _collecte_durees_simulations() -> list:
    """(plan,) -> (moyenne, count) de execution_time_seconds des sims terminées."""
    from sqlalchemy import func, select

    from api.database import SessionLocal
    from api.models import Organization, Simulation

    db = SessionLocal()
    try:
        rows = db.execute(
            select(Organization.billing_plan,
                   func.avg(Simulation.execution_time_seconds),
                   func.count())
            .join(Organization, Simulation.org_id == Organization.id)
            .where(Simulation.status == "completed")
            .group_by(Organization.billing_plan)
        ).all()
        return [(plan or "inconnu", float(moy or 0.0), int(n))
                for plan, moy, n in rows]
    finally:
        db.close()


def _collecte_celery() -> dict:
    """État Celery via inspect() — dégradé silencieusement si broker absent."""
    etat = {"workers": 0, "active": 0, "reserved": 0, "scheduled": 0}
    try:
        from workers.celery_app import celery_app
        inspect = celery_app.control.inspect(timeout=1.0)
        stats = inspect.stats() or {}
        etat["workers"] = len(stats)
        for s in (inspect.active() or {}).values():
            etat["active"] += len(s or [])
        for s in (inspect.reserved() or {}).values():
            etat["reserved"] += len(s or [])
        for s in (inspect.scheduled() or {}).values():
            etat["scheduled"] += len(s or [])
    except Exception as e:
        logger.debug("Collecte Celery indisponible : %s", e)
    return etat


class MetriquesMetierCollector:
    """Collecteur Prometheus : métriques métier lues en base + Celery."""

    def collect(self):
        jobs = GaugeMetricFamily(
            "drainpilot_jobs",
            "Jobs par type et statut (instantané base).",
            labels=["job_type", "status"],
        )
        try:
            for jt, st, n in _collecte_jobs():
                jobs.add_metric([jt, st], n)
        except Exception as e:
            logger.warning("Collecte jobs impossible : %s", e)
        yield jobs

        sims = GaugeMetricFamily(
            "drainpilot_simulations_total",
            "Simulations par plan et statut (instantané base).",
            labels=["plan", "status"],
        )
        try:
            for plan, st, n in _collecte_simulations():
                sims.add_metric([plan, st], n)
        except Exception as e:
            logger.warning("Collecte simulations impossible : %s", e)
        yield sims

        durees = GaugeMetricFamily(
            "drainpilot_simulation_duration_seconds",
            "Durée moyenne d'exécution SWMM par plan (secondes).",
            labels=["plan"],
        )
        try:
            for plan, moy, _n in _collecte_durees_simulations():
                durees.add_metric([plan], moy)
        except Exception as e:
            logger.warning("Collecte durées impossible : %s", e)
        yield durees

        celery = GaugeMetricFamily(
            "drainpilot_celery_tasks",
            "Tâches Celery par état (workers, active, reserved, scheduled).",
            labels=["state"],
        )
        etat = _collecte_celery()
        for cle in ("active", "reserved", "scheduled"):
            celery.add_metric([cle], etat[cle])
        yield celery

        workers = GaugeMetricFamily(
            "drainpilot_celery_workers",
            "Workers Celery joignables.",
        )
        workers.add_metric([], etat["workers"])
        yield workers


registry.register(MetriquesMetierCollector())


def contenu_metriques() -> Tuple[bytes, str]:
    """Sortie /metrics : (corps, content-type)."""
    return generate_latest(registry), CONTENT_TYPE_LATEST


def client_autorise_metriques(host: str | None,
                              authorization: str | None) -> bool:
    """
    P1-53 — /metrics : réseau interne (loopback/IP privées) OU jeton
    METRICS_TOKEN (Bearer). Sinon refus — stealth 404 côté route.
    """
    import ipaddress
    import secrets

    from config.settings import env

    # request.client.host ne porte jamais de port ; on tolère néanmoins
    # "hote:port" (IPv4/nom) et "[ipv6]:port" sans casser les IPv6 nues.
    h = (host or "").strip()
    if h.startswith("["):
        h = h[1:].split("]", 1)[0]
    elif h.count(":") == 1:
        h = h.rsplit(":", 1)[0]
    h = h.lower()
    try:
        ip = ipaddress.ip_address(h) if h else None
        if ip is not None and (ip.is_loopback or ip.is_private):
            return True
    except ValueError:
        pass
    token_attendu = env("METRICS_TOKEN", "")
    if token_attendu and authorization and authorization.startswith("Bearer "):
        if secrets.compare_digest(authorization[7:], token_attendu):
            return True
    return False

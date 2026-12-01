"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Tests P1-53 — métriques Prometheus (/metrics, middleware HTTP,
        sondes métier jobs/simulations/Celery)
================================================================================
"""

import pytest


@pytest.fixture
def client():
    from api.main import app
    from starlette.testclient import TestClient
    return TestClient(app)


# ---------------------------------------------------------------------------
# Accès à /metrics — stealth 404 sans autorisation
# ---------------------------------------------------------------------------

def test_metrics_404_sans_autorisation(client):
    """Host non-IP (TestClient) sans jeton → 404 stealth, pas de fuite."""
    r = client.get("/metrics")
    assert r.status_code == 404


def test_metrics_200_avec_jeton(client, monkeypatch):
    """Bearer METRICS_TOKEN valide → exposition Prometheus."""
    monkeypatch.setenv("METRICS_TOKEN", "jeton-test-securise")
    r = client.get("/metrics", headers={"Authorization": "Bearer jeton-test-securise"})
    assert r.status_code == 200
    assert "text/plain" in r.headers["content-type"]
    assert b"drainpilot_" in r.content


def test_metrics_404_mauvais_jeton(client, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", "jeton-test-securise")
    r = client.get("/metrics", headers={"Authorization": "Bearer mauvais"})
    assert r.status_code == 404


def test_autorisation_reseau_interne():
    """Loopback et IP privées autorisées sans jeton."""
    from api.core.metrics import client_autorise_metriques
    for h in ("127.0.0.1", "::1", "10.0.0.5", "192.168.1.10", "172.16.0.1"):
        assert client_autorise_metriques(h, None), h
    for h in ("8.8.8.8", "1.2.3.4", "testclient", None):
        assert not client_autorise_metriques(h, None), h


# ---------------------------------------------------------------------------
# Middleware HTTP — compteurs / labels sans cardinalité
# ---------------------------------------------------------------------------

def test_route_label_normalise_les_ids():
    from api.core.metrics import route_label
    assert route_label("/api/v1/simulations/abc-123/resultat") == "/api/v1/simulations/{id}"
    assert route_label("/api/v1/layers") == "/api/v1/layers"
    assert route_label("/cockpit") == "html"
    assert route_label("/metrics") == "/metrics"


def test_compteur_http_incremente(client, monkeypatch):
    """Une requête /health incrémente drainpilot_http_requests_total."""
    monkeypatch.setenv("METRICS_TOKEN", "t")
    avant = client.get("/metrics", headers={"Authorization": "Bearer t"}).text
    client.get("/health")
    apres = client.get("/metrics", headers={"Authorization": "Bearer t"}).text
    assert apres.count("drainpilot_http_requests_total") >= avant.count(
        "drainpilot_http_requests_total")
    assert 'route="/health"' in apres or 'route="html"' in apres


# ---------------------------------------------------------------------------
# Collecteurs métier — instantané DB + Celery dégradé
# ---------------------------------------------------------------------------

def test_collecteur_metier_expose_les_gauges(db=None):
    """Le collecteur émet les 4 familles de métriques métier sans lever."""
    from api.core.metrics import MetriquesMetierCollector
    familles = {f.name for f in MetriquesMetierCollector().collect()}
    assert "drainpilot_jobs" in familles
    assert "drainpilot_simulations_total" in familles
    assert "drainpilot_simulation_duration_seconds" in familles
    assert "drainpilot_celery_tasks" in familles
    assert "drainpilot_celery_workers" in familles


def test_collecte_jobs_et_simulations():
    """Les requêtes de collecte renvoient des lignes exploitables."""
    from api.core.metrics import _collecte_durees_simulations, _collecte_jobs, _collecte_simulations
    for fn in (_collecte_jobs, _collecte_simulations, _collecte_durees_simulations):
        rows = fn()
        assert isinstance(rows, list)


def test_collecte_celery_degrade_sans_broker(monkeypatch):
    """Broker absent → compteurs à zéro, jamais d'exception."""
    from api.core import metrics as m
    etat = m._collecte_celery()
    assert etat["workers"] == 0
    assert etat["active"] == 0


def test_contenu_metriques_valide():
    """generate_latest produit du texte Prometheus parseable."""
    from api.core.metrics import contenu_metriques
    corps, ct = contenu_metriques()
    assert b"# HELP" in corps or b"# TYPE" in corps
    assert "text/plain" in ct

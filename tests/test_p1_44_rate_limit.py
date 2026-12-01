"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-11-30
Objet : Tests LOT P1-44 — limiteur de débit partagé (fenêtre glissante,
        repli mémoire, compteur Redis mutualisé entre workers).
================================================================================
"""

import time

import api.core.rate_limit as rl
import pytest
from api.core.rate_limit import RateLimiter, get_limiter


def test_memoire_allow_et_refus():
    """Repli mémoire : max_hits atteint → refus avec retry_after > 0."""
    lim = RateLimiter("test_memo", max_hits=2, window_s=60)
    assert lim.allow("k1") == (True, 0)
    assert lim.allow("k1") == (True, 0)
    ok, retry = lim.allow("k1")
    assert ok is False and retry > 0
    # clé indépendante
    assert lim.allow("k2") == (True, 0)


def test_memoire_fenetre_expire():
    """Passée la fenêtre, le compteur se réinitialise."""
    lim = RateLimiter("test_memo2", max_hits=1, window_s=0.05)
    assert lim.allow("k") == (True, 0)
    assert lim.allow("k")[0] is False
    time.sleep(0.08)
    assert lim.allow("k") == (True, 0)


def test_peek_ne_consomme_pas():
    """peek() vérifie sans enregistrer ; record() uniquement si favorable."""
    lim = RateLimiter("test_peek", max_hits=1, window_s=60)
    assert lim.peek("k") == (True, 0)
    assert lim.peek("k") == (True, 0)  # toujours vrai : rien enregistré
    lim.record("k")
    ok, _ = lim.peek("k")
    assert ok is False


def test_get_limiter_singleton():
    """Même namespace → même instance (compteur mutualisé en process)."""
    a = get_limiter("ns_test", 3, 60)
    b = get_limiter("ns_test", 3, 60)
    assert a is b


class _FakeRedis:
    """Mini-ZSET en mémoire pour simuler le backend Redis partagé."""

    def __init__(self):
        self.data = {}  # key -> {member: score}

    def zremrangebyscore(self, key, _min, max_score):
        z = self.data.setdefault(key, {})
        for m in [m for m, s in z.items() if s <= float(max_score)]:
            del z[m]

    def zadd(self, key, mapping):
        self.data.setdefault(key, {}).update(mapping)

    def zcard(self, key):
        return len(self.data.get(key, {}))

    def expire(self, key, _ttl):
        return True

    def zrange(self, key, start, end, withscores=False):
        items = sorted(self.data.get(key, {}).items(), key=lambda kv: kv[1])
        sel = items[start:end + 1 if end >= 0 else None]
        return sel if withscores else [m for m, _ in sel]

    def ping(self):
        return True


def test_redis_partage_compteur(monkeypatch):
    """CA P1-44 — deux 'workers' (deux RateLimiter) partagent le compteur
    Redis : les hits de l'un sont visibles par l'autre."""
    fake = _FakeRedis()
    monkeypatch.setattr(rl, "_client_redis", lambda: fake)

    worker_a = RateLimiter("partage", max_hits=2, window_s=60)
    worker_b = RateLimiter("partage", max_hits=2, window_s=60)

    assert worker_a.allow("org:1") == (True, 0)
    assert worker_b.allow("org:1") == (True, 0)
    # Le 3e hit — via n'importe quel worker — est refusé : compteur partagé
    ok, retry = worker_a.allow("org:1")
    assert ok is False and retry > 0
    # Une autre clé n'est pas affectée
    assert worker_b.allow("org:2") == (True, 0)


def test_redis_indisponible_repli_memoire(monkeypatch):
    """Redis en panne → repli mémoire silencieux, même contrat."""
    monkeypatch.setattr(rl, "_client_redis", lambda: None)
    lim = RateLimiter("repli", max_hits=1, window_s=60)
    assert lim.allow("k") == (True, 0)
    assert lim.allow("k")[0] is False

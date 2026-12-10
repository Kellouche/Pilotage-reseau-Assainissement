"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-12-10
Objet : Limiteur de débit à fenêtre glissante partagé (Redis) avec repli
        mémoire — LOT P1-44. Une même clé est comptée à l'identique par
        tous les workers uvicorn/Celery (vs dicts en mémoire par process).
================================================================================
"""

import logging
import threading
import time
import uuid
from collections import deque
from typing import Deque, Dict, Optional, Tuple

from config.settings import env

logger = logging.getLogger("swmm_platform.core.rate_limit")


class _ClientRedisFactice:
    """Enveloppe minimale : n'expose que ce dont le limiteur a besoin."""

    def __init__(self, url: str):
        import redis
        self._r = redis.Redis.from_url(url, socket_timeout=2,
                                       socket_connect_timeout=2)

    def zadd(self, *a, **k):
        return self._r.zadd(*a, **k)

    def zremrangebyscore(self, *a, **k):
        return self._r.zremrangebyscore(*a, **k)

    def zcard(self, *a, **k):
        return self._r.zcard(*a, **k)

    def expire(self, *a, **k):
        return self._r.expire(*a, **k)

    def zrem(self, *a, **k):
        return self._r.zrem(*a, **k)

    def zrange(self, *a, **k):
        return self._r.zrange(*a, **k)

    def delete(self, *a, **k):
        return self._r.delete(*a, **k)

    def ping(self):
        return self._r.ping()


_client_partage: Optional[_ClientRedisFactice] = None
_client_verrou = threading.Lock()
_client_tente = False


def _client_redis() -> Optional[_ClientRedisFactice]:
    """Client Redis mutualisé ou None (indisponible → repli mémoire)."""
    global _client_partage, _client_tente
    if _client_partage is not None:
        return _client_partage
    if _client_tente:
        return None
    with _client_verrou:
        if _client_partage is not None or _client_tente:
            return _client_partage
        _client_tente = True
        try:
            url = env("REDIS_URL", "") or ""
            if not url:
                h, p = env("REDIS_HOST", "localhost"), env("REDIS_PORT", "6379")
                url = f"redis://{h}:{p}/0"
            c = _ClientRedisFactice(url)
            c.ping()
            _client_partage = c
            logger.info("Rate limiter : backend Redis partagé actif (%s)", url)
        except Exception as exc:
            logger.info("Rate limiter : Redis indisponible (%s) — repli mémoire",
                        exc)
            _client_partage = None
    return _client_partage


class RateLimiter:
    """
    Fenêtre glissante `max_hits` requêtes par `window_s` secondes.

    - Backend Redis (ZSET) quand disponible : compteur partagé entre
      workers — condition de l'AC « deux workers partagent le compteur ».
    - Repli dégradé : deque en mémoire (mono-process, dev/tests).
    Clés Redis préfixées `rl:{namespace}:` — isolation par namespace.
    """

    def __init__(self, namespace: str, max_hits: int, window_s: float):
        self.namespace = namespace
        self.max_hits = int(max_hits)
        self.window_s = float(window_s)
        self._memoire: Dict[str, Deque[float]] = {}
        self._memoire_verrou = threading.Lock()

    # ------------------------------------------------------------------ API
    def allow(self, cle: str) -> Tuple[bool, int]:
        """(autorisé, retry_after_secondes). Enregistre le hit si OK."""
        ok, retry = self.peek(cle)
        if ok:
            self.record(cle)
        return ok, retry

    def peek(self, cle: str) -> Tuple[bool, int]:
        """Vérifie le quota SANS enregistrer (pour les décisions composées)."""
        r = _client_redis()
        if r is not None:
            try:
                return self._peek_redis(r, cle)
            except Exception as exc:
                logger.warning("Rate limiter Redis en échec (%s) — repli mémoire",
                               exc)
        return self._peek_memoire(cle)

    def record(self, cle: str) -> None:
        """Enregistre un hit (à n'appeler qu'après un peek favorable)."""
        r = _client_redis()
        if r is not None:
            try:
                self._record_redis(r, cle)
                return
            except Exception as exc:
                logger.warning("Rate limiter Redis en échec (%s) — repli mémoire",
                               exc)
        self._record_memoire(cle)

    def _cle_redis(self, cle: str) -> str:
        return f"rl:{self.namespace}:{cle}"

    # -------------------------------------------------------------- Redis
    def _peek_redis(self, r, cle: str) -> Tuple[bool, int]:
        now = time.time()
        key = self._cle_redis(cle)
        r.zremrangebyscore(key, "-inf", now - self.window_s)
        count = r.zcard(key)
        if count >= self.max_hits:
            plus_vieux = r.zrange(key, 0, 0, withscores=True)
            if plus_vieux:
                ts = float(plus_vieux[0][1])
                return False, max(1, int(ts + self.window_s - now) + 1)
            return False, int(self.window_s)
        return True, 0

    def _record_redis(self, r, cle: str) -> None:
        now = time.time()
        key = self._cle_redis(cle)
        member = f"{now}:{uuid.uuid4().hex[:8]}"
        r.zadd(key, {member: now})
        r.expire(key, int(self.window_s) + 60)

    def reset_pour_tests(self) -> None:
        """Vide le repli mémoire (les clés Redis ne sont pas touchées)."""
        with self._memoire_verrou:
            self._memoire.clear()

    def reset(self, cle: str) -> None:
        """Efface le compteur d'une clé (ex. après une connexion réussie).

        P0-04 : un succès doit repartir d'un compteur d'échecs vierge, sinon
        quelques erreurs anciennes pénaliseraient un utilisateur légitime.
        """
        r = _client_redis()
        if r is not None:
            try:
                r.delete(self._cle_redis(cle))
                return
            except Exception as exc:
                logger.warning("Rate limiter Redis en échec (%s) — repli mémoire",
                               exc)
        with self._memoire_verrou:
            self._memoire.pop(cle, None)

    # -------------------------------------------------------------- Mémoire
    def _purger_memoire(self, hits: Deque[float], now: float) -> None:
        while hits and now - hits[0] > self.window_s:
            hits.popleft()

    def _peek_memoire(self, cle: str) -> Tuple[bool, int]:
        now = time.monotonic()
        with self._memoire_verrou:
            hits = self._memoire.get(cle)
            if not hits:
                return True, 0
            self._purger_memoire(hits, now)
            if len(hits) >= self.max_hits:
                return False, max(1, int(hits[0] + self.window_s - now) + 1)
            return True, 0

    def _record_memoire(self, cle: str) -> None:
        now = time.monotonic()
        with self._memoire_verrou:
            hits = self._memoire.setdefault(cle, deque())
            self._purger_memoire(hits, now)
            hits.append(now)


# --------------------------------------------------------------------------
# Limiteurs mutualisés de l'application (namespace → réglages)
# --------------------------------------------------------------------------
_LIMITERS: Dict[str, RateLimiter] = {}
_LIMITERS_VERROU = threading.Lock()


def get_limiter(namespace: str, max_hits: int, window_s: float) -> RateLimiter:
    """Retourne le limiteur partagé pour ce namespace (créé une fois)."""
    with _LIMITERS_VERROU:
        lim = _LIMITERS.get(namespace)
        if lim is None:
            lim = RateLimiter(namespace, max_hits, window_s)
            _LIMITERS[namespace] = lim
        return lim

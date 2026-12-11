"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Anti-force-brute de la connexion (P0-04) — compteur d'échecs par
        couple (e-mail, IP), blocage progressif après 5 échecs (15 min, puis
        30 min, 1 h… plafonné à 24 h). Compteurs partagés dans Redis entre
        workers, repli mémoire mono-processus (dev/tests). Les clés ne
        contiennent qu'une empreinte SHA-256 du couple, jamais l'e-mail.
================================================================================
"""

import hashlib
import logging
import math
import threading
import time
from typing import Dict, Optional, Tuple

from config.settings import env

logger = logging.getLogger("swmm_platform.core.anti_brute_force")

SEUIL_ECHECS = 5                 # échecs consécutifs avant blocage
FENETRE_ECHECS_S = 15 * 60       # durée de vie du compteur d'échecs
BLOCAGE_BASE_S = 15 * 60         # premier blocage : 15 min
BLOCAGE_MAX_S = 24 * 3600        # plafond du blocage progressif
MEMOIRE_PALIERS_S = 24 * 3600    # les paliers retombent après 24 h calmes

_PREFIXE = "abf"


def _empreinte(email: str, ip: str) -> str:
    """Empreinte du couple (e-mail normalisé, IP) — aucune donnée en clair."""
    brut = f"{(email or '').strip().lower()}|{ip or 'inconnue'}"
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()[:32]


# --------------------------------------------------------------------------
# Stockage : Redis partagé, repli mémoire
# --------------------------------------------------------------------------
class _StockageMemoire:
    """Clés à expiration en mémoire (un seul processus)."""

    def __init__(self) -> None:
        self._valeurs: Dict[str, Tuple[int, float]] = {}
        self._verrou = threading.Lock()

    def _lire(self, cle: str) -> Optional[Tuple[int, float]]:
        entree = self._valeurs.get(cle)
        if entree and entree[1] <= time.monotonic():
            self._valeurs.pop(cle, None)
            return None
        return entree

    def incr(self, cle: str, ttl_s: int) -> int:
        with self._verrou:
            entree = self._lire(cle)
            if entree is None:
                self._valeurs[cle] = (1, time.monotonic() + ttl_s)
                return 1
            self._valeurs[cle] = (entree[0] + 1, entree[1])
            return entree[0] + 1

    def poser(self, cle: str, ttl_s: int) -> None:
        with self._verrou:
            self._valeurs[cle] = (1, time.monotonic() + ttl_s)

    def ttl(self, cle: str) -> int:
        with self._verrou:
            entree = self._lire(cle)
            if entree is None:
                return 0
            return max(1, math.ceil(entree[1] - time.monotonic()))

    def supprimer(self, cle: str) -> None:
        with self._verrou:
            self._valeurs.pop(cle, None)

    def vider(self) -> None:
        with self._verrou:
            self._valeurs.clear()


class _StockageRedis:
    """Mêmes opérations sur Redis (compteurs partagés entre workers)."""

    def __init__(self, client) -> None:
        self._r = client

    def incr(self, cle: str, ttl_s: int) -> int:
        valeur = int(self._r.incr(cle))
        if valeur == 1:
            self._r.expire(cle, ttl_s)
        return valeur

    def poser(self, cle: str, ttl_s: int) -> None:
        self._r.set(cle, 1, ex=ttl_s)

    def ttl(self, cle: str) -> int:
        restant = int(self._r.ttl(cle))
        return restant if restant > 0 else 0

    def supprimer(self, cle: str) -> None:
        self._r.delete(cle)


_memoire = _StockageMemoire()
_redis: Optional[_StockageRedis] = None
_redis_tente = False
_redis_verrou = threading.Lock()


def _stockage():
    """Redis si joignable (tenté une fois), sinon repli mémoire."""
    global _redis, _redis_tente
    if _redis is not None:
        return _redis
    if _redis_tente:
        return _memoire
    with _redis_verrou:
        if not _redis_tente:
            _redis_tente = True
            try:
                import redis
                url = env("REDIS_URL", "") or ""
                if not url:
                    url = (f"redis://{env('REDIS_HOST', 'localhost')}:"
                           f"{env('REDIS_PORT', '6379')}/0")
                client = redis.Redis.from_url(
                    url, socket_timeout=2, socket_connect_timeout=2)
                client.ping()
                _redis = _StockageRedis(client)
                logger.info("Anti-force-brute : compteurs Redis partagés")
            except Exception as exc:
                logger.info("Anti-force-brute : Redis indisponible (%s) — "
                            "repli mémoire", exc)
    return _redis or _memoire


def _executer(operation):
    """Exécute sur le stockage courant ; une panne Redis bascule en mémoire."""
    stockage = _stockage()
    try:
        return operation(stockage)
    except Exception as exc:
        if stockage is _memoire:
            raise
        logger.warning("Anti-force-brute : Redis en échec (%s) — repli mémoire",
                       exc)
        return operation(_memoire)


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------
def secondes_de_blocage(email: str, ip: str) -> int:
    """Secondes restantes de blocage pour ce couple (0 = autorisé)."""
    h = _empreinte(email, ip)
    return _executer(lambda s: s.ttl(f"{_PREFIXE}:bloc:{h}"))


def enregistrer_echec(email: str, ip: str) -> int:
    """
    Compte un échec. Retourne la durée du blocage déclenché (secondes),
    ou 0 si le seuil n'est pas atteint. Chaque nouveau blocage dans les
    24 h double la durée du précédent (15 min, 30 min, 1 h…, max 24 h).
    """
    h = _empreinte(email, ip)

    def _op(s) -> int:
        echecs = s.incr(f"{_PREFIXE}:echecs:{h}", FENETRE_ECHECS_S)
        if echecs < SEUIL_ECHECS:
            return 0
        palier = s.incr(f"{_PREFIXE}:palier:{h}", MEMOIRE_PALIERS_S)
        duree = min(BLOCAGE_BASE_S * (2 ** (palier - 1)), BLOCAGE_MAX_S)
        s.poser(f"{_PREFIXE}:bloc:{h}", duree)
        s.supprimer(f"{_PREFIXE}:echecs:{h}")
        return duree

    return _executer(_op)


def reinitialiser(email: str, ip: str) -> None:
    """Connexion réussie : compteur d'échecs et paliers remis à zéro."""
    h = _empreinte(email, ip)

    def _op(s) -> None:
        s.supprimer(f"{_PREFIXE}:echecs:{h}")
        s.supprimer(f"{_PREFIXE}:palier:{h}")

    _executer(_op)


def reinitialiser_pour_tests() -> None:
    """Vide le repli mémoire (les clés Redis ne sont pas touchées)."""
    _memoire.vider()


def journaliser_blocage(db, email: str, ip: str, duree_s: int) -> None:
    """
    Trace le blocage : journal applicatif toujours, journal d'audit chaîné
    de l'organisation quand l'e-mail correspond à un compte (l'audit exige
    une organisation ; un e-mail inconnu n'y laisse donc aucune trace).
    """
    logger.warning("Connexion bloquée %d s après %d échecs (empreinte %s)",
                   duree_s, SEUIL_ECHECS, _empreinte(email, ip)[:12])
    try:
        from sqlalchemy import select

        from api.crud import log_audit
        from api.models import User

        user = db.execute(select(User).where(
            User.email == (email or "").strip().lower())).scalar_one_or_none()
        if user is None or not user.memberships:
            return
        log_audit(db, action="auth.login_bloque",
                  org_id=user.memberships[0].org_id, user_id=user.id,
                  target_type="user", target_id=user.id,
                  details={"ip": ip, "echecs": SEUIL_ECHECS,
                           "duree_blocage_s": duree_s})
    except Exception as exc:  # l'audit ne doit jamais casser la connexion
        logger.warning("Audit du blocage de connexion impossible : %s", exc)

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-12-14
Objet : Cache de second niveau partagé (disque pickle) pour les gros objets
        — LOT P1-45 / ADR 0010. Les workers uvicorn d'un même conteneur
        partagent le système de fichiers : un objet sérialisé par l'un est
        servi par l'autre sans redémarrage. Clé = sha256|chemin (contenu
        adressé → invalidation naturelle à chaque modification GPKG).
================================================================================
"""

import logging
import os
import pickle
import threading
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("swmm_platform.core.shared_cache")

# Répertoire racine : data/.shared_cache/{namespace}/
_RACINE = Path("data") / ".shared_cache"

# Espace du graphe réseau, versionné : changer le suffixe quand la
# construction du graphe change (P6-10 : réseaux sans projection).
ESPACE_CACHE_GRAPHE = "graphe_reseau_v2"


class SharedCache:
    """
    Cache L2 disque (pickle) à taille bornée, par namespace.

    - `get(cle)` : désérialise ou None (absent/périmé/illisible).
    - `put(cle, obj)` : sérialise de façon atomique (.tmp → rename).
    - `invalidate(cle)` : supprime l'entrée d'une clé exacte.
    - Borne `max_items` par namespace (éviction des plus vieux fichiers).
    """

    def __init__(self, namespace: str, max_items: int = 64,
                 ttl_s: Optional[float] = None):
        self.namespace = namespace
        self.max_items = int(max_items)
        self.ttl_s = ttl_s
        self._dir = _RACINE / namespace
        self._verrou = threading.Lock()

    # -------------------------------------------------------------- helpers
    def _chemin(self, cle: str) -> Path:
        # Nom de fichier = empreinte stable de la clé (tout caractère sûr)
        import hashlib
        h = hashlib.sha256(cle.encode("utf-8")).hexdigest()[:32]
        return self._dir / f"{h}.pkl"

    # ------------------------------------------------------------------ API
    def get(self, cle: str) -> Optional[Any]:
        p = self._chemin(cle)
        try:
            if not p.exists():
                return None
            if self.ttl_s is not None and \
                    (time.time() - p.stat().st_mtime) > self.ttl_s:
                try:
                    p.unlink()
                except OSError:
                    pass
                return None
            with open(p, "rb") as f:
                # nosec B301 — cache disque interne : les .pkl sont écrits
                # par l'application elle-même (data/), jamais par une entrée
                # utilisateur non fiable.
                return pickle.load(f)  # nosec B301
        except Exception as exc:
            logger.debug("SharedCache get %s/%s : %s", self.namespace, cle, exc)
            return None

    def put(self, cle: str, obj: Any) -> None:
        tmp = None
        try:
            with self._verrou:
                self._dir.mkdir(parents=True, exist_ok=True)
                p = self._chemin(cle)
                tmp = p.with_suffix(".tmp")
                with open(tmp, "wb") as f:
                    pickle.dump(obj, f, protocol=pickle.HIGHEST_PROTOCOL)
                # Windows : os.replace peut lever PermissionError si un
                # indexeur/antivirus verrouille brièvement le fichier —
                # sans retry, le put était perdu silencieusement.
                for tentative in range(4):
                    try:
                        os.replace(tmp, p)
                        break
                    except PermissionError:
                        if tentative == 3:
                            raise
                        time.sleep(0.05 * (tentative + 1))
                else:  # pragma: no cover
                    raise OSError("os.replace impossible")
                # Horodatage strictement croissant : sous Windows la
                # résolution mtime est ~15,6 ms — des put() successifs
                # partagent le même tick et l'éviction devient arbitraire.
                # On force ts > max(mtimes existants) → ordre d'insertion
                # garanti, multi-processus compris (scan du répertoire).
                ts = self._prochain_horodatage()
                try:
                    os.utime(p, ns=(ts, ts))
                except OSError:
                    pass
                self._borner()
        except Exception as exc:
            logger.debug("SharedCache put %s/%s : %s", self.namespace, cle, exc)
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except Exception:
                    pass

    def invalidate(self, cle: str) -> int:
        """Supprime l'entrée d'une clé exacte (P3-31). Retourne 1 si supprimée."""
        try:
            with self._verrou:
                p = self._chemin(cle)
                if p.exists():
                    p.unlink()
                    return 1
        except Exception as exc:
            logger.debug("SharedCache invalidate %s/%s : %s", self.namespace, cle, exc)
        return 0

    def invalidate_all(self) -> int:
        n = 0
        try:
            if self._dir.exists():
                for p in self._dir.glob("*.pkl"):
                    try:
                        p.unlink()
                        n += 1
                    except OSError:
                        pass
        except Exception as exc:
            logger.debug("SharedCache invalidate_all : %s", exc)
        return n

    def _prochain_horodatage(self) -> int:
        """Horodatage > tous les mtime existants (et > maintenant si possible)."""
        try:
            mx = 0
            if self._dir.exists():
                for p in self._dir.glob("*.pkl"):
                    try:
                        mx = max(mx, p.stat().st_mtime_ns)
                    except OSError:
                        pass
            maintenant = time.time_ns()
            # Garde-fou TTL : si les horodatages synthétiques dérivent de
            # plus d'un jour dans le futur, on revient à l'horloge réelle.
            if mx > maintenant + 86_400_000_000_000:
                return maintenant
            # Pas de 1 ms : Windows stocke les dates en unités de 100 ns
            # (FILETIME) — un pas plus fin serait tronqué à la lecture et
            # les dates « croissantes » redeviendraient identiques.
            return max(maintenant, mx + 1_000_000)
        except Exception:
            return time.time_ns()

    def _borner(self) -> None:
        """Évince les fichiers les plus anciens au-delà de max_items."""
        try:
            fichiers = sorted(
                self._dir.glob("*.pkl"),
                key=lambda p: (p.stat().st_mtime_ns, p.name))
            while len(fichiers) > self.max_items:
                fichiers.pop(0).unlink(missing_ok=True)
        except Exception:
            pass


# --------------------------------------------------------------------------
# Instances mutualisées par namespace
# --------------------------------------------------------------------------
_CACHE_INSTANCES: dict = {}
_INSTANCES_VERROU = threading.Lock()


def get_shared_cache(namespace: str, max_items: int = 64,
                     ttl_s: Optional[float] = None) -> SharedCache:
    with _INSTANCES_VERROU:
        c = _CACHE_INSTANCES.get(namespace)
        if c is None:
            c = SharedCache(namespace, max_items=max_items, ttl_s=ttl_s)
            _CACHE_INSTANCES[namespace] = c
        return c

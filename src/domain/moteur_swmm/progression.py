"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : Signalement des étapes réelles d'une simulation (P3-49)

Le moteur annonce chaque étape qu'il exécute réellement (lecture du réseau,
extraction du bassin, calcul SWMM…) par `signaler_etape`. Qui veut suivre
la simulation (le worker Celery, qui écrit le message du Job affiché dans
l'interface) installe un rapporteur avec `rapporteur_progression`. Sans
rapporteur, les signalements ne coûtent rien : le domaine ne dépend jamais
de l'API.
================================================================================
"""

import contextvars
import logging
import time
from contextlib import contextmanager
from typing import Callable, Iterator, Optional

logger = logging.getLogger("swmm_platform.moteur_swmm.progression")

Rapporteur = Callable[[str, Optional[int]], None]

_rapporteur: contextvars.ContextVar[Optional[Rapporteur]] = contextvars.ContextVar(
    "rapporteur_progression", default=None)


@contextmanager
def rapporteur_progression(fonction: Rapporteur) -> Iterator[None]:
    """Installe `fonction(message, pourcentage)` pour la durée du bloc."""
    jeton = _rapporteur.set(fonction)
    try:
        yield
    finally:
        _rapporteur.reset(jeton)


def nombre_fr(valeur: int) -> str:
    """Entier avec séparateur de milliers à la française (10 295)."""
    return f"{int(valeur):,}".replace(",", "\u202f")


def signaler_etape(message: str, pourcentage: Optional[int] = None) -> None:
    """Annonce une étape au rapporteur installé ; n'interrompt jamais le calcul."""
    fonction = _rapporteur.get()
    if fonction is None:
        return
    try:
        fonction(message[:250], pourcentage)
    except Exception as exc:  # le suivi ne doit jamais casser la simulation
        logger.debug("Signalement d'étape ignoré (%s) : %s", message, exc)


def suivi_avancement_solveur(debut_pct: int, fin_pct: int, intervalle_s: float = 1.0):
    """Rend une fonction `(fraction 0..1) -> None` qui signale l'avancement du
    calcul SWMM au plus une fois par `intervalle_s`, entre `debut_pct` et `fin_pct`."""
    # Premier relevé après `intervalle_s` : le message annonçant la taille du
    # modèle reste lisible au lieu d'être remplacé aussitôt par « 0 % ».
    etat = {"dernier": time.monotonic()}

    def _signaler(fraction: float) -> None:
        if _rapporteur.get() is None:
            return
        maintenant = time.monotonic()
        if maintenant - etat["dernier"] < intervalle_s:
            return
        etat["dernier"] = maintenant
        fraction = max(0.0, min(1.0, float(fraction)))
        pct = int(debut_pct + (fin_pct - debut_pct) * fraction)
        signaler_etape(
            f"Calcul EPA SWMM 5.2 (Saint-Venant 1D) : {fraction * 100:.0f} % de la durée simulée",
            pct)

    return _signaler

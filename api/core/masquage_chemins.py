"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : P0-23 — aucune réponse JSON ne révèle un chemin absolu du serveur
        (constat F-06 de l'audit d'usage). Middleware ASGI de sortie : toute
        chaîne JSON qui est un chemin absolu (lecteur Windows ou racine Unix
        système) est remplacée par le seul nom de fichier. Les chemins restent
        intacts en interne (résultats stockés, résolution de version GPKG).
================================================================================
"""

import re

# Chemin absolu à l'intérieur d'une chaîne JSON — valeur entière ou fin d'un
# message (« Fichier introuvable : D:\\... ») — jusqu'au guillemet fermant :
#   C:\\... ou C:/...  (lecteur Windows, barre oblique inverse échappée en JSON)
#   /app/..., /home/..., /tmp/...  (racines Unix des déploiements)
_MOTIF_CHEMIN = re.compile(
    rb'(?<=["\s(\'=])((?:[A-Za-z]:(?:\\\\|/)|/(?:app|home|srv|tmp|var|opt|mnt|root|usr)/)(?:[^"\\]|\\.)*)(?=")'
)
_SEPARATEURS = re.compile(rb"\\\\|/")
# Pré-filtre par recherche de sous-chaînes (rapide) : début de chemin Windows
# (« :\\\\ » échappé en JSON, ou « :/ » hors « :// » des URL) ou racine Unix
# système. Évite la substitution sur l'immense majorité des réponses.
_RACINES_UNIX = tuple(f"/{r}/".encode() for r in ("app", "home", "srv", "tmp", "var", "opt", "mnt", "root", "usr"))


def _contient_un_chemin(corps: bytes) -> bool:
    if b":\\\\" in corps or corps.count(b":/") != corps.count(b"://"):
        return True
    return any(racine in corps for racine in _RACINES_UNIX)


_TYPES_JSON = (b"application/json", b"application/geo+json", b"application/problem+json")


def masquer_chemins_json(corps: bytes) -> bytes:
    """Remplace chaque chemin absolu d'un corps JSON par son nom de fichier."""
    if not corps or not _contient_un_chemin(corps):
        return corps
    return _MOTIF_CHEMIN.sub(lambda m: _SEPARATEURS.split(m.group(1))[-1], corps)


class MasquageCheminsMiddleware:
    """Applique `masquer_chemins_json` aux réponses JSON (les autres passent tel quel)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        debut = None
        morceaux = []

        async def envoyer(message):
            nonlocal debut
            if message["type"] == "http.response.start":
                entetes = dict(message.get("headers") or [])
                type_contenu = entetes.get(b"content-type", b"").lower()
                if type_contenu.startswith(_TYPES_JSON):
                    debut = message  # différé : la longueur du corps peut changer
                    return
                await send(message)
                return
            if message["type"] == "http.response.body" and debut is not None:
                morceaux.append(message.get("body", b""))
                if message.get("more_body", False):
                    return
                corps = masquer_chemins_json(b"".join(morceaux))
                entetes = [(k, v) for k, v in debut.get("headers", []) if k.lower() != b"content-length"]
                entetes.append((b"content-length", str(len(corps)).encode("latin-1")))
                await send({**debut, "headers": entetes})
                await send({"type": "http.response.body", "body": corps, "more_body": False})
                return
            await send(message)

        await self.app(scope, receive, envoyer)

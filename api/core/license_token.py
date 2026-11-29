# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Jetons de licence signés Ed25519 (P0-10) — format SP-LIC2.<payload>.<sig>,
        vérification hors-ligne par clé publique embarquée, révocation par liste.
================================================================================
"""

import base64
import binascii
import hashlib
import json
import logging
import os
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)
from cryptography.exceptions import InvalidSignature

logger = logging.getLogger("swmm.licensing.token")

# Clé publique de DÉVELOPPEMENT embarquée (fallback quand LICENSE_PUBLIC_KEY_B64
# n'est pas définie). En production, l'opérateur fournit la clé publique réelle
# via LICENSE_PUBLIC_KEY_B64 — la clé privée correspondante ne quitte jamais
# l'infrastructure d'émission (LICENSE_PRIVATE_KEY_B64, jamais embarquée).
_CLE_PUBLIQUE_DEV_B64 = "3OmE3kK4pXw+laH9v4Fo8heaSICdz5pRRZHOvbNdsaQ="

PREFIXE_JETON = "SP-LIC2."


def _cle_privee() -> Optional[Ed25519PrivateKey]:
    """Clé privée de signature — disponible UNIQUEMENT côté émission (opérateur)."""
    raw = os.getenv("LICENSE_PRIVATE_KEY_B64", "").strip()
    if not raw:
        return None
    try:
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(raw))
    except (binascii.Error, ValueError) as exc:
        logger.error("LICENSE_PRIVATE_KEY_B64 illisible : %s", exc)
        return None


def _cle_publique() -> Ed25519PublicKey:
    """Clé publique de vérification — embarquée ou fournie par LICENSE_PUBLIC_KEY_B64."""
    raw = os.getenv("LICENSE_PUBLIC_KEY_B64", "").strip() or _CLE_PUBLIQUE_DEV_B64
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(raw))


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def hash_jeton(token: str) -> str:
    """Empreinte SHA-256 du jeton — stockée dans la liste de révocation."""
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def generer_jeton_signee(
    org_id: str,
    plan: str,
    duree_jours: int,
    modules: Optional[list] = None,
    emetteur: str = "drainpilot-operator",
) -> Optional[str]:
    """
    Émet un jeton SP-LIC2 signé Ed25519. Retourne None si la clé privée
    n'est pas configurée (l'appelant retombe sur le jeton aléatoire hérité).
    Payload : {v, jti, org, plan, modules, iat, exp, iss}.
    """
    cle = _cle_privee()
    if cle is None:
        return None

    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "v": 1,
        "jti": secrets.token_hex(12),
        "org": org_id,
        "plan": plan,
        "modules": modules or [],
        "iat": int(now.timestamp()),
        "exp": int((now.timestamp() + duree_jours * 86400)),
        "iss": emetteur,
    }
    corps = _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = cle.sign(corps.encode("ascii"))
    return f"{PREFIXE_JETON}{corps}.{_b64url(signature)}"


def claims_depuis_jeton(token: str) -> Optional[Dict[str, Any]]:
    """Extrait les claims d'un jeton SP-LIC2 SANS vérifier la signature
    (usage interne : journalisation, révocation par jti)."""
    brut = (token or "").strip()
    if not brut.startswith(PREFIXE_JETON):
        return None
    parties = brut[len(PREFIXE_JETON):].split(".")
    if len(parties) != 2:
        return None
    try:
        return json.loads(_b64url_decode(parties[0]).decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None


def verifier_jeton_signee(token: str) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """
    Vérification HORS-LIGNE d'un jeton SP-LIC2 : signature Ed25519 + claims.
    Ne consulte AUCUNE base — la révocation est traitée en amont par l'appelant.
    Retourne (valide, claims, motif_ou_None).
    """
    brut = (token or "").strip()
    if not brut.startswith(PREFIXE_JETON):
        return False, None, "Jeton signé attendu (préfixe SP-LIC2.)."

    reste = brut[len(PREFIXE_JETON):]
    parties = reste.split(".")
    if len(parties) != 2:
        return False, None, "Format de jeton signé invalide."
    corps_b64, sig_b64 = parties

    try:
        corps = _b64url_decode(corps_b64)
        signature = _b64url_decode(sig_b64)
        claims = json.loads(corps.decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return False, None, "Jeton signé malformé."

    try:
        _cle_publique().verify(signature, corps_b64.encode("ascii"))
    except InvalidSignature:
        return False, None, "Signature de licence invalide — jeton altéré ou non émis par l'opérateur."

    exp = claims.get("exp")
    if not isinstance(exp, (int, float)):
        return False, None, "Jeton signé sans échéance (exp) — refusé."
    if datetime.now(timezone.utc).timestamp() > exp:
        return False, None, "Ce jeton de licence a expiré."

    if not claims.get("org") or not claims.get("plan"):
        return False, None, "Jeton signé incomplet (organisation/plan manquants)."

    return True, claims, None

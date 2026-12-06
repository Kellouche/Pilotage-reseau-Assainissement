"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-06
Date de modification : 2026-12-06
Objet : P2-23 — Journal d'audit infalsifiable : chaînage de hash SHA-256
        par organisation, vérification d'intégrité et export.
================================================================================

Chaque entrée `audit_logs` reçoit :
- ``chain_seq``   : numéro de séquence monotone par organisation (1, 2, 3…) ;
- ``prev_hash``   : empreinte SHA-256 de l'entrée précédente de la chaîne
                    (``GENESIS_HASH`` pour la première) ;
- ``entry_hash``  : SHA-256 de la sérialisation canonique des champs de
                    l'entrée + ``prev_hash``.

Toute modification, suppression ou insertion d'une entrée rompt la chaîne à
partir de ce point : ``verifier_chaine_audit`` recalcule les empreintes et
localise la première rupture. Les lignes historiques sans ``chain_seq``
(avant migration) sont dénombrées comme ``non_chaines`` — elles ne peuvent
pas être rattachées sans remettre en cause l'ordre d'insertion.

Limite assumée : le chaînage est calculé côté application au moment de
l'écriture ; il rend toute falsification *ultérieure* détectable, pas une
écriture elle-même malveillante dans la base.
"""

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models import AuditLog

logger = logging.getLogger("swmm_platform.audit_chain")

GENESIS_HASH = "0" * 64
_NB_ESSAIS_MAX = 3

# Champs couverts par l'empreinte : tout ce qui compose l'entrée métier.
_CHAMPS_HACHES = (
    "id",
    "org_id",
    "user_id",
    "action",
    "target_type",
    "target_id",
    "ip_address",
    "details",
    "created_at",
    "chain_seq",
    "prev_hash",
)


def _json_canonique(valeur: Any) -> str:
    """Sérialisation JSON canonique (clés triées, séparateurs compacts)."""
    return json.dumps(
        valeur, sort_keys=True, ensure_ascii=False,
        separators=(",", ":"), default=str,
    )


def _payload_hache(log: AuditLog) -> Dict[str, Any]:
    """Extrait les champs hachés d'une entrée sous forme canonique."""
    payload: Dict[str, Any] = {}
    for champ in _CHAMPS_HACHES:
        valeur = getattr(log, champ, None)
        if isinstance(valeur, datetime):
            # Normalisation : le même instant doit produire la même chaîne
            # que l'objet soit naïf (relecture SQLite) ou aware (avant
            # flush). On canonise en UTC sans fuseau.
            if valeur.tzinfo is not None:
                valeur = valeur.astimezone(UTC).replace(tzinfo=None)
            valeur = valeur.isoformat()
        payload[champ] = valeur
    return payload


def calculer_hash_entree(log: AuditLog) -> str:
    """SHA-256 de la sérialisation canonique des champs + prev_hash."""
    brut = _json_canonique(_payload_hache(log)) + "|" + (log.prev_hash or "")
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()


def _derniere_entree_chanee(db: Session, org_id: str) -> Optional[AuditLog]:
    """Dernière entrée chaînée de l'organisation (chain_seq maximal)."""
    return db.execute(
        select(AuditLog)
        .where(AuditLog.org_id == org_id, AuditLog.chain_seq.is_not(None))
        .order_by(AuditLog.chain_seq.desc())
        .limit(1)
    ).scalars().first()


def _affecter_chainage(db: Session, log: AuditLog) -> None:
    """Calcule seq/prev_hash/entry_hash à partir de la tête de chaîne courante."""
    derniere = _derniere_entree_chanee(db, log.org_id)
    log.chain_seq = (derniere.chain_seq or 0) + 1 if derniere else 1
    log.prev_hash = derniere.entry_hash if derniere else GENESIS_HASH
    log.entry_hash = calculer_hash_entree(log)


def chainer_entree_audit(db: Session, log: AuditLog) -> AuditLog:
    """
    Prépare une entrée `AuditLog` pour insertion en l'intégrant à la chaîne
    de son organisation : identifiants/horodatage par défaut, puis
    ``chain_seq``/``prev_hash``/``entry_hash``.

    L'insertion est flushée dans un savepoint avec retry : la contrainte
    unique ``(org_id, chain_seq)`` rejette une fourche concurrente et la
    tentative est recalculée sur la nouvelle tête de chaîne.
    """
    if not log.id:
        log.id = str(uuid.uuid4())
    if log.created_at is None:
        log.created_at = datetime.now(UTC)
    if not log.org_id:
        log.org_id = "system"

    db.add(log)
    derniere_erreur: Optional[Exception] = None
    for _ in range(_NB_ESSAIS_MAX):
        try:
            with db.begin_nested():
                _affecter_chainage(db, log)
                db.flush()
            return log
        except IntegrityError as exc:
            derniere_erreur = exc
            # Le savepoint est annulé : la session reste utilisable et la
            # prochaine tentative relit la tête de chaîne (un concurrent a
            # peut-être pris le seq entre-temps).
    raise derniere_erreur  # type: ignore[misc]


def rechainera_org(db: Session, org_id: str) -> int:
    """
    Recalcule ``prev_hash``/``entry_hash`` de toutes les entrées chaînées
    d'une organisation, dans l'ordre de ``chain_seq``.

    Réservé aux mutations légitimes de champs hachés (ex. anonymisation
    RGPD de ``user_id`` à la suppression de compte) : sans recalcul, la
    chaîne serait rompue ; avec, l'intégrité reste vérifiable. Les lignes
    non chaînées (``chain_seq`` NULL) ne sont pas touchées.
    Retourne le nombre d'entrées retraitées.
    """
    entrees = db.execute(
        select(AuditLog)
        .where(AuditLog.org_id == org_id, AuditLog.chain_seq.is_not(None))
        .order_by(AuditLog.chain_seq)
    ).scalars().all()
    precedente_hash: Optional[str] = None
    for log in entrees:
        log.prev_hash = precedente_hash or GENESIS_HASH
        log.entry_hash = calculer_hash_entree(log)
        precedente_hash = log.entry_hash
    db.flush()
    return len(entrees)


def verifier_chaine_audit(
    db: Session, org_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Recalcule la chaîne d'audit et localise la première rupture.

    Retourne un rapport : ``ok``, ``entrees_verifiees``, ``non_chaines``
    (lignes historiques sans empreinte) et ``premiere_rupture`` (seq, id,
    raison) si la chaîne est compromise.
    """
    requete = select(AuditLog).order_by(AuditLog.org_id, AuditLog.chain_seq)
    if org_id is not None:
        requete = requete.where(AuditLog.org_id == org_id)
    entrees = db.execute(requete).scalars().all()

    par_org: Dict[str, List[AuditLog]] = {}
    non_chaines = 0
    for log in entrees:
        if log.chain_seq is None or not log.entry_hash:
            non_chaines += 1
            continue
        par_org.setdefault(log.org_id, []).append(log)

    rapport: Dict[str, Any] = {
        "ok": True,
        "entrees_verifiees": 0,
        "non_chaines": non_chaines,
        "organisations": {},
        "premiere_rupture": None,
    }

    for org, logs in par_org.items():
        precedente_hash: Optional[str] = None
        precedent_seq = 0
        org_ok = True
        for log in logs:
            rapport["entrees_verifiees"] += 1
            if log.chain_seq != precedent_seq + 1:
                org_ok = False
                rapport["premiere_rupture"] = {
                    "org_id": org, "chain_seq": log.chain_seq, "id": log.id,
                    "raison": f"saut de séquence (attendu {precedent_seq + 1})",
                }
                break
            if log.prev_hash != (precedente_hash or GENESIS_HASH):
                org_ok = False
                rapport["premiere_rupture"] = {
                    "org_id": org, "chain_seq": log.chain_seq, "id": log.id,
                    "raison": "prev_hash ne correspond pas à l'empreinte précédente",
                }
                break
            if calculer_hash_entree(log) != log.entry_hash:
                org_ok = False
                rapport["premiere_rupture"] = {
                    "org_id": org, "chain_seq": log.chain_seq, "id": log.id,
                    "raison": "empreinte recalculée différente (contenu altéré)",
                }
                break
            precedente_hash = log.entry_hash
            precedent_seq = log.chain_seq
        rapport["organisations"][org] = {
            "ok": org_ok,
            "entrees": len(logs),
            "dernier_chain_seq": logs[-1].chain_seq if logs else 0,
        }
        if not org_ok:
            rapport["ok"] = False

    if not rapport["ok"]:
        logger.warning(
            "[audit-chain] RUPTURE détectée : %s", rapport["premiere_rupture"])
    return rapport

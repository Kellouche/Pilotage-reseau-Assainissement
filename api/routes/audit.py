"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-14
Objet : Journal d'audit des actions utilisateurs, modifications et traçabilité
================================================================================
"""

import csv
import io
import json
from datetime import UTC, datetime
from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from api import crud, schemas
from api.core.security import TenantContext, require_role
from api.database import get_db
from api.models import AuditLog
from api.services.audit_chain import verifier_chaine_audit

router = APIRouter(prefix="/audit", tags=["Traçabilité / Audit"])


@router.get("/logs", response_model=List[schemas.AuditLogResponse])
def list_audit_logs(
    action: Optional[str] = Query(None, description="Filtrer par action (ex: network.import, anomaly.correct)"),
    target_type: Optional[str] = Query(None, description="Filtrer par type de cible (ex: regard, conduite)"),
    target_id: Optional[str] = Query(None, description="Filtrer par ID d'enregistrement cible"),
    user_id: Optional[str] = Query(None, description="Filtrer par utilisateur"),
    # Paramètres de rétrocompatibilité :
    operation: Optional[str] = Query(None, description="Alias rétrocompatible pour action"),
    table_name: Optional[str] = Query(None, description="Alias rétrocompatible pour target_type"),
    record_id: Optional[str] = Query(None, description="Alias rétrocompatible pour target_id"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer")),
):
    """
    Liste les logs d'audit avec filtres optionnels, strictement cloisonnés par organisation.
    Requiert au minimum le rôle 'viewer' au sein de l'organisation active.
    """
    query = db.query(AuditLog).filter(AuditLog.org_id == ctx.org_id)

    effective_action = action or operation
    if effective_action:
        query = query.filter(AuditLog.action == effective_action)

    effective_target_type = target_type or table_name
    if effective_target_type:
        query = query.filter(AuditLog.target_type == effective_target_type)

    effective_target_id = target_id or (str(record_id) if record_id is not None else None)
    if effective_target_id:
        query = query.filter(AuditLog.target_id == effective_target_id)

    if user_id:
        query = query.filter(AuditLog.user_id == user_id)

    logs = query.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()
    return logs


@router.get("/logs/{record_id}", response_model=List[schemas.AuditLogResponse])
def get_audit_logs_for_record(
    record_id: str,
    target_type: Optional[str] = Query(None, description="Type de cible (ex: regard, conduite)"),
    table_name: Optional[str] = Query(None, description="Alias rétrocompatible pour target_type"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer")),
):
    """
    Récupère l'historique d'un enregistrement par son identifiant ou identifiant cible,
    strictement cloisonné à l'organisation active.
    """
    effective_target_type = target_type or table_name
    query = db.query(AuditLog).filter(
        AuditLog.org_id == ctx.org_id,
        (AuditLog.target_id == str(record_id)) | (AuditLog.id == str(record_id))
    )
    if effective_target_type:
        query = query.filter(AuditLog.target_type == effective_target_type)

    logs = query.order_by(AuditLog.created_at.desc()).all()
    return logs


@router.get("/regards/{regard_id}/history", response_model=List[dict])
def get_regard_history(
    regard_id: Any,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer")),
):
    """
    Historique des versions d'un regard au sein de l'organisation.
    Applique la règle de 404 furtive si le regard n'appartient pas à l'organisation.
    """
    regard = crud.get_regard(db, regard_id, org_id=ctx.org_id)
    if not regard:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Regard non trouvé."
        )

    logs = db.query(AuditLog).filter(
        AuditLog.org_id == ctx.org_id,
        AuditLog.target_type.in_(["regard", "regards"]),
        AuditLog.target_id == str(regard_id)
    ).order_by(AuditLog.created_at.desc()).all()

    history = []
    for log in logs:
        entry = log.to_dict()
        entry["version"] = getattr(regard, "version", 1)
        entry["current_values"] = regard.to_dict() if hasattr(regard, "to_dict") else {}
        history.append(entry)

    return history


@router.get("/conduites/{conduite_id}/history", response_model=List[dict])
def get_conduite_history(
    conduite_id: Any,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("viewer")),
):
    """
    Historique des versions d'une canalisation au sein de l'organisation.
    Applique la règle de 404 furtive si la canalisation n'appartient pas à l'organisation.
    """
    conduite = crud.get_canalisation(db, conduite_id, org_id=ctx.org_id)
    if not conduite:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Canalisation non trouvée."
        )

    logs = db.query(AuditLog).filter(
        AuditLog.org_id == ctx.org_id,
        AuditLog.target_type.in_(["conduite", "conduites"]),
        AuditLog.target_id == str(conduite_id)
    ).order_by(AuditLog.created_at.desc()).all()

    history = []
    for log in logs:
        entry = log.to_dict()
        entry["version"] = getattr(conduite, "version", 1)
        entry["current_values"] = conduite.to_dict() if hasattr(conduite, "to_dict") else {}
        history.append(entry)

    return history


# ============================================================
# P2-23 — INFALSIFIABILITÉ : VÉRIFICATION ET EXPORT DE LA CHAÎNE
# ============================================================

@router.get("/chain/verify")
def verify_audit_chain_integrity(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("admin")),
):
    """
    Vérifie l'intégrité de la chaîne de hash des entrées d'audit de
    l'organisation active : recalcule chaque empreinte SHA-256 et chaque
    lien ``prev_hash``, puis localise la première rupture éventuelle.
    Réservé au rôle 'admin'.
    """
    return verifier_chaine_audit(db, ctx.org_id)


@router.get("/export")
def export_audit_logs(
    format: Literal["json", "csv"] = Query("json", description="Format d'export"),
    action: Optional[str] = Query(None),
    target_type: Optional[str] = Query(None),
    user_id: Optional[str] = Query(None),
    since: Optional[datetime] = Query(None, description="Entrées postérieures à (ISO 8601)"),
    until: Optional[datetime] = Query(None, description="Entrées antérieures à (ISO 8601)"),
    limit: int = Query(50000, ge=1, le=50000),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("admin")),
):
    """
    Exporte le journal d'audit de l'organisation avec ses empreintes de
    chaîne (``chain_seq``, ``prev_hash``, ``entry_hash``) — base de la
    vérification externe d'intégrité. Réservé au rôle 'admin'.
    """
    query = db.query(AuditLog).filter(AuditLog.org_id == ctx.org_id)
    if action:
        query = query.filter(AuditLog.action == action)
    if target_type:
        query = query.filter(AuditLog.target_type == target_type)
    if user_id:
        query = query.filter(AuditLog.user_id == user_id)
    if since:
        query = query.filter(AuditLog.created_at >= since)
    if until:
        query = query.filter(AuditLog.created_at <= until)

    logs = query.order_by(AuditLog.chain_seq.asc().nulls_last(), AuditLog.created_at.asc()).limit(limit).all()

    if format == "csv":
        tampon = io.StringIO()
        colonnes = [
            "chain_seq", "id", "created_at", "user_id", "action",
            "target_type", "target_id", "ip_address", "details",
            "prev_hash", "entry_hash",
        ]
        ecrivain = csv.DictWriter(tampon, fieldnames=colonnes)
        ecrivain.writeheader()
        for log in logs:
            ecrivain.writerow({
                "chain_seq": log.chain_seq,
                "id": log.id,
                "created_at": log.created_at.isoformat() if log.created_at else "",
                "user_id": log.user_id,
                "action": log.action,
                "target_type": log.target_type,
                "target_id": log.target_id,
                "ip_address": log.ip_address,
                "details": json.dumps(log.details or {}, ensure_ascii=False, sort_keys=True),
                "prev_hash": log.prev_hash,
                "entry_hash": log.entry_hash,
            })
        return Response(
            content=tampon.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=audit_logs_export.csv"},
        )

    return {
        "org_id": ctx.org_id,
        "exported_at": datetime.now(UTC).isoformat(),
        "count": len(logs),
        "logs": [log.to_dict() for log in logs],
    }

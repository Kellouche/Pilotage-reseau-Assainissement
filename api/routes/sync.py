"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-13
Objet : Endpoints de synchronisation bidirectionnelle mobile/terrain et bureau
================================================================================
"""

import logging
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from api import crud, crud_terrain, schemas
from api.core.modules_souscrits import require_module
from api.core.security import TenantContext, require_feature, require_role
from api.database import get_db
from api.websocket import manager

router = APIRouter(
    prefix="/sync",
    tags=["Synchronisation"],
    dependencies=[Depends(require_feature("has_mobile_access"))],
)


# ============================================================
# DELTA DOWNLOAD (client → server: "what changed since T?")
# ============================================================

logger = logging.getLogger(__name__)

@router.get("/delta", response_model=schemas.DeltaResponse, dependencies=[Depends(require_module("A"))])
def get_delta(
    since_version: int = Query(..., ge=0, description="Version client actuelle"),
    tables: str = Query("regards,conduites,rejets", description="Tables à synchroniser"),
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """
    Retourne les modifications depuis la version spécifiée.
    Pour synchronisation descendante (server → client, cloisonné par organisation).
    """
    table_list = [t.strip() for t in tables.split(",")]
    all_changes = []
    max_new_version = since_version

    for table in table_list:
        # Récupérer changements depuis version+1 (strictement filtrés par org_id)
        changes = crud.get_changes_since(db, table, since_version + 1, org_id=ctx.org_id)
        for change in changes:
            # Convertir en DeltaChange
            all_changes.append({
                "type": "update",  # pour POC, on ne gère que updates créés via API
                "layer": table,
                "feature_id": str(change.get("id") or change.get("fid")),
                "changes": change
            })

        # Version max de cette table pour l'organisation
        table_max_version = crud.get_max_version(db, table, org_id=ctx.org_id)
        if table_max_version > max_new_version:
            max_new_version = table_max_version

    return {
        "version": max_new_version,
        "timestamp": datetime.utcnow(),
        "changes": all_changes,
        "deleted_ids": []  # TODO: gérer suppressions
    }


# ============================================================
# DELTA UPLOAD (client → server: "here are my changes")
# ============================================================



from api.core.rate_limit import get_limiter

SYNC_COOLDOWN_SECONDS = 5
# P1-44 — fenêtre glissante partagée Redis (repli mémoire) : le compteur
# est identique pour tous les workers uvicorn, plus de dict par process.
_SYNC_LIMITER = get_limiter("sync_push", max_hits=1, window_s=SYNC_COOLDOWN_SECONDS)


def _resoudre_regard_push(db: Session, feature_id, changes: dict, org_id):
    """
    Résout le regard cible d'un push /sync.

    `feature_id` est ambigu : /delta émet la PK (`str(id)`) tandis que le
    terrain pousse le code métier — et les codes sont numériques
    ("1045"), donc `int(feature_id)` entrait en collision avec `regard.id`.

    Ordre de résolution :
    1. `changes["id"]` si présent — l'écho /delta inclut l'enregistrement
       complet (to_dict) qui auto-décrit sa PK ;
    2. code métier (contrat terrain/GPKG) ;
    3. PK numérique en repli.
    """
    pid = (changes or {}).get("id")
    if pid is not None:
        try:
            r = crud.get_regard(db, int(pid), org_id=org_id)
            if r is not None:
                return r
        except (TypeError, ValueError):
            pass
    code = str(feature_id)
    r = crud.get_regard_by_code(db, code, org_id=org_id)
    if r is not None:
        return r
    try:
        return crud.get_regard(db, int(code), org_id=org_id)
    except (TypeError, ValueError):
        return None


def _resoudre_conduite_push(db: Session, feature_id, changes: dict, org_id):
    """
    Même contrat que _resoudre_regard_push pour les conduites :
    `changes["id"]` (écho delta) > fid métier > PK numérique.
    `fid` étant une colonne Integer, les identifiants non numériques
    ne peuvent pas matcher — on évite aussi l'erreur de typage SQL.
    """
    pid = (changes or {}).get("id")
    if pid is not None:
        try:
            c = crud.get_canalisation(db, int(pid), org_id=org_id)
            if c is not None:
                return c
        except (TypeError, ValueError):
            pass
    fid_str = str(feature_id)
    if fid_str.isdigit():
        c = crud.get_canalisation_by_fid(db, fid_str, org_id=org_id)
        if c is not None:
            return c
        try:
            return crud.get_canalisation(db, int(fid_str), org_id=org_id)
        except (TypeError, ValueError):
            return None
    return None


@router.post("/push", response_model=schemas.SyncAck, dependencies=[Depends(require_module("A"))])
def push_changes(
    push: schemas.SyncPush,
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_role("field_operator")),
    db: Session = Depends(get_db)
):
    """
    Reçoit des modifications depuis un client mobile.
    Applique les changements avec résolution de conflits simple (cloisonné par organisation).
    """
    actor_id = getattr(ctx.actor, "id", None) if ctx.actor else "user"
    user_id = str(actor_id or ctx.org_id)

    # Rate limiting par utilisateur / organisation (partagé inter-workers)
    autorise, retry_after = _SYNC_LIMITER.allow(user_id)
    if not autorise:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Please wait {retry_after}s before next sync.",
            headers={"Retry-After": str(retry_after)},
        )

    accepted = 0
    rejected = 0
    conflicts = []

    for change in push.changes:
        try:
            layer = change.layer
            feature_id = change.feature_id
            changes = change.changes
            op_type = change.type

            if op_type == "delete":
                # TODO: gestion suppressions
                rejected += 1
                continue

            if layer == "regards":
                # Résolution code métier prioritaire (voir _resoudre_regard_push)
                regard = _resoudre_regard_push(db, change.feature_id, changes, ctx.org_id)

                if regard:
                    # P2-22 — politique de conflits des cotes : un écart
                    # > seuil est rejeté et consigné `a_valider_bureau`
                    # au lieu d'écraser la valeur en base (LWW aveugle).
                    from api.services.sync_conflits_service import (
                        consigner_conflits_cotes,
                        evaluer_conflits_cotes,
                    )
                    changes_acceptees, confs = evaluer_conflits_cotes(regard, changes, "regards")
                    for c in confs:
                        consigner_conflits_cotes(
                            db, org_id=ctx.org_id,
                            project_id=regard.network_id,
                            node_id=regard.code,
                            conflits=[c], user_id=user_id,
                            layer="regards", feature_id=change.feature_id)
                        conflicts.append({
                            "layer": layer, "feature_id": change.feature_id,
                            "type": "conflit_cote", "champ": c["champ"],
                            "ancienne_valeur": c["ancienne_valeur"],
                            "nouvelle_valeur": c["nouvelle_valeur"],
                            "ecart_m": c["ecart_m"],
                            "statut": "a_valider_bureau",
                        })
                    if changes_acceptees:
                        # Update
                        crud.update_regard(
                            db=db,
                            regard_id=regard.id,
                            update_data=changes_acceptees,
                            user_id=user_id,
                            org_id=ctx.org_id
                        )
                        accepted += 1
                    else:
                        # Tous les champs poussés étaient des cotes en conflit
                        rejected += 1
                else:
                    # Create
                    crud.create_regard(db, changes, user_id=user_id, org_id=ctx.org_id)
                    accepted += 1

            elif layer == "conduites":
                # Résolution fid métier prioritaire (voir _resoudre_conduite_push)
                canalisation = _resoudre_conduite_push(db, change.feature_id, changes, ctx.org_id)

                if canalisation:
                    # P2-22 — mêmes règles de conflit de cotes que regards
                    # (prof_fe_am/av) ; le nœud consigné est celui de la
                    # cote de fil d'eau concernée.
                    from api.services.sync_conflits_service import (
                        consigner_conflits_cotes,
                        evaluer_conflits_cotes,
                    )
                    changes_acceptees, confs = evaluer_conflits_cotes(canalisation, changes, "conduites")
                    for c in confs:
                        node_id = (canalisation.id_amont if c["champ"] == "prof_fe_am"
                                   else canalisation.id_aval)
                        consigner_conflits_cotes(
                            db, org_id=ctx.org_id,
                            project_id=canalisation.network_id,
                            node_id=node_id,
                            conflits=[c], user_id=user_id,
                            layer="conduites", feature_id=change.feature_id)
                        conflicts.append({
                            "layer": layer, "feature_id": change.feature_id,
                            "type": "conflit_cote", "champ": c["champ"],
                            "ancienne_valeur": c["ancienne_valeur"],
                            "nouvelle_valeur": c["nouvelle_valeur"],
                            "ecart_m": c["ecart_m"],
                            "statut": "a_valider_bureau",
                        })
                    if changes_acceptees:
                        crud.update_canalisation(
                            db=db,
                            canalisation_id=canalisation.id,
                            update_data=changes_acceptees,
                            user_id=user_id,
                            org_id=ctx.org_id
                        )
                        accepted += 1
                    else:
                        rejected += 1
                else:
                    crud.create_canalisation(db, changes, user_id=user_id, org_id=ctx.org_id)
                    accepted += 1

            elif layer == "inspections":
                crud_terrain.create_inspection(db, changes, user_id=user_id, org_id=ctx.org_id)
                accepted += 1

            elif layer == "incidents":
                if "id" in changes and changes["id"]:
                    crud_terrain.update_incident_status(
                        db=db,
                        incident_id=int(changes["id"]),
                        statut=changes.get("statut", "À traiter"),
                        user_id=user_id,
                        org_id=ctx.org_id
                    )
                    accepted += 1
                else:
                    crud_terrain.create_incident(db, changes, user_id=user_id, org_id=ctx.org_id)
                    accepted += 1

            else:
                rejected += 1

        except ValueError as ve:
            # Conflit ou erreur validation
            conflicts.append({
                "layer": change.layer,
                "feature_id": change.feature_id,
                "error": str(ve)
            })
            rejected += 1
        except Exception as e:
            logger.error(f"[SYNC ERROR] Failed to update {change.layer} {change.feature_id}: {repr(e)}")
            import traceback
            traceback.print_exc()
            rejected += 1

    # Nouvelle version globale pour cette organisation
    new_version = crud.get_max_version(db, "regards", org_id=ctx.org_id)
    new_version = max(new_version, crud.get_max_version(db, "conduites", org_id=ctx.org_id))

    logger.info(f"Push completed: accepted={accepted}, rejected={rejected}")

    # Notifier les clients WebSocket des modifications
    if accepted > 0:
        from datetime import datetime

        # Créer un message détaillé pour chaque modification acceptée
        messages = []
        change_index = 0

        for change in push.changes:
            if change_index >= accepted:
                break

            layer = change.layer
            feature_id = change.feature_id

            if layer == "regards":
                try:
                    regard = None
                    try:
                        regard = crud.get_regard(db, int(feature_id), org_id=ctx.org_id)
                    except (ValueError, TypeError):
                        regard = crud.get_regard_by_code(db, str(feature_id), org_id=ctx.org_id)
                    if regard:
                        # Format: Objet : Regard [CODE] [X,Y] -- DateTime
                        coord_x = regard.longitude if regard.longitude is not None else 0.0
                        coord_y = regard.latitude if regard.latitude is not None else 0.0
                        code = regard.code if regard.code else f'ID:{regard.id}'
                        timestamp = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')

                        message = f"Objet : Regard {code} [{coord_x:.6f},{coord_y:.6f}] -- {timestamp}"
                        messages.append(message)
                except Exception as e:
                    logger.error(f"Erreur récupération regard {feature_id}: {e}")

            elif layer == "conduites":
                try:
                    conduite = None
                    if isinstance(feature_id, int) or (isinstance(feature_id, str) and feature_id.isdigit()):
                        conduite = crud.get_canalisation(db, int(feature_id), org_id=ctx.org_id)
                    if not conduite:
                        conduite = crud.get_canalisation_by_fid(db, str(feature_id), org_id=ctx.org_id)

                    if conduite:
                        import re
                        wkt = getattr(conduite, "geometry_wkt", "")
                        coord_x, coord_y = 0.0, 0.0
                        if wkt:
                            matches = re.findall(r"([0-9.-]+)\s+([0-9.-]+)", wkt)
                            if matches:
                                coord_x, coord_y = float(matches[0][0]), float(matches[0][1])
                        fid = conduite.fid if conduite.fid else f'ID:{conduite.id}'
                        timestamp = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')
                        message = f"Objet : Conduite {fid} [{coord_x:.6f},{coord_y:.6f}] -- {timestamp}"
                        messages.append(message)
                except Exception as e:
                    logger.error(f"Erreur récupération conduite {feature_id}: {e}")

            change_index += 1

        # Calculer le nombre total de modifications
        total_modified = len(push.changes)

        # Diffuser le résumé d'abord
        summary_message = f"Modifications synchronisées: {accepted} acceptées"
        if total_modified > 1:
            summary_message += f" ({total_modified} points modifiés)"
        logger.info(f"Sending broadcast: {summary_message}")
        background_tasks.add_task(manager.broadcast, summary_message)

        # Puis diffuser chaque message détaillé
        for message in messages:
            logger.info(f"Sending broadcast: {message}")
            background_tasks.add_task(manager.broadcast, message)

    return {
        "accepted": accepted,
        "rejected": rejected,
        "new_version": new_version,
        "conflicts": conflicts if conflicts else None
    }


# ============================================================
# SESSION SYNC (pour mobile : enregistrer dernier sync)
# ============================================================

@router.post("/session", dependencies=[Depends(require_module("A"))])
def register_sync_session(
    device_id: str,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Enregistre/renvoie la session de synchronisation d'un appareil."""
    return {
        "device_id": device_id,
        "registered": True,
        "message": "Session enregistrée"
    }

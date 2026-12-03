"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : Politique de conflits des cotes pour la synchronisation terrain (P2-22).
         Remplace le Last-Write-Wins aveugle : un écart de cote > seuil est
         rejeté et consigné avec le statut `a_valider_bureau` (ADR 0007) au
         lieu d'écraser silencieusement la valeur en base.
================================================================================
"""

import logging
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from api.models import NodeCoteValidation

logger = logging.getLogger("swmm_platform.services.sync_conflits")

# Champs altimétriques soumis à la règle de conflit, par couche sync.
# regards   : profondeur (fil d'eau), profrad / hfermsol (champs hérités).
# conduites : prof_fe_am / prof_fe_av (cotes de fil d'eau amont/aval).
CHAMPS_COTE_PAR_COUCHE: Dict[str, frozenset] = {
    "regards": frozenset({"profondeur", "profrad", "hfermsol"}),
    "conduites": frozenset({"prof_fe_am", "prof_fe_av"}),
}

# Seuil d'écart (mètres) au-delà duquel une mise à jour de cote est
# traitée comme un conflit à arbitrer — ordre de grandeur de référence :
# ADR 0007 (« cote de radier créant une contre-pente artificielle de
# ~2 mètres »). En dessous, la correction terrain est acceptée (LWW).
SEUIL_CONFLIT_COTE_M = 2.0

# Statut du registre node_cote_validations pour les conflits de sync.
STATUT_CONFLIT_BUREAU = "a_valider_bureau"


def _est_nombre(val: Any) -> bool:
    try:
        float(val)
        return True
    except (TypeError, ValueError):
        return False


def evaluer_conflits_cotes(
    record: Any,
    changes: Dict[str, Any],
    layer: str,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Filtre `changes` pour la couche `layer` : tout champ cote dont l'écart
    avec la valeur en base dépasse SEUIL_CONFLIT_COTE_M est retiré des
    changements acceptés et retourné comme conflit.

    Retourne (changes_acceptées, conflits). Ne mute jamais `changes`.
    """
    champs = CHAMPS_COTE_PAR_COUCHE.get(layer, frozenset())
    if not champs:
        return dict(changes), []

    acceptes: Dict[str, Any] = {}
    conflits: List[Dict[str, Any]] = []

    for champ, nouvelle_valeur in changes.items():
        if champ not in champs:
            acceptes[champ] = nouvelle_valeur
            continue

        ancienne = getattr(record, champ, None)
        if (
            ancienne is None
            or nouvelle_valeur is None
            or not _est_nombre(ancienne)
            or not _est_nombre(nouvelle_valeur)
        ):
            # Pas de base de comparaison fiable → pas de conflit détectable,
            # la valeur est acceptée (comportement LWW historique).
            acceptes[champ] = nouvelle_valeur
            continue

        ecart = abs(float(nouvelle_valeur) - float(ancienne))
        if ecart > SEUIL_CONFLIT_COTE_M:
            conflits.append({
                "champ": champ,
                "ancienne_valeur": float(ancienne),
                "nouvelle_valeur": float(nouvelle_valeur),
                "ecart_m": round(ecart, 3),
            })
        else:
            acceptes[champ] = nouvelle_valeur

    return acceptes, conflits


def consigner_conflits_cotes(
    db: Session,
    org_id: Optional[str],
    project_id: Optional[str],
    node_id: Optional[str],
    conflits: List[Dict[str, Any]],
    user_id: Optional[str] = None,
    layer: str = "regards",
    feature_id: Any = None,
) -> None:
    """
    Consigne chaque conflit de cote :
    - NodeCoteValidation (statut `a_valider_bureau`) quand l'identité du
      nœud et du projet est connue — visible dans le registre des cotes
      suspectes pour arbitrage bureau ;
    - AuditLog immuable `terrain.sync.cote_conflit` dans tous les cas.
    """
    from api.crud import log_audit

    for c in conflits:
        champ = c["champ"]
        if project_id and node_id:
            try:
                rec = (
                    db.query(NodeCoteValidation)
                    .filter(
                        NodeCoteValidation.project_id == project_id,
                        NodeCoteValidation.org_id == org_id,
                        NodeCoteValidation.node_id == str(node_id),
                        NodeCoteValidation.champ == champ,
                    )
                    .first()
                )
                if rec is None:
                    rec = NodeCoteValidation(
                        org_id=org_id,
                        project_id=project_id,
                        node_id=str(node_id),
                        champ=champ,
                    )
                    db.add(rec)
                rec.valeur_brute = float(c["nouvelle_valeur"])
                rec.valeur_suggeree = float(c["ancienne_valeur"])
                # On préserve valeur_validee : si le bureau avait déjà
                # arbitré, son choix n'est pas effacé par un nouveau conflit.
                rec.statut = STATUT_CONFLIT_BUREAU
                rec.motif_suspicion = (
                    f"Conflit de synchronisation terrain : valeur poussée "
                    f"{c['nouvelle_valeur']:.2f} m vs {c['ancienne_valeur']:.2f} m en base "
                    f"(écart {c['ecart_m']:.2f} m > seuil {SEUIL_CONFLIT_COTE_M:.1f} m) — "
                    f"modification rejetée, en attente d'arbitrage bureau"
                )
            except Exception as e:
                logger.warning("Consignation NodeCoteValidation impossible (%s) : %s", node_id, e)

        log_audit(
            db=db,
            action="terrain.sync.cote_conflit",
            org_id=org_id,
            user_id=user_id,
            target_type=layer,
            target_id=str(feature_id) if feature_id is not None else None,
            details={
                "node_id": str(node_id) if node_id else None,
                "champ": champ,
                "ancienne_valeur": c["ancienne_valeur"],
                "nouvelle_valeur": c["nouvelle_valeur"],
                "ecart_m": c["ecart_m"],
                "seuil_m": SEUIL_CONFLIT_COTE_M,
                "statut": STATUT_CONFLIT_BUREAU,
            },
        )

    try:
        db.commit()
    except Exception:
        db.rollback()

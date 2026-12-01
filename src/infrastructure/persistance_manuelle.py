"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-30
Objet : Module de sauvegarde et persistance des corrections manuelles (Multi-Tenant)

P1-46 : stockage primaire en base (`bassins_manuels`, table isolée par
`org_id`) pour un fonctionnement multi-conteneurs sans volume partagé.
Le JSON local (`data/manual_overrides*`) est conservé comme repli quand la
base est injoignable (scripts hors-ligne, tests unitaires isolés) et comme
source de migration (P1-47).
================================================================================
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("swmm_platform.infrastructure.persistance_manuelle")

DATA_DIR = Path("data")
OVERRIDES_FILE = DATA_DIR / "manual_overrides.json"


def _resoudre_fichier_overrides(org_id: Optional[str] = None) -> Path:
    """
    Résout le fichier JSON de stockage des bassins manuels (repli fichier) :
    - Si org_id est fourni : partitionné sous data/manual_overrides/{org_id}.json
    - Si org_id est None : repli vers OVERRIDES_FILE (legacy / monkeypatch tests)
    """
    if org_id:
        clean_org = "".join(c for c in str(org_id) if c.isalnum() or c in ("-", "_"))
        if clean_org:
            (DATA_DIR / "manual_overrides").mkdir(parents=True, exist_ok=True)
            return DATA_DIR / "manual_overrides" / f"{clean_org}.json"
    return OVERRIDES_FILE


def _cle_org(org_id: Optional[str]) -> str:
    return str(org_id) if org_id else ""


# ---------------------------------------------------------------------------
# Backend base de données (primaire — P1-46)
# ---------------------------------------------------------------------------

def _session_db():
    """Session DB paresseuse — None si la couche API/DB est indisponible."""
    try:
        from api.database import SessionLocal
        return SessionLocal()
    except Exception:
        return None


def _sauvegarder_db(data: Dict[str, Any], org_id: Optional[str]) -> Optional[Dict[str, Any]]:
    db = _session_db()
    if db is None:
        return None
    try:
        from api.models import BassinManuel
        from sqlalchemy import func, select
        from sqlalchemy.exc import IntegrityError

        cle = _cle_org(org_id)
        for _essai in range(3):
            max_id = db.execute(
                select(func.max(BassinManuel.bassin_id)).where(BassinManuel.org_id == cle)
            ).scalar() or 0
            nouveau_id = int(max_id) + 1

            payload = dict(data)
            payload["id"] = nouveau_id
            if org_id:
                payload["org_id"] = str(org_id)

            ligne = BassinManuel(
                org_id=cle,
                project_id=payload.get("project_id"),
                bassin_id=nouveau_id,
                payload=payload,
            )
            try:
                with db.begin_nested():
                    db.add(ligne)
                    db.flush()
                db.commit()
                return payload
            except IntegrityError:
                # Course concurrente sur (org_id, bassin_id) : recalculer et réessayer
                continue
        return None
    except Exception as e:
        db.rollback()
        logger.warning("[persistance_manuelle] Écriture DB impossible, repli fichier : %s", e)
        return None
    finally:
        db.close()


def _charger_db(org_id: Optional[str]) -> Optional[List[Dict[str, Any]]]:
    db = _session_db()
    if db is None:
        return None
    try:
        from api.models import BassinManuel
        from sqlalchemy import select

        rows = db.execute(
            select(BassinManuel)
            .where(BassinManuel.org_id == _cle_org(org_id))
            .order_by(BassinManuel.bassin_id)
        ).scalars().all()
        return [dict(r.payload) for r in rows]
    except Exception as e:
        logger.warning("[persistance_manuelle] Lecture DB impossible, repli fichier : %s", e)
        return None
    finally:
        db.close()


def _supprimer_db(bassin_id: Any, org_id: Optional[str]) -> Optional[bool]:
    if isinstance(bassin_id, str) and bassin_id.startswith("M_"):
        try:
            bassin_id = int(bassin_id.split("_")[1])
        except (ValueError, IndexError):
            return None
    try:
        b_id_int = int(bassin_id)
    except (ValueError, TypeError):
        return False

    db = _session_db()
    if db is None:
        return None
    try:
        from api.models import BassinManuel
        from sqlalchemy import delete, select

        cle = _cle_org(org_id)
        row = db.execute(
            select(BassinManuel).where(
                BassinManuel.org_id == cle,
                BassinManuel.bassin_id == b_id_int,
            )
        ).scalars().first()
        if row is None:
            return False
        db.execute(delete(BassinManuel).where(BassinManuel.id == row.id))
        db.commit()
        return True
    except Exception as e:
        db.rollback()
        logger.warning("[persistance_manuelle] Suppression DB impossible, repli fichier : %s", e)
        return None
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Backend fichier (repli — et source de migration P1-47)
# ---------------------------------------------------------------------------

def initialiser_stockage(org_id: Optional[str] = None) -> Path:
    target = _resoudre_fichier_overrides(org_id)
    if not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with open(target, "w", encoding="utf-8") as f:
            json.dump([], f)
    return target


def _sauvegarder_fichier(data: Dict[str, Any], org_id: Optional[str]) -> Dict[str, Any]:
    target = initialiser_stockage(org_id)
    try:
        with open(target, encoding="utf-8") as f:
            overrides = json.load(f)
    except Exception:
        overrides = []

    # Ajouter un ID unique par organisation
    max_id = max([b.get("id", 0) for b in overrides if isinstance(b.get("id"), int)], default=0)
    data["id"] = max_id + 1
    if org_id:
        data["org_id"] = str(org_id)
    overrides.append(data)

    with open(target, "w", encoding="utf-8") as f:
        json.dump(overrides, f, indent=4, ensure_ascii=False)
    return data


def _charger_fichier(org_id: Optional[str]) -> List[Dict[str, Any]]:
    target = _resoudre_fichier_overrides(org_id)
    if not target.exists():
        return []
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _supprimer_fichier(bassin_id: Any, org_id: Optional[str]) -> bool:
    """Supprime un bassin par son ID (peut être 'M_1' ou 1). Retourne True si trouvé et supprimé, False sinon."""
    if isinstance(bassin_id, str) and bassin_id.startswith("M_"):
        try:
            bassin_id = int(bassin_id.split("_")[1])
        except (ValueError, IndexError):
            return False
    try:
        b_id_int = int(bassin_id)
    except (ValueError, TypeError):
        return False

    target = _resoudre_fichier_overrides(org_id)
    overrides = _charger_fichier(org_id)
    new_overrides = [b for b in overrides if b.get("id") != b_id_int]

    if len(new_overrides) == len(overrides):
        return False

    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(new_overrides, f, indent=4, ensure_ascii=False)
    return True


# ---------------------------------------------------------------------------
# API publique — DB d'abord, fichier en repli
# ---------------------------------------------------------------------------

def sauvegarder_bassin_manuel(data: Dict[str, Any], org_id: Optional[str] = None) -> Dict[str, Any]:
    res = _sauvegarder_db(data, org_id)
    if res is not None:
        return res
    return _sauvegarder_fichier(data, org_id)


def charger_bassins_manuels(org_id: Optional[str] = None) -> List[Dict[str, Any]]:
    res = _charger_db(org_id)
    if res is not None:
        return res
    return _charger_fichier(org_id)


def supprimer_bassin_manuel(bassin_id: Any, org_id: Optional[str] = None) -> bool:
    """Supprime un bassin par son ID (peut être 'M_1' ou 1). Retourne True si trouvé et supprimé, False sinon."""
    res = _supprimer_db(bassin_id, org_id)
    if res is not None:
        return res
    return _supprimer_fichier(bassin_id, org_id)

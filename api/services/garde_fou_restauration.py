"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : P2-37 — verdict du garde-fou (Agent 0) aligné sur le paramétrage
        COURANT du projet lorsqu'une simulation est restaurée (cache disque,
        déduplication par param_hash, cache-hit asynchrone).

Le paramétrage garde-fou n'entre pas dans l'empreinte de cache : un simple
changement de seuil ne doit pas relancer SWMM. En contrepartie, à chaque
restauration, le verdict est recalculé (sans moteur) si la configuration
qui l'a produit diffère de la configuration effective du projet.
================================================================================
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, Optional

from api.services.garde_fou_service import (
    CHECKS_ACTIFS_DEFAUT,
    config_effective,
    seuils_par_defaut,
)

logger = logging.getLogger(__name__)

MOTIF_RESTAURATION = "garde_fou_restauration_resultat"


def _normaliser(seuils: Dict[str, Any], checks: Dict[str, Any]):
    """Signature comparable (flottants arrondis, booléens) d'une config."""
    s = {}
    for k, v in (seuils or {}).items():
        try:
            s[k] = round(float(v), 9)
        except (TypeError, ValueError):
            s[k] = v
    c = {k: bool(v) for k, v in (checks or {}).items()}
    return s, c


def config_verdict_a_jour(verdict: Dict[str, Any],
                          cfg_effective: Dict[str, Any]) -> bool:
    """
    Vrai si le verdict stocké a été produit avec `cfg_effective`.

    - trace absente (`config_garde_fou` = None) → verdict calculé avec les
      constantes de l'agent, identiques aux défauts du catalogue ;
    - trace sans `checks_actives` (verdicts antérieurs à P2-37) → contrôles
      inconnus : considéré comme non à jour, recalcul unique.
    """
    if not isinstance(verdict, dict) or not verdict.get("fiabilite_modele"):
        return False
    trace = verdict.get("config_garde_fou")
    if trace is None:
        stocke = _normaliser(seuils_par_defaut(), CHECKS_ACTIFS_DEFAUT)
    else:
        if not isinstance(trace, dict) or "checks_actives" not in trace:
            return False
        stocke = _normaliser(trace.get("seuils") or {},
                             trace.get("checks_actives") or {})
    courant = _normaliser(cfg_effective.get("seuils") or {},
                          cfg_effective.get("checks_actives") or {})
    return stocke == courant


def rafraichir_verdict_garde_fou(data: Dict[str, Any],
                                 garde_fou_config: Optional[Dict[str, Any]]
                                 ) -> bool:
    """
    Recalcule en place le verdict de l'Agent 0 de `data` si la configuration
    effective du projet a changé depuis son calcul. Retourne True si le
    verdict a été remplacé. N'échoue jamais : un incident laisse le verdict
    d'origine (journalisé).
    """
    if not isinstance(data, dict):
        return False
    agents = data.get("agents_expertise")
    if not isinstance(agents, dict):
        return False
    ancien = agents.get("controle_modele_hydraulique") or {}
    cfg = config_effective(garde_fou_config)
    if config_verdict_a_jour(ancien, cfg):
        return False
    try:
        from src.domain.agents_expertise.agent_hydraulicien_garde_fou import (
            AgentHydraulicienGardeFou,
        )
        gf = AgentHydraulicienGardeFou().analyser(data, config=cfg)
    except Exception as e:
        logger.warning("Garde-fou : recalcul à la restauration impossible : %s", e)
        return False
    agents["controle_modele_hydraulique"] = {
        **gf,
        "audit_automatique": {
            "date": datetime.now(UTC).isoformat(),
            "motif": MOTIF_RESTAURATION,
            "verdict_precedent": ancien.get("fiabilite_modele"),
        },
    }
    meta = data.get("meta")
    if isinstance(meta, dict):
        meta["garde_fou_config"] = garde_fou_config or None
    logger.info("Garde-fou : verdict recalculé à la restauration (%s → %s)",
                ancien.get("fiabilite_modele"), gf.get("fiabilite_modele"))
    return True


def maj_kpis_verdict(sim: Any, data: Dict[str, Any]) -> None:
    """Reporte le verdict courant de `data` dans `sim.summary_kpis`."""
    gf = ((data.get("agents_expertise") or {})
          .get("controle_modele_hydraulique") or {})
    audit = gf.get("audit_automatique") or {}
    kpis = dict(sim.summary_kpis or {})
    kpis["fiabilite_modele"] = gf.get("fiabilite_modele")
    kpis["fiabilite_anomalies"] = gf.get("nb_anomalies", 0)
    kpis["audit_garde_fou"] = {
        "date": audit.get("date") or datetime.now(UTC).isoformat(),
        "verdict_precedent": audit.get("verdict_precedent"),
        "anomalies": [a.get("code") for a in (gf.get("anomalies") or [])],
    }
    sim.summary_kpis = kpis


def persister_verdict_restaure(db: Any, project: Any, data: Dict[str, Any],
                               cache_file: Optional[Path] = None,
                               sim: Any = None) -> None:
    """
    Persiste un verdict recalculé pour que l'historique et les restaurations
    suivantes le voient : réécriture du fichier de résultat et des
    `summary_kpis` des simulations du projet qui pointent dessus.
    """
    from api.models import Simulation
    from api.services.garde_fou_service import _persister_resultat

    try:
        cibles = []
        if sim is not None:
            _persister_resultat(sim, data)
            cibles.append(sim)
        elif cache_file is not None:
            p = Path(cache_file)
            if p.is_file():
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
            cibles = (db.query(Simulation)
                      .filter(Simulation.project_id == project.id,
                              Simulation.results_s3_key == str(p.resolve()))
                      .all())
        for s in cibles:
            maj_kpis_verdict(s, data)
        if cibles:
            db.commit()
    except Exception as e:
        logger.warning("Garde-fou : persistance du verdict recalculé impossible : %s", e)
        try:
            db.rollback()
        except Exception:
            pass


def synchroniser_verdict_restaure(db: Any, project: Any, data: Dict[str, Any],
                                  cache_file: Optional[Path] = None,
                                  sim: Any = None) -> bool:
    """Recalcule le verdict d'un résultat restauré et le persiste s'il change."""
    if not rafraichir_verdict_garde_fou(
            data, getattr(project, "garde_fou_config", None)):
        return False
    persister_verdict_restaure(db, project, data, cache_file=cache_file, sim=sim)
    return True

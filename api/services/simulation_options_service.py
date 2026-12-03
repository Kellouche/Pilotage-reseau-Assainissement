"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : Résolution unifiée des options avancées de simulation —
        P2-14 paramètres hydrologiques (requête > projet > défauts),
        P2-15 imperméabilisation par occupation du sol, P2-16 pente des
        sous-bassins depuis le MNT. Appelée par la route /run (chemin
        synchrone) et par executer_en_async (worker) AVANT l'empreinte
        de cache : chaque option résolue entre dans le hash. Une option
        explicitement demandée mais sans source exploitable lève
        OptionsSimulationRefusees — jamais de repli silencieux.
================================================================================
"""

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("swmm_platform.services.simulation_options")


class OptionsSimulationRefusees(Exception):
    """Option de simulation demandée mais non résolvable (→ 422 / échec)."""

    def __init__(self, status_code: int, detail: Any):
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


def resoudre_options_avancees(
    db, org_id: str, proj: Optional[Any], params: Any
) -> Dict[str, Any]:
    """
    Résout hydro_params / occupation_sol / pente_mnt pour une requête
    de simulation. `params` expose les attributs du contrat
    SimulationRunRequest (payload route ou params_exec du worker).

    Retourne {
        "hydro_params": dict|None, "hydro_provenance": dict|None,
        "occupation_sol": dict|None, "pente_mnt": dict|None,
    }.
    """
    out: Dict[str, Any] = {
        "hydro_params": None,
        "hydro_provenance": None,
        "occupation_sol": None,
        "pente_mnt": None,
    }

    # --- P2-14 : paramètres hydrologiques (requête > projet > défauts) ---
    hydro_params_eff = None
    hydro_provenance = None
    if proj is not None:
        from api.services.hydro_config_service import resoudre_hydro_params
        hydro_params_eff, hydro_provenance = resoudre_hydro_params(
            proj, getattr(params, "hydro_params", None)
            or (params.get("hydro_params") if isinstance(params, dict) else None))
    out["hydro_params"] = hydro_params_eff
    out["hydro_provenance"] = hydro_provenance

    if proj is None:
        for opt in ("occupation_sol", "pente_mnt"):
            if getattr(params, opt, None) or (
                    isinstance(params, dict) and params.get(opt)):
                raise OptionsSimulationRefusees(
                    422, f"Option « {opt} » indisponible : aucun projet résolu.")
        return out

    # --- P2-15 : imperméabilisation par occupation du sol ---
    _occ_demande = getattr(params, "occupation_sol", None)
    if _occ_demande is None and isinstance(params, dict):
        _occ_demande = params.get("occupation_sol")
    if _occ_demande:
        from api.services.aux_impermeabilisation_service import (
            preparer_occupation_sol,
        )
        _layer = getattr(params, "occupation_layer_id", None)
        _col = getattr(params, "occupation_colonne", None)
        if isinstance(params, dict):
            _layer = _layer or params.get("occupation_layer_id")
            _col = _col or params.get("occupation_colonne")
        _defaut = float((hydro_params_eff or {}).get("imperv_pct") or 65.0)
        _occ = preparer_occupation_sol(
            db, org_id, proj.id, layer_id=_layer, colonne=_col,
            defaut_pct=_defaut)
        if _occ.get("statut") != "ok":
            raise OptionsSimulationRefusees(422, {
                "message": f"Couche d'occupation du sol refusée : {_occ.get('raison')}",
                "statut_occupation": _occ.get("statut"),
            })
        out["occupation_sol"] = _occ

    # --- P2-16 : pente des sous-bassins depuis le MNT ---
    _pente_demande = getattr(params, "pente_mnt", None)
    if _pente_demande is None and isinstance(params, dict):
        _pente_demande = params.get("pente_mnt")
    if _pente_demande:
        from api.services.aux_pente_mnt_service import preparer_pente_mnt
        _layer = getattr(params, "pente_mnt_layer_id", None)
        if isinstance(params, dict):
            _layer = _layer or params.get("pente_mnt_layer_id")
        _defaut = float(
            (hydro_params_eff or {}).get("pente_sous_bassin_pct") or 0.5)
        _pente = preparer_pente_mnt(
            db, org_id, proj.id, layer_id=_layer, defaut_pct=_defaut)
        if _pente.get("statut") != "ok":
            raise OptionsSimulationRefusees(422, {
                "message": f"Source MNT refusée : {_pente.get('raison')}",
                "statut_pente_mnt": _pente.get("statut"),
            })
        out["pente_mnt"] = _pente

    return out

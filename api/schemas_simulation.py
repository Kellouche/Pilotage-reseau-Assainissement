"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-04
Objet : Schéma de requête de simulation SWMM (SimulationRunRequest) —
        extrait de api/routes/simulations_run.py pour respecter la limite
        de 600 lignes (P2-24). Ré-exporté par les modules routes pour
        compatibilité des imports existants.
================================================================================
"""

from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel


class SimulationRunRequest(BaseModel):
    scenario_key: str = "pluie_decennale"
    duree_heures: Optional[float] = None
    pas_routage_sec: int = 5
    cluster_id: Optional[Union[int, str]] = None
    bassin_ref: Optional[str] = None
    pente_moyenne_pct: Optional[float] = 1.0
    buffer_m: Optional[float] = 35.0
    valider_raccordement: Optional[bool] = True
    typologie_sol: Optional[str] = "habitat_mixte"
    imperv_pct: Optional[float] = None
    intensite_max_mmh: Optional[float] = None
    station_id: Optional[str] = "chlef_anrh_siege"
    raccordements_orphelins: Optional[List[Dict[str, Any]]] = None
    force_recalculate: Optional[bool] = False
    # LOT P0.1 — projet explicite (requis si plusieurs projets actifs)
    project_id: Optional[str] = None
    # Paramètres de simulation d'un Bulletin Météorologique Spécial (BMS ONM)
    bms_mode: Optional[bool] = False
    bms_vigilance: Optional[str] = "orange"
    bms_cumul_mm: Optional[float] = 30.0
    bms_heure_debut: Optional[str] = "07:00"
    bms_heure_fin: Optional[str] = "21:00"
    bms_duree_heures: Optional[float] = None
    bms_profil: Optional[str] = "cloche"
    # Date du bulletin BMS (YYYY-MM-DD) — métadonnée de traçabilité,
    # propagée dans meta.bms_info et l'ordre de mission PDF.
    bms_date: Optional[str] = None
    # LOT P1.3 — apports de temps sec (DWF) : injectés par défaut quand le
    # projet en possède d'actifs ; False = désactivation explicite.
    dwf_actif: Optional[bool] = None
    # LOT A3-DWF — simulation flexible : si True, exclut les apports DWF incompatibles
    # au lieu d'interrompre en HTTP 422.
    dwf_compatibles_seulement: Optional[bool] = False
    # Option C (docs/SHP.md §7bis) — altimétrie terrain IDW dans le .inp :
    # opt-in explicite, jamais automatique ; couche optionnelle.
    altimetrie_terrain: Optional[bool] = False
    altimetrie_layer_id: Optional[str] = None
    # État physique du réseau (Colmatage & Vieillissement)
    etat_reseau: Optional[Dict[str, Any]] = None
    # P2-14 — surcharge hydrologique par requête (Horton, imperv, pente,
    # largeur, buffer) ; prioritaire sur projects.hydro_config, lui-même
    # prioritaire sur les défauts moteur (« par défaut — à valider »).
    hydro_params: Optional[Dict[str, Any]] = None
    # P2-15 — imperméabilisation par occupation du sol : opt-in explicite.
    # `occupation_sol=True` active la couche auxiliaire `occupation_sol`
    # (ou `bv_officiel`) du projet ; `occupation_layer_id`/`occupation_colonne`
    # permettent de cibler une couche et sa colonne de classes.
    occupation_sol: bool = False
    occupation_layer_id: Optional[str] = None
    occupation_colonne: Optional[str] = None
    # P2-16 — pente des sous-bassins depuis le MNT (grille IDW des points
    # cotés) : opt-in explicite ; `pente_mnt_layer_id` cible une couche
    # altimetrie_points précise. Repli sur pente_sous_bassin_pct tracé.
    pente_mnt: bool = False
    pente_mnt_layer_id: Optional[str] = None
    # P2-17 — seuils du bilan de continuité : {"avertissement_pct": 2.0,
    # "bloquant_pct": 5.0} par défaut ; ≥ seuil bloquant → rapport non
    # certifiable (compliance_continuity = False).
    seuils_continuite: Optional[Dict[str, Any]] = None
    # P2-18 — analyse de sensibilité OAT (±20 %, 8 solves SWMM
    # supplémentaires) : active par défaut, False pour la désactiver.
    sensibilite_oat: Optional[bool] = None
    # P2-20 — scénario Avant/Après curage : relance le même jeu de
    # paramètres à l'état nominal et renvoie un comparatif de KPIs.
    # Opt-in (double le coût solve), sans effet si l'état est nominal.
    comparaison_etat: Optional[bool] = None
    # Mode de lancement : "express_defauts" quand la simulation part du
    # bouton « Simulation express » (paramètres 100 % par défaut) —
    # persisté dans parameters pour le badge historique ; null sinon.
    mode_lancement: Optional[str] = None


SimulationRunRequest.model_rebuild()

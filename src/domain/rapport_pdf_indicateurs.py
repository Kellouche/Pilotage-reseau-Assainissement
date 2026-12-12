"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-12
Objet : Indicateurs du rapport d'expertise PDF (P3-35) — source UNIQUE de
        tous les chiffres imprimés, dérivés des résultats SWMM stockés et
        des sorties des agents (volet décisionnel recalculé). Aucune valeur
        par défaut « plausible » : une donnée absente vaut None (« n.c. »).
================================================================================
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


def _f(val: Any) -> Optional[float]:
    try:
        return None if val is None or val == "" else float(val)
    except (TypeError, ValueError):
        return None


@dataclass
class Indicateurs:
    """Faits chiffrés du rapport (None = non calculable / non fourni)."""
    # identification
    projet: str = "Réseau urbain"
    bassin: str = "Bassin versant"
    organisme: Optional[str] = None
    reference: str = "DP-SANS-REF"
    date_edition: str = ""
    date_simulation: Optional[str] = None
    # périmètre
    surface_ha: Optional[float] = None
    nb_conduites: Optional[int] = None
    nb_regards: Optional[int] = None
    nb_exutoires: Optional[int] = None
    nb_sous_bassins: Optional[int] = None
    lineaire_reseau_m: Optional[float] = None
    # pluie
    scenario: Optional[str] = None
    periode_retour: Optional[str] = None
    intensite_max_mmh: Optional[float] = None
    cumul_mm: Optional[float] = None
    duree_h: Optional[float] = None
    station: Optional[str] = None
    # bilans
    debit_pointe_m3s: Optional[float] = None
    heure_pointe: Optional[str] = None
    vol_pluie_m3: Optional[float] = None
    vol_ruissele_m3: Optional[float] = None
    vol_infiltre_m3: Optional[float] = None
    vol_rejete_m3: Optional[float] = None
    coef_ruissellement: Optional[float] = None
    q_rationnel_m3s: Optional[float] = None
    coherence_pluie_debit: Optional[str] = None
    continuite_statut: Optional[str] = None
    continuite_erreur_pct: Optional[float] = None
    # désordres
    regards_debordants: List[Dict[str, Any]] = field(default_factory=list)
    nb_debordements: int = 0
    # P3-42 — regards au déversement mesuré par SWMM (> 0 m³ ; résolution ≈ 1 m³)
    nb_deversants: int = 0
    vol_deborde_m3: float = 0.0
    duree_submersion_max_h: Optional[float] = None
    regard_plus_critique: Optional[str] = None
    nb_regards_en_charge: int = 0
    nb_troncons_charge: int = 0
    lineaire_charge_m: Optional[float] = None
    lineaire_charge_pct: Optional[float] = None
    taux_charge_max: Optional[float] = None
    nb_goulots: int = 0
    nb_erosion: int = 0
    nb_autocurage_faible: int = 0
    vitesse_max_ms: Optional[float] = None
    # programme
    budget_plan_dzd: Optional[float] = None
    cout_stockage_dzd: Optional[float] = None   # rétention de la variante recommandée (P2-41)
    enveloppe_dzd: Optional[float] = None       # plan + stockage : « Enveloppe globale » de la note de décision
    cout_gc_dzd: Optional[float] = None
    lineaire_recalibre_m: Optional[float] = None
    nb_troncons_recalibres: int = 0
    volume_tampon_m3: Optional[float] = None
    nb_p1: int = 0
    nb_p2: int = 0
    nb_p3: int = 0
    # qualité des données
    part_profondeurs_estimees_pct: Optional[float] = None
    source_altimetrique: Optional[str] = None
    params_par_defaut: List[str] = field(default_factory=list)
    anomalies_modele: List[Dict[str, Any]] = field(default_factory=list)
    fiabilite_modele: Optional[str] = None


_LIBELLES_PARAMS = {
    "horton_f0": "capacité d'infiltration initiale f0",
    "horton_fc": "capacité d'infiltration finale fc",
    "horton_k": "constante de décroissance k",
    "imperv_pct": "taux d'imperméabilisation",
    "pente_sous_bassin_pct": "pente des sous-bassins",
    "largeur_m": "largeur caractéristique",
    "buffer_m": "tampon de délimitation Voronoï",
}


def calculer_indicateurs(sim: Dict[str, Any], agents: Dict[str, Any],
                         project_name: Optional[str] = None,
                         organisme: Optional[str] = None) -> Indicateurs:
    """Construit les indicateurs depuis la simulation et les agents recalculés."""
    from src.domain.rapport_carte_geometrie import compter_elements_modele
    meta = sim.get("meta") or {}
    kpis = sim.get("kpis") or sim
    diag = agents.get("diagnostic_causal") or {}
    gc = agents.get("prescriptions_genie_civil") or {}
    lid = agents.get("solutions_hydrologie_durable") or {}
    risk = (agents.get("matrice_risques") or {}).get("synthese") or {}
    ctrl = agents.get("controle_modele_hydraulique") or {}
    prov = sim.get("provenance") or {}

    ind = Indicateurs()
    ind.projet = project_name or sim.get("project_name") or meta.get("project_name") or ind.projet
    ind.bassin = meta.get("bassin_nom") or meta.get("cluster_nom") or ind.bassin
    ind.organisme = organisme
    sid = str(sim.get("simulation_id") or sim.get("id") or prov.get("inp_sha256") or "")
    ind.reference = f"DP-{sid.replace('-', '')[:8].upper()}" if sid else ind.reference
    ind.date_edition = datetime.now().strftime("%d/%m/%Y")
    executee = prov.get("executed_at_utc")
    if executee:
        try:
            ind.date_simulation = datetime.fromisoformat(str(executee)).strftime("%d/%m/%Y %H:%M UTC")
        except ValueError:
            ind.date_simulation = str(executee)

    comptes = compter_elements_modele(meta.get("inp_content") or sim.get("inp_content") or "")
    ind.nb_conduites = comptes.get("conduites") or meta.get("conduits_count")
    ind.nb_regards = comptes.get("regards") or meta.get("junctions_count")
    ind.nb_exutoires = comptes.get("exutoires") or meta.get("outfalls_count")
    ind.nb_sous_bassins = meta.get("subcatchments_count")
    ind.surface_ha = _f(meta.get("total_area_ha") or meta.get("surface_totale_ha"))
    ind.lineaire_reseau_m = _f(kpis.get("total_network_length_m"))

    ind.scenario = meta.get("pluvio_scenario_nom") or meta.get("scenario")
    ind.periode_retour = meta.get("pluvio_periode_retour") or kpis.get("pluvio_periode_retour")
    ind.intensite_max_mmh = _f(kpis.get("pluvio_intensite_max_mmh") or meta.get("pluvio_intensite_max_mmh"))
    ind.cumul_mm = _f(kpis.get("pluvio_hauteur_totale_mm") or meta.get("pluvio_hauteur_totale_mm"))
    ind.duree_h = _f(meta.get("duree_heures"))
    ind.station = meta.get("pluvio_station")

    ind.debit_pointe_m3s = _f(kpis.get("peak_outflow_m3s"))
    ind.heure_pointe = kpis.get("peak_time_str")
    ind.vol_pluie_m3 = _f(kpis.get("total_precipitation_volume_m3"))
    ind.vol_ruissele_m3 = _f(kpis.get("total_runoff_volume_m3"))
    ind.vol_infiltre_m3 = _f(kpis.get("total_infiltration_volume_m3"))
    ind.vol_rejete_m3 = _f(kpis.get("total_outflow_m3"))
    ind.coef_ruissellement = _f(kpis.get("effective_runoff_coeff"))
    coh = kpis.get("coherence_pluie_debit") or {}
    ind.q_rationnel_m3s = _f(coh.get("q_rationnel_m3s"))
    ind.coherence_pluie_debit = coh.get("statut")
    cont = kpis.get("bilan_continuite") or {}
    ind.continuite_statut = cont.get("statut")
    ind.continuite_erreur_pct = _f(cont.get("erreur_max_pct"))

    noeuds = sim.get("node_results") or {}
    debordants = [n for n in (sim.get("flooded_nodes") or []) if isinstance(n, dict)]
    if not debordants:
        debordants = [n for n in noeuds.values() if n.get("status") == "flooded"]
    debordants.sort(key=lambda n: (-(_f(n.get("flood_volume_m3")) or 0.0),
                                   -(_f(n.get("hours_flooded")) or 0.0)))
    ind.regards_debordants = debordants
    ind.nb_debordements = len(debordants) or int(diag.get("nb_debordements") or kpis.get("flooded_nodes_count") or 0)
    ind.nb_deversants = sum(1 for n in debordants if (_f(n.get("flood_volume_m3")) or 0.0) > 0.0)
    ind.vol_deborde_m3 = sum(_f(n.get("flood_volume_m3")) or 0.0 for n in debordants)
    durees = [_f(n.get("hours_flooded")) for n in debordants if _f(n.get("hours_flooded")) is not None]
    ind.duree_submersion_max_h = max(durees) if durees else None
    ind.regard_plus_critique = str(debordants[0].get("node")) if debordants else None
    ind.nb_regards_en_charge = sum(1 for n in noeuds.values() if n.get("status") == "surcharged")

    ind.nb_troncons_charge = int(diag.get("nb_surcharges") or 0)
    ind.lineaire_charge_m = _f(kpis.get("surcharged_length_m"))
    ind.lineaire_charge_pct = _f(kpis.get("surcharged_length_pct"))
    ratios = [_f(link.get("flow_ratio")) for link in diag.get("surcharged_links") or []]
    ratios = [r for r in ratios if r is not None]
    ind.taux_charge_max = max(ratios) if ratios else None
    ind.nb_goulots = int(diag.get("nb_goulots") or 0)
    ind.nb_erosion = int(diag.get("nb_erosion") or 0)
    ind.nb_autocurage_faible = int(diag.get("nb_autocurage_faible") or 0)
    ind.vitesse_max_ms = _f(kpis.get("max_velocity_ms"))

    ind.budget_plan_dzd = _f(risk.get("cout_total_dzd"))
    ind.cout_gc_dzd = _f(gc.get("cout_global_estime_dzd"))
    if ind.budget_plan_dzd is None:
        ind.budget_plan_dzd = ind.cout_gc_dzd
    # Même formule que la note de décision : enveloppe = plan de travaux + stockage de la variante recommandée
    fin = agents.get("analyse_variantes_financiere") or {}
    reco = next((v for v in fin.get("variantes") or [] if v.get("id") == fin.get("variante_recommandee")), None)
    stockage = _f((reco or {}).get("cout_retention_dzd"))
    if stockage:
        ind.cout_stockage_dzd = stockage
        ind.enveloppe_dzd = (ind.budget_plan_dzd or 0.0) + stockage
    ind.lineaire_recalibre_m = _f(gc.get("metres_lineaires_totaux"))
    ind.nb_troncons_recalibres = int(gc.get("nb_troncons_a_recalibrer") or len(gc.get("prescriptions") or []))
    ind.volume_tampon_m3 = _f(lid.get("volume_tampon_requis_m3"))
    ind.nb_p1 = int(risk.get("nb_p1_critique") or 0)
    ind.nb_p2 = int(risk.get("nb_p2_majeur") or 0)
    ind.nb_p3 = int(risk.get("nb_p3_maintenance") or 0)

    alti = prov.get("altimetrie") or {}
    nb_cotes, nb_est = _f(alti.get("nb_cotes")), _f(alti.get("nb_profondeurs_estimees"))
    if nb_cotes and nb_est is not None:
        ind.part_profondeurs_estimees_pct = 100.0 * nb_est / nb_cotes
    ind.source_altimetrique = meta.get("source_altimetrique")
    ind.params_par_defaut = [
        _LIBELLES_PARAMS.get(p, p) for p, src in (meta.get("hydro_provenance") or {}).items()
        if src not in ("requete", "projet")
    ]
    ind.anomalies_modele = list(ctrl.get("anomalies") or [])
    ind.fiabilite_modele = ctrl.get("fiabilite_modele")
    return ind


def phrase_regards(ind: Indicateurs) -> str:
    """P3-42 — « 42 regard(s) atteignent la surface, dont 24 déversent » : un regard
    mis en pression jusqu'au tampon sans volume mesurable n'est pas compté comme déversant."""
    if ind.nb_deversants and ind.nb_deversants < ind.nb_debordements:
        return (f"{ind.nb_debordements} regard(s) atteignent la surface, "
                f"dont {ind.nb_deversants} déversent")
    return f"{ind.nb_debordements} regard(s) débordent"


def verdict(ind: Indicateurs) -> Dict[str, str]:
    """Verdict factuel de premier niveau (libellé, couleur, phrase)."""
    if ind.nb_debordements > 0:
        return {"libelle": "Insuffisance hydraulique avérée — débordements en surface",
                "couleur": "#c62828",
                "phrase": (f"Pour la pluie de projet, {phrase_regards(ind)} et "
                           f"{ind.nb_troncons_charge} tronçon(s) fonctionnent en charge.")}
    if ind.nb_troncons_charge > 0:
        return {"libelle": "Capacité limite — mise en charge sans débordement",
                "couleur": "#d97706",
                "phrase": (f"Aucun débordement n'est simulé, mais {ind.nb_troncons_charge} tronçon(s) "
                           "fonctionnent en charge : la marge de sécurité est épuisée.")}
    return {"libelle": "Réseau suffisant pour la pluie de projet",
            "couleur": "#2e7d32",
            "phrase": "Le réseau évacue la pluie de projet en écoulement à surface libre, sans débordement."}

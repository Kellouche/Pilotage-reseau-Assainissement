"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-11
Objet : Agent Expert 5 : Chiffrage budgétaire DZD et priorisation financière
        (P3-42 : variante recommandée calculée — meilleur score, puis moindre coût)
        P3-32 — toutes les QUANTITÉS sont dérivées du bassin simulé (métré
        GC, tronçons surchargés, volume GDO, surface) ; seuls les prix
        unitaires restent des hypothèses, issues de l'étude de calage
        d'origine (Cité 80 Logts) ramenées à l'unité. P3-37 — variante 0
        limitée aux raccordements réels (ouvrage « déjà en place » au droit
        d'un regard : mentionné, sans coût). L'ancienne version
        imprimait dans tous les rapports les chiffres de cette étude
        (7 591,9 ml, 97 tronçons, 6 595 m³, 15 000 hab., TRI 14,8 %…).
        P3-40 — efficacité, risque aval et score de chaque variante
        dérivés de la simulation (tronçons en charge traités, volume
        débordé stocké) au lieu de valeurs figées (~62 %, 9,2/10…).
================================================================================
"""

from typing import Any, Dict, List, Optional

from src.domain.ouvrages_orphelins import SEUIL_DEJA_EN_PLACE_M

from .common import formater_cout_dzd, formater_nombre_fr
from .indicateurs_performance import part_pct, score_variante, volume_deborde_m3

# Prix unitaires de calage (étude d'origine ramenée à l'unité)
PRIX_RESEAU_REPLI_DZD_ML = 44_000.0       # BPU moyen DN400-DN800 si aucun métré GC
COUT_BASSIN_DZD_M3 = 35_000_000.0 / 6595.0    # ≈ 5 307 DA/m³ (terrassement + régulation)
COUT_NOUES_DZD_M3 = 8_500_000.0 / 6595.0      # ≈ 1 289 DA/m³ (noues, dépavements)
COUT_RETENTION_PURE_DZD_M3 = 112_500_000.0 / 18500.0  # ≈ 6 081 DA/m³
RATIO_VOLUME_GDO_PURE = 18500.0 / 6595.0      # rétention seule ≈ 2,8 × volume du mixte
DENSITE_HAB_HA = 127.0                         # tissu urbain dense de référence
DOMMAGES_EVITES_DZD_HAB_AN = 45_000_000.0 / 15000.0  # 3 000 DA/hab/an (EAD)
TAUX_ACTUALISATION = 0.06                      # BTPH Algérie
HORIZON_ANNEES = 20


def _nombre(valeur: Any, defaut: float = 0.0) -> float:
    """Valeur numérique ; le défaut ne s'applique qu'aux valeurs absentes."""
    try:
        return float(valeur) if valeur is not None else defaut
    except (TypeError, ValueError):
        return defaut


def _facteur_actualisation(taux: float, annees: int) -> float:
    if abs(taux) < 1e-9:
        return float(annees)
    return (1 - (1 + taux) ** -annees) / taux


def _tri(investissement: float, flux_annuel: float, annees: int) -> Optional[float]:
    """Taux de rentabilité interne (bissection) ; None s'il n'existe pas."""
    if investissement <= 0 or flux_annuel <= 0 or flux_annuel * annees <= investissement:
        return None
    bas, haut = 0.0, 10.0
    for _ in range(200):
        milieu = (bas + haut) / 2
        if flux_annuel * _facteur_actualisation(milieu, annees) > investissement:
            bas = milieu
        else:
            haut = milieu
    return round(bas * 100.0, 1)


def _longueur(troncons: List[Dict[str, Any]]) -> float:
    return sum(_nombre(t.get("longueur_m", t.get("longueur"))) for t in troncons or [])


def _deja_en_place(ro: Dict[str, Any]) -> bool:
    """Ouvrage implanté au droit du regard (P3-37) — rétro-compatible sans le drapeau."""
    if "deja_en_place" in ro:
        return bool(ro["deja_en_place"])
    return _nombre(ro.get("distance_m"), SEUIL_DEJA_EN_PLACE_M) < SEUIL_DEJA_EN_PLACE_M


def _fmt_m(valeur: float) -> str:
    return f"{valeur:.1f}".replace(".", ",")


def _variante_0(racc_orph: List[Dict[str, Any]], cout_gc: float):
    """Variante 0 et préambule de la note financière.

    Un ouvrage « déjà en place » (au droit d'un regard) est activé dans la
    simulation sans travaux : il ne constitue pas une variante d'aménagement
    et n'est que mentionné. La variante 0 ne chiffre que les raccordements
    réels (longueur > 1 m), au prix du métré.
    """
    en_place = [ro for ro in racc_orph if _deja_en_place(ro)]
    a_creer = [ro for ro in racc_orph if not _deja_en_place(ro)]
    note = ""
    if en_place:
        noms = ", ".join(ro.get("nom", "Ouvrage spécial") for ro in en_place)
        note = (f"Ouvrage(s) existant(s) déjà implanté(s) au droit du réseau et activé(s) comme points de "
                f"décharge dans la simulation, sans travaux : {noms}. ")
    if not a_creer:
        return None, note

    ml_v0 = round(sum(_nombre(ro.get("distance_m"), 15.0) for ro in a_creer), 1)
    cout_v0 = round(sum(_nombre(ro.get("cout_estime_dzd"), 150000.0) for ro in a_creer), 0)
    noms_v0 = ", ".join(ro.get("nom", "Ouvrage spécial") for ro in a_creer)
    nb_v0 = len(a_creer)
    d_max = max(_nombre(ro.get("distance_m"), 15.0) for ro in a_creer)
    gain_txt = ""
    if cout_gc > 0:
        gain_v0_pct = round((1.0 - cout_v0 / cout_gc) * 100.0, 1)
        gain_txt = (f" ({_fmt_m(gain_v0_pct)} % de moins que le recalibrage lourd de "
                    f"{formater_cout_dzd(cout_gc)})")
    variante = {
        "id": "V0",
        "nom": "Variante 0 : raccordement opportuniste immédiat (ouvrages spéciaux proches)",
        "description": (f"Raccordement par collecteur court ({_fmt_m(ml_v0)} ml au total) de {nb_v0} ouvrage(s) "
                        f"spécial(aux) existant(s) : {noms_v0}."),
        "recalibrage_ml": ml_v0,
        "nb_troncons": nb_v0,
        "volume_retention_m3": 0,
        "cout_reseau_dzd": cout_v0,
        "cout_retention_dzd": 0,
        "cout_total_dzd": cout_v0,
        "gain_hydraulique": "Soulagement local du réseau amont par décharge vers l'ouvrage existant",
        "emprise_fonciere": f"Quasi nulle (liaisons de {_fmt_m(d_max)} m au plus sur domaine public)",
        "impact_voirie": "Minime (tranchées locales ponctuelles)",
        "risque_aval": "Faible (valorisation des ouvrages de décharge existants)",
        "delai_mois": "15 à 30 jours",
        # Effet non simulé (ouvrages hors modèle) : pas de score inventé
        "score_resilience": None,
        "criteres_score": {"capacite_pct": None, "ecretement_pct": None,
                           "ponderation": "à évaluer par une simulation de la variante"},
        "statut": "ACTION PRIORITAIRE IMMÉDIATE (PHASE 0)",
        "avis_expert": (f"Action d'urgence : pour {formater_cout_dzd(cout_v0)}{gain_txt}, le raccordement valorise "
                        "le patrimoine existant ; effet à confirmer par la simulation."),
    }
    note += (f"Variante 0 : raccordement de {nb_v0} ouvrage(s) spécial(aux) situé(s) à {_fmt_m(d_max)} m au plus "
             f"du réseau ({_fmt_m(ml_v0)} ml, {formater_cout_dzd(cout_v0)}){gain_txt}. ")
    return variante, note


def _m3(valeur: float) -> str:
    return f"{valeur:,.0f}".replace(",", " ") + " m³"


def _couverture(volume: float, reference: float, objet: str) -> str:
    """« 34 % du volume … » ou « 1,3 fois le volume … » (part non plafonnée)."""
    pct = part_pct(volume, reference)
    if pct is None:
        return f"n.c. du {objet}"
    if pct >= 100.0:
        return f"{volume / reference:.1f}".replace(".", ",") + f" fois le {objet}"
    return f"{pct:.0f} % du {objet}"


def _textes_efficacite(nb_charge: int, nb_gc: int, vol_v2: float, vol_lid: float,
                       vol_deb: float, vol_ecoule: float, q_pointe: float) -> Dict[str, str]:
    """Efficacité hydraulique et risque aval des variantes V1-V3, chiffrés
    sur la simulation (tronçons en charge, volume débordé, volume écoulé)."""
    q_txt = f"{q_pointe:.3f}".replace(".", ",")
    if vol_deb > 0:
        stock_v2 = (f"{_m3(vol_v2)} stockés, soit {_couverture(vol_v2, vol_deb, 'volume débordé simulé')} "
                    f"({_m3(vol_deb)})")
        stock_v3 = (f"un stockage de {_m3(vol_lid)}, soit "
                    f"{_couverture(vol_lid, vol_deb, 'volume débordé simulé')} ({_m3(vol_deb)})")
    else:
        stock_v2 = f"écrêtement préventif ({_m3(vol_v2)}) : aucun débordement simulé"
        stock_v3 = f"écrêtement préventif ({_m3(vol_lid)}) : aucun débordement simulé"
    deficit = (f" ; déficit capacitaire des {nb_gc} tronçon(s) à recalibrer non traité" if nb_gc
               else " ; aucun tronçon à déficit capacitaire intrinsèque")
    return {
        "V1": (f"Capacité rétablie sur les {nb_charge} tronçon(s) en charge (100 %), sans écrêtement "
               f"de la pointe ({q_txt} m³/s transférés à l'aval)"),
        "V2": f"Partiel : {stock_v2}{deficit}",
        "V3": (f"Capacité rétablie sur les {nb_charge} tronçon(s) en charge et {stock_v3} "
               "(à confirmer par simulation de la variante)"),
        "aval_V2": f"Faible (stockage égal à {_couverture(vol_v2, vol_ecoule, 'volume écoulé à l’exutoire')})",
        "aval_V3": (f"Minimal (écrêtement de la pointe de {q_txt} m³/s : stockage égal à "
                    f"{_couverture(vol_lid, vol_ecoule, 'volume écoulé')} de {_m3(vol_ecoule)})"),
    }


class AgentFinancierEtVariantes:
    """
    Expert en Ingénierie Financière & Économie de Projets d'Assainissement (ONA / BTPH).
    Modélise l'analyse multicritère des 3 grandes familles d'aménagement (100 % tout-réseau,
    100 % gestion durable des ouvrages / rétention, et mixte optimisée) et calcule les indicateurs directeurs
    de rentabilité socio-économique (VAN, TRI, Payback, Dommages annuels évités EAD,
    coût par mètre linéaire et coût par habitant équivalent protégé).
    """

    def analyser_variantes(
        self,
        kpis: Dict[str, Any],
        gc: Dict[str, Any],
        lid: Dict[str, Any],
        meta: Dict[str, Any],
        diag: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cout_gc = _nombre(gc.get("cout_global_estime_dzd"))
        ml_recalibre = _nombre(gc.get("metres_lineaires_totaux"))
        nb_troncons_gc = int(_nombre(gc.get("nb_troncons_a_recalibrer"), len(gc.get("prescriptions") or [])))
        prix_ml = cout_gc / ml_recalibre if ml_recalibre > 0 else PRIX_RESEAU_REPLI_DZD_ML

        # Gestion durable des ouvrages (GDO) : volume dimensionné par l'agent 3
        vol_lid = _nombre(lid.get("volume_tampon_requis_m3"))
        cout_gdo_mixte = round(vol_lid * (COUT_BASSIN_DZD_M3 + COUT_NOUES_DZD_M3), 0)

        # Variante 1 : tout-réseau — recalibrage de TOUS les tronçons surchargés,
        # y compris ceux que l'agent GC juge suffisants (surcharge par remous).
        remous = gc.get("conduites_suffisantes_remous") or []
        ml_remous = _longueur(remous)
        nb_troncons_v1 = nb_troncons_gc + len(remous)
        ml_v1 = round(ml_recalibre + ml_remous, 1)
        cout_v1 = round(cout_gc + ml_remous * prix_ml, 0)

        # Variante 2 : rétention seule (sans renforcement du réseau)
        vol_v2 = round(vol_lid * RATIO_VOLUME_GDO_PURE, 0)
        cout_v2 = round(vol_v2 * COUT_RETENTION_PURE_DZD_M3, 0)

        # Variante 3 : mixte (recalibrage ciblé GC + GDO)
        cout_v3 = round(cout_gc + cout_gdo_mixte, 0)
        economie_vs_v1 = round(cout_v1 - cout_v3, 0)
        # Sans tronçon à recalibrer, le tout-réseau coûte 0 : pourcentage sans objet
        economie_pct = round(economie_vs_v1 / cout_v1 * 100.0, 1) if cout_v1 > 0 else None

        # Indicateurs socio-économiques — population du bassin simulé
        surface_ha = _nombre(meta.get("surface_totale_ha") or meta.get("total_area_ha"))
        pop_protegee = int(round(surface_ha * DENSITE_HAB_HA))
        nb_debordements = int(_nombre(kpis.get("flooded_nodes_count")))
        volume_orage_m3 = _nombre(kpis.get("total_outflow_m3"))
        dommages_annuels_evites_dzd = round(pop_protegee * DOMMAGES_EVITES_DZD_HAB_AN, 0)

        cout_par_ml = round(cout_gc / ml_recalibre, 0) if ml_recalibre > 0 else 0.0

        q_pointe = _nombre(kpis.get("peak_outflow_m3s"))
        # Goulots détectés par l'agent 1 (et non les clés des prescriptions
        # structurelles de pose, qui en donnaient toujours 7)
        nb_goulots = int(_nombre((diag or {}).get("nb_goulots"), len((diag or {}).get("bottlenecks") or [])))

        # P3-40 — efficacité et score de chaque variante mesurés sur la simulation :
        # volume à stocker = volume débordé simulé (à défaut : volume tampon agent 3)
        vol_deb = volume_deborde_m3(diag)
        vol_cible = vol_deb if vol_deb > 0 else vol_lid
        textes = _textes_efficacite(nb_troncons_v1, nb_troncons_gc, vol_v2, vol_lid,
                                    vol_deb, volume_orage_m3, q_pointe)
        score_v1, criteres_v1 = score_variante(nb_troncons_v1, nb_troncons_v1, 0.0, vol_cible)
        score_v2, criteres_v2 = score_variante(0, nb_troncons_v1, vol_v2, vol_cible)
        score_v3, criteres_v3 = score_variante(nb_troncons_v1, nb_troncons_v1, vol_lid, vol_cible)
        pct_txt = f" ({abs(economie_pct):.1f}%)" if economie_pct is not None else ""
        comparaison_v1 = (
            f"une économie nette de {formater_cout_dzd(economie_vs_v1)}{pct_txt}"
            if economie_vs_v1 >= 0 else
            f"un surcoût de {formater_cout_dzd(-economie_vs_v1)}{pct_txt.replace('(', '(+')}, "
            f"contrepartie de l'écrêtement de la pointe"
        )

        variantes = [
            {
                "id": "V1",
                "nom": "Variante 1 : 100 % tout-réseau (recalibrage des collecteurs seul)",
                "description": (f"Recalibrage de l'ensemble des {nb_troncons_v1} tronçons surchargés "
                                "(remous compris), sans ouvrage de rétention amont."),
                "recalibrage_ml": ml_v1,
                "nb_troncons": nb_troncons_v1,
                "volume_retention_m3": 0,
                "cout_reseau_dzd": cout_v1,
                "cout_retention_dzd": 0,
                "cout_total_dzd": cout_v1,
                "gain_hydraulique": textes["V1"],
                "emprise_fonciere": "Nulle (travaux intégralement sous voirie)",
                "impact_voirie": f"ÉLEVÉ ({formater_nombre_fr(ml_v1, 0)} ml de tranchées sous voirie)",
                "risque_aval": "ÉLEVÉ (report direct de la pointe de crue sans régulation vers le milieu récepteur)",
                "delai_mois": "18 à 24 mois",
                "score_resilience": score_v1,
                "criteres_score": criteres_v1,
                "statut": "NON RETENU",
                "avis_expert": ("La pointe de crue est transférée sans régulation au milieu "
                                "récepteur aval."),
            },
            {
                "id": "V2",
                "nom": "Variante 2 : 100 % gestion durable des ouvrages (GDO / rétention)",
                "description": "Aménagement exclusif de bassins d'orage à ciel ouvert, noues et chaussées drainantes sans recalibrage de collecteurs.",
                "recalibrage_ml": 0,
                "nb_troncons": 0,
                "volume_retention_m3": vol_v2,
                "cout_reseau_dzd": 0,
                "cout_retention_dzd": cout_v2,
                "cout_total_dzd": cout_v2,
                "gain_hydraulique": textes["V2"],
                "emprise_fonciere": f"ÉLEVÉE (≈ {formater_nombre_fr(vol_v2 / 1.8 / 10000, 2)} ha à 1,8 m de profondeur utile)",
                "impact_voirie": "Faible (travaux en dehors des voies circulées)",
                "risque_aval": textes["aval_V2"],
                "delai_mois": "12 à 15 mois (si disponibilité foncière immédiate)",
                "score_resilience": score_v2,
                "criteres_score": criteres_v2,
                "statut": "INSUFFISANT" if nb_troncons_gc else "ENVISAGEABLE",
                "avis_expert": ((f"Insuffisant isolément : ne résout pas le déficit capacitaire intrinsèque des "
                                 f"{nb_troncons_gc} tronçons à recalibrer"
                                 + (f" ni les {nb_goulots} goulots d'étranglement géométriques." if nb_goulots else "."))
                                if nb_troncons_gc else
                                "Envisageable : aucun tronçon ne présente de déficit capacitaire intrinsèque ; "
                                "la rétention traite la mise en charge par remous."),
            },
            {
                "id": "V3",
                "nom": "Variante 3 : Mixte optimisée — recalibrage ciblé et rétention amont",
                "description": (f"Recalibrage ciblé des {nb_troncons_gc} tronçons à déficit capacitaire intrinsèque "
                                f"({formater_nombre_fr(ml_recalibre, 1)} ml) couplé à un bassin d'écrêtement amont ({formater_nombre_fr(vol_lid, 0)} m³) "
                                "et à des noues paysagères."),
                "recalibrage_ml": ml_recalibre,
                "nb_troncons": nb_troncons_gc,
                "volume_retention_m3": vol_lid,
                "cout_reseau_dzd": cout_gc,
                "cout_retention_dzd": cout_gdo_mixte,
                "cout_total_dzd": cout_v3,
                "gain_hydraulique": textes["V3"],
                "emprise_fonciere": f"Modérée (≈ {formater_nombre_fr(lid.get('surface_bassin_m2'), 0)} m² de bassin en tête de réseau)",
                "impact_voirie": (f"Modéré et phasable ({formater_nombre_fr(ml_recalibre, 0)} ml de collecteurs ciblés, "
                                  "phasage P1 à 3 mois / P2 à 12 mois)"),
                "risque_aval": textes["aval_V3"],
                "delai_mois": "10 à 14 mois",
                "score_resilience": score_v3,
                "criteres_score": criteres_v3,
                "statut": "NON RETENU",
                "avis_expert": (f"Traite le déficit capacitaire et écrête la pointe, pour "
                                f"{comparaison_v1} par rapport au tout-réseau."),
            },
        ]

        # P3-42 — aucun investissement recommandé sans tronçon en charge ni débordement mesuré
        besoin = nb_troncons_v1 > 0 or vol_deb > 0
        recommandee = _decider(variantes, nb_troncons_gc) if besoin else _aucune_variante(variantes)

        # Ratios directeurs calculés sur la variante RETENUE (et non plus toujours sur V3)
        cout_ref = _nombre(recommandee.get("cout_total_dzd")) if recommandee else 0.0
        cout_par_hab = round(cout_ref / pop_protegee, 0) if pop_protegee > 0 else 0.0
        # P2-31 : aucun débordement ou volume mesuré -> ratio non calculable (None, pas de division par 1)
        cout_par_debordement = round(cout_ref / nb_debordements, 0) if nb_debordements > 0 else None
        cout_par_m3_regule = round(cout_ref / volume_orage_m3, 1) if volume_orage_m3 > 0 else None
        payback_annees = (round(cout_ref / dommages_annuels_evites_dzd, 1)
                          if dommages_annuels_evites_dzd > 0 and cout_ref > 0 else None)
        tri_pct = _tri(cout_ref, dommages_annuels_evites_dzd, HORIZON_ANNEES) if cout_ref > 0 else None
        van_dzd = round(dommages_annuels_evites_dzd
                        * _facteur_actualisation(TAUX_ACTUALISATION, HORIZON_ANNEES) - cout_ref, 0)

        # Variante 0 : raccordement opportuniste vers des ouvrages existants proches
        variante_0, note_v0_prefix = _variante_0(meta.get("raccordements_orphelins") or [], cout_gc)
        if variante_0:
            variantes.insert(0, variante_0)

        rentabilite = (
            f"un temps de retour (Payback) de {formater_nombre_fr(payback_annees, 1)} ans, "
            + (f"un Taux de Rentabilité Interne (TRI) de {tri_pct}%, " if tri_pct is not None
               else "sans taux de rentabilité interne positif sur 20 ans, ")
            if payback_annees is not None else
            ("aucun dommage évité chiffrable (surface inconnue), " if recommandee
             else "un bilan sans objet (aucun investissement), ")
        )
        note_financiere = (
            note_v0_prefix
            + (_phrase_decision(variantes, recommandee) if recommandee else
               "Aucun tronçon en charge ni débordement mesuré : aucun investissement n'est requis "
               "pour cet événement. ")
            + f"Pour la variante mixte, en limitant le renouvellement "
            f"de conduites aux {nb_troncons_gc} tronçons à déficit capacitaire avéré ({formater_nombre_fr(ml_recalibre, 1)} ml) et en "
            f"intégrant un bassin d'écrêtement amont de {formater_nombre_fr(vol_lid, 0)} m³, le coût global du projet s'établit à "
            f"{formater_cout_dzd(cout_v3)}, soit {comparaison_v1} par rapport au recalibrage de l'ensemble des "
            f"{nb_troncons_v1} tronçons surchargés ({formater_cout_dzd(cout_v1)}). "
            f"Sur le plan socio-économique, pour environ {formater_nombre_fr(pop_protegee, 0)} habitants protégés "
            f"({formater_nombre_fr(surface_ha, 1)} ha à {DENSITE_HAB_HA:.0f} hab/ha) et des dommages annuels moyens évités estimés à "
            f"{formater_cout_dzd(dommages_annuels_evites_dzd)}/an, l'investissement de la variante retenue présente {rentabilite}"
            f"et une Valeur Actuelle Nette (VAN sur 20 ans @ 6%) de {'+' if van_dzd >= 0 else ''}"
            f"{formater_cout_dzd(van_dzd)}. Hypothèses de prix unitaires : étude de calage DrainPilot "
            f"(à actualiser selon le BPU du maître d'ouvrage)."
        )

        return {
            "agent": "Agent 5 : Ingénierie Financière & Analyse des Variantes",
            "variantes": variantes,
            "variante_recommandee": recommandee["id"] if recommandee else None,
            "methode_score": ("Score sur 10 = 60 % part des tronçons en charge traités + 40 % part du "
                              "volume débordé simulé stockée (à défaut : volume tampon de l'agent 3)."),
            "regle_decision": ("Variante recommandée = meilleur score de couverture ; à score égal, "
                               "la moins coûteuse. Une variante qui laisse des tronçons à déficit "
                               "capacitaire sans traitement est jugée insuffisante."),
            "volume_deborde_m3": vol_deb,
            "economie_realisee_dzd": economie_vs_v1,
            "economie_pourcentage": economie_pct,
            "ratios_directeurs": {
                "cout_par_ml_renove_dzd": cout_par_ml,
                "cout_par_habitant_protege_dzd": cout_par_hab,
                "cout_par_debordement_resorbe_dzd": cout_par_debordement,
                "cout_par_m3_eau_regule_dzd": cout_par_m3_regule,
                "population_protegee_hab": pop_protegee,
                "dommages_annuels_evites_dzd": dommages_annuels_evites_dzd,
                "payback_annees": payback_annees,
                "tri_pourcentage": tri_pct,
                "van_actualisee_20ans_dzd": van_dzd,
                "taux_actualisation_pct": TAUX_ACTUALISATION * 100.0
            },
            "note_technique": note_financiere
        }


def _decider(variantes: List[Dict[str, Any]], nb_troncons_gc: int) -> Dict[str, Any]:
    """P3-42 — variante recommandée CALCULÉE (et non plus écrite en dur) :
    meilleur score de couverture, puis moindre coût. Met à jour les statuts."""
    def cle(v: Dict[str, Any]):
        score = v.get("score_resilience")
        return (-(score if score is not None else -1.0), _nombre(v.get("cout_total_dzd")))

    recommandee = sorted(variantes, key=cle)[0]
    for v in variantes:
        capacite = (v.get("criteres_score") or {}).get("capacite_pct")
        if v is recommandee:
            v["statut"] = "RECOMMANDÉ"
        elif nb_troncons_gc and capacite is not None and capacite < 100.0:
            v["statut"] = "INSUFFISANT"
        else:
            v["statut"] = "NON RETENU"
    return recommandee


def _aucune_variante(variantes: List[Dict[str, Any]]) -> None:
    """Réseau suffisant : aucune variante n'est recommandée."""
    for v in variantes:
        v["statut"] = "NON REQUIS"
    return None


def _phrase_decision(variantes: List[Dict[str, Any]], recommandee: Dict[str, Any]) -> str:
    """Arbitrage chiffré : ce que coûte la variante retenue de plus que la moins chère."""
    nom = recommandee["nom"].split(" — ")[0]
    moins_chere = min(variantes, key=lambda v: _nombre(v.get("cout_total_dzd")))
    phrase = (f"La règle de décision (meilleur score de couverture, puis moindre coût) retient la {nom} "
              f"({formater_nombre_fr(recommandee.get('score_resilience'), 1)}/10). ")
    if moins_chere is not recommandee:
        ecart = _nombre(recommandee.get("cout_total_dzd")) - _nombre(moins_chere.get("cout_total_dzd"))
        phrase += (f"Elle coûte {formater_cout_dzd(ecart)} de plus que la {moins_chere['nom'].split(' — ')[0]} "
                   f"({formater_nombre_fr(moins_chere.get('score_resilience'), 1)}/10), écart qui rémunère "
                   "la meilleure couverture hydraulique. ")
    return phrase

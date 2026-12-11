"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-11
Objet : Agent Expert 6 : Synthèse décisionnelle et génération de rapport d'expertise
        P3-40 — score de résilience calculé sur la simulation (regards sans
        débordement, tronçons hors charge, volume contenu) au lieu de
        92/100 ou 98/100 selon la seule présence d'actions P1.
================================================================================
"""

from typing import Any, Dict, Optional

from .common import formater_nombre_fr
from .indicateurs_performance import score_resilience_reseau


class AgentSyntheseExecutive:
    """
    Agent coordinateur : rédige la note de synthèse stratégique prête pour les
    directeurs d'exploitation (ONA, DRE) et les bureaux d'études.
    """

    def generer_note(
        self,
        kpis: Dict[str, Any],
        meta: Dict[str, Any],
        diag: Dict[str, Any],
        gc: Dict[str, Any],
        lid: Dict[str, Any],
        risques: Dict[str, Any],
        finance: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        p1_count = risques["synthese"]["nb_p1_critique"]
        p2_count = risques["synthese"]["nb_p2_majeur"]
        # P3-32 — les points de débordement sont des REGARDS débordants ; les
        # actions P1 (recalibrages compris) n'en sont pas le décompte.
        nb_debordements = int((diag or {}).get("nb_debordements")
                              or kpis.get("flooded_nodes_count") or 0)
        nb_troncons_charge = int((diag or {}).get("nb_surcharges") or 0)

        if nb_debordements > 0:
            verdict = "VULNÉRABILITÉ ÉLEVÉE — DÉBORDEMENTS DÉTECTÉS"
            couleur = "#ef4444"
            recommandation_cle = (
                f"Le réseau présente {nb_debordements} point(s) de débordement en surface et {nb_troncons_charge} "
                f"tronçon(s) en charge ; {p1_count} intervention(s) prioritaire(s) P1 sont programmées. "
                f"La combinaison d'un bassin d'écrêtement de {formater_nombre_fr(lid.get('volume_tampon_requis_m3', 0), 0)} m³ en amont et du "
                f"recalibrage de {formater_nombre_fr(gc.get('metres_lineaires_totaux', 0), 1)} m de collecteurs structurants vise la résorption théorique "
                f"intégrale des débordements pour l'événement pluviométrique de dimensionnement analysé (à confirmer par une "
                f"simulation de vérification)."
            )
            avis_direction_generale = (
                "Engager sans délai le programme d'interventions P1 (recalibrage des collecteurs structurants et mise en place "
                "du bassin d'écrêtement amont) et l'inscrire au budget pluriannuel de la collectivité."
            )
        elif p1_count > 0 or p2_count > 0 or nb_troncons_charge > 0:
            verdict = "CAPACITÉ LIMITE — MISE EN CHARGE HYDRAULIQUE"
            couleur = "#f59e0b"
            recommandation_cle = (
                f"Aucun débordement en surface, mais {nb_troncons_charge} tronçon(s) travaillent en charge. "
                "Le réseau est à saturation pour cet événement pluvial : des techniques alternatives d'infiltration "
                "sont vivement recommandées pour préserver la marge de sécurité."
            )
            avis_direction_generale = (
                "Programmer les techniques alternatives d'infiltration et renforcer la surveillance des tronçons "
                "en charge avant la prochaine crue de dimensionnement."
            )
        else:
            verdict = "RÉSEAU CONFORME & ÉCOULEMENT FLUIDE"
            couleur = "#10b981"
            recommandation_cle = (
                "L'ensemble du réseau absorbe l'événement de pluie simulé en régime d'écoulement gravitaire libre "
                "sans mise en charge critique ni débordement. Prévoir uniquement l'entretien courant."
            )
            avis_direction_generale = (
                "Maintenir le plan d'entretien courant et la surveillance périodique du réseau ; aucun investissement "
                "correctif n'est requis pour cet événement."
            )

        # Bilan Hydraulique Décisionnel (Option 3 - Lecture Décisionnelle)
        nom_bv = meta.get("bassin_nom") or meta.get("cluster_nom") or (f"Bassin {meta.get('cluster_id')}" if meta.get("cluster_id") is not None else "Bassin versant")
        q_exutoire = round(float(kpis.get("q_exutoire_m3s", kpis.get("peak_outflow_m3s", 0.0))), 3)
        q_derive = round(float(kpis.get("q_derive_m3s", kpis.get("q_deleste_m3s", 0.0))), 3)
        q_genere = round(float(kpis.get("q_genere_m3s", q_exutoire + q_derive)), 3)
        nb_ouvrages_actifs = int(kpis.get("nb_ouvrages_raccordes", 0))

        if q_genere > 0:
            taux_derive_pct = round((q_derive / q_genere) * 100.0, 1)
            taux_exutoire_pct = round(100.0 - taux_derive_pct, 1)
        else:
            taux_derive_pct = 0.0
            taux_exutoire_pct = 100.0

        texte_decisionnel = kpis.get("bilan_hydraulique_decisionnel") or (
            f"Bassin versant : {nom_bv}\n"
            f"• Débit total généré par le bassin : {q_genere:.3f} m³/s\n"
            f"• Soulagement du collecteur principal : {taux_derive_pct:.1f}%\n"
            f"• Débit résiduel vers l'exutoire principal : {q_exutoire:.3f} m³/s ({taux_exutoire_pct:.1f}%)\n"
            f"• Débit capté par {nb_ouvrages_actifs} ouvrages spéciaux mobilisés : {q_derive:.3f} m³/s ({taux_derive_pct:.1f}%)"
        )

        note_technique = (
            f"Synthèse stratégique d'aide à la décision destinée à la Direction Générale (ONA, DRE, Wilaya). "
            f"Le verdict hydraulique conclut à : {verdict}. "
            f"Le couplage du recalibrage des points critiques P1 avec les aménagements d'écrêtement et de gestion durable des ouvrages (GDO) constitue "
            f"la stratégie optimale recommandée pour restaurer la capacité d'évacuation gravitaire et réduire significativement "
            f"les risques de submersion urbaine pour cet événement pluvial."
        )

        if q_derive > 0:
            note_technique += (
                f"\n\nBilan de transfert hydraulique : "
                f"Sur les {formater_nombre_fr(q_genere, 3)} m³/s générés par le bassin versant, {formater_nombre_fr(q_derive, 3)} m³/s "
                f"({formater_nombre_fr(taux_derive_pct, 1)} %) sont captés par {nb_ouvrages_actifs} ouvrage(s) spécial(aux) mobilisé(s), "
                f"assurant un soulagement de {formater_nombre_fr(taux_derive_pct, 1)} % du collecteur principal et réduisant le flux "
                f"résiduel à l'exutoire à {formater_nombre_fr(q_exutoire, 3)} m³/s."
            )

        indicateurs = {
            "debit_pointe_m3s": kpis.get("peak_outflow_m3s", 0.0),
            "volume_total_m3": kpis.get("total_outflow_m3", 0.0),
            "debit_total_genere_m3s": q_genere,
            "debit_maintenu_reseau_principal_m3s": q_exutoire,
            "taux_exutoire_pct": taux_exutoire_pct,
            "debit_devie_ouvrages_speciaux_m3s": q_derive,
            "taux_soulagement_reseau_pct": taux_derive_pct,
            "taux_reduction_charge_pct": taux_derive_pct,
            "nb_ouvrages_speciaux_actifs": nb_ouvrages_actifs,
            "points_critiques_p1": p1_count,
            "troncons_en_charge_p2": p2_count,
            "cout_travaux_gc_estime_dzd": gc.get("cout_global_estime_dzd", 0.0),
            "volume_tampon_lid_requis_m3": lid.get("volume_tampon_requis_m3", 0.0)
        }

        score_resilience, detail_resilience = score_resilience_reseau(kpis, meta, diag)
        indicateurs["score_resilience_reseau"] = score_resilience

        if finance:
            ratios = finance.get("ratios_directeurs", {})
            indicateurs["cout_par_habitant_dzd"] = ratios.get("cout_par_habitant_protege_dzd", 0.0)
            indicateurs["payback_annees"] = ratios.get("payback_annees", 0.0)
            indicateurs["economie_variante_mixte_dzd"] = finance.get("economie_realisee_dzd", 0.0)

        return {
            "agent": "Agent 6 : Synthèse Exécutive",
            "titre": "Note d'aide à la décision en assainissement urbain",
            "perimetre": meta.get("cluster_nom") or "Réseau Urbain Complet",
            "scenario": meta.get("scenario") or "Pluie Décennale",
            "verdict": verdict,
            "couleur": couleur,
            "recommandation_cle": recommandation_cle,
            "note_technique": note_technique,
            "avis_direction_generale": avis_direction_generale,
            "score_resilience_reseau": score_resilience,
            "detail_resilience": detail_resilience,
            "indicateurs_marquants": indicateurs,
            "bilan_hydraulique": {
                "bassin_nom": nom_bv,
                "q_genere_m3s": q_genere,
                "q_exutoire_m3s": q_exutoire,
                "taux_exutoire_pct": taux_exutoire_pct,
                "q_derive_m3s": q_derive,
                "taux_derive_pct": taux_derive_pct,
                "nb_ouvrages_actifs": nb_ouvrages_actifs,
                "soulagement_reseau_pct": taux_derive_pct,
                "reduction_charge_pct": taux_derive_pct,
                "texte_decisionnel": texte_decisionnel
            },
            "bilan_hydraulique_decisionnel": texte_decisionnel
        }


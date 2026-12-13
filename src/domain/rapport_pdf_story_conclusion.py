"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-12
Objet : Rapport PDF (P3-35) — chapitre 5 « Variantes et évaluation
        économique », chapitre 6 « Conclusions et recommandations » et
        annexes (méthode et limites, traçabilité, sensibilité du tampon).
================================================================================
"""

from typing import Any, Dict, List, Optional

from reportlab.lib.units import cm
from reportlab.platypus import Paragraph
from src.domain import rapport_pdf_charte as ch
from src.domain.rapport_pdf_indicateurs import Indicateurs, phrase_regards


def _couleur_statut(statut: str) -> str:
    s = (statut or "").upper()
    return ch.VERT if "RECOMMAND" in s else ch.ROUGE if "NON" in s else ch.ORANGE


def story_economie(finance: Dict[str, Any], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    variantes = finance.get("variantes") or []
    s: List[Any] = titres.h1("Variantes d'aménagement et évaluation économique")
    if not variantes:
        return s + [Paragraph("L'analyse des variantes n'est pas disponible pour cette simulation.", st.corps)]
    s.append(Paragraph(
        "Trois familles de solutions sont comparées : le recalibrage seul du réseau (tout-réseau), le stockage "
        "seul (gestion durable des ouvrages) et une solution mixte associant recalibrage ciblé et écrêtement "
        "amont. Les quantités sont dérivées des résultats de la simulation ; les prix unitaires sont des "
        "valeurs de calage à actualiser selon le bordereau du maître d'ouvrage.", st.corps))
    s += titres.h2("Comparaison des variantes")
    lignes, couleurs = [], []
    for v in variantes:
        couleur = _couleur_statut(v.get("statut", ""))
        couleurs.append(couleur)
        lignes.append([f"<b>{ch.echapper(v.get('nom', '—'))}</b>",
                       ch.nombre(v.get("recalibrage_ml"), 0) if v.get("recalibrage_ml") else "—",
                       ch.nombre(v.get("volume_retention_m3"), 0) if v.get("volume_retention_m3") else "—",
                       f"<b>{ch.montant(v.get('cout_total_dzd'), unite=False)}</b>",
                       ch.echapper(v.get("gain_hydraulique", "—")), ch.echapper(v.get("impact_voirie", "—")),
                       f"{ch.nombre(v.get('score_resilience'), 1)} / 10",
                       f"<font color='{couleur}'><b>{ch.echapper(v.get('statut', '—'))}</b></font>"])
    s.append(ch.tableau(["Variante", "Réseau (m)", "Stockage (m³)", "Coût (DA)", "Efficacité hydraulique",
                         "Impact voirie", "Note", "Décision"], lignes,
                        [3.1 * cm, 1.4 * cm, 1.5 * cm, 2.1 * cm, 2.7 * cm, 2.5 * cm, 1.2 * cm, 3.1 * cm], st,
                        droite=(1, 2, 3, 6), couleurs_lignes=couleurs))
    s.append(st.tab("Analyse multicritère des variantes.", st.legende))
    eco = finance.get("economie_realisee_dzd")
    pct = finance.get("economie_pourcentage")
    if isinstance(eco, int | float):
        sens = "une économie" if eco >= 0 else "un surcoût"
        txt = f"La variante mixte représente <b>{sens} de {ch.montant(abs(eco))}</b>"
        if isinstance(pct, int | float):
            txt += f" ({ch.pourcent(abs(pct))})"
        txt += " par rapport au tout-réseau."
        if eco < 0:
            txt += (" Ce surcoût est le prix de l'écrêtement : il réduit la pointe transmise à l'aval et "
                    "limite l'emprise des travaux sous voirie, ce que le seul coût d'investissement ne mesure pas.")
        s.append(Paragraph(txt, st.corps))

    ratios = finance.get("ratios_directeurs") or {}
    s += titres.h2("Indicateurs socio-économiques de la variante recommandée")
    s.append(ch.fiche([
        ["Coût au mètre rénové", f"{ch.montant(ratios.get('cout_par_ml_renove_dzd'))}/m",
         "Population protégée", f"{ch.nombre(ratios.get('population_protegee_hab'))} hab."],
        ["Coût par habitant protégé", ch.montant(ratios.get("cout_par_habitant_protege_dzd")),
         "Dommages évités", f"{ch.montant(ratios.get('dommages_annuels_evites_dzd'))}/an"],
        ["Temps de retour", f"{ch.nombre(ratios.get('payback_annees'), 1)} ans",
         "Taux de rentabilité interne", ch.pourcent(ratios.get("tri_pourcentage"))],
        ["VAN sur 20 ans", ch.montant(ratios.get("van_actualisee_20ans_dzd")),
         "Taux d'actualisation", ch.pourcent(ratios.get("taux_actualisation_pct"), 0)],
    ], st))
    if ratios.get("tri_pourcentage") is None and ratios.get("payback_annees") is not None:
        s += ch.encadre("vigilance", "Rentabilité non atteinte sur l'horizon d'étude",
                        "L'investissement n'est pas amorti sur 20 ans par les seuls dommages évités chiffrés : "
                        "le taux de rentabilité interne n'existe pas et la VAN est négative. La décision relève "
                        "alors d'un arbitrage de service public (sécurité des biens et des personnes, "
                        "obligations réglementaires) plus que d'un critère financier.", st)
    s += ch.encadre("constat", "Analyse technico-économique", ch.echapper(finance.get("note_technique")), st)
    return s


def story_conclusion(ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h1("Conclusions et recommandations")
    s += titres.h2("Conclusions")
    c = []
    if ind.nb_debordements:
        c.append(f"Le réseau du bassin {ch.echapper(ind.bassin)} est insuffisant pour la pluie de projet : "
                 f"{phrase_regards(ind)} ({ch.nombre(ind.vol_deborde_m3, 0)} m³) et "
                 f"{ind.nb_troncons_charge} tronçon(s) fonctionnent en charge.")
    elif ind.nb_troncons_charge:
        c.append(f"Le réseau évacue la pluie de projet sans débordement mais {ind.nb_troncons_charge} tronçon(s) "
                 "fonctionnent en charge : il n'a plus de marge de sécurité.")
    else:
        c.append("Le réseau évacue la pluie de projet en écoulement libre ; seul l'entretien courant est requis.")
    if ind.budget_plan_dzd:
        c.append(f"Le plan de travaux s'élève à {ch.montant(ind.budget_plan_dzd)}, dont "
                 f"{ch.montant(ind.cout_gc_dzd)} de recalibrage sur {ch.nombre(ind.lineaire_recalibre_m, 1)} m"
                 + (f" ; avec le stockage ({ch.montant(ind.cout_stockage_dzd)}), l'enveloppe globale atteint "
                    f"{ch.montant(ind.enveloppe_dzd)}." if ind.enveloppe_dzd else "."))
    c.append("Les résultats sont conditionnés par la qualité des données d'entrée, en particulier les cotes "
             "radier et les paramètres d'infiltration (voir Annexe A).")
    s += [Paragraph(f"<b>{i}.</b> {t}", st.corps) for i, t in enumerate(c, start=1)]
    s += titres.h2("Recommandations")
    s += ch.encadre("avis", "À court terme (0 à 3 mois)", [
        f"Engager l'avant-projet des {ind.nb_p1} action(s) P1 et sécuriser leur financement.",
        "Mettre sous surveillance renforcée, lors des épisodes pluvieux, les regards qui atteignent la surface.",
    ], st)
    s += ch.encadre("avis", "À moyen terme (3 à 12 mois)", [
        f"Programmer les {ind.nb_p2} action(s) P2 et les opérations d'entretien P3 (curage, inspection).",
        "Étudier l'implantation foncière de l'ouvrage d'écrêtement amont.",
    ], st)
    s += ch.encadre("constat", "Études complémentaires préalables à la phase projet", [
        "Levé topographique des regards du bassin (cotes tampon et radier).",
        "Inspection télévisée des tronçons P1 pour confirmer l'état structurel.",
        "Calage du modèle sur des mesures (pluviographe et débitmètre) avant dimensionnement définitif.",
        "Simulation de l'état projeté pour vérifier la résorption des débordements.",
    ], st)
    return s


def _annexe_listes(sim: Dict[str, Any], ind: Indicateurs, diag: Dict[str, Any],
                   titres: Any, st: ch.Styles) -> List[Any]:
    """Annexe C : listes complètes des désordres quand le corps n'en montre qu'un extrait."""
    from src.domain import rapport_pdf_story_resultats as res
    if not res.listes_longues(diag, ind):
        return []
    s: List[Any] = titres.h1("Listes détaillées des désordres")
    s.append(Paragraph("Listes exhaustives des regards en débordement et des tronçons en charge, dont le "
                       "chapitre 3 ne présente que les éléments les plus critiques.", st.corps))
    if ind.regards_debordants:
        s += titres.h2("Regards en débordement")
        s.append(res.tableau_debordements(ind, st))
        s.append(st.tab("Liste complète des regards en débordement.", st.legende))
    if diag.get("surcharged_links"):
        s += titres.h2("Tronçons en charge")
        table, marque = res.tableau_surcharges(diag, ind, st)
        s += [table, st.tab("Liste complète des tronçons en charge.", st.legende)]
        if marque:
            s.append(Paragraph(res.NOTE_SUSPECT, st.note))
    return s


def story_annexes(sim: Dict[str, Any], ind: Indicateurs, buffer_sens: Dict[str, Any],
                  titres: Any, st: ch.Styles, diag: Optional[Dict[str, Any]] = None) -> List[Any]:
    diag = diag or {}
    titres.debut_annexes()
    s: List[Any] = titres.h1("Méthode et limites de l'étude")
    s += ch.puces([
        "Modélisation : EPA SWMM 5.2, onde dynamique (Saint-Venant 1D), ruissellement par réservoir non linéaire, "
        "infiltration de Horton, pluie de projet synthétique de type Chicago.",
        "Interprétation : les analyses (causes, prescriptions, risques, variantes) sont produites par des règles "
        "d'expertise déterministes et versionnées appliquées aux résultats SWMM ; aucun modèle de langage "
        "n'intervient et chaque chiffre est reproductible.",
        "Le modèle n'est pas calé sur des mesures : les débits et volumes sont des ordres de grandeur fiables "
        "pour hiérarchiser les désordres, pas des valeurs de dimensionnement définitif.",
        "Les coûts sont des estimations de niveau diagnostic (prix unitaires de calage), à actualiser selon le "
        "bordereau des prix du maître d'ouvrage.",
        "Le réseau est simulé dans son état nominal, sans colmatage ni dépôts, sauf mention contraire au chapitre 2.",
    ], st)
    from src.domain.rapport_pdf_story_synthese import vigilances
    vig = vigilances(ind)
    if vig:
        s += ch.encadre("vigilance", "Limites propres à cette simulation", vig, st)

    prov = sim.get("provenance") or {}
    s += titres.h1("Traçabilité de la simulation")
    s.append(Paragraph("Ces éléments permettent de rejouer la simulation à l'identique et de vérifier que le "
                       "rapport correspond au modèle calculé.", st.corps))
    s.append(ch.fiche([
        ["Référence du rapport", ind.reference],
        ["Nature des résultats", ch.echapper(prov.get("nature", "n.c."))],
        ["Moteur de calcul", ch.echapper(f"{prov.get('engine', 'EPA SWMM')} {prov.get('engine_version', '')} · "
                                         f"pyswmm {prov.get('pyswmm_version', 'n.c.')}")],
        ["Date d'exécution", ch.echapper(ind.date_simulation or "n.c.")],
        ["Empreinte du modèle (.inp, SHA-256)", ch.echapper(prov.get("inp_sha256", "n.c."))],
        ["Empreinte des données SIG (GPKG, SHA-256)", ch.echapper(prov.get("gpkg_sha256", "n.c."))],
        ["Empreinte des paramètres", ch.echapper((sim.get("kpis") or sim).get("param_hash", "n.c."))],
    ], st, largeurs=[5.6 * cm, ch.LARGEUR_UTILE - 5.6 * cm]))

    s += _annexe_listes(sim, ind, diag, titres, st)

    courbe = (buffer_sens or {}).get("curve") or []
    if courbe:
        s += titres.h1("Sensibilité au tampon de délimitation des sous-bassins")
        s.append(Paragraph("Les sous-bassins sont délimités par polygones de Voronoï limités à une distance "
                           "tampon autour du réseau. Le tableau mesure l'effet de cette distance sur la surface "
                           "drainée et le débit de pointe.", st.corps))
        simule = (sim.get("meta") or {}).get("buffer_m")

        def _libelle(c: Dict[str, Any]) -> str:
            notes = []
            if simule is not None and abs(float(c.get("buffer_m") or 0) - float(simule)) < 0.5:
                notes.append("simulé")
            if c.get("is_recommended"):
                notes.append("recommandé")
            return f"{ch.nombre(c.get('buffer_m'), 0)} m" + (f" ({', '.join(notes)})" if notes else "")

        lignes = [[_libelle(c),
                   ch.nombre(c.get("surface_ha"), 2), ch.pourcent(c.get("gain_pct"), 1, signe=True),
                   ch.nombre(c.get("peak_flow_m3s"), 3)] for c in courbe]
        s.append(ch.tableau(["Tampon", "Surface drainée (ha)", "Écart de surface", "Débit de pointe (m³/s)"],
                            lignes, [4.4 * cm, 4.4 * cm, 4.4 * cm, 4.4 * cm], st, droite=(1, 2, 3)))
        s.append(st.tab("Sensibilité au tampon de délimitation.", st.legende))
    return s

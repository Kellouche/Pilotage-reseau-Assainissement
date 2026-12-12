"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-12
Objet : Rapport PDF (P3-35) — page de garde (verdict, cartouche, indicateurs
        clés, tableau des indices) et chapitre 1 « Synthèse » : constats
        chiffrés, programme recommandé, avis d'expert, décisions attendues.
================================================================================
"""

from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
from src.domain import rapport_pdf_charte as ch
from src.domain.rapport_pdf_indicateurs import Indicateurs, phrase_regards, verdict


def _bandeau_verdict(ind: Indicateurs, st: ch.Styles) -> Table:
    v = verdict(ind)
    titre = ch._style("VerdT", fontName=ch.POLICE_GRAS, fontSize=11, leading=14,
                      textColor=colors.HexColor(v["couleur"]))
    t = Table([[Paragraph(v["libelle"], titre)], [Paragraph(v["phrase"], st.corps_gauche)]],
              colWidths=[ch.LARGEUR_UTILE])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(ch.FOND_ENTETE)),
        ("LINEBEFORE", (0, 0), (0, -1), 4, colors.HexColor(v["couleur"])),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, 0), 8), ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
    ]))
    return t


def tuiles_cles(ind: Indicateurs, st: ch.Styles) -> Table:
    rouge, orange = ch.ROUGE, ch.ORANGE
    return ch.tuiles([
        (str(ind.nb_deversants or ind.nb_debordements),
         (f"regard(s) déversant(s) sur {ind.nb_debordements} en surface"
          if 0 < ind.nb_deversants < ind.nb_debordements else "regard(s) en débordement"),
         rouge if ind.nb_debordements else ch.VERT),
        (str(ind.nb_troncons_charge), "tronçon(s) en charge", orange if ind.nb_troncons_charge else ch.VERT),
        (f"{ch.nombre(ind.debit_pointe_m3s, 3)} m³/s", "débit de pointe à l'exutoire"),
        (f"{ch.nombre(ind.vol_deborde_m3, 0)} m³", "volume débordé en surface", rouge if ind.vol_deborde_m3 else None),
        (ch.millions(ind.enveloppe_dzd or ind.budget_plan_dzd),
         "enveloppe globale (plan + stockage)" if ind.enveloppe_dzd else "budget du plan d'action"),
        (f"{ch.nombre(ind.lineaire_recalibre_m, 0)} m", "collecteurs à recalibrer"),
    ], st)


def _indices(ind: Indicateurs, st: ch.Styles) -> Table:
    entetes = ["Indice", "Date", "Objet", "Établi par", "Vérifié par", "Approuvé par"]
    ligne = ["A", ind.date_edition, "Première édition — diagnostic de l'état actuel",
             "DrainPilot (calcul)", "", ""]
    return ch.tableau(entetes, [ligne], [1.3 * cm, 2.0 * cm, 6.3 * cm, 2.8 * cm, 2.6 * cm, 2.6 * cm], st)


def story_garde(ind: Indicateurs, st: ch.Styles) -> List[Any]:
    elements = (
        f"{ch.nombre(ind.nb_conduites)} conduites · {ch.nombre(ind.nb_regards)} regards · "
        f"{ch.nombre(ind.nb_exutoires)} exutoire(s)")
    cartouche = ch.fiche([
        ["Maître d'ouvrage", ch.echapper(ind.organisme or "—"), "Bassin versant", ch.echapper(ind.bassin)],
        ["Surface drainée", f"{ch.nombre(ind.surface_ha, 1)} ha", "Modèle", elements],
        ["Pluie de projet", ch.echapper(ind.periode_retour or "n.c."),
         "Intensité / cumul", f"{ch.nombre(ind.intensite_max_mmh, 1)} mm/h · {ch.nombre(ind.cumul_mm, 1)} mm"],
        ["Station de référence", ch.echapper(ind.station or "n.c."),
         "Simulation", ch.echapper(ind.date_simulation or "n.c.")],
    ], st)
    return [
        Spacer(1, 0.3 * cm), _bandeau_verdict(ind, st), Spacer(1, 0.45 * cm),
        cartouche, Spacer(1, 0.45 * cm), tuiles_cles(ind, st), Spacer(1, 0.6 * cm),
        Paragraph("Suivi des indices", st.h2), _indices(ind, st), Spacer(1, 0.3 * cm),
        Paragraph("Les chiffres de ce rapport sont issus d'une simulation hydrodynamique EPA SWMM 5.2 "
                  "(onde dynamique, équations de Saint-Venant 1D) et de règles d'expertise déterministes "
                  "et versionnées. Ils doivent être validés par un ingénieur hydraulicien avant toute "
                  "décision d'investissement.", st.note),
    ]


def constats(ind: Indicateurs) -> List[str]:
    """Constats chiffrés, uniquement à partir des données disponibles."""
    c: List[str] = []
    if ind.nb_debordements:
        txt = (f"<b>{phrase_regards(ind)}</b> pour la pluie de projet, pour un volume "
               f"total de <b>{ch.nombre(ind.vol_deborde_m3, 0)} m³</b> déversé en surface")
        if ind.duree_submersion_max_h is not None:
            txt += f" ; la submersion la plus longue atteint {ch.nombre(ind.duree_submersion_max_h, 2)} h"
        if ind.regard_plus_critique:
            txt += f" (regard le plus critique : {ch.echapper(ind.regard_plus_critique)})"
        c.append(txt + ".")
    else:
        c.append("Aucun débordement en surface n'est simulé pour la pluie de projet.")
    if ind.nb_troncons_charge:
        txt = f"<b>{ind.nb_troncons_charge} tronçon(s) fonctionnent en charge</b>"
        if ind.lineaire_charge_m is not None:
            txt += (f", soit {ch.nombre(ind.lineaire_charge_m, 0)} m "
                    f"({ch.pourcent(ind.lineaire_charge_pct)} du linéaire modélisé)")
        if ind.taux_charge_max is not None:
            txt += f" ; le rapport débit/capacité culmine à {ch.nombre(ind.taux_charge_max * 100, 0)} %"
        c.append(txt + ".")
    if ind.debit_pointe_m3s is not None:
        txt = f"Le débit de pointe à l'exutoire atteint <b>{ch.nombre(ind.debit_pointe_m3s, 3)} m³/s</b>"
        if ind.heure_pointe:
            txt += f" à {ch.echapper(ind.heure_pointe)} après le début de la pluie"
        c.append(txt + ".")
    if ind.nb_goulots or ind.nb_erosion or ind.nb_autocurage_faible:
        c.append(f"Fonctionnement à surveiller : {ind.nb_goulots} réduction(s) de section vers l'aval, "
                 f"{ind.nb_erosion} conduite(s) à vitesse érosive (> 4 m/s), "
                 f"{ind.nb_autocurage_faible} conduite(s) sans autocurage.")
    if ind.continuite_erreur_pct is not None:
        c.append(f"Le calcul est numériquement fiable : erreur de continuité maximale de "
                 f"{ch.nombre(ind.continuite_erreur_pct, 2)} % (seuil d'alerte 2 %).")
    return c


def programme(ind: Indicateurs) -> List[str]:
    p: List[str] = []
    if ind.nb_p1 or ind.nb_p2 or ind.nb_p3:
        p.append(f"Plan d'action hiérarchisé : <b>{ind.nb_p1} action(s) P1</b> (urgentes, sous 3 mois), "
                 f"{ind.nb_p2} action(s) P2 (programmées) et {ind.nb_p3} action(s) P3 (maintenance), "
                 f"pour un plan de travaux de <b>{ch.montant(ind.budget_plan_dzd)}</b>"
                 + (f", soit une enveloppe globale de <b>{ch.montant(ind.enveloppe_dzd)}</b> avec le stockage "
                    f"({ch.montant(ind.cout_stockage_dzd)})." if ind.enveloppe_dzd else "."))
    if ind.lineaire_recalibre_m:
        p.append(f"Recalibrage de {ind.nb_troncons_recalibres} tronçon(s) sur "
                 f"{ch.nombre(ind.lineaire_recalibre_m, 1)} m ({ch.montant(ind.cout_gc_dzd)}).")
    if ind.volume_tampon_m3:
        p.append(f"Écrêtement amont : volume de stockage de {ch.nombre(ind.volume_tampon_m3, 0)} m³ "
                 "(bassin de rétention et techniques de gestion à la source).")
    return p


def vigilances(ind: Indicateurs) -> List[str]:
    v: List[str] = []
    if ind.part_profondeurs_estimees_pct is not None and ind.part_profondeurs_estimees_pct >= 20:
        v.append(f"{ch.nombre(ind.part_profondeurs_estimees_pct, 0)} % des profondeurs de regards du SIG sont "
                 "estimées par interpolation du terrain, et non relevées : les cotes radier conditionnent "
                 "directement les pentes et donc les capacités calculées.")
    if ind.params_par_defaut:
        v.append("Paramètres hydrologiques non renseignés par le projet (valeurs par défaut du moteur) : "
                 + ", ".join(ind.params_par_defaut) + ".")
    for a in ind.anomalies_modele:
        v.append(f"Contrôle du modèle — {ch.echapper(a.get('message', ''))}")
    if ind.vitesse_max_ms is not None and ind.vitesse_max_ms > 8:
        v.append(f"Vitesse maximale calculée de {ch.nombre(ind.vitesse_max_ms, 1)} m/s, physiquement peu "
                 "plausible en assainissement : elle signale une pente locale anormale (cote à vérifier).")
    return v


def story_synthese(ind: Indicateurs, synth: Dict[str, Any], titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h1("Synthèse", nouvelle_page=True)
    s.append(Paragraph(
        f"Le présent rapport établit le diagnostic hydraulique du bassin versant <b>{ch.echapper(ind.bassin)}</b> "
        f"({ch.nombre(ind.surface_ha, 1)} ha) du réseau « {ch.echapper(ind.projet)} », sous la sollicitation "
        f"d'une pluie de projet {ch.echapper((ind.periode_retour or '').lower() or 'de référence')}. Il identifie "
        "les insuffisances de capacité, en analyse les causes et propose un programme de travaux chiffré.",
        st.corps))
    s += titres.h2("Principaux constats")
    s += ch.puces(constats(ind), st)
    prog = programme(ind)
    if prog:
        s += titres.h2("Programme recommandé")
        s += ch.puces(prog, st)
    avis = synth.get("recommandation_cle")
    if avis:
        s.append(Spacer(1, 0.2 * cm))
        s += ch.encadre("avis", "Avis de l'expert", ch.echapper(avis), st)
    vig = vigilances(ind)
    if vig:
        s += ch.encadre("vigilance", "Points de vigilance sur les données d'entrée", vig, st)
    s += titres.h2("Décisions attendues du maître d'ouvrage")
    s += ch.puces([
        "Valider les hypothèses de modélisation (chapitre 2), en particulier les cotes radier estimées.",
        "Engager les études d'avant-projet (APS/APD) des actions P1 et en inscrire le budget.",
        "Programmer une campagne de reconnaissance (levé topographique des regards, inspection télévisée "
        "des tronçons critiques) avant la phase projet.",
        "Faire réaliser une simulation de vérification de l'état projeté après définition des travaux.",
    ], st)
    return s

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-12
Objet : Rapport PDF (P3-35) — chapitre 4 « Diagnostic et programme de
        travaux » : analyse des causes (goulots, remous aval), plan d'action
        P1/P2/P3, recalibrage des collecteurs (détail, récapitulatif par DN,
        décomposition du coût) et gestion des eaux pluviales à la source.
================================================================================
"""

from typing import Any, Dict, List

from reportlab.lib.units import cm
from reportlab.platypus import Paragraph
from src.domain import rapport_pdf_charte as ch
from src.domain.rapport_pdf_indicateurs import Indicateurs

_COULEUR_PRIORITE = {"P1": ch.ROUGE, "P2": ch.ORANGE, "P3": ch.BLEU}


def _causes(diag: Dict[str, Any], gc: Dict[str, Any], titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h2("Analyse des causes")
    s += ch.encadre("constat", "Lecture hydrodynamique", ch.echapper(diag.get("note_technique")), st)
    goulots = diag.get("bottlenecks") or []
    if goulots:
        s.append(Paragraph(
            "Des réductions de diamètre dans le sens de l'écoulement ont été détectées. Elles créent un "
            "étranglement : la conduite aval, moins capable, met en charge tout le tronçon amont.", st.corps))
        lignes = [[f"{ch.echapper(b.get('amont', '—'))} → {ch.echapper(b.get('aval', '—'))}",
                   ch.nombre(b.get("diam_amont"), 0), ch.nombre(b.get("diam_aval"), 0),
                   ch.nombre(b.get("longueur", b.get("longueur_m")), 1),
                   ch.echapper(b.get("description", "Réduction de section vers l'aval"))] for b in goulots]
        s.append(ch.tableau(["Tronçon", "Ø amont (mm)", "Ø aval (mm)", "Longueur (m)", "Conséquence"],
                            lignes, [3.6 * cm, 2.2 * cm, 2.2 * cm, 2.2 * cm, 7.4 * cm], st, droite=(1, 2, 3)))
        s.append(st.tab("Réductions de section vers l'aval (goulots géométriques).", st.legende))
    else:
        s.append(Paragraph("Aucune réduction de section vers l'aval n'est détectée sur le bassin.", st.corps))
    remous = gc.get("conduites_suffisantes_remous") or []
    if remous:
        longueur = sum(float(r.get("longueur_m") or 0) for r in remous)
        s.append(Paragraph(
            f"<b>{len(remous)} tronçon(s) en charge ({ch.nombre(longueur, 1)} m) ont une capacité propre "
            "suffisante</b> : ils sont mis en charge par le remous de l'aval. Ils ne sont pas recalibrés — "
            "le traitement de la cause aval (recalibrage ou écrêtement) suffit à les rétablir en écoulement "
            "libre.", st.corps))
    return s


def _plan_action(risk: Dict[str, Any], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h2("Plan d'action hiérarchisé")
    synth = risk.get("synthese") or {}
    s.append(Paragraph(
        "Les interventions sont hiérarchisées selon la gravité du désordre et son exposition : <b>P1</b> — "
        "débordement ou surcharge critique, à traiter sous 3 mois ; <b>P2</b> — mise en charge, à programmer "
        "sous 12 mois ; <b>P3</b> — entretien et surveillance.", st.corps))
    recap = [[f"<font color='{_COULEUR_PRIORITE[p]}'><b>{p}</b></font>", lib, str(synth.get(n, 0)),
              ch.montant(synth.get(c), unite=False)]
             for p, lib, n, c in (("P1", "Critique — urgence", "nb_p1_critique", "cout_p1_dzd"),
                                  ("P2", "Majeur — programmé", "nb_p2_majeur", "cout_p2_dzd"),
                                  ("P3", "Maintenance", "nb_p3_maintenance", "cout_p3_dzd"))]
    recap.append(["<b>Total</b>", "", str(ind.nb_p1 + ind.nb_p2 + ind.nb_p3),
                  f"<b>{ch.montant(ind.budget_plan_dzd, unite=False)}</b>"])
    if ind.cout_stockage_dzd and ind.enveloppe_dzd:
        recap.append(["Stockage", "Rétention de la variante recommandée", "", ch.montant(ind.cout_stockage_dzd, unite=False)])
        recap.append(["<b>Enveloppe globale</b>", "Plan de travaux + stockage", "",
                      f"<b>{ch.montant(ind.enveloppe_dzd, unite=False)}</b>"])
    s.append(ch.tableau(["Priorité", "Niveau", "Nombre d'actions", "Montant (DA)"], recap,
                        [2.4 * cm, 7.0 * cm, 3.6 * cm, 4.6 * cm], st, droite=(2, 3), total=True))
    s.append(st.tab("Récapitulatif du plan d'action par priorité.", st.legende))
    actions = risk.get("actions_liste") or []
    if actions:
        lignes, couleurs = [], []
        for a in actions:
            prio = a.get("priorite", "P3")
            couleurs.append(_COULEUR_PRIORITE.get(prio))
            lignes.append([f"<font color='{_COULEUR_PRIORITE.get(prio, ch.BLEU)}'><b>{prio}</b></font>",
                           f"<b>{ch.echapper(a.get('conduite', a.get('cible', '—')))}</b>",
                           ch.echapper(a.get("type_risque", "—")), ch.echapper(a.get("action_requise", "—")),
                           ch.montant(a.get("estimation_cout_dzd"), unite=False),
                           ch.echapper(a.get("delai_recommande", "—"))])
        s.append(ch.tableau(["Prio.", "Ouvrage", "Désordre", "Action prescrite", "Coût (DA)", "Délai"], lignes,
                            [1.1 * cm, 2.9 * cm, 3.6 * cm, 5.6 * cm, 2.2 * cm, 2.2 * cm], st, droite=(4,),
                            couleurs_lignes=couleurs))
        s.append(st.tab("Détail des actions du plan.", st.legende))
    s += ch.encadre("avis", "Logique de hiérarchisation", ch.echapper(risk.get("note_technique")), st)
    return s


def _recalibrage(gc: Dict[str, Any], titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h2("Recalibrage des collecteurs")
    prescriptions = gc.get("prescriptions") or []
    if not prescriptions:
        return s + [Paragraph("Aucun recalibrage n'est nécessaire : les capacités existantes sont suffisantes.",
                              st.corps)]
    s.append(Paragraph(
        "Le diamètre requis est calculé par la formule de Manning-Strickler pour écouler le débit de pointe "
        "simulé avec un taux de remplissage H/D ≤ 0,80 et une marge de 25 %, puis arrondi au diamètre "
        "nominal (DN) normalisé supérieur.", st.corps))
    lignes = [[f"<b>{ch.echapper(p.get('conduit', '—'))}</b>", ch.nombre(p.get("diametre_actuel_mm"), 0),
               ch.nombre(p.get("diametre_requis_mm", p.get("diam_theorique_mm")), 0),
               f"DN {ch.nombre(p.get('dn_normalise_mm', p.get('diam_prescrit_mm')), 0)}",
               ch.echapper(p.get("materiau_recommande", "—")), ch.nombre(p.get("longueur_m"), 1),
               ch.montant(p.get("cout_estime_dzd"), unite=False)] for p in prescriptions]
    lignes.append(["<b>Total</b>", "", "", "", "", f"<b>{ch.nombre(gc.get('metres_lineaires_totaux'), 1)}</b>",
                   f"<b>{ch.montant(gc.get('cout_global_estime_dzd'), unite=False)}</b>"])
    s.append(ch.tableau(["Tronçon", "Ø actuel (mm)", "Ø requis (mm)", "DN retenu", "Matériau",
                         "Longueur (m)", "Coût (DA)"], lignes,
                        [3.8 * cm, 1.9 * cm, 1.9 * cm, 1.8 * cm, 3.6 * cm, 2.0 * cm, 2.6 * cm], st,
                        droite=(1, 2, 5, 6), total=True))
    s.append(st.tab("Prescriptions de recalibrage par tronçon.", st.legende))

    recap = gc.get("recapitulatif_par_dn") or []
    if recap:
        lignes = [[f"<b>{ch.echapper(r.get('label', '—'))}</b>", ch.echapper(r.get("materiau", "—")),
                   str(r.get("nb_troncons", 0)), ch.nombre(r.get("lineaire_ml"), 1),
                   ch.montant(r.get("cout_unitaire_ml_dzd"), unite=False),
                   ch.montant(r.get("cout_total_dzd"), unite=False), ch.pourcent(r.get("pct_budget"))]
                  for r in recap]
        s.append(ch.tableau(["DN", "Matériau", "Tronçons", "Linéaire (m)", "Prix (DA/ml)", "Montant (DA)",
                             "Part du budget"], lignes,
                            [1.8 * cm, 4.4 * cm, 1.8 * cm, 2.2 * cm, 2.4 * cm, 2.8 * cm, 2.2 * cm], st,
                            droite=(2, 3, 4, 5, 6)))
        s.append(st.tab("Récapitulatif par diamètre nominal.", st.legende))
    bpu = gc.get("decomposition_bpu") or {}
    postes = [("Terrassement et blindage des fouilles", "montant_terrassement_dzd"),
              ("Fourniture des canalisations", "montant_fourniture_dzd"),
              ("Pose et remblaiement compacté (95 % OPM)", "montant_pose_remblai_dzd"),
              ("Réfection de chaussée", "montant_chaussee_dzd")]
    if any(bpu.get(c) is not None for _, c in postes):
        total = float(gc.get("cout_global_estime_dzd") or 0) or None
        lignes = [[lib, ch.montant(bpu.get(c), unite=False),
                   ch.pourcent(100 * float(bpu.get(c) or 0) / total) if total else "—"] for lib, c in postes]
        s.append(ch.tableau(["Poste", "Montant (DA)", "Part"], lignes, [10.6 * cm, 4.2 * cm, 2.8 * cm], st,
                            droite=(1, 2)))
        s.append(st.tab("Décomposition du coût de recalibrage par poste.", st.legende))
    s += ch.encadre("constat", "Justification du dimensionnement", ch.echapper(gc.get("note_technique")), st)
    return s


def _source(lid: Dict[str, Any], titres: Any, st: ch.Styles) -> List[Any]:
    solutions = lid.get("solutions") or []
    if not (solutions or lid.get("volume_tampon_requis_m3")):
        return []
    s: List[Any] = titres.h2("Gestion des eaux pluviales à la source et écrêtement")
    s.append(Paragraph(
        f"Volume de stockage nécessaire à l'écrêtement de la pointe : <b>{ch.nombre(lid.get('volume_tampon_requis_m3'), 0)} "
        "m³</b>, réparti entre un ouvrage de rétention amont et des techniques alternatives diffuses.", st.corps))
    if solutions:
        lignes = [[f"<b>{ch.echapper(x.get('designation', x.get('solution', '—')))}</b>",
                   ch.echapper(x.get("type", "—")), ch.echapper(x.get("dimensionnement", "—")),
                   ch.echapper(x.get("impact_attendu", x.get("reduction_debit_pointe_estimee", "—")))]
                  for x in solutions]
        s.append(ch.tableau(["Solution", "Type", "Dimensionnement", "Effet attendu"], lignes,
                            [4.6 * cm, 4.0 * cm, 4.6 * cm, 4.4 * cm], st))
        s.append(st.tab("Solutions de gestion à la source.", st.legende))
    s += ch.encadre("constat", "Stratégie d'écrêtement", ch.echapper(lid.get("note_technique")), st)
    return s


def story_travaux(agents: Dict[str, Any], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    diag = agents.get("diagnostic_causal") or {}
    gc = agents.get("prescriptions_genie_civil") or {}
    s: List[Any] = titres.h1("Diagnostic et programme de travaux")
    s += _causes(diag, gc, titres, st)
    s += _plan_action(agents.get("matrice_risques") or {}, ind, titres, st)
    s += _recalibrage(gc, titres, st)
    s += _source(agents.get("solutions_hydrologie_durable") or {}, titres, st)
    return s

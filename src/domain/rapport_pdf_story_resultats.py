"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-12
Objet : Rapport PDF (P3-35) — chapitre 3 « Résultats de la simulation » :
        bilans en volumes et en débits, cartographie (page paysage, légende
        et nord intégrés), regards en débordement, tronçons en charge,
        vitesses d'écoulement, morphologie du bassin et transformation
        pluie-débit (P2-39).
================================================================================
"""

import io
from typing import Any, Dict, List, Optional

from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, Paragraph
from src.domain import rapport_pdf_charte as ch
from src.domain.elements_virtuels import type_conduite_virtuelle
from src.domain.rapport_pdf_indicateurs import Indicateurs
from src.domain.rapport_pdf_story_morphologie import story_morphologie


def _hhmm(minutes: Any) -> str:
    try:
        m = int(round(float(minutes)))
    except (TypeError, ValueError):
        return "n.c."
    return f"{m // 60:02d}:{m % 60:02d}"


def _part(val: Optional[float], ref: Optional[float]) -> str:
    if val is None or not ref:
        return "—"
    return ch.pourcent(100.0 * val / ref, 1)


def _bilans(sim: Dict[str, Any], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    kpis = sim.get("kpis") or sim
    s: List[Any] = titres.h2("Bilan en volumes")
    p = ind.vol_pluie_m3
    lignes = [
        ["Pluie tombée sur le bassin", ch.nombre(p, 0), _part(p, p)],
        ["Volume infiltré", ch.nombre(ind.vol_infiltre_m3, 0), _part(ind.vol_infiltre_m3, p)],
        ["Volume ruisselé vers le réseau", ch.nombre(ind.vol_ruissele_m3, 0), _part(ind.vol_ruissele_m3, p)],
        ["Volume rejeté aux exutoires", ch.nombre(ind.vol_rejete_m3, 0), _part(ind.vol_rejete_m3, p)],
        ["Volume débordé en surface", ch.nombre(ind.vol_deborde_m3, 0), _part(ind.vol_deborde_m3, p)],
    ]
    s.append(ch.tableau(["Composante du bilan", "Volume (m³)", "Part de la pluie"], lignes,
                        [9.6 * cm, 4.0 * cm, 4.0 * cm], st, droite=(1, 2)))
    s.append(st.tab(f"Bilan en volumes de l'événement (coefficient de ruissellement effectif "
                       f"{ch.nombre(ind.coef_ruissellement, 2)}). L'écart entre ruissellement et rejet "
                       "correspond aux volumes débordés, stockés dans le réseau en fin de simulation et "
                       "évaporés.", st.legende))

    s += titres.h2("Bilan en débits de pointe")
    bilan = kpis.get("bilan_hydraulique") or {}
    lignes = [["Débit de pointe généré par le bassin (méthode rationnelle)",
               ch.nombre(bilan.get("q_genere_m3s") or ind.q_rationnel_m3s, 3)],
              ["Débit de pointe simulé à l'exutoire principal", ch.nombre(ind.debit_pointe_m3s, 3)]]
    if bilan.get("q_derive_m3s"):
        lignes.append([f"Débit capté par les ouvrages spéciaux ({bilan.get('nb_ouvrages_actifs', 0)} actif(s))",
                       ch.nombre(bilan.get("q_derive_m3s"), 3)])
    for nom, o in (kpis.get("outfall_loading_summary") or {}).items():
        vol = o.get("vol_10e6_ltr")
        lignes.append([f"Exutoire {ch.echapper(nom)} — débit max · volume rejeté",
                       f"{ch.nombre(o.get('max_cms'), 3)} · {ch.nombre(vol * 1000 if vol is not None else None, 0)} m³"])
    s.append(ch.tableau(["Grandeur", "Valeur (m³/s)"], lignes, [12.6 * cm, 5.0 * cm], st, droite=(1,)))
    s.append(st.tab("Débits caractéristiques de l'événement.", st.legende))
    return s


def _carte(carte_png: Optional[bytes], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    titre = titres.h2("Cartographie de l'état hydraulique au pic de crue")
    if not carte_png:
        return titre + ch.encadre("vigilance", "Cartographie indisponible",
                                  "Le modèle SWMM de cette simulation ne contient pas de coordonnées "
                                  "d'ouvrages : la carte ne peut pas être tracée.", st)
    w_px, h_px = ImageReader(io.BytesIO(carte_png)).getSize()
    largeur, hauteur_max = ch.LARGEUR_UTILE, 19.0 * cm
    hauteur = largeur * h_px / max(w_px, 1)
    if hauteur > hauteur_max:
        hauteur, largeur = hauteur_max, hauteur_max * w_px / max(h_px, 1)
    img = Image(io.BytesIO(carte_png), width=largeur, height=hauteur)
    img.hAlign = "CENTER"
    return [ch.bloc(*titre, img, st.fig(
        f"Bassin {ch.echapper(ind.bassin)} : taux de remplissage maximal des conduites et état des "
        "regards (normal, en charge, en débordement) issus de la simulation SWMM ; mêmes couleurs et mêmes "
        "effectifs que les tableaux du rapport.", st.legende))]


LIMITE_CORPS = 15  # au-delà, le corps montre les plus critiques et l'annexe C la liste complète


def listes_longues(diag: Dict[str, Any], ind: Indicateurs) -> bool:
    return (len(ind.regards_debordants) > LIMITE_CORPS
            or len(diag.get("surcharged_links") or []) > LIMITE_CORPS)


def _mention_extrait(n_affiches: int, n_total: int) -> str:
    return (f" — {n_affiches} plus critiques sur {n_total} ; liste complète en Annexe C"
            if n_total > n_affiches else "")


def tableau_debordements(ind: Indicateurs, st: ch.Styles, limite: Optional[int] = None) -> Any:
    lignes = []
    for n in ind.regards_debordants[:limite]:
        lignes.append([f"<b>{ch.echapper(n.get('node', '—'))}</b>", _hhmm(n.get("flood_time_minute")),
                       ch.nombre(n.get("hours_flooded"), 2), ch.nombre(n.get("peak_flood_flow_cms"), 3),
                       ch.nombre(n.get("flood_volume_m3"), 1), ch.nombre(n.get("max_depth_m"), 2)])
    lignes.append([f"<b>Total ({ind.nb_debordements} regards)</b>", "", "", "",
                   f"<b>{ch.nombre(ind.vol_deborde_m3, 1)}</b>", ""])
    return ch.tableau(["Regard", "Début du débordement", "Durée (h)", "Débit max débordé (m³/s)",
                       "Volume débordé (m³)", "Hauteur max (m)"], lignes,
                      [3.0 * cm, 2.9 * cm, 2.3 * cm, 3.3 * cm, 3.3 * cm, 2.8 * cm], st,
                      droite=(1, 2, 3, 4, 5), total=True)


def _suspects(ind: Indicateurs) -> set:
    suspects = set()
    for a in ind.anomalies_modele:
        suspects.update(str(c) for c in ((a.get("details") or {}).get("conduites") or []))
    return suspects


def tableau_surcharges(diag: Dict[str, Any], ind: Indicateurs, st: ch.Styles,
                       limite: Optional[int] = None) -> Any:
    """(tableau, au moins un tronçon suspect marqué « * »)."""
    liens = sorted(diag.get("surcharged_links") or [], key=lambda x: -(x.get("flow_ratio") or 0))
    suspects = _suspects(ind)
    lignes, marque = [], False
    for link in liens[:limite]:
        taux = (link.get("flow_ratio") or 0) * 100
        couleur = ch.ROUGE if taux >= 100 else ch.ORANGE
        nom = ch.echapper(link.get("conduit", "—"))
        if str(link.get("cid")) in suspects:
            nom, marque = nom + " *", True
        lignes.append([f"<b>{nom}</b>", ch.nombre(link.get("diam"), 0),
                       ch.nombre(link.get("longueur_m", link.get("longueur")), 1),
                       ch.nombre(link.get("q_max", link.get("max_flow_cms")), 3),
                       f"<font color='{couleur}'><b>{ch.nombre(taux, 0)}</b></font>",
                       ch.nombre((link.get("depth_ratio") or 0) * 100, 0),
                       ch.nombre(link.get("vitesse", link.get("max_velocity_ms")), 2)])
    table = ch.tableau(["Tronçon (amont → aval)", "Ø (mm)", "Longueur (m)", "Q max (m³/s)",
                        "Q/Qcap (%)", "H/D (%)", "V max (m/s)"], lignes,
                       [5.0 * cm, 1.8 * cm, 2.2 * cm, 2.3 * cm, 2.1 * cm, 1.9 * cm, 2.3 * cm], st,
                       droite=(1, 2, 3, 4, 5, 6))
    return table, marque


NOTE_SUSPECT = ("* Tronçon signalé par le contrôle du modèle (pente nulle entre ses regards) : sa capacité "
                "gravitaire calculée est quasi nulle, d'où un taux de charge sans signification physique. "
                "Les cotes radier de ses extrémités sont à relever avant toute décision.")


def _debordements(ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h2("Regards en débordement")
    if not ind.regards_debordants:
        return s + [Paragraph("Aucun regard ne déborde pour la pluie de projet.", st.corps)]
    s.append(Paragraph(
        f"{ind.nb_debordements} regard(s) déversent en surface. Ils sont classés par volume débordé décroissant ; "
        "un volume nul avec une durée non nulle traduit une mise en pression jusqu'au tampon sans "
        "déversement significatif.", st.corps))
    n = len(ind.regards_debordants)
    s.append(tableau_debordements(ind, st, LIMITE_CORPS))
    s.append(st.tab("Regards en débordement (temps comptés depuis le début de la pluie)"
                    + _mention_extrait(min(n, LIMITE_CORPS), n) + ".", st.legende))
    return s


def _surcharges(diag: Dict[str, Any], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h2("Tronçons en charge")
    n = len(diag.get("surcharged_links") or [])
    if not n:
        return s + [Paragraph("Aucun tronçon ne fonctionne en charge pour la pluie de projet.", st.corps)]
    intro = Paragraph(
        "Un tronçon est en charge lorsque l'écoulement remplit toute la section et passe en pression. Deux "
        "situations sont à distinguer : <b>l'insuffisance propre</b> (Q/Qcap &gt; 100 %, en rouge), où le "
        "débit dépasse la capacité de la conduite, et <b>la mise en charge par remous</b> (Q/Qcap &lt; 100 %, "
        "en orange), où la conduite est capable mais noyée par la ligne d'eau de l'aval.", st.corps)
    table, marque = tableau_surcharges(diag, ind, st, LIMITE_CORPS)
    legende = st.tab("Tronçons en charge, classés par taux de charge décroissant"
                     + _mention_extrait(min(n, LIMITE_CORPS), n) + ".", st.legende)
    # Titre, définition et tableau insécables (au plus LIMITE_CORPS lignes).
    s = [ch.bloc(*s, intro, table, legende)]
    if marque:
        s.append(Paragraph(NOTE_SUSPECT, st.note))
    return s


def _libelle_troncon(r: Dict[str, Any]) -> str:
    """Libellé du tronçon, étiqueté s'il a été créé par le moteur (P2-41)."""
    texte = str(r.get("conduit") or r.get("cid") or "—")
    nature = type_conduite_virtuelle(r.get("cid"))
    if nature == "raccordement":
        return f"{texte} [raccordement virtuel]"
    if nature == "technique":
        return f"{texte} [tronçon technique du modèle]"
    return texte


def _vitesses(diag: Dict[str, Any], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    rapides = diag.get("high_velocity_links") or []
    if not (rapides or ind.nb_autocurage_faible):
        return []
    s: List[Any] = titres.h2("Vitesses d'écoulement")
    s.append(Paragraph(
        f"{ind.nb_erosion} conduite(s) dépassent 4 m/s au pic (risque d'abrasion du radier et des joints) et "
        f"{ind.nb_autocurage_faible} conduite(s) n'atteignent pas la vitesse d'autocurage (risque de dépôts). "
        "Les vitesses élevées sur un tronçon isolé signalent souvent une cote radier erronée à vérifier.",
        st.corps))
    if rapides:
        lignes = [[ch.echapper(_libelle_troncon(r)), ch.nombre(r.get("vitesse", r.get("velocity_ms")), 2)]
                  for r in sorted(rapides, key=lambda x: -(x.get("vitesse") or 0))[:10]]
        s.append(ch.tableau(["Tronçon (amont → aval)", "V max (m/s)"], lignes, [12.6 * cm, 5.0 * cm], st,
                            droite=(1,)))
        s.append(st.tab("Conduites les plus rapides (10 premières). Les tronçons étiquetés [virtuel] ou [technique] "
                        "sont créés par le moteur de simulation et ne sont pas comptés ci-dessus.", st.legende))
    return s


def story_resultats(sim: Dict[str, Any], diag: Dict[str, Any], ind: Indicateurs,
                    carte_png: Optional[bytes], titres: Any, st: ch.Styles) -> List[Any]:
    s: List[Any] = titres.h1("Résultats de la simulation")
    s += _bilans(sim, ind, titres, st)
    s += _carte(carte_png, ind, titres, st)
    s += _debordements(ind, titres, st)
    s += _surcharges(diag, ind, titres, st)
    s += _vitesses(diag, ind, titres, st)
    s += story_morphologie(sim, titres, st)  # P2-39
    return s

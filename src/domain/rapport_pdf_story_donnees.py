"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-15
Objet : Rapport PDF (P3-35) — chapitre 2 « Données d'entrée et hypothèses » :
        périmètre modélisé, méthode de délimitation des surfaces contributives, pluie de projet, paramètres avec leur provenance
        (projet / défaut à valider / importé), contrôles de qualité du calcul
        et sensibilité OAT.
================================================================================
"""

from typing import Any, Dict, List

from reportlab.lib.units import cm
from reportlab.platypus import Paragraph
from src.domain import rapport_pdf_charte as ch
from src.domain.rapport_pdf_indicateurs import Indicateurs

_PROVENANCE = {
    "requete": ("Saisie de l'étude", ch.VERT),
    "projet": ("Paramètre du projet", ch.VERT),
    "inp_import": ("Importé du modèle — à valider", ch.ORANGE),
}
_STATUTS = {
    "conforme": ("Conforme", ch.VERT), "coherent": ("Cohérent", ch.VERT), "sain": ("Sain", ch.VERT),
    "avertissement": ("Avertissement", ch.ORANGE), "bloquant": ("Bloquant", ch.ROUGE),
    "non_verifiable": ("Non vérifiable", ch.GRIS_DOUX), "incoherent": ("Incohérent", ch.ROUGE),
}
_LIBELLES_CONTROLES = {
    "pluie_prescrite_vs_appliquee": "Pluie prescrite / pluie appliquée par le moteur",
    "runoff_continuity_error_pct": "Continuité du ruissellement",
    "routing_continuity_error_pct": "Continuité du transport hydraulique",
    "runoff_coefficient": "Coefficient de ruissellement global",
    "lag_vs_duree": "Temps de réponse du bassin / durée simulée",
}


def _statut(code: Any) -> str:
    libelle, couleur = _STATUTS.get(str(code or "").lower(), (str(code or "n.c."), ch.GRIS_DOUX))
    return f"<font color='{couleur}'><b>{ch.echapper(libelle)}</b></font>"


def _provenance(code: Any) -> str:
    libelle, couleur = _PROVENANCE.get(code, ("Défaut moteur — à valider", ch.ORANGE))
    return f"<font color='{couleur}'>{libelle}</font>"


def _paragraphes_sous_bassins(meta: Dict[str, Any], st: ch.Styles) -> List[Any]:
    """Méthode de délimitation des surfaces contributives et origine de leurs paramètres."""
    methode = meta.get("subcatchments_methode")
    if not methode:
        return []
    s: List[Any] = [Paragraph(f"<b>Délimitation des surfaces contributives :</b> {ch.echapper(methode)}", st.note)]
    if meta.get("subcatchments_source") != "GPKG_EXISTANT":
        return s
    prov = meta.get("subcatchments_parameters_provenance") or {}
    lib = lambda cle, p: ch.echapper(p.get("libelle") or cle)  # noqa: E731
    importes = [lib(k, p) for k, p in prov.items() if p.get("origine") == "GPKG"]
    def _complement(p: Dict[str, Any], defaut: bool) -> bool:
        o = p.get("origine")
        if o == "MIXTE":
            return ((p.get("source_defaut") or "defaut") == "defaut") == defaut
        return o == ("DEFAUT" if defaut else "CONFIG_PROJET")
    defauts = [lib(k, p) for k, p in prov.items() if _complement(p, True)]
    config = [lib(k, p) for k, p in prov.items() if _complement(p, False)]
    detail = f"{ch.nombre(meta.get('subcatchments_count'))} sous-bassins injectés, " \
             f"{ch.nombre(meta.get('total_area_ha'), 2)} ha simulés."
    if importes:
        detail += f" Paramètres repris de la couche : {', '.join(importes)}."
    if config:
        detail += (" Paramètres absents de la couche, repris de la configuration hydrologique "
                   f"du projet : {', '.join(config)}.")
    if defauts:
        detail += (" Paramètres absents de la couche, complétés par les valeurs par défaut DrainPilot "
                   f"(non mesurées, à valider) : {', '.join(defauts)}.")
    s.append(Paragraph(detail, st.note))
    return s


def story_donnees(sim: Dict[str, Any], ind: Indicateurs, titres: Any, st: ch.Styles) -> List[Any]:
    meta = sim.get("meta") or {}
    kpis = sim.get("kpis") or sim
    s: List[Any] = titres.h1("Données d'entrée et hypothèses de modélisation")

    # 2.1 Périmètre
    s += titres.h2("Périmètre modélisé")
    reco = (meta.get("reconciliation") or {}).get("statut_global")
    s.append(ch.fiche([
        ["Bassin versant", ch.echapper(ind.bassin), "Surface drainée", f"{ch.nombre(ind.surface_ha, 1)} ha"],
        ["Conduites", ch.nombre(ind.nb_conduites), "Linéaire modélisé", f"{ch.nombre(ind.lineaire_reseau_m, 0)} m"],
        ["Regards", ch.nombre(ind.nb_regards), "Exutoire(s)", ch.nombre(ind.nb_exutoires)],
        ["Sous-bassins", ch.nombre(ind.nb_sous_bassins), "Rapprochement SIG / modèle", ch.echapper(reco or "n.c.")],
    ], st))
    s += _paragraphes_sous_bassins(meta, st)
    if ind.source_altimetrique:
        s.append(Paragraph(f"<b>Source altimétrique :</b> {ch.echapper(ind.source_altimetrique)}", st.note))

    # 2.2 Pluie de projet
    s += titres.h2("Pluie de projet")
    s.append(ch.fiche([
        ["Période de retour", ch.echapper(ind.periode_retour or "n.c."),
         "Station", ch.echapper(ind.station or "n.c.")],
        ["Intensité maximale", f"{ch.nombre(ind.intensite_max_mmh, 1)} mm/h",
         "Cumul de l'événement", f"{ch.nombre(ind.cumul_mm, 1)} mm"],
        ["Loi IDF (Montana)", ch.echapper(meta.get("pluvio_montana") or "n.c."),
         "Pluie journalière P24", f"{ch.nombre(meta.get('pluvio_p24_mm'), 1)} mm"],
        ["Durée simulée", f"{ch.nombre(ind.duree_h, 1)} h", "Source", ch.echapper(meta.get("pluvio_source") or "n.c.")],
    ], st))
    s.append(Paragraph(
        "La pluie de projet est un hyétogramme synthétique de type Chicago construit à partir de la loi "
        "Intensité-Durée-Fréquence de la station de référence (référentiel ANRH). Ce choix place le réseau "
        "dans sa situation de dimensionnement : il ne reproduit pas un événement historique particulier.",
        st.corps))

    # 2.3 Hypothèses
    s += titres.h2("Paramètres hydrologiques et hydrauliques")
    params = meta.get("hydro_params") or {}
    prov = meta.get("hydro_provenance") or {}
    lignes = []
    for cle, libelle, unite, dec in (
        ("imperv_pct", "Taux d'imperméabilisation", "%", 0),
        ("horton_f0", "Infiltration initiale f0 (Horton)", "mm/h", 1),
        ("horton_fc", "Infiltration finale fc (Horton)", "mm/h", 1),
        ("horton_k", "Constante de décroissance k (Horton)", "h⁻¹", 2),
        ("pente_sous_bassin_pct", "Pente des sous-bassins", "%", 2),
        ("buffer_m", "Tampon de délimitation Voronoï", "m", 0),
    ):
        val = params.get(cle, meta.get(cle))
        if cle == "buffer_m" and meta.get("subcatchments_source") == "GPKG_EXISTANT":
            lignes.append([libelle, "sans objet", "Surfaces issues de la couche GPKG"])
            continue
        lignes.append([libelle, f"{ch.nombre(val, dec)} {unite}" if val is not None else "n.c.", _provenance(prov.get(cle))])
    etat = meta.get("etat_reseau") or {}
    if etat:
        lignes.append(["État du réseau simulé",
                       "nominal (sans colmatage)" if etat.get("est_nominal") else
                       f"colmatage {ch.nombre(etat.get('colmatage_pct'), 0)} %", "Scénario de l'étude"])
    s.append(ch.tableau(["Paramètre", "Valeur", "Provenance"], lignes, [8.2 * cm, 3.4 * cm, 6.0 * cm], st))
    s.append(st.tab("Paramètres de modélisation et origine de chaque valeur.", st.legende))
    s.append(Paragraph(
        "Le ruissellement de chaque sous-bassin est calculé par le modèle du réservoir non linéaire de SWMM, "
        "les pertes par infiltration suivant la loi de Horton. Le transport dans le réseau est résolu en onde "
        "dynamique (équations complètes de Saint-Venant 1D), qui représente les mises en charge, les remous "
        "et les débordements aux regards.", st.corps))

    # 2.4 Contrôles de qualité
    s += titres.h2("Contrôles de qualité du calcul")
    ctrl_lignes = []
    for c in (kpis.get("verification_invariants") or {}).get("controles") or []:
        ctrl_lignes.append([_LIBELLES_CONTROLES.get(c.get("nom"), ch.echapper(c.get("nom"))),
                            ch.echapper(c.get("detail", "")), _statut(c.get("statut"))])
    coh = kpis.get("coherence_pluie_debit") or {}
    if coh.get("statut"):
        ctrl_lignes.append(["Débit simulé / débit de la méthode rationnelle",
                            f"{ch.nombre(coh.get('q_simule_m3s'), 3)} / {ch.nombre(coh.get('q_rationnel_m3s'), 3)} m³/s "
                            f"(rapport {ch.nombre(coh.get('ratio'), 2)})", _statut(coh.get("statut"))])
    if ind.fiabilite_modele:
        ctrl_lignes.append(["Contrôle de cohérence du modèle (garde-fou)",
                            f"{len(ind.anomalies_modele)} anomalie(s) relevée(s)", _statut(ind.fiabilite_modele)])
    if ctrl_lignes:
        s.append(ch.tableau(["Contrôle", "Résultat", "Statut"], ctrl_lignes, [6.4 * cm, 8.4 * cm, 2.8 * cm], st))
        s.append(st.tab("Contrôles automatiques de validité de la simulation.", st.legende))
    else:
        s.append(Paragraph("Aucun contrôle automatique n'est disponible pour cette simulation.", st.corps))

    oat = kpis.get("sensibilite_oat") or {}
    params_oat = [p for p in oat.get("parametres") or [] if p.get("statut") == "ok"]
    if params_oat:
        s += titres.h2("Sensibilité du débit de pointe aux paramètres")
        s.append(Paragraph(
            f"Chaque paramètre est varié de ±{ch.nombre(oat.get('perturbation_pct'), 0)} % autour de sa valeur, "
            "toutes choses égales par ailleurs (méthode OAT, simulations SWMM réelles). L'élasticité exprime la "
            "variation relative du débit de pointe pour une variation relative du paramètre.", st.corps))
        lignes = []
        for p in sorted(params_oat, key=lambda x: -abs(x.get("variation_pct") or 0)):
            var = p.get("variation_pct") or 0.0
            couleur = ch.ROUGE if abs(var) >= 10 else ch.ORANGE if abs(var) >= 5 else ch.VERT
            lignes.append([ch.echapper(p.get("label", p.get("parametre"))),
                           f"{ch.nombre(p.get('q_baisse_m3s'), 3)}", f"{ch.nombre(p.get('q_hausse_m3s'), 3)}",
                           f"<font color='{couleur}'><b>{ch.pourcent(var, 2, signe=True)}</b></font>",
                           ch.nombre(p.get("elasticite"), 2)])
        s.append(ch.tableau(["Paramètre", "Q pointe à −20 % (m³/s)", "Q pointe à +20 % (m³/s)",
                             "Variation du pic", "Élasticité"], lignes,
                            [6.0 * cm, 3.0 * cm, 3.0 * cm, 3.0 * cm, 2.6 * cm], st, droite=(1, 2, 3, 4)))
        s.append(st.tab(f"Sensibilité OAT (débit de pointe de référence "
                           f"{ch.nombre(oat.get('q_reference_m3s'), 3)} m³/s).", st.legende))
    return s

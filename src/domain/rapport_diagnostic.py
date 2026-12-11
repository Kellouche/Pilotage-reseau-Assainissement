"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-10
Date de modification : 2026-12-11
Objet : Générateur PDF du rapport d'expertise hydraulique (ReportLab).
        P3-35 — refonte : structure d'étude de bureau d'ingénierie (synthèse,
        données et hypothèses, résultats, diagnostic et travaux, variantes,
        conclusions, annexes), charte unique (rapport_pdf_charte), chiffres
        tirés d'une source unique (rapport_pdf_indicateurs), sommaire et
        signets automatiques (multiBuild).
================================================================================
"""

import io
from typing import Any, Dict, Optional

from reportlab.platypus import PageBreak
from src.domain import rapport_pdf_charte as ch
from src.domain.rapport_carte_reseau import _generer_carte_reseau_png
from src.domain.rapport_pdf_gabarit import DocumentRapport, Titres, sommaire
from src.domain.rapport_pdf_indicateurs import calculer_indicateurs


def formater_cout_dzd(montant: Any, avec_decimales: bool = True, inclure_unite: bool = True) -> str:
    """Formate un montant en DA (espace comme séparateur de milliers, virgule décimale)."""
    try:
        val = float(montant or 0.0)
    except (ValueError, TypeError):
        val = 0.0
    s = (f"{val:,.2f}".replace(",", " ").replace(".", ",") if avec_decimales
         else f"{val:,.0f}".replace(",", " "))
    return f"{s} DA" if inclure_unite else s


def formater_nombre_fr(val: Any, decimales: int = 3) -> str:
    """Formate un nombre décimal avec la virgule française."""
    try:
        fval = float(val or 0.0)
    except (ValueError, TypeError):
        fval = 0.0
    return f"{fval:,.{decimales}f}".replace(",", " ").replace(".", ",")


def _agents_recalcules(simulation_data: Dict[str, Any]) -> Dict[str, Any]:
    """Sorties des agents, volet décisionnel (finance, synthèse) recalculé
    depuis les sorties stockées des agents 1-4 (P3-32)."""
    kpis = simulation_data.get("kpis", simulation_data)
    meta = simulation_data.get("meta", {})
    agents = kpis.get("agents_expertise", simulation_data.get("agents_expertise", {})) or {}
    try:
        from src.domain.agents_expertise.orchestrateur import recalculer_volet_decisionnel
        return recalculer_volet_decisionnel(agents, kpis, meta)
    except Exception:
        return agents


def generer_pdf_rapport_diagnostic(
    simulation_data: Dict[str, Any],
    project_name: Optional[str] = None,
    watermark: Optional[str] = None,
    organisme: Optional[str] = None,
) -> bytes:
    """
    Génère le rapport d'expertise hydraulique (PDF) d'une simulation SWMM.

    Args:
        simulation_data: résultats complets de la simulation (meta, kpis,
            node_results, conduit_results, agents_expertise, provenance…).
        project_name: nom du réseau (sinon tiré de la simulation).
        watermark: filigrane éventuel (offre d'essai).
        organisme: organisation destinataire (cartouche « Maître d'ouvrage »).

    Returns:
        Octets du fichier PDF.
    """
    from src.domain.rapport_pdf_story_conclusion import story_annexes, story_conclusion, story_economie
    from src.domain.rapport_pdf_story_donnees import story_donnees
    from src.domain.rapport_pdf_story_resultats import story_resultats
    from src.domain.rapport_pdf_story_synthese import story_garde, story_synthese
    from src.domain.rapport_pdf_story_travaux import story_travaux

    agents = _agents_recalcules(simulation_data)
    ind = calculer_indicateurs(simulation_data, agents, project_name, organisme)
    kpis = simulation_data.get("kpis", simulation_data)
    buffer_sens = kpis.get("buffer_sensitivity", simulation_data.get("buffer_sensitivity", {})) or {}
    # Carte calculée une seule fois pour CE rapport (P3-32 : jamais de cache
    # inter-rapports) ; le multiBuild réutilise la même image à chaque passe.
    carte_png = _generer_carte_reseau_png(simulation_data)

    st = ch.Styles()
    titres = Titres(st)
    story = story_garde(ind, st) + [PageBreak()] + sommaire(st)
    story += story_synthese(ind, agents.get("synthese_executive") or {}, titres, st)
    story += story_donnees(simulation_data, ind, titres, st)
    story += story_resultats(simulation_data, agents.get("diagnostic_causal") or {}, ind, carte_png, titres, st)
    story += story_travaux(agents, ind, titres, st)
    story += story_economie(agents.get("analyse_variantes_financiere") or {}, ind, titres, st)
    story += story_conclusion(ind, titres, st)
    story += story_annexes(simulation_data, ind, buffer_sens, titres, st,
                           diag=agents.get("diagnostic_causal") or {})

    entete = {"bassin": ind.bassin, "projet": ind.projet, "reference": ind.reference,
              "date": ind.date_edition}
    buffer = io.BytesIO()
    doc = DocumentRapport(buffer, entete, watermark=watermark,
                          title=f"Diagnostic hydraulique — {ind.bassin}",
                          author="DrainPilot 5.2", subject="Rapport d'expertise hydraulique EPA SWMM 5.2")
    doc.multiBuild(story)
    return buffer.getvalue()

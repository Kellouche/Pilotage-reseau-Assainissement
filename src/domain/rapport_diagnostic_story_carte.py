"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Section « Cartographie du réseau » du rapport PDF (page paysage),
        extraite de rapport_diagnostic_story.py (P3-32, règle ≤ 600 lignes).
================================================================================
"""

import io
from typing import Any, Callable, List, Optional

from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, NextPageTemplate, PageBreak, Paragraph, Spacer


def ajouter_section_carte(story: List[Any], _section: Callable, carte_png: Optional[bytes],
                          style_corps: ParagraphStyle) -> None:
    """Ajoute la page paysage de cartographie (ou une mention explicite)."""
    # 6.C Cartographie du bassin simulé (PNG calculé une fois par rapport
    # par generer_pdf_rapport_diagnostic et partagé par les deux passes).
    # P3-32 : l'ancien cache en attribut de fonction figeait la carte du
    # PREMIER rapport du processus pour tous les suivants.
    story.append(NextPageTemplate('Paysage'))
    story.append(PageBreak())
    story.extend(_section("CARTOGRAPHIE DU RÉSEAU"))
    if carte_png:
        # Page paysage dédiée à la cartographie pour maximiser le fond de carte
        try:
            w_px, h_px = ImageReader(io.BytesIO(carte_png)).getSize()
        except Exception:
            w_px, h_px = 2200, 1400
        largeur = 25.5 * cm
        hauteur = largeur * (h_px / max(w_px, 1))
        hauteur_max = 15.2 * cm
        if hauteur > hauteur_max:
            hauteur = hauteur_max
            largeur = hauteur * (w_px / max(h_px, 1))
        img_carte = Image(io.BytesIO(carte_png), width=largeur, height=hauteur)
        img_carte.hAlign = "CENTER"
        story.append(img_carte)
        story.append(Spacer(1, 0.2 * cm))
        style_legende_fig = ParagraphStyle(
            'LegendeFigure', parent=style_corps, alignment=1, fontSize=9.5)
        story.append(Paragraph(
            "<i>Bassin simulé — état hydraulique au pic de la simulation SWMM "
            "(couleurs et effectifs identiques aux tableaux de résultats)</i>",
            style_legende_fig))
    else:
        story.append(Paragraph(
            "Cartographie indisponible : le modèle SWMM enregistré avec cette "
            "simulation ne contient pas de coordonnées d'ouvrages.", style_corps))
    # Le gabarit Paysage revient automatiquement au Portrait en fin de page
    story.append(PageBreak())

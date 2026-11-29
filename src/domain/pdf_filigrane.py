# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Dessin du filigrane diagonal sur les pages PDF ReportLab (P0-11).
================================================================================
"""

from reportlab.lib import colors
from reportlab.pdfgen import canvas as pdf_canvas


def dessiner_filigrane(canvas: pdf_canvas.Canvas, texte: str) -> None:
    """Trace un filigrane diagonal translucide centré sur la page courante."""
    try:
        w_page, h_page = canvas._pagesize
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 52)
        canvas.setFillColor(colors.Color(0.45, 0.45, 0.45, alpha=0.10))
        canvas.translate(w_page / 2.0, h_page / 2.0)
        canvas.rotate(45)
        canvas.drawCentredString(0, 0, texte)
        canvas.restoreState()
    except Exception:
        # Le filigrane ne doit jamais faire échouer la génération du PDF
        pass

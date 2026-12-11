"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Gabarit du rapport d'expertise PDF (P3-35) — page de garde à
        bandeau, en-tête/pied courants (référence, bassin, « Page X / Y »),
        sommaire automatique (TableOfContents + multiBuild), signets PDF,
        titres numérotés et gabarit paysage pour la cartographie.
================================================================================
"""

from typing import Any, Callable, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
)
from reportlab.platypus.tableofcontents import TableOfContents
from src.domain import rapport_pdf_charte as ch
from src.domain.pdf_filigrane import dessiner_filigrane

MARGE = 1.7 * cm


def _habillage(canvas: pdf_canvas.Canvas, doc: Any) -> None:
    """En-tête et pied courants ; le total de pages vient de la passe
    précédente du multiBuild (identique à la passe finale)."""
    w, h = canvas._pagesize
    entete = doc.entete
    canvas.saveState()
    canvas.setFont(ch.POLICE_GRAS, 7)
    canvas.setFillColor(colors.HexColor(ch.NAVY))
    titre = "DIAGNOSTIC HYDRAULIQUE"
    canvas.drawString(MARGE, h - 1.05 * cm, titre)
    x = MARGE + canvas.stringWidth(titre, ch.POLICE_GRAS, 7) + 6
    canvas.setFont(ch.POLICE, 7)
    canvas.setFillColor(colors.HexColor(ch.GRIS_DOUX))
    canvas.drawString(x, h - 1.05 * cm, f"|  Bassin {entete.get('bassin', '')}"[:90])
    canvas.drawRightString(w - MARGE, h - 1.05 * cm, f"Réf. {entete.get('reference', '')} · Indice A")
    canvas.setStrokeColor(colors.HexColor(ch.NAVY))
    canvas.setLineWidth(0.6)
    canvas.line(MARGE, h - 1.22 * cm, w - MARGE, h - 1.22 * cm)
    canvas.setStrokeColor(colors.HexColor(ch.GRIS_FILET))
    canvas.setLineWidth(0.4)
    canvas.line(MARGE, 1.25 * cm, w - MARGE, 1.25 * cm)
    canvas.setFont(ch.POLICE, 6.8)
    canvas.drawString(MARGE, 0.85 * cm,
                      f"DrainPilot 5.2 · EPA SWMM 5.2 · Édition du {entete.get('date', '')} · "
                      "Document d'aide à la décision — diffusion restreinte")
    canvas.setFont(ch.POLICE_GRAS, 7)
    canvas.setFillColor(colors.HexColor(ch.NAVY))
    total = doc.total_pages
    canvas.drawRightString(w - MARGE, 0.85 * cm, f"{doc.page} / {total}" if total else str(doc.page))
    canvas.restoreState()
    _filigrane(canvas, doc)


def _filigrane(canvas: pdf_canvas.Canvas, doc: Any) -> None:
    if doc.watermark:
        dessiner_filigrane(canvas, doc.watermark)


def _marque_drainpilot(canvas: pdf_canvas.Canvas, w: float, h: float) -> None:
    """Logotype « DrainPilot 5.2 » et signature de la plateforme en tête de garde."""
    y = h - 1.55 * cm
    canvas.setFillColor(colors.white)
    canvas.setFont(ch.POLICE_GRAS, 17)
    canvas.drawString(MARGE, y, "DrainPilot")
    largeur = canvas.stringWidth("DrainPilot", ch.POLICE_GRAS, 17)
    canvas.setFillColor(colors.HexColor("#5cc8d0"))
    canvas.drawString(MARGE + largeur + 0.15 * cm, y, "5.2")
    canvas.setFillColor(colors.HexColor("#8fb8de"))
    canvas.setFont(ch.POLICE, 7.5)
    canvas.drawRightString(w - MARGE, y + 0.2 * cm, "Plateforme de pilotage des réseaux d'assainissement")
    canvas.drawRightString(w - MARGE, y - 0.2 * cm, "Modélisation hydrodynamique EPA SWMM 5.2")
    canvas.setStrokeColor(colors.HexColor("#2c4f75"))
    canvas.setLineWidth(0.6)
    canvas.line(MARGE, y - 0.55 * cm, w - MARGE, y - 0.55 * cm)


def _dessiner_garde(entete: dict) -> Callable:
    """Bandeau marine de la page de garde (dessiné sous les flowables)."""
    def _dessin(canvas: pdf_canvas.Canvas, doc: Any) -> None:
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(colors.HexColor(ch.NAVY))
        canvas.rect(0, h - 9.6 * cm, w, 9.6 * cm, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor(ch.TURQUOISE))
        canvas.rect(0, h - 9.85 * cm, w, 0.25 * cm, stroke=0, fill=1)
        _marque_drainpilot(canvas, w, h)
        canvas.setFillColor(colors.HexColor("#8fb8de"))
        canvas.setFont(ch.POLICE_GRAS, 8.5)
        canvas.drawString(MARGE, h - 2.75 * cm, "RAPPORT D'EXPERTISE HYDRAULIQUE  ·  DIAGNOSTIC DE CAPACITÉ")
        canvas.setFillColor(colors.white)
        canvas.setFont(ch.POLICE_GRAS, 25)
        canvas.drawString(MARGE, h - 4.0 * cm, "Diagnostic hydraulique")
        canvas.drawString(MARGE, h - 5.1 * cm, "du réseau d'assainissement")
        canvas.setFont(ch.POLICE, 12)
        canvas.setFillColor(colors.HexColor("#d6e4f2"))
        canvas.drawString(MARGE, h - 6.5 * cm, f"Bassin versant : {entete.get('bassin', '')}"[:80])
        canvas.drawString(MARGE, h - 7.2 * cm, f"Réseau : {entete.get('projet', '')}"[:80])
        canvas.setFont(ch.POLICE, 8.5)
        canvas.setFillColor(colors.HexColor("#8fb8de"))
        canvas.drawString(MARGE, h - 8.6 * cm,
                          f"Référence {entete.get('reference', '')}   ·   Indice A   ·   {entete.get('date', '')}"
                          "   ·   Établi avec la plateforme DrainPilot 5.2")
        canvas.restoreState()
        _filigrane(canvas, doc)
    return _dessin


class DocumentRapport(BaseDocTemplate):
    """Document A4 : garde, portrait courant, paysage (cartographie)."""

    def __init__(self, buffer: Any, entete: dict, watermark: Optional[str] = None, **kw: Any) -> None:
        super().__init__(buffer, pagesize=A4, leftMargin=MARGE, rightMargin=MARGE,
                         topMargin=1.8 * cm, bottomMargin=1.7 * cm, **kw)
        self.entete = entete
        self.watermark = watermark
        self.total_pages: Optional[int] = None
        w, h = A4
        lw, lh = landscape(A4)
        self.addPageTemplates([
            PageTemplate(id="Garde", pagesize=A4, onPage=_dessiner_garde(entete),
                         frames=Frame(MARGE, 1.5 * cm, w - 2 * MARGE, h - 11.2 * cm, id="garde"),
                         autoNextPageTemplate="Portrait"),
            PageTemplate(id="Portrait", pagesize=A4, onPageEnd=_habillage,
                         frames=Frame(MARGE, 1.6 * cm, w - 2 * MARGE, h - 3.3 * cm, id="portrait")),
            PageTemplate(id="Paysage", pagesize=landscape(A4), onPageEnd=_habillage,
                         frames=Frame(MARGE, 1.6 * cm, lw - 2 * MARGE, lh - 3.3 * cm, id="paysage"),
                         autoNextPageTemplate="Portrait"),
        ])

    def build(self, flowables: Any, *args: Any, **kwargs: Any) -> None:
        super().build(flowables, *args, **kwargs)
        self.total_pages = self.page  # servira à la passe suivante du multiBuild

    def afterFlowable(self, flowable: Any) -> None:
        entree = getattr(flowable, "_entree_sommaire", None)
        if not entree:
            return
        niveau, texte, cle = entree
        self.canv.bookmarkPage(cle)
        self.canv.addOutlineEntry(texte, cle, level=niveau, closed=False)
        self.notify("TOCEntry", (niveau, texte, self.page, cle))


class Titres:
    """Numérotation automatique « 1. », « 1.1 » et entrées du sommaire."""

    def __init__(self, st: ch.Styles) -> None:
        self.st = st
        self.n1 = 0
        self.n2 = 0
        self._cle = 0
        self.annexe = False

    def _marquer(self, para: Paragraph, niveau: int, texte: str) -> Paragraph:
        self._cle += 1
        para._entree_sommaire = (niveau, texte, f"s{self._cle}")
        return para

    def h1(self, titre: str, nouvelle_page: bool = False) -> List[Any]:
        if self.annexe:
            self.n1 += 1
            numero = f"Annexe {chr(64 + self.n1)}"
            texte = f"{numero} — {titre}"
        else:
            self.n1 += 1
            texte = f"{self.n1}. {titre}"
        self.n2 = 0
        p = self._marquer(Paragraph(texte, self.st.h1), 0, texte)
        filet = Spacer(1, 0.05 * cm)
        saut = PageBreak() if nouvelle_page else CondPageBreak(9 * cm)
        return [saut, Spacer(1, 0.3 * cm), p, filet] if not nouvelle_page else [saut, p, filet]

    def h2(self, titre: str) -> List[Any]:
        self.n2 += 1
        prefixe = chr(64 + self.n1) if self.annexe else str(self.n1)
        texte = f"{prefixe}.{self.n2} {titre}"
        return [self._marquer(Paragraph(texte, self.st.h2), 1, texte)]

    def debut_annexes(self) -> None:
        self.annexe = True
        self.n1 = 0


def sommaire(st: ch.Styles) -> List[Any]:
    toc = TableOfContents()
    toc.levelStyles = [st.toc_1, st.toc_2]
    toc.dotsMinLevel = 0
    return [Paragraph("Sommaire", st.h1), Spacer(1, 0.2 * cm), toc]


def page_paysage() -> List[Any]:
    return [NextPageTemplate("Paysage"), PageBreak()]

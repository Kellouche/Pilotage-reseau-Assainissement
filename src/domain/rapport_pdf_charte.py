"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Charte graphique du rapport d'expertise PDF (P3-35) — police
        DejaVu Sans (livrée avec matplotlib, accents et symboles ³ ≥ Ø →),
        palette, styles de paragraphes, tableaux normalisés, encadrés,
        tuiles d'indicateurs et formatage numérique à la française.
================================================================================
"""

import re
from pathlib import Path
from typing import Any, Iterable, List, Optional, Sequence

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

# ----------------------------------------------------------------- palette
NAVY = "#0f2a47"
BLEU = "#1d5f99"
TURQUOISE = "#0e7490"
GRIS_TEXTE = "#1f2933"
GRIS_DOUX = "#5f6b7a"
GRIS_FILET = "#cfd6de"
FOND_ENTETE = "#eef2f6"
FOND_ZEBRE = "#f6f8fa"
ROUGE = "#c62828"
ORANGE = "#d97706"
VERT = "#2e7d32"

LARGEUR_UTILE = 17.6 * cm  # A4 portrait, marges 1,7 cm

# ------------------------------------------------------------------ police
POLICE = "Helvetica"
POLICE_GRAS = "Helvetica-Bold"
POLICE_ITALIQUE = "Helvetica-Oblique"


def _enregistrer_polices() -> None:
    """DejaVu Sans si disponible (matplotlib), sinon Helvetica (repli)."""
    global POLICE, POLICE_GRAS, POLICE_ITALIQUE
    try:
        import matplotlib
        from reportlab.lib.fonts import addMapping
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        dossier = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        fichiers = {
            "DejaVu": "DejaVuSans.ttf", "DejaVu-Bold": "DejaVuSans-Bold.ttf",
            "DejaVu-Oblique": "DejaVuSans-Oblique.ttf",
            "DejaVu-BoldOblique": "DejaVuSans-BoldOblique.ttf",
        }
        for nom, fichier in fichiers.items():
            if nom not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(nom, str(dossier / fichier)))
        addMapping("DejaVu", 0, 0, "DejaVu")
        addMapping("DejaVu", 1, 0, "DejaVu-Bold")
        addMapping("DejaVu", 0, 1, "DejaVu-Oblique")
        addMapping("DejaVu", 1, 1, "DejaVu-BoldOblique")
        POLICE, POLICE_GRAS, POLICE_ITALIQUE = "DejaVu", "DejaVu-Bold", "DejaVu-Oblique"
    except Exception:
        pass


_enregistrer_polices()


def _style(nom: str, **kw: Any) -> ParagraphStyle:
    base = dict(fontName=POLICE, fontSize=9.2, leading=13.2, textColor=colors.HexColor(GRIS_TEXTE))
    base.update(kw)
    return ParagraphStyle(nom, **base)


class Styles:
    """Jeu de styles unique du rapport (instancié après l'enregistrement des polices)."""

    def __init__(self) -> None:
        self.corps = _style("Corps", alignment=TA_JUSTIFY, spaceAfter=5)
        self.corps_gauche = _style("CorpsG", alignment=TA_LEFT)
        self.puce = _style("Puce", leftIndent=12, bulletIndent=2, spaceAfter=2.5)
        self.h1 = _style("H1", fontName=POLICE_GRAS, fontSize=14.5, leading=18,
                         textColor=colors.HexColor(NAVY), spaceBefore=4, spaceAfter=8)
        self.h2 = _style("H2", fontName=POLICE_GRAS, fontSize=10.8, leading=14,
                         textColor=colors.HexColor(BLEU), spaceBefore=9, spaceAfter=4)
        self.cellule = _style("Cell", fontSize=7.6, leading=9.6)
        self.cellule_d = _style("CellD", fontSize=7.6, leading=9.6, alignment=TA_RIGHT)
        self.cellule_c = _style("CellC", fontSize=7.6, leading=9.6, alignment=TA_CENTER)
        self.entete = _style("Ent", fontName=POLICE_GRAS, fontSize=7.4, leading=9.2,
                             textColor=colors.white)
        self.entete_d = _style("EntD", fontName=POLICE_GRAS, fontSize=7.4, leading=9.2,
                               textColor=colors.white, alignment=TA_RIGHT)
        self.legende = _style("Leg", fontName=POLICE_ITALIQUE, fontSize=7.6, leading=10,
                              textColor=colors.HexColor(GRIS_DOUX), spaceBefore=3, spaceAfter=8)
        self.note = _style("Note", fontSize=7.4, leading=9.8, textColor=colors.HexColor(GRIS_DOUX))
        self.encadre_titre = _style("EncT", fontName=POLICE_GRAS, fontSize=8.6, leading=11.5)
        self.encadre = _style("Enc", fontSize=8.6, leading=12, alignment=TA_JUSTIFY)
        self.kpi_valeur = _style("KpiV", fontName=POLICE_GRAS, fontSize=15, leading=18,
                                 alignment=TA_CENTER, textColor=colors.HexColor(NAVY))
        self.kpi_libelle = _style("KpiL", fontSize=7.2, leading=9, alignment=TA_CENTER,
                                  textColor=colors.HexColor(GRIS_DOUX))
        self.toc_1 = _style("Toc1", fontName=POLICE_GRAS, fontSize=9.6, leading=15)
        self.toc_2 = _style("Toc2", fontSize=8.8, leading=13, leftIndent=14,
                            textColor=colors.HexColor(GRIS_DOUX))
        self.n_tab = 0
        self.n_fig = 0

    def tab(self, texte: str, _style: Any = None) -> Paragraph:
        """Légende de tableau numérotée en séquence dans le document."""
        self.n_tab += 1
        return Paragraph(f"<b>Tableau {self.n_tab}</b> — {texte}", self.legende)

    def fig(self, texte: str, _style: Any = None) -> Paragraph:
        """Légende de figure numérotée en séquence dans le document."""
        self.n_fig += 1
        return Paragraph(f"<b>Figure {self.n_fig}</b> — {texte}", self.legende)


# -------------------------------------------------------------- nombres
def nombre(val: Any, decimales: int = 0, defaut: str = "n.c.") -> str:
    """« 1 234,5 » — espace fine insécable en millier, virgule décimale."""
    if val is None or val == "":
        return defaut
    try:
        f = float(val)
    except (TypeError, ValueError):
        return str(val)
    txt = f"{f:,.{decimales}f}".replace(",", " ").replace(".", ",")
    return txt


def montant(val: Any, unite: bool = True) -> str:
    """Montant arrondi au dinar : « 21 957 050 DA »."""
    if val is None:
        return "n.c."
    txt = nombre(val, 0)
    return f"{txt} DA" if unite else txt


def millions(val: Any) -> str:
    """« 21,96 M DA » pour les tuiles et les synthèses."""
    try:
        return f"{nombre(float(val) / 1e6, 2)} M DA"
    except (TypeError, ValueError):
        return "n.c."


def pourcent(val: Any, decimales: int = 1, signe: bool = False) -> str:
    if val is None:
        return "n.c."
    try:
        f = float(val)
    except (TypeError, ValueError):
        return str(val)
    txt = nombre(abs(f) if signe else f, decimales)
    if signe:
        txt = ("+" if f > 0 else "−" if f < 0 else "") + txt
    return f"{txt} %"


def echapper(texte: Any) -> str:
    """Échappe &, <, > pour un Paragraph ReportLab."""
    return (str(texte if texte is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# --------------------------------------------------------------- blocs
def tableau(entetes: Sequence[str], lignes: Iterable[Sequence[Any]], largeurs: Sequence[float],
            st: Styles, droite: Iterable[int] = (), total: bool = False,
            couleurs_lignes: Optional[List[Optional[str]]] = None) -> Table:
    """Tableau normalisé : en-tête marine, filets horizontaux, zébrage,
    colonnes numériques alignées à droite, ligne de total optionnelle.
    L'en-tête est répété en cas de saut de page."""
    droite = set(droite)
    data = [[Paragraph(h, st.entete_d if i in droite else st.entete) for i, h in enumerate(entetes)]]
    for ligne in lignes:
        data.append([c if not isinstance(c, str) else
                     Paragraph(c, st.cellule_d if i in droite else st.cellule)
                     for i, c in enumerate(ligne)])
    t = Table(data, colWidths=list(largeurs), repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, colors.HexColor(GRIS_FILET)),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor(FOND_ZEBRE)]),
    ]
    if total and len(data) > 1:
        style += [("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(FOND_ENTETE)),
                  ("LINEABOVE", (0, -1), (-1, -1), 0.9, colors.HexColor(NAVY))]
    for i, couleur in enumerate(couleurs_lignes or [], start=1):
        if couleur:
            style.append(("LINEBEFORE", (0, i), (0, i), 2.4, colors.HexColor(couleur)))
    t.setStyle(TableStyle(style))
    return t


def fiche(paires: Sequence[Sequence[str]], st: Styles, largeurs: Optional[Sequence[float]] = None) -> Table:
    """Fiche « libellé : valeur » sur 2 ou 4 colonnes (cartouches, hypothèses)."""
    n = len(paires[0]) if paires else 2
    largeurs = largeurs or ([4.2 * cm, LARGEUR_UTILE - 4.2 * cm] if n == 2 else
                            [3.4 * cm, 5.4 * cm, 3.4 * cm, 5.4 * cm])
    data = [[Paragraph(c, st.cellule if i % 2 else _style("FL", fontName=POLICE_GRAS, fontSize=7.6,
                                                          leading=9.6, textColor=colors.HexColor(NAVY)))
             for i, c in enumerate(ligne)] for ligne in paires]
    t = Table(data, colWidths=list(largeurs))
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor(GRIS_FILET)),
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, colors.HexColor(NAVY)),
        *[("BACKGROUND", (c, 0), (c, -1), colors.HexColor(FOND_ENTETE)) for c in range(0, n, 2)],
    ]))
    return t


_TYPES_ENCADRE = {
    "constat": (BLEU, "#eef4fb"),
    "avis": (TURQUOISE, "#ecf7f9"),
    "vigilance": (ORANGE, "#fdf6ec"),
    "alerte": (ROUGE, "#fcefef"),
    "conforme": (VERT, "#eff6ef"),
}


def encadre(genre: str, titre: str, contenu: Any, st: Styles) -> List[Any]:
    """Encadré à filet gauche : constat, avis d'expert, vigilance, alerte, conforme.
    `contenu` : texte ou liste de puces."""
    if not contenu:
        return []
    filet, fond = _TYPES_ENCADRE.get(genre, _TYPES_ENCADRE["constat"])
    titre_st = _style("EncT_" + genre, fontName=POLICE_GRAS, fontSize=8.6, leading=11.5,
                      textColor=colors.HexColor(filet))
    lignes = [[Paragraph(titre, titre_st)]]
    if isinstance(contenu, list | tuple):
        for item in contenu:
            lignes.append([Paragraph(item, _style("EncP", fontSize=8.6, leading=12, leftIndent=9,
                                                  bulletIndent=0), bulletText="•")])
    else:
        lignes.append([Paragraph(harmoniser_montants(contenu), st.encadre)])
    t = Table(lignes, colWidths=[LARGEUR_UTILE])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(fond)),
        ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(filet)),
        ("TOPPADDING", (0, 0), (-1, -1), 2.6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
    ]))
    return [KeepTogether([t]), Spacer(1, 0.25 * cm)]


def harmoniser_montants(texte: str) -> str:
    """Textes des agents : « 1 891 092,00 DZD » → « 1 891 092 DA » (format du rapport)."""
    texte = re.sub(r",00(\s*)DZD", r"\1DA", texte)
    return texte.replace("DZD", "DA")


def tuiles(items: Sequence[Sequence[str]], st: Styles, par_ligne: int = 3) -> Table:
    """Tuiles d'indicateurs clés : (valeur, libellé[, couleur])."""
    largeur = LARGEUR_UTILE / par_ligne
    cellules, lignes = [], []
    for item in items:
        valeur, libelle = item[0], item[1]
        couleur = item[2] if len(item) > 2 and item[2] else NAVY
        v_st = _style("KpiV_" + couleur, fontName=POLICE_GRAS, fontSize=15, leading=18,
                      alignment=TA_CENTER, textColor=colors.HexColor(couleur))
        cellules.append([Paragraph(valeur, v_st), Paragraph(libelle, st.kpi_libelle)])
        if len(cellules) == par_ligne:
            lignes.append(cellules)
            cellules = []
    if cellules:
        lignes.append(cellules + [""] * (par_ligne - len(cellules)))
    data = []
    for ligne in lignes:
        data.append([c[0] if c else "" for c in ligne])
        data.append([c[1] if c else "" for c in ligne])
    t = Table(data, colWidths=[largeur] * par_ligne)
    style = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    for r in range(0, len(data), 2):
        style += [("BACKGROUND", (0, r), (-1, r + 1), colors.HexColor(FOND_ENTETE)),
                  ("TOPPADDING", (0, r), (-1, r), 8), ("BOTTOMPADDING", (0, r), (-1, r), 1),
                  ("TOPPADDING", (0, r + 1), (-1, r + 1), 0), ("BOTTOMPADDING", (0, r + 1), (-1, r + 1), 8),
                  ("LINEBELOW", (0, r + 1), (-1, r + 1), 3, colors.white)]
    for c in range(1, par_ligne):
        style.append(("LINEBEFORE", (c, 0), (c, -1), 3, colors.white))
    t.setStyle(TableStyle(style))
    return t


def puces(items: Iterable[str], st: Styles) -> List[Any]:
    return [Paragraph(i, st.puce, bulletText="•") for i in items if i]


def bloc(*flowables: Any) -> KeepTogether:
    return KeepTogether([f for f in flowables if f is not None])

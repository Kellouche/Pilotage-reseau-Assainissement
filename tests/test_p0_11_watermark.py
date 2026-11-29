# -*- coding: utf-8 -*-
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Tests P0-11 — filigrane des exports : .inp (commentaires SWMM),
        .rpt, PDF (canvas ReportLab), ZIP pochoir (manifeste + LISEZMOI.txt).
================================================================================
"""

import io

import pytest
from reportlab.pdfgen import canvas as pdf_canvas

from api.core.watermark import (
    WATERMARK_ACADEMIQUE,
    WATERMARK_EVALUATION,
    apply_inp_watermark,
    apply_texte_watermark,
    needs_watermark,
    watermark_label,
)
from api.models import Organization
from src.domain.pdf_filigrane import dessiner_filigrane
from src.domain.bms_ordre_mission import generer_pdf_ordre_mission_bms


def _org(plan: str) -> Organization:
    return Organization(id=f"org_wm_{plan}", name="Org WM", slug=f"org-wm-{plan}",
                        billing_plan=plan)


class TestSelectionFiligrane:
    @pytest.mark.parametrize("plan,label", [
        ("demo", WATERMARK_EVALUATION),
        ("education", WATERMARK_ACADEMIQUE),
        ("bet", None),
        ("exploitation", None),
    ])
    def test_label_par_plan(self, plan, label):
        org = _org(plan)
        assert watermark_label(org) == label
        assert needs_watermark(org) == (label is not None)

    def test_org_absente_pas_de_filigrane(self):
        assert watermark_label(None) is None
        assert needs_watermark(None) is False


class TestFiligraneTexte:
    INP = "[TITLE]\nModele test\n[TITLE_END]\n"

    def test_inp_education_commente_swmm(self):
        out = apply_inp_watermark(self.INP, _org("education"))
        assert out.startswith(";;")
        assert WATERMARK_ACADEMIQUE in out
        assert self.INP in out  # contenu d'origine préservé

    def test_inp_demo_filigrane_evaluation(self):
        out = apply_inp_watermark(self.INP, _org("demo"))
        assert WATERMARK_EVALUATION in out

    def test_inp_bet_inchange(self):
        assert apply_inp_watermark(self.INP, _org("bet")) == self.INP
        assert apply_inp_watermark(self.INP, _org("exploitation")) == self.INP

    def test_rpt_filigrane(self):
        rpt = "ETAILED REPORT\n...\n"
        out = apply_texte_watermark(rpt, _org("education"))
        assert out.startswith("====")
        assert WATERMARK_ACADEMIQUE in out
        assert rpt in out

    def test_rpt_bet_inchange(self):
        rpt = "rapport\n"
        assert apply_texte_watermark(rpt, _org("bet")) == rpt

    def test_contenu_vide_inchange(self):
        assert apply_inp_watermark("", _org("demo")) == ""


class TestFiligranePdf:
    def test_dessiner_filigrane_canvas_reel(self):
        """Le filigrane se dessine sur un canvas PDF réel sans erreur."""
        buf = io.BytesIO()
        c = pdf_canvas.Canvas(buf, pagesize=(595, 842))
        c.drawString(50, 700, "contenu")
        dessiner_filigrane(c, "TEST FILIGRANE")
        c.showPage()
        c.save()
        pdf = buf.getvalue()
        assert pdf.startswith(b"%PDF")

    def test_ordre_mission_bms_avec_filigrane(self):
        """Le générateur PDF accepte le paramètre watermark et produit un PDF."""
        pdf = generer_pdf_ordre_mission_bms(
            simulation_data={},
            bms_info=None,
            nom_bassin="Test",
            watermark=WATERMARK_EVALUATION,
        )
        assert pdf.startswith(b"%PDF")
        assert len(pdf) > 500

    def test_ordre_mission_bms_sans_filigrane_inchange(self):
        pdf = generer_pdf_ordre_mission_bms(
            simulation_data={}, bms_info=None, nom_bassin="Test",
        )
        assert pdf.startswith(b"%PDF")

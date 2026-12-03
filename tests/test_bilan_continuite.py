"""
Tests du bilan de continuité massique systématique (P2-17).
"""
import pytest

from src.domain.bilan_continuite import evaluer_bilan_continuite, SEUILS_DEFAUT


class TestEvaluerBilanContinuite:
    def test_conforme_sous_seuil_alerte(self):
        b = evaluer_bilan_continuite(-0.14, -1.9)
        assert b["statut"] == "conforme"
        assert b["erreur_max_pct"] == pytest.approx(1.9)
        assert b["certifiable"] is True

    def test_avertissement_entre_2_et_5(self):
        b = evaluer_bilan_continuite(-0.14, -2.53)
        assert b["statut"] == "avertissement"
        assert b["certifiable"] is True

    def test_bloquant_au_dela_de_5(self):
        b = evaluer_bilan_continuite(-0.14, -6.2)
        assert b["statut"] == "bloquant"
        assert b["certifiable"] is False

    def test_bloquant_sur_routage_aussi(self):
        b = evaluer_bilan_continuite(-7.0, -0.5)
        assert b["statut"] == "bloquant"
        assert b["certifiable"] is False

    def test_valeurs_absentes_non_verifiable(self):
        b = evaluer_bilan_continuite(None, None)
        assert b["statut"] == "non_verifiable"
        assert b["certifiable"] is False

    def test_seuils_configurables(self):
        b = evaluer_bilan_continuite(-0.1, -3.0,
                                     seuils={"avertissement_pct": 4.0, "bloquant_pct": 8.0})
        assert b["statut"] == "conforme"
        b2 = evaluer_bilan_continuite(-0.1, -9.0,
                                      seuils={"avertissement_pct": 4.0, "bloquant_pct": 8.0})
        assert b2["statut"] == "bloquant"

    def test_bloquant_plancher_a_alerte(self):
        # bloquant < avertissement → borné à avertissement
        b = evaluer_bilan_continuite(-0.1, -3.0,
                                     seuils={"avertissement_pct": 5.0, "bloquant_pct": 1.0})
        assert b["seuils"]["bloquant_pct"] == 5.0

    def test_seuils_invalides_replient_sur_defauts(self):
        b = evaluer_bilan_continuite(-0.1, -3.0, seuils={"avertissement_pct": "abc"})
        assert b["seuils"]["avertissement_pct"] == SEUILS_DEFAUT["avertissement_pct"]


class TestBilanDansAnalyseRapport:
    """Le bilan est calculé systématiquement à l'analyse du .rpt."""

    RPT_MIN = """
Flow Routing Continuity
  Continuity Error (%) ............ -0.14
Runoff Quantity Continuity
  Continuity Error (%) ............ -6.20
"""

    def test_bilan_expose_dans_kpis(self):
        from src.domain.moteur_swmm.analyse_rapport import analyser_rapport_swmm_impl
        kpis = analyser_rapport_swmm_impl(self.RPT_MIN, {"scenario": "test"})
        assert "bilan_continuite" in kpis
        assert kpis["bilan_continuite"]["statut"] == "bloquant"
        assert kpis["compliance_continuity"] is False

    def test_seuils_personnalises_via_meta(self):
        from src.domain.moteur_swmm.analyse_rapport import analyser_rapport_swmm_impl
        kpis = analyser_rapport_swmm_impl(
            self.RPT_MIN, {"scenario": "test",
                           "seuils_continuite": {"avertissement_pct": 1.0, "bloquant_pct": 10.0}})
        assert kpis["bilan_continuite"]["statut"] == "avertissement"
        assert kpis["compliance_continuity"] is True

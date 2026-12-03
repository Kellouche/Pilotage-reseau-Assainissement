"""
Tests de l'analyse de sensibilité OAT (P2-18).
"""
import pytest

from src.domain.moteur_swmm.sensibilite_oat import (
    PARAMETRES_OAT,
    analyser_sensibilite_oat,
    perturber_inp,
)

INP_SAMPLE = """[TITLE]
Test

[SUBCATCHMENTS]
;;Name  RainGage  Outlet  Area  %Imperv  Width  Slope
SB_J1   RG1       J1      0.5   65.00    70.0   0.50
SB_J2   RG1       J2      0.6   65.00    75.0   0.50

[INFILTRATION]
;;Subcatchment  MaxRate  MinRate  Decay  DryTime  MaxInfil
SB_J1          75.00    10.00    4.00   7.0      0.00
SB_J2          75.00    10.00    4.00   7.0      0.00

[OUTFALLS]
OUT1  FREE  0
"""

RPT_TEMPLATE = """
Outfall Loading Summary
***********************
                         Flow       Avg       Max       Total
                         Freq      Flow      Flow      Volume
  Outfall Node           Pcnt       CMS       CMS    10^6 ltr
  -----------------------------------------------------------
System                95.00     0.200     {pic}      {vol}
***********************
"""


def _solve(pic=1.0, vol=100.0):
    def fn(inp: str) -> str:
        return RPT_TEMPLATE.format(pic=pic, vol=vol)
    return fn


class TestPerturberInp:
    def test_imperv_colonne4_multipliee(self):
        out = perturber_inp(INP_SAMPLE, "imperv_pct", 1.2)
        assert "65.00" not in out.split("[SUBCATCHMENTS]")[1].split("[SUBAREAS]")[0]
        assert "78.0000" in out or "78.00" in out

    def test_imperv_borne_a_100(self):
        out = perturber_inp(INP_SAMPLE.replace("65.00", "90.00"), "imperv_pct", 1.2)
        sec = out.split("[SUBCATCHMENTS]")[1].split("[SUBAREAS]")[0]
        assert "100.0000" in sec or "100.00" in sec
        assert "108.0" not in sec

    def test_horton_f0_colonne1(self):
        out = perturber_inp(INP_SAMPLE, "horton_f0", 0.8)
        sec = out.split("[INFILTRATION]")[1]
        assert "60.0000" in sec

    def test_horton_k_colonne3(self):
        out = perturber_inp(INP_SAMPLE, "horton_k", 1.2)
        sec = out.split("[INFILTRATION]")[1]
        assert "4.8000" in sec

    def test_parametre_inconnu_renvoie_none(self):
        assert perturber_inp(INP_SAMPLE, "inexistant", 1.2) is None

    def test_commentaires_et_autres_sections_preserves(self):
        out = perturber_inp(INP_SAMPLE, "imperv_pct", 1.2)
        assert ";;Name" in out
        assert "FREE  0" in out


class TestAnalyserSensibiliteOat:
    def test_ranking_et_elasticite(self):
        # imperv très sensible : pic suit le facteur ; Horton neutre
        def solve(inp: str) -> str:
            if "78.0" in inp or "78.00" in inp:
                pic = 1.2
            elif "52.0" in inp or "52.00" in inp:
                pic = 0.8
            else:
                pic = 1.0
            # Horton : perturbé → même pic (neutre)
            return RPT_TEMPLATE.format(pic=pic, vol=100.0)
        res = analyser_sensibilite_oat(INP_SAMPLE, solve_fn=solve, q_base=1.0, v_base=100.0)
        assert res["statut"] == "ok"
        par = {p["parametre"]: p for p in res["parametres"]}
        assert par["imperv_pct"]["statut"] == "ok"
        assert par["imperv_pct"]["variation_pct"] == pytest.approx(40.0, abs=0.5)
        # horton_f0 : pic identique → variation 0
        assert abs(par["horton_f0"]["variation_pct"]) < 0.01
        assert res["classement"][0] == "imperv_pct"

    def test_parametre_non_evalable_ne_fait_pas_echouer(self):
        def solve(inp: str) -> str:
            if "[INFILTRATION]" in inp and "60.0" in inp:
                raise RuntimeError("solver ko")
            return RPT_TEMPLATE.format(pic=1.0, vol=100.0)
        res = analyser_sensibilite_oat(INP_SAMPLE, solve_fn=solve, q_base=1.0, v_base=100.0)
        par = {p["parametre"]: p for p in res["parametres"]}
        assert par["horton_f0"]["statut"] == "non_evaluable"
        assert res["statut"] == "ok"

    def test_sans_q_base_fait_solve_reference(self):
        appels = []
        def solve(inp: str) -> str:
            appels.append(inp)
            return RPT_TEMPLATE.format(pic=1.5, vol=200.0)
        res = analyser_sensibilite_oat(INP_SAMPLE, solve_fn=solve)
        assert res["q_reference_m3s"] == pytest.approx(1.5)
        # 1 référence + 8 variantes
        assert len(appels) == 9

    def test_q_base_nul_non_verifiable(self):
        def solve(inp: str) -> str:
            return "rapport vide"
        res = analyser_sensibilite_oat(INP_SAMPLE, solve_fn=solve, q_base=None)
        assert res["statut"] == "non_verifiable"

    def test_struct_pct_coherent(self):
        assert PARAMETRES_OAT["imperv_pct"]["section"] == "SUBCATCHMENTS"
        assert PARAMETRES_OAT["horton_f0"]["section"] == "INFILTRATION"
        assert len(PARAMETRES_OAT) == 4

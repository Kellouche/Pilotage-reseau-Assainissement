"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P3-31 — lecture vectorisée du .out SWMM : identité bit à bit avec
        pyswmm, identité de la sortie complète de l'extracteur, rejet des
        fichiers non conformes et repli pyswmm
================================================================================
"""

import json
import shutil
from pathlib import Path

import pytest

pyswmm = pytest.importorskip("pyswmm")
import src.domain.moteur_swmm.timeseries_extractor as extracteur  # noqa: E402
from pyswmm import Output, Simulation  # noqa: E402
from src.domain.moteur_swmm.lecteur_out_vectorise import (  # noqa: E402
    FormatOutInattendu,
    SeriesOutVectorisees,
    lire_resultats_out,
)
from swmm.toolkit.shared_enum import LinkAttribute, NodeAttribute  # noqa: E402


def _inp(polluant: bool = False) -> str:
    """Mini-réseau J1→J2→J3→OUT1 en charge (pluie forte, DN 300)."""
    section_polluant = "[POLLUTANTS]\nTSS MG/L 25 0 0 0\n" if polluant else ""
    return f"""[TITLE]
Test P3-31 lecteur .out
[OPTIONS]
FLOW_UNITS CMS
INFILTRATION HORTON
FLOW_ROUTING DYNWAVE
START_DATE 01/01/2026
START_TIME 00:00:00
END_DATE 01/01/2026
END_TIME 02:00:00
REPORT_STEP 00:01:00
ROUTING_STEP 00:00:05
{section_polluant}[EVAPORATION]
CONSTANT 0
[JUNCTIONS]
J1 10.0 2.0 0 0 0
J2 9.0 2.0 0 0 0
J3 8.0 2.0 0 0 0
[OUTFALLS]
OUT1 7.5 FREE NO
[CONDUITS]
C1 J1 J2 100 0.013 0 0 0 0
C2 J2 J3 100 0.013 0 0 0 0
C3 J3 OUT1 100 0.013 0 0 0 0
[XSECTIONS]
C1 CIRCULAR 0.3 0 0 0 1
C2 CIRCULAR 0.3 0 0 0 1
C3 CIRCULAR 0.3 0 0 0 1
[SUBCATCHMENTS]
S1 RG1 J1 3.0 100 50 1.0 0
[SUBAREAS]
S1 0.015 0.10 2.0 5.0 25 OUTLET
[INFILTRATION]
S1 75 10 4 7 0
[RAINGAGES]
RG1 INTENSITY 0:05 1.0 TIMESERIES TS1
[TIMESERIES]
TS1 00:00 0.00
TS1 00:20 120.00
TS1 01:00 120.00
TS1 02:00 0.00
[REPORT]
INPUT NO
CONTROLS NO
SUBCATCHMENTS ALL
NODES ALL
LINKS ALL
"""


def _executer(tmp_path: Path, polluant: bool = False):
    inp = tmp_path / "modele.inp"
    inp.write_text(_inp(polluant), encoding="utf-8")
    with Simulation(str(inp)) as sim:
        sim.execute()
    return inp, tmp_path / "modele.out"


@pytest.mark.parametrize("polluant", [False, True])
def test_series_identiques_a_pyswmm(tmp_path, polluant):
    """Chaque série nœud/lien est identique, valeur par valeur, à pyswmm."""
    _inp_path, out_path = _executer(tmp_path, polluant)
    n_var_noeud, n_var_lien = (7, 6) if polluant else (6, 5)
    with Output(str(out_path)) as out:
        lecteur = SeriesOutVectorisees(out, str(out_path))
        comparees = 0
        for nid in out.nodes:
            for attr in [a for a in NodeAttribute if a.value < n_var_noeud]:
                assert lecteur.node_series(nid, attr) == out.node_series(nid, attr), (nid, attr)
                comparees += 1
        for lid in out.links:
            for attr in [a for a in LinkAttribute if a.value < n_var_lien]:
                assert lecteur.link_series(lid, attr) == out.link_series(lid, attr), (lid, attr)
                comparees += 1
    assert comparees == 4 * n_var_noeud + 3 * n_var_lien


def test_extraction_complete_identique_au_chemin_pyswmm(tmp_path, monkeypatch):
    """La sortie de extraire_series_temporelles ne dépend pas du lecteur."""
    inp_path, out_path = _executer(tmp_path)
    vectorise = extracteur.extraire_series_temporelles(str(out_path), inp_path=str(inp_path))
    assert vectorise["status"] == "SUCCESS"
    assert vectorise["node_hydraulics"]

    def _refuser(*_a, **_k):
        raise FormatOutInattendu("forcé par le test")

    monkeypatch.setattr(extracteur, "SeriesOutVectorisees", _refuser)
    historique = extracteur.extraire_series_temporelles(str(out_path), inp_path=str(inp_path))
    assert json.dumps(vectorise, sort_keys=True, default=str) == \
        json.dumps(historique, sort_keys=True, default=str)


def test_fichier_tronque_rejete(tmp_path):
    """Un .out tronqué est refusé plutôt que lu de travers."""
    _inp_path, out_path = _executer(tmp_path)
    tronque = tmp_path / "tronque.out"
    donnees = out_path.read_bytes()
    tronque.write_bytes(donnees[:len(donnees) // 2] + donnees[-24:])
    with pytest.raises(FormatOutInattendu):
        lire_resultats_out(str(tronque))


def test_nombre_magique_invalide_rejete(tmp_path):
    _inp_path, out_path = _executer(tmp_path)
    abime = tmp_path / "abime.out"
    shutil.copy(out_path, abime)
    with open(abime, "r+b") as f:
        f.write(b"\x00\x00\x00\x00")
    with pytest.raises(FormatOutInattendu):
        lire_resultats_out(str(abime))


def test_lecture_couvre_toutes_les_periodes(tmp_path):
    _inp_path, out_path = _executer(tmp_path)
    donnees = lire_resultats_out(str(out_path))
    with Output(str(out_path)) as out:
        assert donnees["n_periodes"] == len(out.times)
        assert donnees["noeuds"].shape == (len(out.times), len(out.nodes), 6)
        assert donnees["liens"].shape == (len(out.times), len(out.links), 5)

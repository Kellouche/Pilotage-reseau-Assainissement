"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-12
Objet : Exécution du solveur hydrodynamique EPA SWMM 5.2 via pyswmm
================================================================================
"""

import logging
import os
import tempfile

try:
    from pyswmm import Simulation
except ImportError:
    Simulation = None

logger = logging.getLogger("swmm_platform.moteur_swmm.execution_solver")


class SimulationInterrompue(RuntimeError):
    """
    LOT P1-41 — interruption coopérative du solveur : annulation
    utilisateur ('cancelled') ou dépassement du délai par plan
    ('timeout'). `motif` est lu par la couche Job/Simulation.
    """

    def __init__(self, motif: str):
        super().__init__(f"Simulation interrompue : {motif}")
        self.motif = motif


def executer_solver_swmm(inp_content: str, return_timeseries: bool = False,
                         controle_interruption=None, suivi_avancement=None):
    """
    Écrit le fichier .inp temporaire, invoque pyswmm.Simulation et lit le rapport .rpt.
    Si return_timeseries=True, extrait également les données dynamiques du .out pour le Time Slider.
    Retourne (rpt_content, tmp_inp_path) ou (rpt_content, tmp_inp_path, timeseries_data).
    Nettoie les fichiers temporaires associés (.inp, .rpt, .out).
    `suivi_avancement(fraction)` (P3-49) reçoit l'avancement 0..1 de la durée
    simulée ; il impose l'exécution pas à pas, dont le surcoût est négligeable
    (2,65 s contre 2,56 s mesurés sur 15 600 pas).
    """
    with tempfile.NamedTemporaryFile(suffix=".inp", mode="w", delete=False, encoding="utf-8") as f:
        f.write(inp_content)
        tmp_inp = f.name

    rpt_path = tmp_inp.replace(".inp", ".rpt")
    out_path = tmp_inp.replace(".inp", ".out")

    if Simulation is None:
        raise RuntimeError(
            "Le solveur EPA SWMM 5.2 requiert le package 'pyswmm'. "
            "Veuillez lancer le serveur avec l'environnement virtuel du projet : "
            ".venv\\Scripts\\python.exe run_server.py (ou run_api.py)."
        )

    timeseries_data = None
    try:
        logger.info("Lancement du moteur EPA SWMM 5.2 via pyswmm sur %s", tmp_inp)
        with Simulation(tmp_inp) as sim:
            if controle_interruption is None and suivi_avancement is None:
                try:
                    sim.execute()
                except Exception:
                    for _ in sim:
                        pass
            else:
                # LOT P1-41 — exécution pas à pas avec point d'arrêt
                # coopératif : le callable retourne 'cancelled',
                # 'timeout' ou None à chaque pas de temps routé.
                # P3-49 — avancement réel lu tous les 200 pas.
                for numero_pas, _pas in enumerate(sim):
                    if controle_interruption is not None:
                        motif = controle_interruption()
                        if motif:
                            raise SimulationInterrompue(motif)
                    if suivi_avancement is not None and numero_pas % 200 == 0:
                        suivi_avancement(sim.percent_complete)

        rpt_text = ""
        if os.path.exists(rpt_path):
            with open(rpt_path, encoding="utf-8", errors="ignore") as rf:
                rpt_text = rf.read()

        # Extraction des séries temporelles (Phase 6.B & 6.C) avant suppression du fichier binaire .out
        if return_timeseries and os.path.exists(out_path):
            from src.domain.moteur_swmm.progression import signaler_etape
            signaler_etape("Lecture des résultats SWMM (séries temporelles des nœuds et conduites)…", 86)
            try:
                from src.domain.moteur_swmm.timeseries_extractor import extraire_series_temporelles
                timeseries_data = extraire_series_temporelles(out_path, inp_path=tmp_inp)
            except Exception as e_ts:
                logger.warning("Impossible d'extraire les séries temporelles: %s", e_ts)
                timeseries_data = {"status": "ERROR", "error": str(e_ts), "steps": []}

        if return_timeseries:
            return rpt_text, tmp_inp, timeseries_data
        return rpt_text, tmp_inp

    finally:
        for p in [tmp_inp, rpt_path, out_path]:
            if os.path.exists(p):
                try:
                    os.unlink(p)
                except Exception:
                    pass


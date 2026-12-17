"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P3-49 — étapes réelles d'une simulation affichées à l'utilisateur :
        signalement par le moteur, avancement réel du solveur SWMM, relais
        dans le message du Job, et fin des phases déduites du chronomètre.
================================================================================
"""

from pathlib import Path

import pytest
from api.core.jobs import create_job, rapporteur_etapes_job
from api.database import SessionLocal
from api.models import Job
from src.domain.moteur_swmm import execution_solver
from src.domain.moteur_swmm.execution_solver import executer_solver_swmm
from src.domain.moteur_swmm.moteur import MoteurSWMM
from src.domain.moteur_swmm.progression import (
    rapporteur_progression,
    signaler_etape,
    suivi_avancement_solveur,
)

from tests.async_jobs_support import (  # noqa: F401
    _construire_tenant,
    init_db_schema,
    test_setup,
)

RACINE = Path(__file__).resolve().parents[1]
GPKG_TEST = RACINE / "tests" / "data" / "network_Assainissement_Ville.gpkg"


def test_signalement_sans_rapporteur_est_sans_effet():
    signaler_etape("Étape quelconque", 50)  # ne lève rien


def test_signalement_relaye_et_jamais_bloquant():
    recus = []
    with rapporteur_progression(lambda m, p: recus.append((m, p))):
        signaler_etape("Lecture du réseau", 68)
    signaler_etape("hors bloc", 70)
    assert recus == [("Lecture du réseau", 68)]

    def _en_panne(_m, _p):
        raise RuntimeError("base indisponible")

    with rapporteur_progression(_en_panne):
        signaler_etape("Étape", 70)  # l'échec du suivi ne casse pas le calcul


def test_avancement_solveur_borne_et_espace(monkeypatch):
    recus = []
    horloge = {"t": 0.0}
    monkeypatch.setattr("src.domain.moteur_swmm.progression.time.monotonic", lambda: horloge["t"])
    with rapporteur_progression(lambda m, p: recus.append(p)):
        suivre = suivi_avancement_solveur(78, 86, intervalle_s=1.0)
        horloge["t"] = 10.0
        suivre(0.0)
        horloge["t"] = 10.5
        suivre(0.3)  # moins d'une seconde après : ignoré
        horloge["t"] = 11.5
        suivre(0.5)
        horloge["t"] = 13.0
        suivre(1.0)
    assert recus == [78, 82, 86]


def test_solveur_signale_son_avancement_reel(monkeypatch):
    class _FakeSimulation:
        def __init__(self, _chemin):
            self.percent_complete = 0.0

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def __iter__(self):
            for i in range(1000):
                self.percent_complete = i / 1000
                yield i

        def execute(self):  # ne doit pas être utilisé quand on suit l'avancement
            raise AssertionError("execute() appelé malgré le suivi")

    monkeypatch.setattr(execution_solver, "Simulation", _FakeSimulation)
    fractions = []
    executer_solver_swmm(";; inp factice", suivi_avancement=fractions.append)
    assert fractions == [0.0, 0.2, 0.4, 0.6, 0.8]


def test_rapporteur_job_ecrit_message_et_progression_croissante(test_setup):  # noqa: F811
    db = SessionLocal()
    try:
        job = create_job(db, test_setup["org_a_id"], "simulation_swmm")
        rapporter = rapporteur_etapes_job(job.id)
        rapporter("Extraction du bassin…", 70)
        rapporter("Calcul EPA SWMM 5.2…", 78)
        rapporter("Message tardif sans recul", 60)  # la progression ne recule jamais
        db.expire_all()
        job_lu = db.get(Job, job.id)
        assert job_lu.message == "Message tardif sans recul"
        assert job_lu.progress == 78
    finally:
        db.close()


@pytest.mark.skipif(not GPKG_TEST.exists(), reason="GeoPackage de test non présent")
def test_moteur_annonce_ses_etapes_dans_l_ordre():
    recus = []
    with rapporteur_progression(lambda m, p: recus.append((m, p))):
        res = MoteurSWMM().executer_simulation(
            gpkg_path=GPKG_TEST,
            scenario_key="decennale_chlef_orage",
            cluster_id="25_ouvrages_speciaux_348883",
            pente_moyenne_pct=1.0,
            raccordements_orphelins=[],
            execution_mode="sync",
        )
    assert res["status"] == "SUCCESS"
    messages = [m for m, _ in recus]
    attendus = ["Topologie du réseau", "Lecture du réseau", "Extraction du bassin",
                "Sous-bassins versants", "Écriture du modèle SWMM",
                "Calcul EPA SWMM 5.2 (Saint-Venant 1D) :", "Lecture des résultats SWMM",
                "Sensibilité à la zone tampon", "Expertise"]
    positions = [next(i for i, m in enumerate(messages) if m.startswith(a)) for a in attendus]
    assert positions == sorted(positions), messages
    # Le message de calcul donne la taille réelle du modèle
    calcul = next(m for m in messages if m.startswith("Calcul EPA SWMM 5.2 (Saint-Venant 1D) :") and "nœuds" in m)
    assert "conduites" in calcul and "sous-bassins" in calcul
    pourcentages = [p for _, p in recus if p is not None]
    assert pourcentages == sorted(pourcentages)


def test_interface_sans_phases_deduites_du_chronometre():
    src = (RACINE / "static" / "js" / "app" / "simulation_ui_lancement.js").read_text(encoding="utf-8")
    assert "totalSec < 2" not in src and "totalSec < 5" not in src
    assert "sonderJobSimulationEnVol" in src
    asy = (RACINE / "static" / "js" / "app" / "simulation_ui_async.js").read_text(encoding="utf-8")
    assert "window.sonderJobSimulationEnVol = function" in asy


def test_voile_de_chargement_annonce_les_etapes_reelles():
    app = RACINE / "static" / "js" / "app"
    etat = (app / "carte_reseau_etat.js").read_text(encoding="utf-8")
    assert "window.annoncerReseauRecu = function" in etat
    assert "window.annoncerReseauRecu(d.compteurs)" in (app / "carte_reseau.js").read_text(encoding="utf-8")
    detection = (app / "bassins_detection.js").read_text(encoding="utf-8")
    assert "_minuteurDecoupageLong" in detection and "premier calcul" in detection

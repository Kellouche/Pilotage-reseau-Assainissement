"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-33 — même lecture de l'altimétrie par le contrôle qualité et par le
        moteur (constat C7), altimétrie synthétique jugée « majeure » (F-09).
        Depuis l'option C (2533106), les cotes SIG n'étaient plus jamais
        utilisées ; et des cotes générées à pente uniforme (Hay Gaz : 1,00 %
        sur 99 % des conduites) étaient certifiées « mesurées ».
================================================================================
"""
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from src.domain.agents_expertise.agent_hydraulicien_garde_fou import AgentHydraulicienGardeFou
from src.domain.altimetrie_diagnostic import diagnostiquer_pentes
from src.domain.moteur_swmm.assainissement_topologique import _resoudre_altimetrie_noeuds

DONNEES = Path(__file__).parent / "data"
GPKG_HAY_GAZ = DONNEES / "network_HAY_GAZ_HASSANIA.gpkg"
GPKG_GOLDEN = DONNEES / "golden_dataset" / "golden_network.gpkg"


def _couches(gpkg: Path):
    if not gpkg.exists():
        pytest.skip(f"Jeu de test absent : {gpkg}")
    return (gpd.read_file(gpkg, layer="regards"),
            gpd.read_file(gpkg, layer="canalisations"),
            gpd.read_file(gpkg, layer="rejets"))


def test_cotes_sig_lues_et_annoncees_synthetiques():
    """Les cotes SIG sont lues (échouait : « Pente moyenne utilisateur ») et,
    générées à pente uniforme, annoncées comme telles."""
    regards, canalisations, rejets = _couches(GPKG_HAY_GAZ)
    _, source = _resoudre_altimetrie_noeuds(
        regards, canalisations, rejets, "55", pente_moyenne_pct=1.0)
    assert source.startswith("Cotes SIG à pente uniforme (COTETN : 1,00 %")
    assert "à confirmer par levé" in source


def test_meme_cote_radier_que_le_controle_qualite():
    """Le radier du moteur (cote terrain − profondeur) est celui que le
    contrôle qualité lit dans COTRAD."""
    regards, canalisations, rejets = _couches(GPKG_HAY_GAZ)
    cotes, _ = _resoudre_altimetrie_noeuds(
        regards, canalisations, rejets, "55", pente_moyenne_pct=1.0)
    radier_qualite = pd.to_numeric(regards["COTRAD"], errors="coerce")
    ecarts = [abs(cotes[str(code)] - z)
              for code, z in zip(regards["Code"], radier_qualite, strict=True)
              if pd.notna(z) and str(code) in cotes]
    assert len(ecarts) == len(regards)
    assert max(ecarts) < 0.01


def test_reseau_sans_cote_reste_en_pente_de_secours():
    """Sans colonne d'altitude (profondeurs seules), la pente saisie reste
    le seul recours : le Golden Master n'est pas concerné."""
    regards, canalisations, rejets = _couches(GPKG_GOLDEN)
    _, source = _resoudre_altimetrie_noeuds(
        regards, canalisations, rejets, str(regards["Code"].iloc[0]), pente_moyenne_pct=1.0)
    assert source.startswith("Pente moyenne utilisateur")


def test_diagnostic_distingue_leve_et_pente_uniforme():
    uniforme = diagnostiquer_pentes([1.0] * 18 + [0.4, 2.3])
    assert uniforme["statut"] == "uniforme" and uniforme["part_uniforme_pct"] == 90.0
    leve = diagnostiquer_pentes([0.3, 0.8, 1.2, 2.5, 0.6, 1.9, 3.1, 0.45, 1.05, 4.2, 0.9, 1.6])
    assert leve["statut"] == "mesuree"
    assert diagnostiquer_pentes([1.0] * 5)["statut"] == "insuffisant"


@pytest.mark.parametrize("source", [
    "Pente moyenne utilisateur (1.0%)",
    "Cotes SIG à pente uniforme (COTETN : 1,00 % sur 99 % des conduites) — "
    "altimétrie synthétique probable, à confirmer par levé",
])
def test_garde_fou_altimetrie_synthetique_majeure(source):
    """F-09 : une altimétrie synthétique rend le modèle « à vérifier »."""
    contenu = ("[JUNCTIONS]\nJ1 101.0 2.0 0 0 0\nJ2 100.5 2.0 0 0 0\n"
               "[OUTFALLS]\nO1 100.0 FREE NO\n"
               "[CONDUITS]\nC1 J1 J2 50 0.013 0 0 0 0\nC2 J2 O1 50 0.013 0 0 0 0\n")
    res = AgentHydraulicienGardeFou().analyser({
        "inp_content": contenu, "kpis": {}, "meta": {"source_altimetrique": source}})
    alt = [a for a in res["anomalies"] if a["code"] == "ALTIMETRIE_SYNTHETIQUE"]
    assert alt and alt[0]["severite"] == "majeure"
    assert "levé" in alt[0]["message"]
    assert res["fiabilite_modele"] != "SAIN"


def test_controle_qualite_ne_certifie_pas_une_pente_uniforme():
    """C7 : sur des cotes générées à pente uniforme, le contrôle qualité
    pose le même diagnostic que le moteur et ne certifie aucune pente."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")
    from src.analyse_qualite_gpkg import analyser_qualite_gpkg
    rapport = analyser_qualite_gpkg(GPKG_HAY_GAZ, "Hay Gaz")
    alt = rapport["statistiques_globales"]["altimetrie"]
    assert alt["statut"] == "uniforme" and alt["pente_dominante_pct"] == 1.0
    certifiees = [a for cat in rapport["anomalies"].values() for a in cat
                  if a.get("provenance") == "mesure_ngf"]
    assert certifiees == []

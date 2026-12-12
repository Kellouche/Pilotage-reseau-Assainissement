"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-36 tâche 1 - stabilité des noms d'exutoires sur les allers-retours
        export .inp -> import GeoPackage -> réexport (aucun OUT_OUT_ empilé).
================================================================================
"""
from pathlib import Path

import pytest
from src.domain.inp_parser import convertir_inp_vers_gpkg
from src.domain.moteur_swmm import MoteurSWMM

GPKG_HAY_GAZ = Path(__file__).parent / "data" / "network_HAY_GAZ_HASSANIA.gpkg"


def _exutoires(contenu: str) -> list:
    """Noms déclarés dans la section [OUTFALLS] d'un .inp."""
    noms, section = [], None
    for ligne in contenu.splitlines():
        s = ligne.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s.upper()
            continue
        if section == "[OUTFALLS]" and s and not s.startswith(";"):
            noms.append(s.split()[0])
    return noms


def _junctions(contenu: str) -> list:
    noms, section = [], None
    for ligne in contenu.splitlines():
        s = ligne.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s.upper()
            continue
        if section == "[JUNCTIONS]" and s and not s.startswith(";"):
            noms.append(s.split()[0])
    return noms


def test_aller_retour_inp_noms_exutoires_stables(tmp_path):
    """Deux allers-retours export -> import -> export : les noms d'exutoires
    sont identiques à chaque passage et aucun OUT_OUT_ n'apparaît."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")

    moteur = MoteurSWMM()
    gpkg = GPKG_HAY_GAZ
    contenu, _ = moteur.assembler_modele_inp(
        gpkg_path=gpkg, pente_moyenne_pct=1.0)

    passages = [_exutoires(contenu)]
    for i in range(2):
        inp = tmp_path / f"passage_{i}.inp"
        inp.write_text(contenu, encoding="utf-8")
        gpkg = tmp_path / f"passage_{i}.gpkg"
        convertir_inp_vers_gpkg(inp, gpkg)
        contenu, _ = moteur.assembler_modele_inp(
            gpkg_path=gpkg, pente_moyenne_pct=1.0)
        passages.append(_exutoires(contenu))

    assert passages[0], "aucun exutoire exporté"
    for liste in passages:
        assert liste == passages[0], (
            f"noms d'exutoires instables : {passages[0]} -> {liste}")
        assert not any("OUT_OUT_" in n for n in liste), liste
        assert len(liste) == len(set(liste)), f"exutoires dupliqués : {liste}"


def test_aller_retour_inp_exutoire_jamais_en_junction(tmp_path):
    """Le nœud exutoire n'est déclaré qu'en [OUTFALLS] (jamais aussi en
    [JUNCTIONS], ce qui serait invalide pour SWMM)."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")

    moteur = MoteurSWMM()
    contenu, _ = moteur.assembler_modele_inp(
        gpkg_path=GPKG_HAY_GAZ, pente_moyenne_pct=1.0)
    inp = tmp_path / "passage.inp"
    inp.write_text(contenu, encoding="utf-8")
    gpkg = tmp_path / "passage.gpkg"
    convertir_inp_vers_gpkg(inp, gpkg)
    contenu, _ = moteur.assembler_modele_inp(
        gpkg_path=gpkg, pente_moyenne_pct=1.0)

    exutoires = set(_exutoires(contenu))
    junctions = set(_junctions(contenu))
    assert exutoires, "aucun exutoire exporté"
    assert not (exutoires & junctions), sorted(exutoires & junctions)


# ---------------------------------------------------------------------------
# T?che 2 : le raccordement virtuel ne doit pas ?tre mat?rialis? en double
# ---------------------------------------------------------------------------

def _carte_forcee():
    """Carte d'exutoires o? OUT_55 est marqu? d?port? (7,1 m du regard 55),
    hypoth?se d?crite par l'audit C8."""
    from src.domain.detecteur_clusters import trouver_exutoires_physiques
    from src.domain.graphe_reseau import construire_graphe
    G = construire_graphe(str(GPKG_HAY_GAZ))
    carte = dict(trouver_exutoires_physiques(G, inclure_exutoires_implicites=True))
    carte["OUT_55"] = {**carte["OUT_55"], "est_deporte": True,
                       "regard_proche_id": "55",
                       "distance_regard_proche_m": 7.1}
    return G, carte


def _conduites_entre(contenu: str, a: str, b: str) -> list:
    """Conduites du .inp dont les extr?mit?s sont {a, b}."""
    paires, section = [], None
    for ligne in contenu.splitlines():
        s = ligne.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s.upper()
            continue
        if section == "[CONDUITS]" and s and not s.startswith(";"):
            parts = s.split()
            if {parts[1], parts[2]} == {a, b}:
                paires.append(parts[0])
    return paires


def test_raccordement_virtuel_non_duplique(tmp_path):
    """Si le regard proche est d?j? reli? ? l'ouvrage, le raccordement
    virtuel n'ajoute pas une seconde conduite parall?le (capacit? doubl?e)."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")
    G, carte = _carte_forcee()
    contenu, _ = MoteurSWMM().assembler_modele_inp(
        gpkg_path=GPKG_HAY_GAZ, cluster_id="OUT_55", G_topo=G,
        exutoires_map=carte, pente_moyenne_pct=1.0,
        valider_raccordement_deporte=True)
    paires = _conduites_entre(contenu, "55", "OUT_55")
    assert len(paires) == 1, f"conduites parall?les 55->OUT_55 : {paires}"


def test_raccordement_virtuel_non_duplique(tmp_path):
    """Si le regard proche est d?j? reli? ? l'ouvrage, le raccordement
    virtuel n'ajoute pas une seconde conduite parall?le (capacit? doubl?e)."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")
    G, carte = _carte_forcee()
    contenu, _ = MoteurSWMM().assembler_modele_inp(
        gpkg_path=GPKG_HAY_GAZ, cluster_id="OUT_55", G_topo=G,
        exutoires_map=carte, pente_moyenne_pct=1.0,
        valider_raccordement_deporte=True)
    paires = _conduites_entre(contenu, "55", "OUT_55")
    assert len(paires) == 1, f"conduites parall?les 55->OUT_55 : {paires}"

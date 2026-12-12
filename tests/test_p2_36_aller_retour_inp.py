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

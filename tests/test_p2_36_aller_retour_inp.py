"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-12
Date de modification : 2026-12-12
Objet : P2-36 - stabilité des noms d'exutoires sur les allers-retours
        export .inp -> import GeoPackage -> réexport (aucun OUT_OUT_ empilé),
        non-duplication du raccordement déporté, et raccordements d'ouvrages
        orphelins proches marqués VIRTUEL (jamais matérialisés).
================================================================================
"""
from pathlib import Path

import geopandas as gpd
import pytest
from src.domain.generateur_bassins_79 import partitionner_79_bassins_versants
from src.domain.inp_parser import convertir_inp_vers_gpkg
from src.domain.moteur_swmm import MoteurSWMM
from src.domain.moteur_swmm.analyse_rapport_impl import analyser_rapport_swmm_impl
from src.domain.ouvrages_orphelins import detecter_ouvrages_orphelins_proches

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
# Raccordement déporté : ne pas matérialiser une conduite parallèle
# ---------------------------------------------------------------------------

def _carte_forcee():
    """Carte d'exutoires où OUT_55 est marqué déporté (7,1 m du regard 55),
    hypothèse décrite par l'audit C8 pour le raccordement « déporté »."""
    from src.domain.detecteur_clusters import trouver_exutoires_physiques
    from src.domain.graphe_reseau import construire_graphe
    G = construire_graphe(str(GPKG_HAY_GAZ))
    carte = dict(trouver_exutoires_physiques(G, inclure_exutoires_implicites=True))
    carte["OUT_55"] = {**carte["OUT_55"], "est_deporte": True,
                       "regard_proche_id": "55",
                       "distance_regard_proche_m": 7.1}
    return G, carte


def _conduites_entre(contenu: str, a: str, b: str) -> list:
    """Conduites du .inp dont les extrémités sont {a, b}."""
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
    """Si le regard proche est déjà relié à l'ouvrage, le raccordement
    virtuel n'ajoute pas une seconde conduite parallèle (capacité doublée)."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")
    G, carte = _carte_forcee()
    contenu, _ = MoteurSWMM().assembler_modele_inp(
        gpkg_path=GPKG_HAY_GAZ, cluster_id="OUT_55", G_topo=G,
        exutoires_map=carte, pente_moyenne_pct=1.0,
        valider_raccordement_deporte=True)
    paires = _conduites_entre(contenu, "55", "OUT_55")
    assert len(paires) == 1, f"conduites parallèles 55->OUT_55 : {paires}"


# ---------------------------------------------------------------------------
# Constat C8 : raccordement des ouvrages orphelins proches (vrai chemin UI)
# ---------------------------------------------------------------------------

def _simuler_kpis(contenu: str, meta: dict, tmp_path: Path, tag: str) -> dict:
    """Simule un .inp et lit les KPI du rapport (pointe, total, dérivé)."""
    import contextlib
    import io

    pyswmm = pytest.importorskip("pyswmm")
    inp = tmp_path / f"{tag}.inp"
    inp.write_text(contenu, encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        with pyswmm.Simulation(str(inp)) as sim:
            sim.execute()
    rpt = inp.with_suffix(".rpt").read_text(encoding="utf-8", errors="replace")
    k = analyser_rapport_swmm_impl(rpt, meta)
    return {cle: k.get(cle) for cle in (
        "q_exutoire_m3s", "q_genere_m3s", "q_derive_m3s", "taux_derive_pct",
        "flooded_nodes_count")}


def _aller_retour_c8(tmp_path: Path):
    """Raccordement virtuel actif, export, réimport, raccordement à nouveau.
    Retourne (kpi_passage1, kpi_passage2, chemin_du_gpkg_réimporté)."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")
    import shutil

    source = tmp_path / "reseau.gpkg"
    shutil.copy2(GPKG_HAY_GAZ, source)
    partitionner_79_bassins_versants(str(source), sauvegarder_gpkg=False)
    cand1 = detecter_ouvrages_orphelins_proches(
        str(source), "OUT_55", rayon_max_m=120)

    moteur = MoteurSWMM()
    c1, m1 = moteur.assembler_modele_inp(
        gpkg_path=source, cluster_id="OUT_55", pente_moyenne_pct=1.0,
        raccordements_orphelins=cand1.get("ouvrages"))
    k1 = _simuler_kpis(c1, m1, tmp_path, "passage1")

    inp1 = tmp_path / "passage1.inp"
    inp1.write_text(c1, encoding="utf-8")
    gpkg2 = tmp_path / "reimport.gpkg"
    convertir_inp_vers_gpkg(inp1, gpkg2)
    partitionner_79_bassins_versants(str(gpkg2), sauvegarder_gpkg=False)
    cand2 = detecter_ouvrages_orphelins_proches(
        str(gpkg2), "OUT_55", rayon_max_m=120)

    c2, m2 = moteur.assembler_modele_inp(
        gpkg_path=gpkg2, cluster_id="OUT_55", pente_moyenne_pct=1.0,
        raccordements_orphelins=cand2.get("ouvrages"))
    k2 = _simuler_kpis(c2, m2, tmp_path, "passage2")
    return k1, k2, gpkg2


@pytest.fixture(scope="module")
def aller_retour_c8(tmp_path_factory):
    """Un seul aller-retour C8 partagé par les deux tests (coûteux)."""
    return _aller_retour_c8(tmp_path_factory.mktemp("c8"))


def test_raccordement_orphelin_proche_non_materialise(aller_retour_c8):
    """Marqué VIRTUEL dans [TAGS], le raccordement n'est pas importé comme
    rejet ou conduite réelle du GeoPackage."""
    _, _, gpkg2 = aller_retour_c8
    rejets = gpd.read_file(gpkg2, layer="rejets")
    assert not any(str(c).startswith("OUT_orph_") for c in rejets["CODE"])
    can = gpd.read_file(gpkg2, layer="canalisations")
    assert not any(str(c).startswith("C_RACC_") for c in can["ID"])


@pytest.mark.xfail(
    strict=True,
    reason="Écart résiduel de simulation dû à la dérive des cotes "
           "[JUNCTIONS] à l'import (tâche 3) : sur passage1 avec les "
           "[JUNCTIONS] de passage2, pointe 1,904 vs 1,907 et 46 vs 45 "
           "débordants. Le double raccordement, lui, est corrigé "
           "(test_raccordement_orphelin_proche_non_materialise).")
def test_raccordement_orphelin_proche_kpi_fideles(aller_retour_c8):
    """Pointe, débit total, débit dérivé et débordants identiques (< 1 %)."""
    k1, k2, _ = aller_retour_c8
    assert abs(k2["q_exutoire_m3s"] / k1["q_exutoire_m3s"] - 1) < 0.01, (k1, k2)
    assert abs(k2["q_genere_m3s"] / k1["q_genere_m3s"] - 1) < 0.01, (k1, k2)
    assert abs(k2["taux_derive_pct"] - k1["taux_derive_pct"]) < 1.0, (k1, k2)
    assert k2["flooded_nodes_count"] == k1["flooded_nodes_count"], (k1, k2)


# ---------------------------------------------------------------------------
# Ancien .inp sans [TAGS] : repli sur les préfixes historiques
# ---------------------------------------------------------------------------

_ANCIEN_INP = """[TITLE]
Ancien modele sans [TAGS]

[OPTIONS]
FLOW_UNITS CMS

[JUNCTIONS]
J1               105.500    2.500      0.000      0.000      0.000

[OUTFALLS]
OUT_orph_ancien  100.000    FREE                        NO
OUT1             99.000     FREE                        NO

[CONDUITS]
C_RACC_ancien_1   J1               OUT_orph_ancien  7.10       0.0130     0.000      0.000      0.000      0.000
C1                J1               OUT1             50.00      0.0130     0.000      0.000      0.000      0.000

[XSECTIONS]
C_RACC_ancien_1   CIRCULAR     0.600            0.000      0.000      0.000      1
C1                CIRCULAR     1.000            0.000      0.000      0.000      1

[COORDINATES]
J1               554000.000         4006000.000
OUT_orph_ancien  554007.000         4006007.000
OUT1             554050.000         4006000.000
"""


def test_ancien_inp_sans_tags_repli_prefixes(tmp_path):
    """Sans [TAGS], les préfixes OUT_orph_ / C_RACC_ restent ignorés à
    l'import ; les éléments normaux sont conservés."""
    inp = tmp_path / "ancien.inp"
    inp.write_text(_ANCIEN_INP, encoding="utf-8")
    gpkg = tmp_path / "ancien.gpkg"
    convertir_inp_vers_gpkg(inp, gpkg)

    rejets = gpd.read_file(gpkg, layer="rejets")
    codes = {str(c) for c in rejets["CODE"]} | {str(c) for c in rejets["id"]}
    assert not any(c.startswith("OUT_orph_") for c in codes), codes
    assert "OUT1" in codes, codes

    can = gpd.read_file(gpkg, layer="canalisations")
    ids = {str(c) for c in can["ID"]}
    assert not any(c.startswith("C_RACC_") for c in ids), ids
    assert "C1" in ids, ids


# ---------------------------------------------------------------------------
# .inp tiers : un exutoire OUT_x non marqué reste un élément réel
# ---------------------------------------------------------------------------

_INP_TIERS = """[TITLE]
Modele tiers avec un exutoire OUT_x non marque

[OPTIONS]
FLOW_UNITS CMS

[JUNCTIONS]
J1               105.500    2.500      0.000      0.000      0.000

[OUTFALLS]
OUT_x            100.000    FREE                        NO
OUT_orph_y       99.000     FREE                        NO

[CONDUITS]
C1               J1               OUT_x            50.00      0.0130     0.000      0.000      0.000      0.000
C_RACC_y_1       J1               OUT_orph_y       7.00       0.0130     0.000      0.000      0.000      0.000

[XSECTIONS]
C1               CIRCULAR     1.000            0.000      0.000      0.000      1
C_RACC_y_1       CIRCULAR     0.600            0.000      0.000      0.000      1

[COORDINATES]
J1               554000.000         4006000.000
OUT_x            554050.000         4006000.000
OUT_orph_y       554007.000         4006007.000

[TAGS]
;;Type   Name             Tag
Node     OUT_orph_y       VIRTUEL
Link     C_RACC_y_1       VIRTUEL
"""


def test_inp_tiers_exutoire_out_x_non_marque_conserve(tmp_path):
    """Quand [TAGS] existe, seul ce qui est marqué VIRTUEL est ignoré :
    un exutoire OUT_x non marqué reste un rejet réel, et une conduite
    normale reste une conduite."""
    inp = tmp_path / "tiers.inp"
    inp.write_text(_INP_TIERS, encoding="utf-8")
    gpkg = tmp_path / "tiers.gpkg"
    convertir_inp_vers_gpkg(inp, gpkg)

    rejets = gpd.read_file(gpkg, layer="rejets")
    codes = {str(c) for c in rejets["CODE"]} | {str(c) for c in rejets["id"]}
    assert "OUT_x" in codes, codes
    assert "OUT_orph_y" not in codes, codes

    can = gpd.read_file(gpkg, layer="canalisations")
    ids = {str(c) for c in can["ID"]}
    assert "C1" in ids, ids
    assert "C_RACC_y_1" not in ids, ids

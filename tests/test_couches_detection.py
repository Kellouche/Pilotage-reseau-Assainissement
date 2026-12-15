"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-44 (M1) — tests du domaine src/domain/couches : inventaire,
        détection multicritère (noms FR/EN, layer_0, ordre du catalogue,
        couches produites, ambiguïté), conduites désaffectées (§13.E),
        validation et contrôle par opération (§13.B), résolveur.
================================================================================
"""
from pathlib import Path
from typing import List, Optional, Tuple

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, Polygon
from src.domain.couches.desaffectees import proposer_exclusion
from src.domain.couches.detection import CERTAINE, INCERTAINE, MANQUANTE, detecter
from src.domain.couches.inventaire import EXPLOITABLE, PRODUITE, inventorier
from src.domain.couches.resolution import (
    A_VALIDER,
    INCOMPLET,
    MIGRE_AUTO,
    AffectationRole,
    ResolutionCouches,
    config_initiale,
    resolution_depuis_config,
    resolution_historique,
)
from src.domain.couches.validation import valider

CRS = "EPSG:32631"


def _regards(ids=("R1", "R2", "R3", "R4"), champ_id="Code") -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({champ_id: list(ids), "COTRAD": [10.0, 9.0, 8.0, 7.0][:len(ids)]},
                            geometry=[Point(i * 10, 0) for i in range(len(ids))], crs=CRS)


def _canalisations(champs=("ID_AMONT", "ID_AVAL"), statut: Optional[List[str]] = None) -> gpd.GeoDataFrame:
    am, av = champs
    data = {am: ["R1", "R2", "R3"], av: ["R2", "R3", "R4"], "DIAMETRE": [300, 300, 400]}
    if statut is not None:
        data["ETAT"] = statut
    return gpd.GeoDataFrame(data, geometry=[LineString([(i * 10, 0), (i * 10 + 10, 0)]) for i in range(3)], crs=CRS)


def _rejets() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"Code": ["O1"]}, geometry=[Point(50, 0)], crs=CRS)


def _ecrire(chemin: Path, couches: List[Tuple[str, gpd.GeoDataFrame]]) -> Path:
    for nom, gdf in couches:
        gdf.to_file(chemin, layer=nom, driver="GPKG")
    return chemin


@pytest.fixture
def gpkg_classique(tmp_path) -> Path:
    return _ecrire(tmp_path / "classique.gpkg",
                   [("regards", _regards()), ("canalisations", _canalisations()), ("rejets", _rejets())])


# ---------------------------------------------------------------------------
# Inventaire
# ---------------------------------------------------------------------------

def test_inventaire_decrit_couches_et_classe_les_produites(tmp_path):
    p = _ecrire(tmp_path / "inv.gpkg", [("regards", _regards()), ("elements_orphelins_regards", _regards())])
    inv = {c.nom: c for c in inventorier(p)}
    assert inv["regards"].genre == "point" and inv["regards"].nb_entites == 4
    assert "Code" in inv["regards"].champs and inv["regards"].crs
    assert inv["regards"].categorie == EXPLOITABLE
    assert inv["elements_orphelins_regards"].categorie == PRODUITE


# ---------------------------------------------------------------------------
# Détection
# ---------------------------------------------------------------------------

def test_noms_francais_detectes_certains(gpkg_classique):
    d = detecter(gpkg_classique)
    assert (d["regards"].niveau, d["regards"].couche) == (CERTAINE, "regards")
    assert (d["canalisations"].niveau, d["canalisations"].couche) == (CERTAINE, "canalisations")
    assert d["rejets"].couche == "rejets"
    assert d["stations_relevage"].niveau == MANQUANTE


def test_junctions_et_pipes_utilisables_sans_renommage(tmp_path):
    p = _ecrire(tmp_path / "en.gpkg", [("junctions", _regards()), ("pipes", _canalisations())])
    d = detecter(p)
    assert (d["regards"].couche, d["regards"].niveau) == ("junctions", CERTAINE)
    assert (d["canalisations"].couche, d["canalisations"].niveau) == ("pipes", CERTAINE)
    assert config_initiale(d)["statut"] == MIGRE_AUTO


def test_layer_0_layer_1_proposes_mais_jamais_affectes_automatiquement(tmp_path):
    p = _ecrire(tmp_path / "anonyme.gpkg", [("layer_0", _regards()), ("layer_1", _canalisations())])
    d = detecter(p)
    assert d["regards"].couche == "layer_0" and d["canalisations"].couche == "layer_1"
    assert d["regards"].niveau != CERTAINE and d["canalisations"].niveau != CERTAINE
    cfg = config_initiale(d)
    assert cfg["statut"] == A_VALIDER
    assert "regards" not in cfg["roles"] and "canalisations" not in cfg["roles"]


def test_ordre_physique_sans_effet_sur_la_detection(tmp_path):
    couches = [("regards", _regards()), ("canalisations", _canalisations()), ("rejets", _rejets()),
               ("elements_orphelins_regards", _regards(("X1",)))]
    a = detecter(_ecrire(tmp_path / "a.gpkg", couches))
    b = detecter(_ecrire(tmp_path / "b.gpkg", list(reversed(couches))))
    assert {r: (x.couche, x.niveau) for r, x in a.items()} == {r: (x.couche, x.niveau) for r, x in b.items()}


def test_couche_produite_jamais_candidate_contrairement_a_l_historique(tmp_path):
    # Défaut §5.1 de l'audit : l'historique prend la 1re couche contenant « regard ».
    p = _ecrire(tmp_path / "orph.gpkg", [("elements_orphelins_regards", _regards(("X1",))),
                                         ("regards", _regards()), ("canalisations", _canalisations())])
    assert resolution_historique(p, "moteur").nom("regards") == "elements_orphelins_regards"
    d = detecter(p)
    assert d["regards"].couche == "regards"
    assert all(c.couche != "elements_orphelins_regards" for c in d["regards"].candidats)


def test_deux_candidats_equivalents_incertains(tmp_path):
    p = _ecrire(tmp_path / "doublon.gpkg", [("regards_eu", _regards()), ("regards_ep", _regards()),
                                            ("canalisations", _canalisations())])
    d = detecter(p)
    assert d["regards"].niveau == INCERTAINE
    assert not d["regards"].affectable_auto
    assert config_initiale(d)["statut"] == A_VALIDER


def test_obligatoire_sans_candidat_incomplet(tmp_path):
    p = _ecrire(tmp_path / "sans_cana.gpkg", [("regards", _regards())])
    d = detecter(p)
    assert d["canalisations"].niveau == MANQUANTE
    assert config_initiale(d)["statut"] == INCOMPLET


def test_polygones_sous_bassins_et_pochoir(tmp_path):
    poly = gpd.GeoDataFrame({"subcatchment_id": ["S1"], "outlet_node": ["R1"]},
                            geometry=[Polygon([(0, 0), (1, 0), (1, 1)])], crs=CRS)
    p = _ecrire(tmp_path / "poly.gpkg", [("regards", _regards()), ("canalisations", _canalisations()),
                                         ("sous_bassins", poly), ("pochoir", poly[["geometry"]]),
                                         ("sous_bassins_voronoi", poly)])
    d = detecter(p)
    assert d["sous_bassins"].couche == "sous_bassins"
    assert d["pochoir"].couche == "pochoir"


# ---------------------------------------------------------------------------
# Conduites désaffectées (§13.E)
# ---------------------------------------------------------------------------

def test_desaffectees_par_attribut_de_statut_reconnu(tmp_path):
    p = _ecrire(tmp_path / "statut.gpkg",
                [("canalisations", _canalisations(statut=["En service", "Désaffectée", "En service"]))])
    prop = proposer_exclusion(p, "canalisations", ["ID_AMONT", "ID_AVAL", "ETAT"])
    assert prop is not None and prop.colonne == "ETAT" and prop.nb_entites == 1 and prop.nb_total == 3


def test_desaffectees_jamais_deduites_du_nom_de_couche(tmp_path):
    p = _ecrire(tmp_path / "nom.gpkg", [("canalisations_desaffectees", _canalisations())])
    assert proposer_exclusion(p, "canalisations_desaffectees", ["ID_AMONT", "ID_AVAL", "DIAMETRE"]) is None


def test_desaffectees_statut_inconnu_sans_deduction(tmp_path):
    p = _ecrire(tmp_path / "inconnu.gpkg",
                [("canalisations", _canalisations(statut=["A", "B", "C"]))])
    assert proposer_exclusion(p, "canalisations", ["ETAT"]) is None


# ---------------------------------------------------------------------------
# Validation et contrôle par opération (§13.B)
# ---------------------------------------------------------------------------

def test_validation_obligatoire_absent_bloque_simulation_pas_la_carte(gpkg_classique):
    rapport = valider({"regards": {"couche": "regards"}}, inventorier(gpkg_classique))
    assert not rapport.valide
    assert any(a.code == "obligatoire_absent" and a.role == "canalisations" for a in rapport.anomalies)
    assert rapport.operations["simulation"] is False and rapport.operations["carte"] is True


def test_validation_detecte_couche_champ_geometrie_et_partage(gpkg_classique):
    inv = inventorier(gpkg_classique)
    rapport = valider({"regards": {"couche": "canalisations"},
                       "canalisations": {"couche": "canalisations", "champs": {"id_amont": "INEXISTANT"}},
                       "rejets": {"couche": "disparue"}}, inv)
    codes = {(a.code, a.role) for a in rapport.anomalies}
    assert ("geometrie", "regards") in codes
    assert ("champ_absent", "canalisations") in codes
    assert ("couche_absente", "rejets") in codes
    assert ("couche_partagee", "canalisations") in codes
    assert rapport.operations["simulation"] is False


def test_validation_configuration_complete_valide(gpkg_classique):
    rapport = valider({"regards": {"couche": "regards", "champs": {"id": "Code"}},
                       "canalisations": {"couche": "canalisations"}}, inventorier(gpkg_classique))
    assert rapport.valide and rapport.operations["simulation"] is True


# ---------------------------------------------------------------------------
# Résolveur
# ---------------------------------------------------------------------------

def test_resolution_lit_sans_repli_et_reste_immuable(gpkg_classique):
    res = ResolutionCouches(gpkg_classique, [AffectationRole("regards", "regards")], "valide")
    assert len(res.lire("regards")) == 4
    assert res.lire("canalisations").empty  # non affecté : jamais une autre couche
    with pytest.raises(AttributeError):
        res.x = 1  # type: ignore[attr-defined]


def test_empreinte_stable_et_sensible_au_mappage(gpkg_classique):
    a = ResolutionCouches(gpkg_classique, [AffectationRole("regards", "regards")], "valide")
    b = ResolutionCouches(gpkg_classique, [AffectationRole("regards", "regards")], "historique")
    c = ResolutionCouches(gpkg_classique, [AffectationRole("regards", "rejets")], "valide")
    assert a.empreinte == b.empreinte != c.empreinte


def test_champs_reconnus_distincts_des_champs_pris_en_charge(tmp_path):
    p = _ecrire(tmp_path / "ident.gpkg", [("regards", _regards(champ_id="IDENT"))])
    res = resolution_depuis_config(p, {"statut": "valide",
                                       "roles": {"regards": {"couche": "regards", "champs": {"id": "IDENT"}}}})
    etat = res.etat_champs("regards")["id"]
    assert etat == {"colonne": "IDENT", "reconnu": True, "pris_en_charge_moteur": False}


def test_champs_completes_par_le_mapping_de_colonnes_existant(gpkg_classique):
    vus = []

    def resoudre(gpkg, couche, theme):
        vus.append((couche, theme))
        return "Code" if theme == "id" else None

    res = resolution_depuis_config(gpkg_classique, {"roles": {"regards": {"couche": "regards"}}}, resoudre)
    assert res.champs("regards") == {"id": "Code"}
    assert ("regards", "id") in vus
    assert res.provenance == A_VALIDER

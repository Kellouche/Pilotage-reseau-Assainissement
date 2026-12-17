"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : Tests P2-44 M7, sites secondaires branchés sur la configuration des
        couches. Constat du propriétaire (fichier d'épreuve A, couches aux
        noms neutres) : « Erreur calcul profil en long : Layer 'regards'
        could not be opened ». Invariant vérifié pour chaque site : un réseau
        aux couches renommées, avec sa configuration validée, est lu
        exactement comme le réseau d'origine.
================================================================================
"""
from pathlib import Path

import geopandas as gpd
import pytest
from api.services.couches_operation import CouchesNonConfigurees, resolution_site
from src.domain.couches.inventaire import inventorier
from src.domain.couches.resolution import HISTORIQUE, VALIDE

GOLDEN = Path("tests/data/golden_dataset/golden_network.gpkg")
ORIGINE = ("regards", "canalisations", "rejets")
NEUTRES = ("Calque_P1", "Calque_L1", "Calque_P2")


class _Projet:
    def __init__(self, cfg=None):
        self.couches_config = cfg


def _reecrire(cible: Path, noms) -> Path:
    cible.parent.mkdir(parents=True, exist_ok=True)
    for ancien, nouveau in zip(ORIGINE, noms, strict=True):
        gpd.read_file(GOLDEN, layer=ancien).to_file(cible, layer=nouveau, driver="GPKG")
    return cible


def _projet_valide(gpkg: Path) -> _Projet:
    from api.services.couches_config_service import signature_schema
    return _Projet({"statut": VALIDE, "signature_schema": signature_schema(inventorier(gpkg)),
                    "roles": {r: {"couche": c} for r, c in zip(ORIGINE, NEUTRES, strict=True)}})


@pytest.fixture
def reseaux(tmp_path):
    reference = _reecrire(tmp_path / "ref" / "reseau.gpkg", ORIGINE)
    anonyme = _reecrire(tmp_path / "anon" / "reseau.gpkg", NEUTRES)
    return reference, anonyme, _projet_valide(anonyme)


def test_resolution_site_configuration_puis_historique(reseaux):
    reference, anonyme, projet = reseaux
    res = resolution_site(None, projet, anonyme)
    assert res.provenance == VALIDE and res.nom("regards") == "Calque_P1"
    # Sans projet : recherche historique, à l'identique (rien sous ces noms).
    histo = resolution_site(None, None, anonyme)
    assert histo.provenance == HISTORIQUE and histo.nom("regards") is None
    assert resolution_site(None, None, reference).nom("regards") == "regards"


def test_profil_en_long_lit_les_couches_configurees(reseaux):
    """Le cas signalé : le profil en long ne trouvait pas « regards »."""
    from api.services.profil_topo_service import _charger_topo_pour_profil
    reference, anonyme, projet = reseaux
    ref = _charger_topo_pour_profil(reference, avec_graphe=False)
    anon = _charger_topo_pour_profil(anonyme, avec_graphe=False, proj=projet)
    assert anon["node_index"] and anon["node_index"] == ref["node_index"]
    assert len(anon["canalisations"]) == len(ref["canalisations"])


def test_profil_en_long_sans_configuration_message_clair(reseaux):
    from api.services.profil_topo_service import _charger_topo_pour_profil
    _reference, anonyme, _projet = reseaux
    with pytest.raises(CouchesNonConfigurees) as e:
        _charger_topo_pour_profil(anonyme, avec_graphe=False)
    assert "regards" in e.value.message and "could not be opened" not in e.value.message


def test_noeuds_des_apports_dwf(reseaux):
    from api.routes.apports import _noeuds_connectes_gpkg
    from api.services.apports_dwf_service import noeuds_du_gpkg
    reference, anonyme, projet = reseaux
    res = resolution_site(None, projet, anonyme)
    assert noeuds_du_gpkg(anonyme, res) == noeuds_du_gpkg(reference) != set()
    assert noeuds_du_gpkg(anonyme) == set()  # historique inchangé
    assert (_noeuds_connectes_gpkg(anonyme, res)
            == _noeuds_connectes_gpkg(reference, resolution_site(None, None, reference)) != set())


def test_conventions_decouvertes_sur_les_couches_configurees(reseaux):
    from src.domain.topologie.decouverte_conventions import _decouvrir_depuis_gpkg, _index_noeuds_depuis_gpkg
    reference, anonyme, projet = reseaux
    res = resolution_site(None, projet, anonyme)
    assert _index_noeuds_depuis_gpkg(anonyme, res)[0] == _index_noeuds_depuis_gpkg(reference)[0]
    sans_date = lambda c: {k: v for k, v in c.items() if k != "decouvert_le"}  # noqa: E731
    assert sans_date(_decouvrir_depuis_gpkg(anonyme, res)) == sans_date(_decouvrir_depuis_gpkg(reference))


def test_raccordement_ecrit_dans_la_couche_configuree(reseaux):
    """Le raccordement d'un orphelin n'écrit jamais dans une autre couche."""
    import sqlite3

    from api.routes.qualite_conduites import _resoudre_table_canalisations_gpkg
    _reference, anonyme, projet = reseaux
    with sqlite3.connect(str(anonyme)) as conn:
        assert _resoudre_table_canalisations_gpkg(conn, resolution_site(None, projet, anonyme)) == "Calque_L1"

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-33 — topologie du profil en long : graphe servi par le cache
        partagé `_get_graph` (une seule construction), index des regards
        vectorisé identique à l'ancien parcours ligne à ligne, cache disque,
        recherche/audit sans chargement du graphe.
================================================================================
"""

import shutil
import threading

import api.routes.clusters as clusters
import api.services.profil_topo_service as topo
import pytest
from api.core.shared_cache import get_shared_cache

GPKG_DEMO = "data/demo_reseau.gpkg"


@pytest.fixture
def caches_vides(tmp_path):
    """Copie privée du GPKG démo et caches vides (mémoire + disque)."""
    clusters._reset_graph_cache()
    topo._PROFIL_TOPO_CACHE.clear()
    get_shared_cache("profil_topo").invalidate_all()
    gpkg = tmp_path / "reseau.gpkg"
    shutil.copy(GPKG_DEMO, gpkg)
    yield gpkg
    clusters._reset_graph_cache()
    topo._PROFIL_TOPO_CACHE.clear()
    get_shared_cache("profil_topo").invalidate_all()


def _index_ligne_a_ligne(regards):
    """Ancienne implémentation (iterrows) — référence d'équivalence."""
    from src.domain.moteur_swmm.constants import _clean_node_id
    index = {}
    for _, r in regards.iterrows():
        nid = _clean_node_id(r.get("Code"), fallback=str(r.name))
        if nid:
            vals = {n: topo._col_val_profil(r, n)
                    for n in ("Profondeur", "COTETN", "COTTN", "COORDZ", "COTRAD")}
            terrain_val, terrain_src = None, "absent"
            for src in ("COTETN", "COTTN", "COORDZ"):
                if vals[src] is not None:
                    terrain_val, terrain_src = vals[src], src
                    break
            index[nid] = {
                "code": nid, "x": r.geometry.x if r.geometry else 0.0,
                "y": r.geometry.y if r.geometry else 0.0, "profondeur": vals["Profondeur"],
                "cotetn": terrain_val, "cotrad": vals["COTRAD"],
                "terrain_reel": terrain_val is not None, "terrain_source": terrain_src,
            }
    return index


def test_index_vectorise_identique_a_l_ancien(caches_vides):
    import geopandas as gpd
    regards = gpd.read_file(caches_vides, layer="regards")
    # Cas limites : cote nulle, négative, texte, manquante
    regards.loc[regards.index[0], "Profondeur"] = 0
    regards.loc[regards.index[1], "Profondeur"] = -2
    if "COTRAD" in regards.columns:
        regards["COTRAD"] = regards["COTRAD"].astype(object)
        regards.loc[regards.index[2], "COTRAD"] = "n/a"
    assert topo._index_regards_profil(regards) == _index_ligne_a_ligne(regards)


def test_graphe_du_profil_est_celui_du_cache_partage(caches_vides, monkeypatch):
    from src.domain import graphe_reseau
    appels = []
    vrai = graphe_reseau.construire_graphe
    monkeypatch.setattr(graphe_reseau, "construire_graphe",
                        lambda chemin=None: appels.append(chemin) or vrai(chemin))

    t = topo._charger_topo_pour_profil(caches_vides)
    assert t["G"] is clusters._get_graph(str(caches_vides))
    assert t["G"].number_of_nodes() > 0
    topo._charger_topo_pour_profil(caches_vides)
    assert len(appels) == 1, "le graphe ne doit être construit qu'une fois"


def test_index_seul_sans_graphe(caches_vides, monkeypatch):
    from src.domain import graphe_reseau
    monkeypatch.setattr(graphe_reseau, "construire_graphe",
                        lambda chemin=None: pytest.fail("graphe chargé inutilement"))
    t = topo._charger_topo_pour_profil(caches_vides, avec_graphe=False)
    assert t["G"] is None and t["node_index"]


def test_index_servi_par_le_cache_disque(caches_vides, monkeypatch):
    topo._charger_topo_pour_profil(caches_vides, avec_graphe=False)
    topo._PROFIL_TOPO_CACHE.clear()          # autre worker : mémoire vide
    monkeypatch.setattr(topo, "_lire_couches",
                        lambda *a: pytest.fail("GPKG relu malgré le cache disque"))
    assert topo._charger_topo_pour_profil(caches_vides, avec_graphe=False)["node_index"]


def test_index_construit_une_seule_fois_en_concurrence(caches_vides, monkeypatch):
    appels = []
    vrai = topo._lire_couches

    def _lent(*a):
        appels.append(1)
        return vrai(*a)

    monkeypatch.setattr(topo, "_lire_couches", _lent)
    fils = [threading.Thread(target=topo._charger_topo_pour_profil,
                             args=(caches_vides,), kwargs={"avec_graphe": False}) for _ in range(4)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert appels == [1]


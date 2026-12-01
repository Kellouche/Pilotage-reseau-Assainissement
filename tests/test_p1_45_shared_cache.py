"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-11-30
Objet : Tests LOT P1-45 — cache de second niveau partagé (disque pickle,
        clé sha256|chemin, taille bornée, invalidation).
================================================================================
"""

import api.core.shared_cache as sc
import networkx as nx
import pytest
from api.core.shared_cache import SharedCache, get_shared_cache


@pytest.fixture
def cache_tmp(tmp_path, monkeypatch):
    """SharedCache isolé dans tmp_path (pas de pollution data/)."""
    monkeypatch.setattr(sc, "_RACINE", tmp_path / "shared")
    sc._CACHE_INSTANCES.clear()
    yield
    sc._CACHE_INSTANCES.clear()


def test_put_get_roundtrip(cache_tmp):
    c = SharedCache("ns1")
    obj = {"a": [1, 2, 3], "g": nx.DiGraph([(1, 2)])}
    c.put("cle|test", obj)
    out = c.get("cle|test")
    assert out["a"] == [1, 2, 3]
    assert isinstance(out["g"], nx.DiGraph)


def test_get_absent_et_illisible(cache_tmp):
    c = SharedCache("ns2")
    assert c.get("inexistant") is None
    # Fichier corrompu → None (jamais d'exception)
    p = c._chemin("casse")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\x00\x01pas-un-pickle")
    assert c.get("casse") is None


def test_taille_bornee(cache_tmp):
    c = SharedCache("ns3", max_items=2)
    c.put("k1", {"v": 1})
    c.put("k2", {"v": 2})
    c.put("k3", {"v": 3})
    assert c.get("k1") is None   # évincé (le plus ancien)
    assert c.get("k2") is not None
    assert c.get("k3") is not None


def test_invalidate_all(cache_tmp):
    c = SharedCache("ns4")
    c.put("k1", 1)
    c.put("k2", 2)
    assert c.invalidate_all() == 2
    assert c.get("k1") is None
    assert c.get("k2") is None


def test_get_graph_partage_entres_workers(cache_tmp, tmp_path, monkeypatch):
    """CA P1-45 — un 2e 'worker' (cache mémoire vidé) sert le graphe
    depuis le disque partagé sans reconstruire."""
    import api.routes.clusters as clusters
    from src.domain import graphe_reseau

    gpkg = tmp_path / "faux.gpkg"
    gpkg.write_bytes(b"gpkg-content-v1")

    appels = {"n": 0}
    G_test = nx.DiGraph([(1, 2), (2, 3)])

    def _fake_construire(_path=None):
        appels["n"] += 1
        return G_test

    monkeypatch.setattr(graphe_reseau, "construire_graphe", _fake_construire)
    clusters._GRAPH_CACHES.clear()

    G1 = clusters._get_graph(str(gpkg))
    assert appels["n"] == 1
    assert G1 is G_test

    # Simule un autre worker : mémoire vide, disque partagé conservé
    clusters._GRAPH_CACHES.clear()
    G2 = clusters._get_graph(str(gpkg))
    assert appels["n"] == 1, "le graphe aurait dû être servi par le cache disque"
    assert isinstance(G2, nx.DiGraph)

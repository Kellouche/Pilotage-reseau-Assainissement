"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P3-31 — construction « single-flight » du graphe réseau et
        herméticité du cache disque partagé pendant les tests
================================================================================
"""

import threading
import time
from pathlib import Path

import networkx as nx

import api.core.shared_cache as shared_cache
import api.routes.clusters as clusters


def _gpkg_factice(tmp_path: Path, contenu: bytes = b"gpkg-factice") -> str:
    chemin = tmp_path / "reseau.gpkg"
    chemin.write_bytes(contenu)
    return str(chemin)


def test_appels_concurrents_ne_construisent_le_graphe_qu_une_fois(tmp_path, monkeypatch):
    """4 requêtes simultanées sur un graphe froid → une seule construction."""
    chemin = _gpkg_factice(tmp_path)
    appels = []

    def construire_lent(_chemin):
        appels.append(_chemin)
        time.sleep(0.3)  # simule les ≈16 s du réseau Ville
        G = nx.DiGraph()
        G.add_edge("A", "B")
        return G

    import src.domain.graphe_reseau as graphe_reseau
    monkeypatch.setattr(graphe_reseau, "construire_graphe", construire_lent)
    clusters._reset_graph_cache()

    resultats, erreurs = [], []

    def appeler():
        try:
            resultats.append(clusters._get_graph(chemin))
        except Exception as exc:  # pragma: no cover - diagnostic
            erreurs.append(exc)

    threads = [threading.Thread(target=appeler) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert not erreurs
    assert len(appels) == 1, f"graphe construit {len(appels)} fois"
    assert len(resultats) == 4
    assert all(G is resultats[0] for G in resultats)
    clusters._reset_graph_cache()


def test_echec_de_construction_n_empoisonne_pas_le_cache(tmp_path, monkeypatch):
    """Une construction en échec relâche le verrou : l'appel suivant réessaie."""
    chemin = _gpkg_factice(tmp_path, b"autre-gpkg")
    tentatives = []

    def construire_capricieux(_chemin):
        tentatives.append(1)
        if len(tentatives) == 1:
            raise RuntimeError("GPKG illisible")
        G = nx.DiGraph()
        G.add_node("N1")
        return G

    import src.domain.graphe_reseau as graphe_reseau
    monkeypatch.setattr(graphe_reseau, "construire_graphe", construire_capricieux)
    clusters._reset_graph_cache()

    try:
        clusters._get_graph(chemin)
        raise AssertionError("l'échec aurait dû remonter")
    except RuntimeError:
        pass
    G = clusters._get_graph(chemin)
    assert "N1" in G
    assert len(tentatives) == 2
    clusters._reset_graph_cache()


def test_cache_disque_des_tests_hors_du_dossier_data():
    """La suite ne doit jamais purger le vrai cache data/.shared_cache."""
    racine = Path(shared_cache._RACINE).resolve()
    assert racine != (Path("data") / ".shared_cache").resolve()
    cache = shared_cache.get_shared_cache("graphe_reseau")
    assert Path(cache._dir).resolve().is_relative_to(racine)

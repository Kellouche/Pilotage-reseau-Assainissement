"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : Tests P3-31 piste 3 — invalidation ciblée des caches graphe/clusters
        (par GPKG, par organisation) au lieu du vidage global, et borne LRU
        du cache mémoire des graphes.
================================================================================
"""

import uuid
from pathlib import Path

import api.routes.clusters as clusters
import networkx as nx
import pytest
from api.core.shared_cache import ESPACE_CACHE_GRAPHE, get_shared_cache
from api.main import app
from api.services.gpkg_versions import sha256_fichier
from api.services.invalidation_graphe_service import invalider_caches_gpkg
from config.settings import settings
from fastapi.testclient import TestClient


@pytest.fixture
def caches_vides():
    """Caches graphe/clusters vides avant et après chaque test."""
    clusters._reset_graph_cache()
    yield
    clusters._reset_graph_cache()


def _cle(chemin: Path) -> str:
    return f"{sha256_fichier(chemin)[:16]}|{chemin}"


def _gpkg(tmp_path: Path, nom: str, contenu: bytes) -> Path:
    p = tmp_path / nom
    p.write_bytes(contenu)
    return p


def _memoriser(cle: str, G) -> None:
    clusters._GRAPH_CACHES[cle] = G
    get_shared_cache(ESPACE_CACHE_GRAPHE, max_items=16).put(cle, G)


def test_contenu_inchange_conserve_contenu_modifie_evince(tmp_path, caches_vides):
    a = _gpkg(tmp_path, "a.gpkg", b"version-1")
    b = _gpkg(tmp_path, "b.gpkg", b"autre-reseau")
    cle_a_v1, cle_b = _cle(a), _cle(b)
    _memoriser(cle_a_v1, nx.DiGraph([(1, 2)]))
    _memoriser(cle_b, nx.DiGraph([(3, 4)]))

    # Contenu inchangé : rien n'est évincé (l'entrée reste valide).
    assert invalider_caches_gpkg([a])["graphes"] == 0
    assert cle_a_v1 in clusters._GRAPH_CACHES

    # Le fichier est réécrit : l'ancienne entrée est périmée, mémoire + disque.
    a.write_bytes(b"version-2")
    bilan = invalider_caches_gpkg([a])
    assert bilan == {"graphes": 1, "disque": 1, "clusters": 0}
    assert cle_a_v1 not in clusters._GRAPH_CACHES
    assert get_shared_cache(ESPACE_CACHE_GRAPHE).get(cle_a_v1) is None
    # L'autre GPKG n'est jamais touché.
    assert cle_b in clusters._GRAPH_CACHES
    assert get_shared_cache(ESPACE_CACHE_GRAPHE).get(cle_b) is not None


def test_fichier_disparu_evince(tmp_path, caches_vides):
    a = _gpkg(tmp_path, "a.gpkg", b"x")
    cle = _cle(a)
    _memoriser(cle, nx.DiGraph())
    a.unlink()
    assert invalider_caches_gpkg([a])["graphes"] == 1
    assert cle not in clusters._GRAPH_CACHES


def test_force_evince_aussi_entree_disque_hors_memoire(tmp_path, caches_vides):
    """Un autre worker a pu écrire l'entrée disque sans passer par ce processus."""
    a = _gpkg(tmp_path, "a.gpkg", b"x")
    cle = _cle(a)
    get_shared_cache(ESPACE_CACHE_GRAPHE, max_items=16).put(cle, nx.DiGraph())
    bilan = invalider_caches_gpkg([a], force=True)
    assert bilan["disque"] == 1
    assert get_shared_cache(ESPACE_CACHE_GRAPHE).get(cle) is None


def test_chemin_relatif_et_absolu_equivalents(tmp_path, caches_vides, monkeypatch):
    a = _gpkg(tmp_path, "a.gpkg", b"x")
    cle_abs = _cle(a)
    clusters._GRAPH_CACHES[cle_abs] = nx.DiGraph()
    monkeypatch.chdir(tmp_path)
    assert invalider_caches_gpkg(["a.gpkg"], force=True)["graphes"] == 1


def test_cache_clusters_snapshot_immuable_conserve(tmp_path, caches_vides, monkeypatch):
    snap_dir = tmp_path / "snap"
    snap_dir.mkdir()
    monkeypatch.setattr(settings, "gpkg_cache_dir", snap_dir)
    snapshot = _gpkg(snap_dir, "abc.gpkg", b"fige")
    mutable = _gpkg(tmp_path, "upload.gpkg", b"modifiable")
    clusters._CLUSTERS_CACHE.update({
        str(snapshot): {"r": 1},
        str(mutable): {"r": 2},
        f"{mutable}|ovr=deadbeef": {"r": 3},
        "default": {"r": 4},
    })

    assert invalider_caches_gpkg([snapshot, mutable])["clusters"] == 2
    assert set(clusters._CLUSTERS_CACHE) == {str(snapshot), "default"}

    # Reconstruction forcée : le snapshot est purgé lui aussi.
    assert invalider_caches_gpkg([snapshot], force=True)["clusters"] == 1
    assert set(clusters._CLUSTERS_CACHE) == {"default"}


def test_lru_borne_la_memoire(tmp_path, caches_vides, monkeypatch):
    from src.domain import graphe_reseau
    monkeypatch.setattr(settings, "graph_cache_max_memoire", 2)
    monkeypatch.setattr(graphe_reseau, "construire_graphe",
                        lambda chemin=None: nx.DiGraph(name=str(chemin)))
    g1, g2, g3 = (_gpkg(tmp_path, f"g{i}.gpkg", f"c{i}".encode()) for i in (1, 2, 3))

    clusters._get_graph(str(g1))
    clusters._get_graph(str(g2))
    clusters._get_graph(str(g1))          # g1 redevient le plus récent
    clusters._get_graph(str(g3))          # évince g2 (le moins récent)
    assert set(clusters._GRAPH_CACHES) == {_cle(g1), _cle(g3)}

    # Le graphe évincé de la mémoire est resservi depuis le disque partagé.
    appels = []
    monkeypatch.setattr(graphe_reseau, "construire_graphe",
                        lambda chemin=None: appels.append(chemin))
    assert clusters._get_graph(str(g2)).name == str(g2)
    assert appels == []


# ------------------------------------------------------------------ routes
def _compte(client: TestClient) -> dict:
    email = f"inval.{uuid.uuid4().hex[:10]}@example.com"
    reg = client.post("/api/v1/auth/register", json={
        "email": email, "password": "SecurePassword123!",
        "full_name": "Invalidation", "org_name": f"Org {email}",
        "plan_type": "pro"})
    assert reg.status_code == 201, reg.text
    ver = client.post("/api/v1/auth/verify-email",
                      json={"email": email, "code": reg.json()["dev_code"]})
    assert ver.status_code == 200, ver.text
    data = ver.json()
    token = data.get("access_token") or data.get("tokens", {}).get("access_token")
    return {"Authorization": f"Bearer {token}"}


def test_import_et_rebuild_n_evincent_pas_les_autres_organisations(tmp_path, caches_vides):
    """Le graphe d'une autre organisation survit aux imports, à la
    réinitialisation et à la reconstruction admin de l'organisation A."""
    client = TestClient(app)
    entetes_a = _compte(client)

    autre = _gpkg(tmp_path, "org_b.gpkg", b"reseau-de-l-organisation-b")
    cle_b, G_b = _cle(autre), nx.DiGraph([(1, 2)])
    _memoriser(cle_b, G_b)
    clusters._CLUSTERS_CACHE[str(autre)] = {"bassins": "B"}

    r = client.post("/api/v1/network/load-demo", headers=entetes_a)
    assert r.status_code == 200, r.text

    # Graphe de A en cache, puis reconstruction admin de A : il est évincé
    # (puis préchauffé à neuf), celui de B est intact.
    G_a_demo = clusters._get_graph(str(Path("data/demo_reseau.gpkg")))
    cles_a = [c for c in clusters._GRAPH_CACHES if c != cle_b]
    assert cles_a
    r = client.post("/api/v1/clusters/graph/rebuild", headers=entetes_a)
    assert r.status_code == 200, r.text
    for cle in cles_a:
        assert clusters._GRAPH_CACHES.get(cle) is not G_a_demo

    r = client.post("/api/v1/network/reset", headers=entetes_a)
    assert r.status_code == 200, r.text

    assert clusters._GRAPH_CACHES.get(cle_b) is G_b
    assert get_shared_cache(ESPACE_CACHE_GRAPHE).get(cle_b) is not None
    assert clusters._CLUSTERS_CACHE.get(str(autre)) == {"bassins": "B"}

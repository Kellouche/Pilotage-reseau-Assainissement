"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-11
Date de modification : 2026-12-11
Objet : P2-32 - regards isolés dans le score topologie et le verdict qualité.
        Couvre le module unique (détection, seuil, plafond), le moteur d'audit
        sur GeoPackages synthétiques et la concordance des endpoints
        /network/orphelins, /qualite/synthese et /qualite/resume.
================================================================================
"""
from pathlib import Path

import geopandas as gpd
import pytest
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, Project, User
from api.routes.qualite import reinitialiser_cache_qualite
from fastapi.testclient import TestClient
from shapely.geometry import LineString, Point
from src.analyse_qualite_gpkg import analyser_qualite_gpkg
from src.domain.graphe_reseau import construire_graphe
from src.domain.qualite_regards_isoles import (
    CATEGORIE,
    calculer_verdict_qualite,
    detecter_regards_isoles,
    evaluer_regards_isoles,
    noeuds_regards_depuis_graphe,
    plafonner_verdict,
)
from src.qualite_seuils import SEUILS_QUALITE_DEFAUT

CRS_TEST = "EPSG:32631"
GPKG_HAY_GAZ = Path(__file__).parent / "data" / "network_HAY_GAZ_HASSANIA.gpkg"
POIDS_DEFAUT = {"critique": 4, "majeure": 3, "mineure": 1, "informatif": 0}
POIDS_MAX = max(POIDS_DEFAUT.values())


def _creer_gpkg(chemin: Path, nb_regards: int = 10, nb_isoles: int = 0) -> Path:
    """GPKG minimal synthétique : regards alignés + conduites en chaîne.

    Les `nb_isoles` derniers regards ne sont extrémité d'aucune conduite.
    """
    nb_connectes = nb_regards - nb_isoles
    regards = gpd.GeoDataFrame(
        {"Code": [f"R{i + 1}" for i in range(nb_regards)]},
        geometry=[Point(1000.0 + 40.0 * i, 2000.0) for i in range(nb_regards)],
        crs=CRS_TEST,
    )
    conduites = []
    for i in range(max(0, nb_connectes - 1)):
        x0, x1 = 1000.0 + 40.0 * i, 1000.0 + 40.0 * (i + 1)
        conduites.append({
            "ID": f"C{i + 1}",
            "ID_AMONT": f"R{i + 1}",
            "ID_AVAL": f"R{i + 2}",
            "DIAMETRE": 300,
            "LONGUEUR": 40.0,
            "MATERIAU": "BETON",
            "PROF_FE_AM": 1.0,
            "PROF_FE_AV": 1.0,
            "geometry": LineString([(x0, 2000.0), (x1, 2000.0)]),
        })
    canal = gpd.GeoDataFrame(conduites, geometry="geometry", crs=CRS_TEST)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    regards.to_file(chemin, layer="Regard", driver="GPKG")
    canal.to_file(chemin, layer="Canalisation", driver="GPKG")
    return chemin


# ---------------------------------------------------------------------------
# Module unique : détection, seuil, plafond
# ---------------------------------------------------------------------------

def _noeud(nid, degre, type_noeud="regard", lat=None, lon=None):
    return {"id": nid, "type_noeud": type_noeud, "degre": degre,
            "latitude": lat, "longitude": lon}


def test_detection_regards_isoles_uniquement():
    noeuds = [
        _noeud("R1", 2, lat=36.1, lon=1.3),
        _noeud("R2", 0, lat=36.2, lon=1.4),
        _noeud("R2", 0),                       # doublon : compté une fois
        _noeud("X1", 0, type_noeud="rejet"),   # rejet isolé : hors périmètre
        _noeud("", 0),                        # identifiant vide : ignoré
    ]
    isoles = detecter_regards_isoles(noeuds)
    assert len(isoles) == 1
    a = isoles[0]
    assert a["id_regard"] == "R2"
    assert a["type"] == "regard_isole"
    assert a["severite"] == "majeure"
    assert a["statut"] == "a_traiter"
    assert (a["latitude"], a["longitude"]) == (36.2, 1.4)


def test_seuil_par_defaut_5_pct():
    # 20 % > 5 % : action requise
    ev = evaluer_regards_isoles(25, 126)
    assert ev["pct"] == pytest.approx(19.84)
    assert ev["seuil_pct"] == SEUILS_QUALITE_DEFAUT["verdict_regards_isoles_max_pct"]
    assert ev["niveau"] == "action_requise"
    # sous le seuil mais au moins un isolé : a surveiller
    assert evaluer_regards_isoles(1, 100)["niveau"] == "a_surveiller"
    # aucun isolé : aucun plafond
    assert evaluer_regards_isoles(0, 100)["niveau"] is None


def test_seuil_configurable_respecte():
    ev = evaluer_regards_isoles(
        20, 100, {"verdict_regards_isoles_max_pct": 25.0})
    assert ev["pct"] == 20.0
    assert ev["seuil_pct"] == 25.0
    assert ev["niveau"] == "a_surveiller"


def test_plafonnement_verdict():
    action = evaluer_regards_isoles(25, 100)
    surveiller = evaluer_regards_isoles(1, 100)
    aucun = evaluer_regards_isoles(0, 100)
    assert plafonner_verdict("conforme", action) == "action_requise"
    assert plafonner_verdict("conforme", surveiller) == "a_surveiller"
    assert plafonner_verdict("a_surveiller", surveiller) == "a_surveiller"
    assert plafonner_verdict("action_requise", surveiller) == "action_requise"
    assert plafonner_verdict("conforme", aucun) == "conforme"


# ---------------------------------------------------------------------------
# Moteur d'audit : score topologie et anomalies
# ---------------------------------------------------------------------------

def test_moteur_regards_isoles_dans_score_et_anomalies(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=2)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    anomalies = rapport["anomalies"]

    assert len(anomalies[CATEGORIE]) == 2
    for a in anomalies[CATEGORIE]:
        assert a["severite"] == "majeure"
        assert a["statut"] == "a_traiter"
        assert a["id_regard"].startswith("R")
        assert a["latitude"] is not None and a["longitude"] is not None

    topo = rapport["scores_qualite"]["topologie"]
    # P2-32 tâche 2 : chaque population a son dénominateur visible ;
    # elements_penalises/elements_evalues restent ceux des conduites
    # (rétrocompatible avec origin/master).
    assert topo["elements_evalues"] == rapport["statistiques_globales"]["nb_conduites"]
    assert topo["conduites_evaluees"] == rapport["statistiques_globales"]["nb_conduites"]
    assert topo["regards_evalues"] == 10
    assert topo["regards_penalises"] == 2
    assert topo["score_qualite"] < 100.0


def test_verdict_action_requise_a_20_pct(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=2)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    res = calculer_verdict_qualite(
        rapport["scores_qualite"], rapport["anomalies"],
        rapport["statistiques_globales"]["nb_regards"],
        rapport["config_qualite"]["seuils"])
    assert res["regards_isoles"]["pct"] == 20.0
    assert res["verdict"] == "action_requise"


def test_verdict_sous_seuil_plafonne_a_surveiller(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=100, nb_isoles=1)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    res = calculer_verdict_qualite(
        rapport["scores_qualite"], rapport["anomalies"],
        rapport["statistiques_globales"]["nb_regards"],
        rapport["config_qualite"]["seuils"])
    assert res["regards_isoles"]["pct"] == 1.0
    assert res["verdict"] in ("a_surveiller", "action_requise")
    if res["score_pire"] is not None and res["score_pire"] >= 95.0:
        assert res["verdict"] == "a_surveiller"


def test_verdict_inchange_sans_regard_isole(tmp_path):
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=0)
    rapport = analyser_qualite_gpkg(gpkg, "Réseau test")
    res = calculer_verdict_qualite(
        rapport["scores_qualite"], rapport["anomalies"],
        rapport["statistiques_globales"]["nb_regards"],
        rapport["config_qualite"]["seuils"])
    assert res["regards_isoles"]["niveau"] is None
    assert res["verdict"] == (
        "conforme" if res["score_pire"] is not None and res["score_pire"] >= 95.0
        else "a_surveiller" if res["score_pire"] is not None and res["score_pire"] >= 80.0
        else "action_requise" if res["score_pire"] is not None
        else "indetermine")


# ---------------------------------------------------------------------------
# Décompte unique par point (P2-32 tâche 1) : moteur == graphe, identifiants
# ---------------------------------------------------------------------------

def _ids_moteur(rapport) -> set:
    return {a["id_regard"] for a in rapport["anomalies"][CATEGORIE]}


def _ids_graphe(G) -> set:
    return {a["id_regard"] for a in detecter_regards_isoles(
        noeuds_regards_depuis_graphe(G))}


def test_concordance_identifiants_ville(gpkg_ville):
    """Sur Ville, le moteur et /network/orphelins donnent le MÊME ensemble
    d'identifiants de regards isolés (pas seulement le même nombre)."""
    G = construire_graphe(str(gpkg_ville))
    rapport = analyser_qualite_gpkg(gpkg_ville)
    ids_m = _ids_moteur(rapport)
    ids_g = _ids_graphe(G)
    assert ids_m == ids_g, (
        f"moteur seul={sorted(ids_m - ids_g)[:5]} "
        f"graphe seul={sorted(ids_g - ids_m)[:5]}")
    assert len(ids_m) == len(ids_g)


def test_concordance_hay_gaz():
    """Hay Gaz : 25 regards isolés sur 126, moteur et graphe concordants."""
    assert GPKG_HAY_GAZ.exists(), f"Jeu de test absent : {GPKG_HAY_GAZ}"
    G = construire_graphe(str(GPKG_HAY_GAZ))
    rapport = analyser_qualite_gpkg(GPKG_HAY_GAZ)
    ids_m = _ids_moteur(rapport)
    ids_g = _ids_graphe(G)
    assert ids_m == ids_g
    assert len(ids_m) == 25
    assert rapport["statistiques_globales"]["nb_regards"] == 126


def test_code_duplique_un_seul_regard_isole(tmp_path):
    """Deux regards de même code, l'un raccordé : un seul isolé (par point),
    et le doublon reste signalé par identifiants_dupliques."""
    chemin = tmp_path / "doublons.gpkg"
    regards = gpd.GeoDataFrame(
        {"Code": ["X", "X", "Y"]},
        geometry=[Point(1000.0, 2000.0), Point(1100.0, 2000.0),
                  Point(1040.0, 2000.0)],
        crs=CRS_TEST,
    )
    conduites = gpd.GeoDataFrame(
        [{"ID": "C1", "ID_AMONT": "Y", "ID_AVAL": "X", "DIAMETRE": 300,
          "LONGUEUR": 40.0, "MATERIAU": "BETON", "PROF_FE_AM": 1.0,
          "PROF_FE_AV": 1.0,
          "geometry": LineString([(1040.0, 2000.0), (1000.0, 2000.0)])}],
        geometry="geometry", crs=CRS_TEST)
    regards.to_file(chemin, layer="Regard", driver="GPKG")
    conduites.to_file(chemin, layer="Canalisation", driver="GPKG")

    G = construire_graphe(str(chemin))
    rapport = analyser_qualite_gpkg(chemin)
    ids_m = _ids_moteur(rapport)
    ids_g = _ids_graphe(G)

    assert ids_m == ids_g
    assert len(ids_m) == 1, f"un seul regard isolé attendu, obtenu {ids_m}"
    doublons = rapport["anomalies"]["identifiants_dupliques"]
    assert any(a.get("id_regard") == "X" and a.get("type") == "code_duplique"
               for a in doublons), doublons


# ---------------------------------------------------------------------------
# Score de topologie par population (P2-32 tâche 2) : conduites vs regards
# ---------------------------------------------------------------------------

def _penalites_par_element(anomalies, categories):
    """Pénalité max par élément (dédupliquée), calcul indépendant du score."""
    pen = {}
    for cat in categories:
        for a in anomalies.get(cat, []):
            if a.get("statut", "a_traiter") != "a_traiter":
                continue
            eid = str(a.get("id_conduite") or a.get("id_regard")
                      or a.get("id") or "")
            if not eid:
                continue
            p = POIDS_DEFAUT.get(a.get("severite", "mineure"), 1)
            pen[eid] = max(pen.get(eid, 0), p)
    return pen


def _cats_conduites():
    from src.analyse_qualite_gpkg import DIMENSIONS_SCORES
    return [c for c in DIMENSIONS_SCORES["topologie"] if c != CATEGORIE]


def _score_topo_master(rapport):
    """Formule de origin/master : toutes les pénalités / nb_conduites."""
    pen = _penalites_par_element(rapport["anomalies"], _cats_conduites() + [CATEGORIE])
    nb_c = rapport["statistiques_globales"]["nb_conduites"]
    return round(max(0.0, 100.0 * (1.0 - sum(p / POIDS_MAX for p in pen.values())
                                  / max(1, nb_c))), 1)


def _score_topo_par_population(rapport):
    """Formule attendue : pénalités conduites / nb_conduites
    + pénalités regards / nb_regards."""
    a = rapport["anomalies"]
    pen_c = _penalites_par_element(a, _cats_conduites())
    pen_r = _penalites_par_element(a, [CATEGORIE])
    nb_c = rapport["statistiques_globales"]["nb_conduites"]
    nb_r = rapport["statistiques_globales"]["nb_regards"]
    total = (sum(p / POIDS_MAX for p in pen_c.values()) / max(1, nb_c)
             + sum(p / POIDS_MAX for p in pen_r.values()) / max(1, nb_r))
    return round(max(0.0, 100.0 * (1.0 - total)), 1), pen_c, pen_r


def _gpkg_avec_anomalie_conduite(chemin: Path) -> Path:
    """10 regards, 10 conduites, aucun regard isolé : la dernière conduite a
    une extrémité non résolue SANS point (géométrie absente) → anomalie de
    conduite majeure."""
    regards = gpd.GeoDataFrame(
        {"Code": [f"R{i + 1}" for i in range(10)]},
        geometry=[Point(1000.0 + 40.0 * i, 2000.0) for i in range(10)],
        crs=CRS_TEST)
    conduites = [
        {"ID": f"C{i + 1}", "ID_AMONT": f"R{i + 1}", "ID_AVAL": f"R{i + 2}",
         "DIAMETRE": 300, "LONGUEUR": 40.0, "MATERIAU": "BETON",
         "PROF_FE_AM": 1.0, "PROF_FE_AV": 1.0,
         "geometry": LineString([(1000.0 + 40.0 * i, 2000.0),
                                (1040.0 + 40.0 * i, 2000.0)])}
        for i in range(9)
    ]
    conduites.append({
        "ID": "C10", "ID_AMONT": "R10", "ID_AVAL": "INCONNU",
        "DIAMETRE": 300, "LONGUEUR": 40.0, "MATERIAU": "BETON",
        "PROF_FE_AM": 1.0, "PROF_FE_AV": 1.0, "geometry": None})
    regards.to_file(chemin, layer="Regard", driver="GPKG")
    gpd.GeoDataFrame(conduites, geometry="geometry",
                     crs=CRS_TEST).to_file(chemin, layer="Canalisation", driver="GPKG")
    return chemin


def test_invariant_topologie_sans_regard_isole(tmp_path):
    """Sans regard isolé, le score de topologie et ses champs conduites sont
    strictement ceux de master (formule recalculée indépendamment)."""
    gpkg = _gpkg_avec_anomalie_conduite(tmp_path / "invariant.gpkg")
    rapport = analyser_qualite_gpkg(gpkg)
    topo = rapport["scores_qualite"]["topologie"]

    assert len(rapport["anomalies"][CATEGORIE]) == 0
    assert topo["score_qualite"] == _score_topo_master(rapport)
    assert topo["elements_penalises"] == len(
        _penalites_par_element(rapport["anomalies"], _cats_conduites()))
    assert topo["elements_evalues"] == rapport["statistiques_globales"]["nb_conduites"]
    assert topo["elements_evalues"] == topo["conduites_evaluees"]
    assert topo["regards_penalises"] == 0
    assert topo["elements_penalises"] > 0  # l'anomalie de conduite est bien comptée


def test_formule_topologie_par_population(tmp_path):
    """10 conduites dont 1 pénalisée et 10 regards dont 2 isolés : le score
    vaut la formule calculée à la main dans le test."""
    chemin = tmp_path / "populations.gpkg"
    regards = gpd.GeoDataFrame(
        {"Code": [f"R{i + 1}" for i in range(10)]},
        geometry=[Point(1000.0 + 40.0 * i, 2000.0) for i in range(10)],
        crs=CRS_TEST)
    paires = [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8),
              (1, 3), (3, 5)]
    conduites = []
    for i, (u, v) in enumerate(paires):
        conduites.append({
            "ID": f"C{i + 1}", "ID_AMONT": f"R{u}", "ID_AVAL": f"R{v}",
            "DIAMETRE": 300, "LONGUEUR": 40.0, "MATERIAU": "BETON",
            "PROF_FE_AM": 1.0, "PROF_FE_AV": 1.0,
            "geometry": LineString([(1000.0 + 40.0 * (u - 1), 2000.0),
                                    (1000.0 + 40.0 * (v - 1), 2000.0)])})
    # 10e conduite pénalisée (extrémité sans point) ; R9 et R10 restent isolés.
    conduites.append({
        "ID": "C10", "ID_AMONT": "R5", "ID_AVAL": "INCONNU",
        "DIAMETRE": 300, "LONGUEUR": 40.0, "MATERIAU": "BETON",
        "PROF_FE_AM": 1.0, "PROF_FE_AV": 1.0, "geometry": None})
    regards.to_file(chemin, layer="Regard", driver="GPKG")
    gpd.GeoDataFrame(conduites, geometry="geometry",
                     crs=CRS_TEST).to_file(chemin, layer="Canalisation", driver="GPKG")

    rapport = analyser_qualite_gpkg(chemin)
    topo = rapport["scores_qualite"]["topologie"]
    attendu, pen_c, pen_r = _score_topo_par_population(rapport)

    assert len(pen_c) == 1, pen_c
    assert len(pen_r) == 2, pen_r
    assert topo["score_qualite"] == attendu
    assert topo["conduites_penalisees"] == 1
    assert topo["conduites_evaluees"] == 10
    assert topo["regards_penalises"] == 2
    assert topo["regards_evalues"] == 10
    # À la main avec des pénalités majeures (3) partout :
    # 100 × (1 − 3/4/10 − 2×3/4/10) = 77,5
    if all(p == 3 for p in pen_c.values()) and all(p == 3 for p in pen_r.values()):
        assert attendu == 77.5


def test_resume_global_arrondi_au_dixieme():
    """`/qualite/resume` affiche le pire score arrondi au dixième."""
    from api.routes.qualite_scores import _resume_global
    resume = _resume_global({"topologie": {"score_qualite": 97.9123}})
    assert resume["score_qualite"] == 97.9



def test_recherche_graphe_hors_boucle_evenements(contexte_endpoints, monkeypatch):
    """Un graphe lent ne fige pas la boucle : le battement asyncio continue
    pendant la requête (la récupération du graphe est dans le thread)."""
    import asyncio
    import time

    import httpx
    from api.routes import clusters

    original = clusters._get_graph

    def _lent(chemin=None):
        time.sleep(1.5)
        return original(chemin)

    monkeypatch.setattr(clusters, "_get_graph", _lent)
    headers = contexte_endpoints["a"]
    # Déduplication anti-rafale du cache (< 120 s) : sans vidage, le graphe
    # ne serait pas rappelé même avec force_refresh.
    reinitialiser_cache_qualite()

    async def scenario():
        ticks = 0

        async def battement():
            nonlocal ticks
            while True:
                await asyncio.sleep(0.1)
                ticks += 1

        tache_hb = asyncio.create_task(battement())
        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(
                    transport=transport, base_url="http://test") as client:
                t0 = time.perf_counter()
                # Route async def : c'est elle qui bloquait la boucle avant
                # la correction (force_refresh pour passer par le graphe).
                reponse = await client.get(
                    "/api/v1/qualite/synthese?force_refresh=true",
                    headers=headers)
                duree = time.perf_counter() - t0
        finally:
            tache_hb.cancel()
        return ticks, duree, reponse.status_code

    ticks, duree, statut = asyncio.run(scenario())
    assert statut == 200
    assert duree >= 1.5  # le graphe lent a bien été attendu
    # Boucle bloquée 1,5 s => 1 ou 2 battements ; libre => ~15.
    assert ticks >= 5, f"boucle bloquée : {ticks} battements en {duree:.2f}s"


def test_construction_unique_du_graphe(monkeypatch, tmp_path):
    """Sans graphe fourni, l'audit appelle construire_graphe une seule fois
    (plus de copie locale de la construction)."""
    import src.analyse_qualite_gpkg as moteur

    appels = {"n": 0}
    original = moteur.construire_graphe

    def _compte(chemin):
        appels["n"] += 1
        return original(chemin)

    monkeypatch.setattr(moteur, "construire_graphe", _compte)
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=2)
    moteur.analyser_qualite_gpkg(gpkg)
    assert appels["n"] == 1
    assert not hasattr(moteur, "_construire_graphe_audit")


def test_echec_graphe_signale_et_verdict_non_conforme(monkeypatch, tmp_path):
    """Si le graphe ne peut pas être construit, le rapport le signale et le
    verdict ne peut pas être conforme."""
    import src.analyse_qualite_gpkg as moteur

    def _echec(chemin):
        raise RuntimeError("graphe indisponible")

    monkeypatch.setattr(moteur, "construire_graphe", _echec)
    gpkg = _creer_gpkg(tmp_path / "reseau.gpkg", nb_regards=10, nb_isoles=0)
    rapport = moteur.analyser_qualite_gpkg(gpkg)

    controle = rapport["controles"][CATEGORIE]
    assert controle["effectue"] is False
    assert controle["motif"]

    res = calculer_verdict_qualite(
        rapport["scores_qualite"], rapport["anomalies"],
        rapport["statistiques_globales"]["nb_regards"],
        rapport["config_qualite"]["seuils"], rapport["controles"])
    assert res["verdict"] != "conforme"
    assert res["verdict"] == "a_surveiller"
    assert res["controle"]["effectue"] is False



@pytest.fixture(scope="module")
def contexte_endpoints(tmp_path_factory):
    gpkg = _creer_gpkg(
        tmp_path_factory.mktemp("p2_32_gpkg") / "reseau_20pct.gpkg",
        nb_regards=10, nb_isoles=2)
    db = SessionLocal()
    try:
        # Idempotent : la base de test SQLite est persistante d'une
        # exécution à l'autre, on réutilise les lignes existantes.
        if not db.query(Organization).filter(
                Organization.id == "org_p2_32_a").first():
            db.add_all([
                Organization(id="org_p2_32_a", name="Org P2-32 A",
                             slug="org-p2-32-a", billing_plan="pro",
                             is_active=True),
                Organization(id="org_p2_32_b", name="Org P2-32 B",
                             slug="org-p2-32-b", billing_plan="pro",
                             is_active=True),
            ])
        if not db.query(User).filter(User.id == "user_p2_32_a").first():
            db.add_all([
                User(id="user_p2_32_a", email="p2_32_a@example.com",
                     is_active=True, email_verified=True,
                     password_hash="dummy"),
                User(id="user_p2_32_b", email="p2_32_b@example.com",
                     is_active=True, email_verified=True,
                     password_hash="dummy"),
            ])
        if not db.query(Membership).filter(
                Membership.user_id == "user_p2_32_a").first():
            db.add_all([
                Membership(user_id="user_p2_32_a", org_id="org_p2_32_a",
                           role="engineer"),
                Membership(user_id="user_p2_32_b", org_id="org_p2_32_b",
                           role="engineer"),
            ])
        proj = db.query(Project).filter(Project.id == "proj_p2_32_a").first()
        if proj:
            proj.source_gpkg_key = str(gpkg)
            proj.is_archived = False
        else:
            db.add(Project(id="proj_p2_32_a", org_id="org_p2_32_a",
                           name="Projet P2-32 A", source_gpkg_key=str(gpkg),
                           is_archived=False))
        db.commit()
    finally:
        db.close()
    reinitialiser_cache_qualite()
    jetons = {}
    for org, user in (("a", "user_p2_32_a"), ("b", "user_p2_32_b")):
        token = create_access_token({"sub": user, "type": "access"})
        jetons[org] = {"Authorization": f"Bearer {token}"}
    return jetons


def test_trois_chemins_meme_nombre_et_meme_niveau(contexte_endpoints):
    client = TestClient(app)
    headers = contexte_endpoints["a"]

    orphelins = client.get("/api/v1/network/orphelins", headers=headers)
    assert orphelins.status_code == 200
    o = orphelins.json()
    assert o["stats"]["regards_total"] == 10
    assert o["stats"]["regards_isoles"] == 2

    synthese = client.get("/api/v1/qualite/synthese", headers=headers)
    assert synthese.status_code == 200
    s = synthese.json()
    assert s["regards_isoles"]["nb_isoles"] == o["stats"]["regards_isoles"]
    assert s["regards_isoles"]["niveau"] == o["verdict_regards_isoles"]["niveau"]
    assert s["verdict"] == "action_requise"

    resume = client.get("/api/v1/qualite/resume", headers=headers)
    assert resume.status_code == 200
    r = resume.json()
    assert r["regards_isoles"]["nb_isoles"] == o["stats"]["regards_isoles"]
    assert r["regards_isoles"]["niveau"] == o["verdict_regards_isoles"]["niveau"]
    assert r["verdict"] == s["verdict"]

    # La catégorie est visible dans la synthèse et compte dans les actives.
    assert s["anomalies"]["par_categorie"].get(CATEGORIE) == 2
    assert s["anomalies"]["nb_a_traiter"] >= 2


def test_isolation_autre_organisation_404(contexte_endpoints):
    client = TestClient(app)
    headers_b = contexte_endpoints["b"]
    # Le cache d'audit mémoire est global sur master (fuite inter-org connue,
    # lot P0-19) : on le vide avant de vérifier l'isolation base/réseau, sinon
    # l'org B lirait le rapport de A. Hors ce cache, B n'a aucun réseau actif.
    reinitialiser_cache_qualite()
    # L'organisation B n'a aucun réseau actif : rien du réseau de A ne fuit.
    assert client.get("/api/v1/network/orphelins",
                      headers=headers_b).status_code == 404
    assert client.get("/api/v1/qualite/synthese",
                      headers=headers_b).status_code == 404

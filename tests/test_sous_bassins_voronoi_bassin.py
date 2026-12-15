"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : P2-43 option 2 — sous-bassins Voronoï d'un bassin : cellules du réseau
        complet découpées par l'enveloppe urbaine du bassin. Enveloppe extraite
        sans changement, génération partielle identique, règles de découpe,
        carte = simulation = INP, propriétés géométriques sur jeux réels et
        paramètres de la route /network/subcatchments.
================================================================================
"""
import uuid
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union
from src.domain.hydrologie import GenerateurHydrologie, enveloppe_urbaine
from src.domain.moteur_swmm import MoteurSWMM
from src.domain.moteur_swmm.sous_bassins_gpkg import SOURCE_VORONOI
from src.domain.moteur_swmm.sous_bassins_voronoi_bassin import decouper_par_enveloppe

DONNEES = Path(__file__).parent / "data"
GPKG_HAY_GAZ = DONNEES / "network_HAY_GAZ_HASSANIA.gpkg"
GPKG_VILLE = DONNEES / "network_Assainissement_Ville.gpkg"
CRS = "EPSG:32631"


def _gpkg_sans_sous_bassins(tmp_path: Path) -> Path:
    """Jeu HAY_GAZ réduit au réseau (cas B : pas de couche 'sous_bassins')."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")
    dest = tmp_path / "reseau.gpkg"
    for couche in ("canalisations", "regards", "rejets"):
        gpd.read_file(GPKG_HAY_GAZ, layer=couche).to_file(dest, layer=couche, driver="GPKG")
    return dest


def _sous_bassins_inp(contenu: str) -> dict:
    """{sous-bassin: surface_ha} lus dans [SUBCATCHMENTS]."""
    res, section = {}, None
    for ligne in contenu.splitlines():
        s = ligne.strip()
        if s.startswith("["):
            section = s.upper()
            continue
        if section == "[SUBCATCHMENTS]" and s and not s.startswith(";"):
            res[s.split()[0]] = float(s.split()[3])
    return res


def _polygones_inp(contenu: str) -> dict:
    """{sous-bassin: Polygon} reconstruits depuis [POLYGONS]."""
    coords, section = {}, None
    for ligne in contenu.splitlines():
        s = ligne.strip()
        if s.startswith("["):
            section = s.upper()
            continue
        if section == "[POLYGONS]" and s and not s.startswith(";"):
            p = s.split()
            coords.setdefault(p[0], []).append((float(p[1]), float(p[2])))
    return {k: Polygon(v) for k, v in coords.items()}


# ---------------------------------------------------------------------------
# Enveloppe urbaine extraite et génération partielle
# ---------------------------------------------------------------------------

def test_enveloppe_urbaine_comble_les_vides():
    """Boucle de conduites autour d'un îlot : le vide intérieur est comblé."""
    boucle = gpd.GeoDataFrame(geometry=[LineString([(0, 0), (300, 0), (300, 300), (0, 300), (0, 0)])])
    env = enveloppe_urbaine([Point(0, 0), Point(1000, 1000)], boucle, 35.0)
    assert isinstance(env, MultiPolygon)  # regard isolé : partie distincte conservée
    assert all(len(p.interiors) == 0 for p in env.geoms)
    assert env.covers(Point(150, 150))  # îlot intérieur comblé
    assert enveloppe_urbaine([], None, 35.0) is None


def test_generation_partielle_identique_a_la_generation_complete():
    """Cellules retenues identiques ; identifiants dédoublonnés sur tout le réseau."""
    points = [Point(x * 40.0, y * 40.0) for x in range(6) for y in range(5)]
    codes = [f"R{i}" for i in range(len(points))]
    codes[7] = codes[3]  # doublon : SB_R3 puis SB_R3_2
    regards = gpd.GeoDataFrame({"Code": codes}, geometry=points, crs=CRS)
    gh = GenerateurHydrologie()
    complet = gh.generer_sous_bassins(regards, gpd.GeoDataFrame())
    retenus = {"R3", "R12", "R20"}
    partiel = gh.generer_sous_bassins(regards, gpd.GeoDataFrame(), exutoires_retenus=retenus)
    attendu = complet[complet["outlet"].isin(retenus)].set_index("subcatchment_id")
    obtenu = partiel.set_index("subcatchment_id")
    assert sorted(obtenu.index) == sorted(attendu.index) == ["SB_R12", "SB_R20", "SB_R3", "SB_R3_2"]
    for sid in obtenu.index:
        assert obtenu.loc[sid, "area_m2"] == attendu.loc[sid, "area_m2"]
        assert obtenu.loc[sid, "geometry"].equals_exact(attendu.loc[sid, "geometry"], 0.0)


# ---------------------------------------------------------------------------
# Règles de découpe
# ---------------------------------------------------------------------------

def _cellules(geoms, sorties):
    aires = [round(g.area, 2) for g in geoms]
    return gpd.GeoDataFrame({
        "subcatchment_id": [f"SB_{s}" for s in sorties], "outlet": sorties,
        "area_m2": aires, "area_ha": [max(round(a / 1e4, 4), 0.0001) for a in aires],
        "width_m": [0.0] * len(geoms)}, geometry=geoms, crs=CRS)


def test_decoupe_cellule_couverte_inchangee_et_partielle_recalculee():
    env = box(0, 0, 100, 100)
    sb = _cellules([box(10, 10, 50, 50), box(80, 0, 140, 100)], ["A", "B"])
    res, stats = decouper_par_enveloppe(sb, env, {"A": Point(20, 20), "B": Point(90, 50)},
                                        GenerateurHydrologie())
    assert stats["decoupees"] == 1 and stats["multi_parties"] == 0 and stats["vides"] == 0
    assert res.iloc[0]["width_m"] == 0.0  # cellule couverte : intacte
    assert res.iloc[1]["area_m2"] == 2000.0 and res.iloc[1]["area_ha"] == 0.2
    assert res.iloc[1]["width_m"] == pytest.approx(44.72, abs=0.01)  # √2000
    assert res.geometry.iloc[1].equals(box(80, 0, 100, 100))


def test_decoupe_multi_parties_garde_la_partie_du_regard():
    env = unary_union([box(0, 0, 100, 100), box(200, 0, 260, 100)])
    sb = _cellules([box(50, 0, 250, 100)], ["A"])
    res, stats = decouper_par_enveloppe(sb, env, {"A": Point(60, 50)}, GenerateurHydrologie(largeur_m=12.0))
    assert stats["multi_parties"] == 1
    assert stats["surface_ecartee_m2"] == pytest.approx(5000.0)
    assert res.geometry.iloc[0].equals(box(50, 0, 100, 100))
    assert res.iloc[0]["width_m"] == 12.0  # largeur imposée par la config


def test_decoupe_cellule_hors_enveloppe_disque_de_5_m():
    sb = _cellules([box(500, 500, 600, 600)], ["A"])
    res, stats = decouper_par_enveloppe(sb, box(0, 0, 100, 100), {"A": Point(550, 550)},
                                        GenerateurHydrologie())
    assert stats["vides"] == 1
    assert res.geometry.iloc[0].area == pytest.approx(78.5, abs=0.5)


# ---------------------------------------------------------------------------
# Jeux réels : carte = simulation = INP ; propriétés géométriques
# ---------------------------------------------------------------------------

def test_bassin_carte_egale_simulation_et_inp(tmp_path):
    """OUT_55 (HAY_GAZ sans couche) : mêmes cellules, surfaces et contours partout."""
    from api.services.sous_bassins_carte_service import sous_bassins_bassin_carte
    gpkg = _gpkg_sans_sous_bassins(tmp_path)
    contenu, meta = MoteurSWMM().assembler_modele_inp(
        gpkg_path=gpkg, cluster_id="OUT_55", pente_moyenne_pct=1.0)
    carte = sous_bassins_bassin_carte(gpkg, "OUT_55", 35.0)
    regards = gpd.read_file(gpkg, layer="regards")
    cellules = gpd.GeoDataFrame.from_features(carte["features"], crs="EPSG:4326").to_crs(regards.crs)
    cellules = cellules.set_index("subcatchment_id")
    surfaces_inp, contours_inp = _sous_bassins_inp(contenu), _polygones_inp(contenu)

    assert carte["subcatchments_source"] == meta["subcatchments_source"] == SOURCE_VORONOI
    assert set(cellules.index) == set(surfaces_inp)
    assert meta["total_area_ha"] == pytest.approx(29.78, abs=0.05)
    assert carte["total_area_ha"] == pytest.approx(meta["total_area_ha"], abs=0.01)
    assert meta["surface_urbaine_ha"] == pytest.approx(meta["total_area_ha"], abs=0.01)
    for sid, aire in surfaces_inp.items():
        assert cellules.loc[sid, "area_ha"] == pytest.approx(aire, abs=1e-4), sid
        assert cellules.loc[sid, "geometry"].symmetric_difference(contours_inp[sid]).area < 1.0, sid


def test_bassin_92_sans_chevauchement_ni_vide():
    """Bassin 92 : partition propre, perte limitée aux parties détachées signalées."""
    if not GPKG_VILLE.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_VILLE}")
    from api.services.sous_bassins_carte_service import sous_bassins_bassin_carte
    carte = sous_bassins_bassin_carte(GPKG_VILLE, "92", 35.0)
    cellules = gpd.GeoDataFrame.from_features(carte["features"], crs="EPSG:4326").to_crs(CRS)
    somme = float(cellules.area.sum())
    union = float(unary_union(list(cellules.geometry)).area)

    assert carte["subcatchments_count"] == 362
    assert carte["total_area_ha"] == pytest.approx(74.72, abs=0.05)
    assert cellules.is_valid.all() and not cellules.is_empty.any()
    assert set(cellules.geom_type) == {"Polygon"}
    assert (somme - union) / 1e4 < 0.01  # aucun chevauchement
    assert any("0.09 ha détachés" in a for a in carte["subcatchments_warnings"])


# ---------------------------------------------------------------------------
# Route /network/subcatchments?cluster_id=
# ---------------------------------------------------------------------------

@pytest.fixture
def client_demo():
    from api.main import app
    from fastapi.testclient import TestClient
    client = TestClient(app)
    email = f"sb.bassin.{uuid.uuid4().hex[:12]}@example.com"
    reg = client.post("/api/v1/auth/register", json={
        "email": email, "password": "SecurePassword123!", "full_name": "Testeur Bassin",
        "org_name": f"Labo Bassin {email[9:17]}", "plan_type": "pro"})
    assert reg.status_code == 201
    ver = client.post("/api/v1/auth/verify-email", json={"email": email, "code": reg.json()["dev_code"]})
    data = ver.json()
    token = data.get("access_token") or data.get("tokens", {}).get("access_token")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/network/load-demo", headers=headers).status_code == 200
    return client, headers


def test_route_bassin_transmet_les_parametres_de_simulation(client_demo, monkeypatch):
    import api.services.sous_bassins_carte_service as service
    client, headers = client_demo
    appels, options = [], []
    monkeypatch.setattr(service, "sous_bassins_bassin_carte",
                        lambda *a, **k: appels.append(a) or options.append(k)
                        or {"type": "FeatureCollection", "features": []})

    r = client.get("/api/v1/network/subcatchments?cluster_id=7", headers=headers)
    assert r.status_code == 200
    _, cid, tampon, _, valider = appels[-1]
    assert (cid, tampon, valider) == ("7", 35.0, True)  # défauts de /simulations/run
    # P2-44 M5a : le jeu démo (producteur à noms fixes) a une configuration
    # `valide`, transmise à la carte comme à la simulation.
    assert options[-1]["couches"].nom("regards")

    r = client.get("/api/v1/network/subcatchments?cluster_id=7&buffer_m=45&valider_raccordement=false",
                   headers=headers)
    assert r.status_code == 200
    assert appels[-1][2:] == (45.0, None, False)

    r = client.get("/api/v1/network/subcatchments?bassin_ref=bassin_inexistant_zz", headers=headers)
    assert r.status_code == 404 and r.json()["detail"] == "Ressource introuvable"
    assert client.get("/api/v1/network/subcatchments?cluster_id=7&buffer_m=-1",
                      headers=headers).status_code == 422


def test_route_bassin_sans_reseau_reste_vide():
    """Sans réseau chargé, la vue bassin ne génère rien (même réponse que la vue globale)."""
    from api.main import app
    from fastapi.testclient import TestClient
    client = TestClient(app)
    email = f"sb.vide.{uuid.uuid4().hex[:12]}@example.com"
    reg = client.post("/api/v1/auth/register", json={
        "email": email, "password": "SecurePassword123!", "full_name": "Testeur Vide",
        "org_name": f"Labo Vide {email[7:15]}", "plan_type": "pro"})
    ver = client.post("/api/v1/auth/verify-email", json={"email": email, "code": reg.json()["dev_code"]})
    data = ver.json()
    token = data.get("access_token") or data.get("tokens", {}).get("access_token")
    r = client.get("/api/v1/network/subcatchments?cluster_id=7",
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json()["subcatchments_count"] == 0

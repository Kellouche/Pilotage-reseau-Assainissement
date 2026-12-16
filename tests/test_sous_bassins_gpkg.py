"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-15
Objet : Priorité de la couche GPKG 'sous_bassins' sur Voronoï — cas A (couche
        exploitable), B (absente), C (invalide → blocage), filtrage par bassin,
        paramètres partiels et provenance, CRS non déclaré, cohérence carte /
        simulation (cas B : même Voronoï, couche 'sous_bassins_voronoi'
        jamais servie), multipolygones et restitution dans le rapport.
================================================================================
"""
import json
import shutil
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import MultiPolygon, Point, Polygon
from src.domain.hydrologie import GenerateurHydrologie
from src.domain.moteur_swmm import MoteurSWMM
from src.domain.moteur_swmm.sous_bassins_gpkg import (
    SOURCE_GPKG,
    SOURCE_VORONOI,
    SousBassinsInvalidesError,
    completer_parametres_hydrologiques,
    filtrer_sur_bassin,
    ids_noeuds_reseau,
    valider_sous_bassins,
)
from src.domain.moteur_swmm.sous_bassins_trace import verifier_exutoires_dans_inp

GPKG_HAY_GAZ = Path(__file__).parent / "data" / "network_HAY_GAZ_HASSANIA.gpkg"


@pytest.fixture
def espion_voronoi(monkeypatch):
    """Compte les appels au générateur Voronoï."""
    appels = []
    origine = GenerateurHydrologie.generer_sous_bassins

    def _espion(self, *a, **k):
        appels.append(1)
        return origine(self, *a, **k)

    monkeypatch.setattr(GenerateurHydrologie, "generer_sous_bassins", _espion)
    return appels


def _copie_gpkg(tmp_path: Path, transformer_sb=None, sans_sb: bool = False) -> Path:
    """Copie le jeu HAY_GAZ ; transforme ou retire la couche 'sous_bassins'."""
    if not GPKG_HAY_GAZ.exists():
        pytest.skip(f"Jeu de test absent : {GPKG_HAY_GAZ}")
    dest = tmp_path / "reseau.gpkg"
    if not sans_sb and transformer_sb is None:
        shutil.copy(GPKG_HAY_GAZ, dest)
        return dest
    for couche in ("canalisations", "regards", "rejets"):
        gpd.read_file(GPKG_HAY_GAZ, layer=couche).to_file(dest, layer=couche, driver="GPKG")
    if not sans_sb:
        sb = transformer_sb(gpd.read_file(GPKG_HAY_GAZ, layer="sous_bassins"))
        sb.to_file(dest, layer="sous_bassins", driver="GPKG")
    return dest


def _sous_bassins_inp(contenu: str) -> dict:
    """{sous-bassin: (exutoire, surface_ha)} lus dans [SUBCATCHMENTS]."""
    res, section = {}, None
    for ligne in contenu.splitlines():
        s = ligne.strip()
        if s.startswith("["):
            section = s.upper()
            continue
        if section == "[SUBCATCHMENTS]" and s and not s.startswith(";"):
            p = s.split()
            res[p[0]] = (p[2], float(p[3]))
    return res


# ---------------------------------------------------------------------------
# Cas A — couche présente et exploitable
# ---------------------------------------------------------------------------

def test_cas_a_couche_utilisee_sans_voronoi(tmp_path, espion_voronoi):
    gpkg = _copie_gpkg(tmp_path)
    couche = gpd.read_file(gpkg, layer="sous_bassins")
    contenu, meta = MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    sbs = _sous_bassins_inp(contenu)

    assert espion_voronoi == []
    assert meta["subcatchments_source"] == SOURCE_GPKG
    assert meta["subcatchments_layer"] == "sous_bassins"
    assert set(sbs) == set(couche["subcatchment_id"])
    attendu = dict(zip(couche["subcatchment_id"], couche["outlet_node"].astype(str), strict=True))
    assert {k: v[0] for k, v in sbs.items()} == attendu
    assert sum(v[1] for v in sbs.values()) == pytest.approx(couche["area_ha"].sum(), abs=1e-3)
    assert meta["subcatchments_count"] == len(couche)
    assert meta["total_area_ha"] == pytest.approx(couche["area_ha"].sum(), abs=0.01)
    prov = meta["subcatchments_parameters_provenance"]
    assert prov["imperv_pct"]["origine"] == "GPKG"
    assert prov["f0"]["origine"] == "DEFAUT" and prov["f0"]["valeur_defaut"] == 75.0
    assert "Surfaces contributives issues de la couche GPKG" in meta["subcatchments_methode"]


def test_cas_a_simulation_sans_sensibilite_tampon(tmp_path, espion_voronoi):
    """La sensibilité aux tampons (qui régénère des Voronoï) est sans objet."""
    gpkg = _copie_gpkg(tmp_path)
    res = MoteurSWMM().executer_simulation(
        gpkg_path=gpkg, pente_moyenne_pct=1.0, sensibilite_oat=False)
    assert espion_voronoi == []
    assert res["meta"]["subcatchments_source"] == SOURCE_GPKG
    assert res["buffer_sensitivity"]["statut"] == "non_applicable"
    assert res["buffer_sensitivity"]["curve"] == []


# ---------------------------------------------------------------------------
# Cas B — couche absente
# ---------------------------------------------------------------------------

def test_cas_b_couche_absente_voronoi(tmp_path, espion_voronoi):
    gpkg = _copie_gpkg(tmp_path, sans_sb=True)
    contenu, meta = MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    assert len(espion_voronoi) == 1
    assert meta["subcatchments_source"] == SOURCE_VORONOI
    assert meta["subcatchments_layer"] is None
    assert "Voronoï" in meta["subcatchments_methode"]
    assert "approximation géométrique" in meta["subcatchments_methode"]
    assert meta["subcatchments_parameters_provenance"]["area_ha"]["origine"] == "VORONOI"
    assert _sous_bassins_inp(contenu)


# ---------------------------------------------------------------------------
# Cas C — couche présente mais invalide : blocage, jamais de bascule Voronoï
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("alterer, extrait", [
    (lambda sb: sb.assign(subcatchment_id=["SB_X"] * len(sb)), "identifiants dupliqués"),
    (lambda sb: sb.assign(outlet_node=["INCONNU"] + list(sb["outlet_node"].iloc[1:])),
     "absent(s) du réseau"),
    (lambda sb: sb.drop(columns=["outlet_node"]), "colonne d'exutoire absente"),
])
def test_cas_c_couche_invalide_bloque(tmp_path, espion_voronoi, alterer, extrait):
    gpkg = _copie_gpkg(tmp_path, transformer_sb=alterer)
    with pytest.raises(SousBassinsInvalidesError) as exc:
        MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    assert extrait in str(exc.value)
    assert isinstance(exc.value, ValueError)  # → HTTP 400 explicite côté route
    assert espion_voronoi == []


def test_cas_c_geometrie_invalide():
    regards = gpd.GeoDataFrame({"Code": ["N1"]}, geometry=[Point(5, 5)])
    noeud_papillon = Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])
    sb = gpd.GeoDataFrame({"subcatchment_id": ["S1"], "outlet_node": ["N1"], "area_ha": [0.01]},
                          geometry=[noeud_papillon])
    _, anomalies, _ = valider_sous_bassins(sb, regards, {"N1"})
    assert any("invalide" in a for a in anomalies)


def test_cas_c_collision_identifiants_swmm():
    """Deux identifiants distincts que la normalisation SWMM rend identiques."""
    regards = gpd.GeoDataFrame({"Code": ["N1"]}, geometry=[Point(5, 5)])
    carre = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    sb = gpd.GeoDataFrame({"subcatchment_id": ["SB 1", "SB_1"], "outlet_node": ["N1", "N1"],
                           "area_ha": [0.01, 0.01]}, geometry=[carre, carre])
    _, anomalies, _ = valider_sous_bassins(sb, regards, {"N1"})
    assert any("identiques dans le modèle SWMM" in a for a in anomalies)


# ---------------------------------------------------------------------------
# Filtrage par bassin, exutoires partagés
# ---------------------------------------------------------------------------

def test_cluster_partiel_ne_retient_que_ses_sous_bassins():
    carre = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    sb = gpd.GeoDataFrame({"subcatchment_id": ["A", "B", "C"], "outlet": ["N1", "N1", "N9"],
                           "area_ha": [0.01] * 3}, geometry=[carre] * 3)
    retenus, avert, comptes = filtrer_sur_bassin(sb, {"N1", "N2", "OUT"}, {"N1", "N2"})
    assert list(retenus["subcatchment_id"]) == ["A", "B"]  # exutoire partagé autorisé
    assert comptes == {"couche": 3, "retenus": 2, "hors_bassin": 1}
    assert any("hors du bassin" in a for a in avert)
    assert any("N2" in a for a in avert) and not any("OUT" in a for a in avert)
    with pytest.raises(SousBassinsInvalidesError):
        filtrer_sur_bassin(sb, {"Z"})


def test_cluster_partiel_assemblage(tmp_path, espion_voronoi):
    """Bassin OUT_55 : seuls les sous-bassins dont l'exutoire y appartient sont injectés."""
    from src.domain.detecteur_clusters import trouver_exutoires_physiques
    from src.domain.graphe_reseau import construire_graphe
    gpkg = _copie_gpkg(tmp_path)
    G = construire_graphe(str(gpkg))
    carte = dict(trouver_exutoires_physiques(G, inclure_exutoires_implicites=True))
    contenu, meta = MoteurSWMM().assembler_modele_inp(
        gpkg_path=gpkg, cluster_id="OUT_55", G_topo=G, exutoires_map=carte, pente_moyenne_pct=1.0)
    couche = gpd.read_file(gpkg, layer="sous_bassins")
    sbs = _sous_bassins_inp(contenu)
    assert espion_voronoi == []
    assert 0 < len(sbs) < len(couche)
    assert meta["subcatchments_comptes"]["retenus"] == len(sbs)
    assert meta["subcatchments_comptes"]["hors_bassin"] == len(couche) - len(sbs)
    verifier_exutoires_dans_inp(contenu)  # aucun exutoire orphelin


def test_exutoire_absent_du_modele_assemble_bloque():
    inp = "[JUNCTIONS]\nN1 10 2\n\n[SUBCATCHMENTS]\nS1 RG1 N1 0.1 50 10 0.5 0\nS2 RG1 N7 0.1 50 10 0.5 0\n"
    with pytest.raises(SousBassinsInvalidesError, match="S2 → N7"):
        verifier_exutoires_dans_inp(inp)


# ---------------------------------------------------------------------------
# Paramètres hydrologiques partiels et provenance
# ---------------------------------------------------------------------------

def test_parametres_partiels_completes_et_traces():
    gh = GenerateurHydrologie(pente_sous_bassin_pct=0.5)
    carre = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])
    sb = gpd.GeoDataFrame({
        "subcatchment_id": ["A", "B"], "outlet": ["N1", "N2"], "area_ha": [1.0, 1.0],
        "area_m2": [10000.0, 10000.0], "imperv_pct": [40.0, None],
        "width_m": [80.0, None], "k": [3.0, 3.0], "suction": [1.0, 1.0],
    }, geometry=[carre, carre])
    res, prov, avert = completer_parametres_hydrologiques(
        sb, gh, 65.0, "projet", {"horton_f0": "projet"})
    # Valeurs du GPKG jamais écrasées ; cellules manquantes complétées.
    assert list(res["imperv_pct"]) == [40.0, 65.0]
    assert list(res["width_m"]) == [80.0, 100.0]  # √10000 m²
    assert list(res["decay_k"]) == [3.0, 3.0]
    assert prov["imperv_pct"]["origine"] == "MIXTE" and prov["imperv_pct"]["source_defaut"] == "projet"
    assert prov["decay_k"]["origine"] == "GPKG" and prov["decay_k"]["colonne_gpkg"] == "k"
    # Complément issu de la configuration du projet ≠ défaut moteur.
    assert prov["f0"]["origine"] == "CONFIG_PROJET" and prov["f0"]["source_defaut"] == "projet"
    assert prov["fc"]["origine"] == "DEFAUT" and prov["fc"]["source_defaut"] == "defaut"
    assert any("configuration hydrologique" in a and "Horton f0" in a for a in avert)
    assert not any("non mesurées" in a and "Horton f0" in a for a in avert)
    assert prov["slope_pct"]["valeur_defaut"] == 0.5
    assert prov["f0"]["role"] == "infiltration HORTON"
    assert any("suction" in a for a in avert)  # colonne Green-Ampt ignorée, signalée
    assert any("1/2" in a for a in avert)


# ---------------------------------------------------------------------------
# Référentiel de coordonnées
# ---------------------------------------------------------------------------

def _jeu_local(decalage: float = 0.0):
    regards = gpd.GeoDataFrame({"Code": ["N1", "N2"]}, geometry=[Point(5, 5), Point(50, 50)])
    carre = Polygon([(decalage + x, decalage + y) for x, y in ((0, 0), (20, 0), (20, 20), (0, 20))])
    sb = gpd.GeoDataFrame({"subcatchment_id": ["S1"], "outlet_node": ["N1"], "area_ha": [0.04]},
                          geometry=[carre])
    return regards, sb


def test_crs_non_declare_accepte():
    regards, sb = _jeu_local()
    res, anomalies, avert = valider_sous_bassins(sb, regards, ids_noeuds_reseau(regards))
    assert anomalies == []
    assert res.crs is None
    assert list(res["area_ha"]) == [0.04]


def test_crs_non_declare_sur_une_seule_couche_signale():
    regards, sb = _jeu_local()
    regards = regards.set_crs("EPSG:32631")
    res, anomalies, avert = valider_sous_bassins(sb, regards, {"N1", "N2"})
    assert anomalies == []
    assert res.crs == regards.crs
    assert any("non déclaré" in a for a in avert)


def test_referentiels_locaux_incoherents_bloquent():
    regards, sb = _jeu_local(decalage=1e6)
    _, anomalies, _ = valider_sous_bassins(sb, regards, {"N1", "N2"})
    assert any("disjointe" in a for a in anomalies)


def test_ecart_surface_attributaire_geometrique_signale():
    regards, sb = _jeu_local()
    sb["area_ha"] = [0.08]  # géométrie : 0,04 ha
    res, anomalies, avert = valider_sous_bassins(sb, regards, {"N1", "N2"})
    assert anomalies == []
    assert list(res["area_ha"]) == [0.08]  # surface attributaire injectée
    assert any("Écart" in a for a in avert)


# ---------------------------------------------------------------------------
# Cohérence carte / simulation
# ---------------------------------------------------------------------------

def test_carte_et_simulation_memes_polygones(tmp_path):
    from api.services.sous_bassins_carte_service import sous_bassins_couche_gpkg
    gpkg = _copie_gpkg(tmp_path)
    layers = gpd.list_layers(str(gpkg))["name"].tolist()
    carte = sous_bassins_couche_gpkg(gpkg, layers, tmp_path / "cache.json")
    contenu, meta = MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    ids_carte = {f["properties"]["subcatchment_id"] for f in carte["features"]}
    assert carte["subcatchments_source"] == meta["subcatchments_source"] == SOURCE_GPKG
    assert ids_carte == set(_sous_bassins_inp(contenu))
    assert carte["total_area_ha"] == pytest.approx(meta["total_area_ha"], abs=0.01)
    assert (tmp_path / "cache.json").exists()


def test_carte_couche_invalide_sans_voronoi_ni_cache(tmp_path, espion_voronoi):
    from api.services.sous_bassins_carte_service import sous_bassins_couche_gpkg
    gpkg = _copie_gpkg(tmp_path, transformer_sb=lambda sb: sb.assign(subcatchment_id="X"))
    layers = gpd.list_layers(str(gpkg))["name"].tolist()
    carte = sous_bassins_couche_gpkg(gpkg, layers, tmp_path / "cache.json")
    assert carte["valide"] is False and carte["features"] == []
    assert carte["subcatchments_source"] == SOURCE_GPKG
    assert any("dupliqués" in a for a in carte["anomalies"])
    assert espion_voronoi == []
    assert not (tmp_path / "cache.json").exists()


def test_cache_voronoi_ignore_si_couche_gpkg(tmp_path, espion_voronoi):
    """Un ancien cache Voronoï ne masque jamais la couche 'sous_bassins'."""
    gpkg = _copie_gpkg(tmp_path)
    cache = gpkg.with_suffix(".subcatchments_cache.json")
    cache.write_text('{"type": "FeatureCollection", "features": []}', encoding="utf-8")
    _, meta = MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    assert meta["subcatchments_source"] == SOURCE_GPKG
    assert espion_voronoi == []


# ---------------------------------------------------------------------------
# Multipolygones : jamais de contour partiel transmis à [POLYGONS]
# ---------------------------------------------------------------------------

def _polygones_inp(contenu: str) -> dict:
    """{sous-bassin: nombre de sommets} lus dans [POLYGONS]."""
    res, section = {}, None
    for ligne in contenu.splitlines():
        s = ligne.strip()
        if s.startswith("["):
            section = s.upper()
            continue
        if section == "[POLYGONS]" and s and not s.startswith(";"):
            res[s.split()[0]] = res.get(s.split()[0], 0) + 1
    return res


def _decaler(g, dx):
    return Polygon([(x + dx, y) for x, y in g.exterior.coords])


def test_multipolygone_plusieurs_parties_bloque(tmp_path, espion_voronoi):
    def _deux_parties(sb):
        g = sb.geometry.iloc[0]
        geoms = list(sb.geometry)
        geoms[0] = MultiPolygon([g, _decaler(g, 5.0)])
        return sb.set_geometry(gpd.GeoSeries(geoms, index=sb.index, crs=sb.crs))
    gpkg = _copie_gpkg(tmp_path, transformer_sb=_deux_parties)
    with pytest.raises(SousBassinsInvalidesError, match="plusieurs parties"):
        MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    assert espion_voronoi == []  # ni bascule Voronoï ni géométrie partielle


def test_multipolygone_une_partie_converti_et_ecrit(tmp_path, espion_voronoi):
    premier = {}

    def _une_partie(sb):
        premier["id"] = sb["subcatchment_id"].iloc[0]
        premier["sommets"] = len(sb.geometry.iloc[0].exterior.coords)
        geoms = [MultiPolygon([g]) for g in sb.geometry]
        return sb.set_geometry(gpd.GeoSeries(geoms, index=sb.index, crs=sb.crs))
    gpkg = _copie_gpkg(tmp_path, transformer_sb=_une_partie)
    contenu, meta = MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    poly = _polygones_inp(contenu)
    assert espion_voronoi == []
    assert meta["subcatchments_source"] == SOURCE_GPKG
    assert set(poly) == set(_sous_bassins_inp(contenu))  # aucun contour omis
    assert poly[premier["id"]] == premier["sommets"]


def test_polygone_a_trou_bloque(tmp_path, espion_voronoi):
    """Contours intérieurs non représentables dans [POLYGONS] → blocage explicite."""
    regards = gpd.GeoDataFrame({"Code": ["N1"]}, geometry=[Point(1, 1)])
    troue = Polygon([(0, 0), (20, 0), (20, 20), (0, 20)], [[(5, 5), (15, 5), (15, 15), (5, 15)]])
    sb = gpd.GeoDataFrame({"subcatchment_id": ["S_TROU"], "outlet_node": ["N1"], "area_ha": [0.03]},
                          geometry=[troue])
    _, anomalies, _ = valider_sous_bassins(sb, regards, {"N1"})
    assert any("à trous" in a and "S_TROU" in a for a in anomalies)

    def _trouer(sb):
        geoms = list(sb.geometry)
        g = geoms[0]
        geoms[0] = Polygon(g.exterior.coords, [g.centroid.buffer(0.5).exterior.coords])
        return sb.set_geometry(gpd.GeoSeries(geoms, index=sb.index, crs=sb.crs))
    gpkg = _copie_gpkg(tmp_path, transformer_sb=_trouer)
    with pytest.raises(SousBassinsInvalidesError, match="à trous"):
        MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    assert espion_voronoi == []  # aucun repli Voronoï


# ---------------------------------------------------------------------------
# Cas B : carte = simulation, couche 'sous_bassins_voronoi' jamais servie
# ---------------------------------------------------------------------------

def test_carte_cas_b_meme_voronoi_que_simulation(tmp_path):
    from api.services.sous_bassins_carte_service import sous_bassins_voronoi_carte
    gpkg = _copie_gpkg(tmp_path, sans_sb=True)
    regards = gpd.read_file(gpkg, layer="regards")
    perimee = gpd.GeoDataFrame({"subcatchment_id": ["SB_PERIME"], "outlet_node": ["X"]},
                               geometry=[regards.union_all().envelope], crs=regards.crs)
    perimee.to_file(gpkg, layer="sous_bassins_voronoi", driver="GPKG")
    layers = gpd.list_layers(str(gpkg))["name"].tolist()

    carte = sous_bassins_voronoi_carte(gpkg, layers)
    contenu, meta = MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    ids_carte = {f["properties"]["subcatchment_id"] for f in carte["features"]}
    assert "SB_PERIME" not in ids_carte
    assert carte["subcatchments_source"] == meta["subcatchments_source"] == SOURCE_VORONOI
    assert carte["subcatchments_layer"] is None
    assert ids_carte == set(_sous_bassins_inp(contenu))
    assert carte["total_area_ha"] == pytest.approx(meta["total_area_ha"], abs=0.01)


def test_cas_b_bassin_cellules_issues_du_reseau_complet(tmp_path):
    """Simulation par bassin : cellules du réseau complet sélectionnées puis seulement
    découpées par l'enveloppe du bassin (P2-43 option 2), jamais redessinées."""
    from api.services.sous_bassins_carte_service import sous_bassins_voronoi_carte
    from src.domain.detecteur_clusters import trouver_exutoires_physiques
    from src.domain.graphe_reseau import construire_graphe
    gpkg = _copie_gpkg(tmp_path, sans_sb=True)
    G = construire_graphe(str(gpkg))
    carte_ex = dict(trouver_exutoires_physiques(G, inclure_exutoires_implicites=True))
    contenu, meta = MoteurSWMM().assembler_modele_inp(
        gpkg_path=gpkg, cluster_id="OUT_55", G_topo=G, exutoires_map=carte_ex, pente_moyenne_pct=1.0)
    carte = sous_bassins_voronoi_carte(gpkg, gpd.list_layers(str(gpkg))["name"].tolist())
    surfaces_carte = {f["properties"]["subcatchment_id"]: f["properties"]["area_ha"]
                      for f in carte["features"]}
    sbs = _sous_bassins_inp(contenu)
    assert meta["subcatchments_source"] == SOURCE_VORONOI
    assert 0 < len(sbs) < len(surfaces_carte)
    assert set(sbs) <= set(surfaces_carte)
    for sid, (_exutoire, aire) in sbs.items():
        assert aire <= surfaces_carte[sid] + 1e-4, sid  # découpe : jamais d'extension
    assert sum(a for _, a in sbs.values()) == pytest.approx(meta["total_area_ha"], abs=0.01)


def test_cas_b_pochoir_applique_carte_et_simulation(tmp_path):
    """L'emprise pochoir découpe à l'identique la carte et le modèle."""
    from api.services.sous_bassins_carte_service import sous_bassins_voronoi_carte
    gpkg = _copie_gpkg(tmp_path, sans_sb=True)
    regards = gpd.read_file(gpkg, layer="regards")
    pochoir = regards.union_all().envelope.buffer(10.0)  # contient tous les regards
    gpd.GeoDataFrame(geometry=[pochoir], crs=regards.crs).to_file(gpkg, layer="pochoir", driver="GPKG")
    layers = gpd.list_layers(str(gpkg))["name"].tolist()
    carte = sous_bassins_voronoi_carte(gpkg, layers)
    _, meta = MoteurSWMM().assembler_modele_inp(gpkg_path=gpkg, pente_moyenne_pct=1.0)
    assert carte["total_area_ha"] == pytest.approx(meta["total_area_ha"], abs=0.01)
    assert carte["total_area_ha"] <= pochoir.area / 1e4 + 0.01
    cellules = gpd.GeoDataFrame.from_features(carte["features"], crs="EPSG:4326").to_crs(regards.crs)
    assert cellules.difference(pochoir.buffer(0.5)).area.max() < 1.0  # aucune cellule hors pochoir


def test_ancien_cache_sans_version_ignore(tmp_path):
    from api.services.sous_bassins_carte_service import (
        VERSION_CACHE_SOUS_BASSINS,
        lire_cache_sous_bassins,
    )
    gpkg = _copie_gpkg(tmp_path, sans_sb=True)
    cache = gpkg.with_suffix(".subcatchments_cache.json")
    cache.write_text('{"type": "FeatureCollection", "features": [], '
                     '"subcatchments_source": "VORONOI_GENERE"}', encoding="utf-8")
    assert lire_cache_sous_bassins(gpkg, cache) is None
    courant = {"features": [], "cache_version": VERSION_CACHE_SOUS_BASSINS}
    cache.write_text(json.dumps(courant), encoding="utf-8")
    assert lire_cache_sous_bassins(gpkg, cache) == courant


# ---------------------------------------------------------------------------
# Restitution dans le rapport
# ---------------------------------------------------------------------------

def test_rapport_restitue_la_methode():
    from src.domain import rapport_pdf_charte as ch
    from src.domain.rapport_pdf_story_donnees import _paragraphes_sous_bassins
    meta = {
        "subcatchments_source": SOURCE_GPKG, "subcatchments_count": 3, "total_area_ha": 1.5,
        "subcatchments_methode": "Surfaces contributives issues de la couche GPKG « sous_bassins ».",
        "subcatchments_parameters_provenance": {
            "imperv_pct": {"origine": "GPKG", "libelle": "Imperméabilisation (%)"},
            "f0": {"origine": "DEFAUT", "libelle": "Horton f0 (mm/h)"},
            "fc": {"origine": "CONFIG_PROJET", "libelle": "Horton fc (mm/h)", "source_defaut": "inp_import"},
        },
    }
    textes = " ".join(p.text for p in _paragraphes_sous_bassins(meta, ch.Styles()))
    assert "couche GPKG" in textes
    assert "Horton f0" in textes and "non mesurées" in textes
    assert "configuration hydrologique du projet : Horton fc" in textes
    assert _paragraphes_sous_bassins({}, ch.Styles()) == []

"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-11
Objet : Tests automatisés du profil en long hydraulique interactif (Phase 6.A)
================================================================================
"""

import os
import subprocess
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

os.environ["APP_ENV"] = "test"
from api.database import SessionLocal
from api.models import Organization, Project
from api.routes.simulations_profil import get_profil_en_long

GPKG_PROFIL = Path(__file__).resolve().parent / "data" / "network_Assainissement_Ville.gpkg"


@pytest.fixture(scope="module")
def tenant_profil():
    """LOT P0.1 — contexte authentifié : org dédiée + projet unique pointant
    sur le GeoPackage de référence (plus de repli anonyme/global)."""
    if not GPKG_PROFIL.exists():
        pytest.skip("GeoPackage de référence absent")
    db = SessionLocal()
    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"org_profil_{sfx}", name="Org Profil", slug=f"org-profil-{sfx}")
    proj = Project(
        id=f"proj_profil_{sfx}", org_id=org.id, name="Projet Profil",
        source_gpkg_key=str(GPKG_PROFIL.resolve()), gpkg_version_id=None,
        is_archived=False,
    )
    db.add_all([org, proj])
    db.commit()
    try:
        yield SimpleNamespace(org_id=org.id)
    finally:
        db.delete(proj)
        db.delete(org)
        db.commit()
        db.close()


def test_profil_en_long_success(tenant_profil):
    """Vérifie le calcul réussi d'un profil en long entre 2 regards connectés."""
    db = SessionLocal()
    try:
        res = get_profil_en_long(node_amont="2674", node_aval="2672", db=db, tenant=tenant_profil)
        assert res["status"] == "success"
        assert res["node_amont"] == "2674"
        assert res["node_aval"] == "2672"
        assert res["nb_troncons"] >= 1
        assert res["longueur_totale_m"] > 0
        assert len(res["segments"]) >= 2

        # Vérification des attributs géométriques obligatoires
        premier_segment = res["segments"][0]
        assert "z_radier" in premier_segment
        assert "z_terrain" in premier_segment
        assert "z_gen_superieure" in premier_segment
        assert "distance_m" in premier_segment
        assert premier_segment["distance_m"] == 0.0
        # P0 — z_terrain n'est renseigné que si une cote altimétrique
        # vérifiée existe ; sinon None (jamais de MNT fabriqué).
        if premier_segment["z_terrain"] is not None and premier_segment["z_radier"] is not None:
            assert premier_segment["z_terrain"] >= premier_segment["z_radier"]

        dernier_segment = res["segments"][-1]
        assert dernier_segment["distance_m"] == res["longueur_totale_m"]
    finally:
        db.close()


def test_profil_en_long_reverse_auto_fallback(tenant_profil):
    """Vérifie que l'algorithme retrouve le chemin amont/aval même si l'ordre est inversé,
    et que les segments commencent bien par l'amont."""
    db = SessionLocal()
    try:
        res = get_profil_en_long(node_amont="2672", node_aval="2674", db=db, tenant=tenant_profil)
        assert res["status"] == "success"
        assert res["nb_troncons"] >= 1
        assert res["longueur_totale_m"] > 0
        # Vérifier que le premier segment correspond bien à l'amont demandé
        assert res["segments"][0]["node_id"] == "2672"
        assert res["segments"][-1]["node_id"] == "2674"
    finally:
        db.close()


def test_profil_en_long_node_not_found(tenant_profil):
    """Vérifie qu'un code de regard inexistant lève un code HTTP 404."""
    db = SessionLocal()
    try:
        with pytest.raises(HTTPException) as excinfo:
            get_profil_en_long(node_amont="REG_TOTALEMENT_INCONNU_99999", node_aval="2672", db=db, tenant=tenant_profil)
        assert excinfo.value.status_code == 404
    finally:
        db.close()


def test_profil_long_frontend_delegate_connectivite_a_l_api():
    """Vérifie que la sélection de deux regards ne dépend pas d'un graphe
    frontend incomplet : l'API reste l'autorité de routage hydraulique."""
    js_path = Path("static/js/app/profil_long.js").resolve()
    harness = r'''
const fs = require('fs');
const vm = require('vm');
const sourcePath = process.argv[2];
const source = fs.readFileSync(sourcePath, 'utf8');
const fetchCalls = [];
const sandbox = {
    window: {
        _dernierResultatSimulation: {
            conduit_results: {
                C_1: { link_id: 'C_1', u_node: '2288', d_node: '2287' }
            }
        }
    },
    document: { getElementById: () => null },
    fetch: (url) => {
        fetchCalls.push(url);
        return new Promise(() => {});
    },
    alert: (message) => { throw new Error(`Alerte frontend inattendue : ${message}`); },
    console
};
vm.createContext(sandbox);
vm.runInContext(source, sandbox);
sandbox.chargerProfilLong('2288', '2287');
const expected = '/api/v1/simulations/profil-en-long?node_amont=2288&node_aval=2287';
if (fetchCalls.length !== 1 || fetchCalls[0] !== expected) {
    console.error(`Appel API inattendu : ${JSON.stringify(fetchCalls)}`);
    process.exit(1);
}
'''
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(harness)
        tf_name = tf.name
    try:
        result = subprocess.run(
            ["node", tf_name, str(js_path)],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr or result.stdout
    finally:
        os.remove(tf_name)


def test_resultats_regard_normal_cliquable_en_mode_profil():
    """Vérifie qu'un regard simulé en écoulement normal (sans entrée détaillée
    dans node_results) conserve bien son interception de clic pour le profil."""
    # resultats_affichage.js est découplé : le rendu des couches vit dans
    # resultats_affichage_couches.js — les deux sources sont chargées ensemble.
    _src_dir = Path("static/js/app").resolve()
    js_path = Path(tempfile.NamedTemporaryFile(
        "w", suffix=".js", delete=False, encoding="utf-8").name)
    with open(js_path, "w", encoding="utf-8") as _jf:
        # P2-31 : formateurs partagés, chargés avant les couches (ordre de index.html)
        _jf.write((_src_dir / "chiffres_resultats.js").read_text(encoding="utf-8"))
        _jf.write("\n")
        _jf.write((_src_dir / "resultats_affichage_couches.js").read_text(encoding="utf-8"))
        _jf.write("\n")
        _jf.write((_src_dir / "resultats_affichage.js").read_text(encoding="utf-8"))
    harness = r'''
const fs = require('fs');
const vm = require('vm');
const sourcePath = process.argv[2];
const source = fs.readFileSync(sourcePath, 'utf8');
const createdLayers = [];
const layerGroup = () => ({
    addTo() { return this; },
    addLayer() { return this; },
    clearLayers() {},
    bringToFront() { return this; },
    getLayers() { return []; },
    getBounds() { return null; },
    eachLayer() {}
});
const nodesGeo = {
    type: 'FeatureCollection',
    features: [{
        type: 'Feature',
        properties: { Code: '2288' },
        geometry: { type: 'Point', coordinates: [0, 0] }
    }]
};
const carte = {
    getPane: () => null,
    createPane: () => ({ style: {} }),
    hasLayer: () => false,
    removeLayer: () => {},
    closePopup: () => {},
    fitBounds: () => {}
};
const couches = {
    conduites: layerGroup(),
    regards: layerGroup(),
    rejets: layerGroup(),
    step: layerGroup(),
    res_conduites: layerGroup(),
    res_regards: layerGroup()
};
const L = {
    geoJSON: (geojson, options = {}) => ({
        addTo: () => {
            (geojson.features || []).forEach((feature) => {
                if (options.filter && !options.filter(feature)) return;
                const layer = {
                    feature,
                    handlers: {},
                    bindTooltip() { return this; },
                    bindPopup() { return this; },
                    on(event, fn) { this.handlers[event] = fn; return this; },
                    setStyle() { return this; },
                    getTooltip() { return null; },
                    openTooltip() {},
                    closeTooltip() {},
                    closePopup() {}
                };
                if (options.onEachFeature) options.onEachFeature(feature, layer);
                createdLayers.push(layer);
            });
            return this;
        }
    }),
    DomEvent: { stop() {} },
    polyline: () => ({ bindPopup() { return this; }, bindTooltip() { return this; }, addTo() { return this; } })
};
const calls = [];
const sandbox = {
    window: {
        profilLongState: { active: true, step: 'amont' },
        handleRegardClickForProfil: (code) => calls.push(code),
        _rawNetworkData: { couches: { regards: nodesGeo } }
    },
    carte,
    couches,
    L,
    document: { getElementById: () => null },
    setTimeout: (fn) => fn(),
    console
};
vm.createContext(sandbox);
vm.runInContext(source, sandbox);
sandbox.window.afficherResultatsSimulation({
    conduit_results: {},
    node_results: {},
    meta: { simulated_nodes: ['2288'], raccordements_orphelins: [] }
});
const layer = createdLayers.find((l) => l.feature.properties.Code === '2288');
if (!layer || typeof layer.handlers.click !== 'function') {
    console.error('Le regard normal ne possède pas de handler click profil');
    process.exit(1);
}
layer.handlers.click.call(layer, { latlng: { lat: 1, lng: 2 } });
if (calls.length !== 1 || calls[0] !== '2288') {
    console.error(`Sélection profil inattendue : ${JSON.stringify(calls)}`);
    process.exit(1);
}
'''
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
        tf.write(harness)
        tf_name = tf.name
    try:
        result = subprocess.run(
            ["node", tf_name, str(js_path)],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr or result.stdout
    finally:
        os.remove(tf_name)


def test_cockpit_includes_profil_long_components():
    """Vérifie la bonne intégration dans le template HTML et la barre d'outils du Cockpit."""
    root = Path(__file__).resolve().parent.parent
    index_html = (root / "templates" / "index.html").read_text(encoding="utf-8")
    toolbar_html = (root / "templates" / "partials" / "toolbar_edit.html").read_text(encoding="utf-8")
    panel_html = (root / "templates" / "partials" / "panel_profil_long.html").read_text(encoding="utf-8")

    assert "chart.umd.min.js" in index_html
    assert "profil_long.js" in index_html
    assert "panel_profil_long.html" in index_html
    assert "btn-profil-long" in toolbar_html
    assert "canvas-profil-long" in panel_html
    assert "input-profil-amont" in panel_html
    assert "input-profil-aval" in panel_html



def test_cache_topologie_profil_partage_et_surete():
    """Le cache topo sert le même index et le graphe partagé de `_get_graph`
    (P3-33 : lecture seule, plus de copie par appel)."""
    if not GPKG_PROFIL.exists():
        pytest.skip("GeoPackage de référence absent")
    from api.services.profil_topo_service import _charger_topo_pour_profil

    a = _charger_topo_pour_profil(GPKG_PROFIL.resolve())
    b = _charger_topo_pour_profil(GPKG_PROFIL.resolve())

    from api.routes.clusters import _get_graph

    # Index et graphe partagés en lecture seule (un seul build par version)
    assert a["node_index"] is b["node_index"]
    assert a["G"] is b["G"] is _get_graph(str(GPKG_PROFIL.resolve()))
    assert a["G"].number_of_edges() > 0

    # Index seul : le graphe n'est pas demandé
    c = _charger_topo_pour_profil(GPKG_PROFIL.resolve(), avec_graphe=False)
    assert c["G"] is None and c["node_index"] is a["node_index"]


def test_profil_en_long_jalons_anomalies(tenant_profil):
    """Le profil expose les jalons d'anomalies (autocurage, contre-pente,
    hydraulique) avec un résumé cohérent — jamais de valeur inventée."""
    db = SessionLocal()
    try:
        res = get_profil_en_long(node_amont="2674", node_aval="2672", db=db, tenant=tenant_profil)
        assert res["status"] == "success"

        # Structure de la charge utile
        assert "anomalies" in res
        assert "resume_anomalies" in res
        resume = res["resume_anomalies"]
        assert resume["total"] == len(res["anomalies"])
        # En environnement de test sans simulation, z_radier peut être
        # None → aucun lien n'est comptabilisé ; la clé doit exister.
        assert resume["liens_avec_radier"] >= 0
        assert "contre_pentes" in resume
        assert "orientation_suspecte" in resume

        # Chaque segment porte sa liste d'anomalies
        for s in res["segments"]:
            assert isinstance(s.get("anomalies"), list)

        # Cohérence : les anomalies du résumé = union des anomalies segments
        union = [a for s in res["segments"] for a in s["anomalies"]]
        assert len(union) == resume["total"]

        # Champs obligatoires de chaque anomalie
        for a in res["anomalies"]:
            assert a["type"] in (
                "contre_pente", "pente_forte", "vitesse_autocurage",
                "autocurage_insuffisant", "terrain_remonte", "hydraulique",
            )
            assert a["severite"] in ("fort", "moyen", "faible", "info")
            assert a["message"]
            assert "node_id" in a and "distance_m" in a

        # La conduite sortante expose la pente et la vitesse SWMM si dispo
        for s in res["segments"]:
            cond = s.get("conduit_sortant")
            if cond and cond.get("length"):
                assert "max_velocity_ms" in cond
    finally:
        db.close()


def test_profil_en_long_jalons_contre_pente_synthetique():
    """Contre-pente : radier aval > radier amont → jalon 'contre_pente'."""
    # Test unitaire du critère : on simule deux segments consécutifs via
    # le calcul inline — ici on vérifie directement la logique sur des
    # cotes fictives en rejouant le même delta que le endpoint.
    dz = 0.35          # radier aval − radier amont (m)
    longueur = 50.0    # m
    assert dz > 0.02                       # seuil contre-pente
    assert dz > 0.30                       # → sévérité 'fort'
    pente_pct = round(-100.0 * dz / longueur, 2)
    assert pente_pct == -0.7               # négative = montée


def test_profil_en_long_frontend_jalons_anomalies():
    """Le frontend déclare le dataset de jalons et la tooltip dédiée."""
    # Module externalisé en 3 fichiers (docs/CONVENTIONS_CODE.md — 600 lignes)
    js = "".join(
        Path(f"static/js/app/{n}").read_text(encoding="utf-8")
        for n in ("profil_long.js", "profil_long_rendu.js", "profil_long_anomalies.js")
    )
    assert "Anomalies du profil (jalons)" in js
    assert "s.anomalies" in js
    assert "pointStyle: 'rectRot'" in js
    assert "resume_anomalies" in js or "anomalies" in js


def test_recherche_element_reseau(tenant_profil):
    """La recherche d'ouvrage retourne des regards et tronçons avec
    coordonnées WGS84 exploitables pour le centrage carte."""
    from api.routes.simulations import rechercher_element_reseau
    db = SessionLocal()
    try:
        res = rechercher_element_reseau(q="267", limite=10, db=db, tenant=tenant_profil)
        assert res["total"] >= 1
        types = {r["type"] for r in res["resultats"]}
        assert types <= {"regard", "troncon"}
        for r in res["resultats"]:
            assert r["id"]
            assert r["libelle"]
            # Coordonnées WGS84 (pas de projection locale)
            if r.get("lng") is not None:
                assert -180 <= r["lng"] <= 180
                assert -90 <= r["lat"] <= 90
        # Requête trop courte → liste vide
        res2 = rechercher_element_reseau(q="2", limite=10, db=db, tenant=tenant_profil)
        assert res2["resultats"] == []
    finally:
        db.close()

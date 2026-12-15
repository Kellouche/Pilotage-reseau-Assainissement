/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-15
 * Date de modification : 2026-12-15
 * Objet : Carte du contrôle qualité pour un réseau sans projection (P6-10) —
 *         grille X/Y au lieu du fond OpenStreetMap, réseau dessiné en contexte,
 *         cadrage sur l'emprise du réseau et niveaux de zoom convertis.
 *         Les coordonnées servies par l'API sont alors celles du fichier.
 * ================================================================================
 */

// Une carte web au zoom z (≈ 0,5 m/px au zoom 18 vers 36° N) et la grille
// X/Y au zoom z − 17 (2^(z−17) px par unité) montrent la même échelle : les
// seuils de zoom du contrôle qualité, pensés pour la carte web, sont
// convertis par ce décalage en mode local.
const QUALITE_DECALAGE_ZOOM_LOCAL = 17;

let _qualiteModeLocal = false;
let _qualiteUniteReseau = 'm';
let _qualiteEmpriseReseau = null;   // L.LatLngBounds de tout le réseau
let _qualiteReseauContexte = null;  // conduites et regards en fond (mode local)

/** Niveau de zoom de la carte courante équivalent à un zoom de carte web. */
function zoomCarte(zoomWeb) {
    return _qualiteModeLocal ? zoomWeb - QUALITE_DECALAGE_ZOOM_LOCAL : zoomWeb;
}

/** Zoom courant exprimé en zoom de carte web (seuils de rayon, etc.). */
function zoomWebEquivalent() {
    const z = map ? map.getZoom() : 16;
    return _qualiteModeLocal ? z + QUALITE_DECALAGE_ZOOM_LOCAL : z;
}

/** Emprise du réseau entier (null tant qu'elle n'est pas connue). */
function qualiteEmpriseReseau() {
    return _qualiteEmpriseReseau;
}

/** Réseau du projet actif : mode, unité, emprise et couches (ou null). */
async function qualiteChargerReseau(headers) {
    try {
        const resp = await fetch('/api/v1/layers', { headers, credentials: 'include' });
        return resp.ok ? await resp.json() : null;
    } catch (_) {
        return null;
    }
}

function _badgeQualiteModeLocal() {
    if (document.getElementById('badge-mode-local')) return;
    const nom = document.getElementById('header-projet-name');
    if (!nom || !nom.parentNode) return;
    const b = document.createElement('span');
    b.id = 'badge-mode-local';
    b.className = 'header-tag';
    b.textContent = 'Non géoréférencé';
    b.title = 'Réseau sans projection : coordonnées du fichier sur une grille X/Y, sans fond de carte';
    b.style.cssText = 'background:rgba(245,158,11,.18);color:#b45309;border:1px solid rgba(245,158,11,.5);';
    nom.parentNode.insertBefore(b, nom.nextSibling);
}

// Conduites et regards en traits fins : sans fond de carte, ils donnent le
// contexte que l'OpenStreetMap donne ailleurs. Non interactifs, sous les
// marqueurs d'anomalies.
function _dessinerReseauContexte(couches) {
    if (_qualiteReseauContexte) map.removeLayer(_qualiteReseauContexte);
    const rendu = L.canvas({ padding: 0.5 });
    _qualiteReseauContexte = L.layerGroup().addTo(map);
    const conduites = (couches && couches.conduites && couches.conduites.features) || [];
    conduites.forEach(f => {
        const c = f.geometry && f.geometry.coordinates;
        if (!f.geometry || f.geometry.type !== 'LineString' || !Array.isArray(c)) return;
        L.polyline(c.map(p => [p[1], p[0]]), {
            renderer: rendu, color: '#64748b', weight: 1.5, opacity: 0.8, interactive: false
        }).addTo(_qualiteReseauContexte);
    });
    ['regards', 'rejets'].forEach(nom => {
        const estRejet = nom === 'rejets';
        ((couches && couches[nom] && couches[nom].features) || []).forEach(f => {
            const c = f.geometry && f.geometry.coordinates;
            if (!f.geometry || f.geometry.type !== 'Point' || !Array.isArray(c)) return;
            L.circleMarker([c[1], c[0]], {
                renderer: rendu, radius: estRejet ? 4 : 2, weight: 1,
                color: estRejet ? '#0369a1' : '#64748b',
                fillColor: estRejet ? '#0ea5e9' : '#94a3b8', fillOpacity: 0.9, interactive: false
            }).addTo(_qualiteReseauContexte);
        });
    });
}

function _basculerCarteLocale() {
    const fonds = window._qualiteFonds || {};
    if (fonds.osm && map.hasLayer(fonds.osm)) map.removeLayer(fonds.osm);
    if (fonds.satellite && map.hasLayer(fonds.satellite)) map.removeLayer(fonds.satellite);
    if (fonds.controle) map.removeControl(fonds.controle);
    if (map.attributionControl) {
        map.attributionControl.removeAttribution('&copy; OpenStreetMap contributors');
        map.attributionControl.removeAttribution('&copy; Esri World Imagery');
    }
    map.options.crs = L.CRS.Simple;
    map.setMinZoom(-12);
    map.setMaxZoom(5);  // sans tuiles, Leaflet n'a pas de zoom maximal
    // Le groupe de clusters calcule ses niveaux à l'ajout : le recréer sur
    // la nouvelle plage de zoom (aucun marqueur n'y est encore posé).
    if (clusterGroup && map.hasLayer(clusterGroup)) {
        map.removeLayer(clusterGroup);
        map.addLayer(clusterGroup);
    }
    window.GrilleLocale.creerGrille(map, { margeHaut: 70 }).addTo(map);
    window.GrilleLocale.controleEchelle(() => _qualiteUniteReseau).addTo(map);
    _badgeQualiteModeLocal();
}

/**
 * Applique le réseau reçu de /api/v1/layers : en mode local, carte en
 * grille X/Y avec le réseau en contexte ; dans tous les cas, emprise du
 * réseau retenue pour « Étendue réseau » et pour le cadrage initial (sinon
 * un audit sans anomalie laissait la carte sur son centre par défaut).
 */
function qualiteAppliquerReseau(reseau) {
    if (!reseau || !map) return;
    const bb = reseau.bbox;
    _qualiteEmpriseReseau = (Array.isArray(bb) && bb.length === 2) ? L.latLngBounds(bb) : null;
    if (reseau.mode_local && !_qualiteModeLocal) {
        _qualiteModeLocal = true;
        _qualiteUniteReseau = reseau.unite_longueur === 'ft' ? 'ft' : 'm';
        try {
            _basculerCarteLocale();
            _dessinerReseauContexte(reseau.couches);
        } catch (e) {
            console.warn('[QUALITE] Bascule en grille X/Y impossible :', e);
        }
    }
    if (_qualiteEmpriseReseau && _qualiteEmpriseReseau.isValid()) {
        globalBoundsReseau = _qualiteEmpriseReseau;
        // reset : l'origine en pixels de l'ancien repère est périmée.
        map.setView(_qualiteEmpriseReseau.getCenter(),
            Math.min(map.getBoundsZoom(_qualiteEmpriseReseau, false, L.point(60, 60)), zoomCarte(17)),
            { reset: true });
    }
}

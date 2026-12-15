/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-24
 * Date de modification : 2026-12-15 (P6-10 : réseau sans projection — repère et emprise appliqués avant les anomalies, voir qualite_mode_local.js)
 * Objet : État global, initialisation carte Leaflet, chargement données et synthèse — extrait de templates/qualite.html (découpage 600 lignes)
 * ================================================================================
 */

// État Global V2.1
const API_BASE = '/api/v1/qualite';
let currentSynthese = null;
let currentAnomaliesGeoJSON = null;
let currentQueueList = [];
let currentQueueIndex = 0;

let map = null;
let clusterGroup = null;
let fineNetworkGroup = null;
let _fineReseauReq = 0;
let selectedMarker = null;
let highlightMarker = null;
let globalBoundsReseau = null;
let activeGeoJsonLayers = {};
let _orphelinsStats = null;

// Libellés métier explicites (adieu codes techniques N2/N3)
function libelleCategorie(cat) {
    const mapLib = {
        'inversions_sens_ecoulement': 'Sens d\'écoulement suspect (terrain)',
        'pentes_suspectes': 'Pente incohérente',
        'deconnexions_spatiales': 'Extrémité rattachée au mauvais nœud',
        'champs_manquants': 'Diamètre / matériau / longueur manquants',
        'conduites_sans_regards': 'Extrémité sans nœud correspondant',
        'troncons_orphelins': 'Tronçon isolé (extrémités non connectées)',
        'orphelins_regards': 'Ouvrage isolé (sans connexion)',
        'orphelins_troncons': 'Tronçon isolé (hors réseau / sans exutoire)',
        'donnees_manquantes': 'Altimétrie incomplète (cotes/points topo)',
        'identifiants_dupliques': 'Identifiants dupliqués (pollution de données)',
        'regards_isoles': 'Regard isolé (aucune conduite raccordée)',
        'discontinuites_pose': 'Discontinuité de pose (PROF_FE)',
        'incoherences_amont_aval': 'Incohérence radier NGF amont/aval',
        'geometries_invalides': 'Géométrie invalide',
        'capacite_debit': 'Capacité de débit insuffisante'
    };
    return mapLib[cat] || (cat || '').replace(/_/g, ' ');
}

// Action recommandée par catégorie d'anomalie — miroir du LIBELLES
// de api/routes/qualite.py. Le hint « Action prioritaire » du bandeau
// suit l'anomalie affichée au lieu de rester figé sur le top global.
const ACTION_PAR_CATEGORIE = {
    'conduites_sans_regards': 'Raccorder les extrémités non résolues à un nœud',
    'troncons_orphelins': 'Vérifier l\'isolement des tronçons orphelins',
    'orphelins_regards': 'Vérifier le raccordement de l\'élément isolé (aucune conduite rattachée)',
    'orphelins_troncons': 'Rétablir l\'appartenance au graphe (extrémité non résolue ou sous-réseau sans exutoire)',
    'champs_manquants': 'Compléter les attributs manquants (diamètre, matériau, longueur)',
    'geometries_invalides': 'Réparer les géométries corrompues',
    'pentes_suspectes': 'Valider les pentes certifiées NGF sur le terrain',
    'incoherences_amont_aval': 'Corriger les inversions de radier NGF',
    'inversions_sens_ecoulement': 'Recouper le sens d\'écoulement avec le sens de la pente du terrain',
    'deconnexions_spatiales': 'Contrôler les identifiants d\'extrémités suspects',
    'discontinuites_pose': 'Vérifier la continuité de pose (profondeurs PROF_FE)',
    'capacite_debit': 'Contrôler la capacité de débit des tronçons',
    'donnees_manquantes': 'Compléter l\'altimétrie (campagne topo / récolement)',
    'identifiants_dupliques': 'Dédupliquer les codes d\'identification des nœuds',
    'regards_isoles': 'Raccorder les regards isolés (aucune conduite connectée)'
};
let _topActionGlobalHtml = null;

// Initialisation dès chargement DOM
document.addEventListener('DOMContentLoaded', () => {
    initLeafletMap();
    initEventHandlers();
    chargerDonneesQualite(false);
});

// 1. Initialisation de la carte Leaflet
function initLeafletMap() {
    // Centre par défaut Algérie (Chlef : 36.166, 1.334)
    map = L.map('map', {
        center: [36.166, 1.334],
        zoom: 14,
        zoomControl: true
    });

    // Fond de carte OpenStreetMap standard (fiable et rapide)
    const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 19
    }).addTo(map);

    const satellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
        attribution: '&copy; Esri World Imagery',
        maxZoom: 19
    });

    const controleFonds = L.control.layers({
        "Plan Standard (OSM)": osm,
        "Satellite (Esri)": satellite
    }, null, { position: 'topleft' }).addTo(map);
    // Retirés si le réseau n'a pas de projection (qualite_mode_local.js).
    window._qualiteFonds = { osm, satellite, controle: controleFonds };

    // Groupe Clusterisé MarkerCluster avec stylage personnalisé par sévérité
    clusterGroup = L.markerClusterGroup({
        chunkedLoading: true,
        maxClusterRadius: 40,
        iconCreateFunction: function (cluster) {
            const markers = cluster.getAllChildMarkers();
            let hasCritique = false;
            let hasMajeure = false;
            let hasMineure = false;

            markers.forEach(m => {
                const sev = m.options.severite;
                if (sev === 'critique') hasCritique = true;
                else if (sev === 'majeure') hasMajeure = true;
                else if (sev === 'mineure') hasMineure = true;
            });

            let cls = 'cluster-neutre';
            if (hasCritique) cls = 'cluster-critique';
            else if (hasMajeure) cls = 'cluster-majeure';
            else if (hasMineure) cls = 'cluster-mineure';

            return L.divIcon({
                html: `<div>${cluster.getChildCount()}</div>`,
                className: `cluster-marker-custom ${cls}`,
                iconSize: L.point(34, 34)
            });
        }
    });
    map.addLayer(clusterGroup);

    // « Fine réseau » volatile : contexte local du tronçon suspect
    // (conduites + nœuds dans un rayon réduit). Ajouté en dernier pour
    // rester au premier plan ; vidé à chaque changement d'anomalie.
    fineNetworkGroup = L.layerGroup().addTo(map);
}

// 2. Gestion des Événements & Raccourcis Clavier
function initEventHandlers() {
    // Raccourcis clavier J / K (navigation) et Z (zoomer sur anomalie)
    window.addEventListener('keydown', (e) => {
        if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'SELECT') return;
        if (e.key === 'j' || e.key === 'J' || e.key === 'ArrowDown') {
            e.preventDefault();
            naviguerQueue(1);
        } else if (e.key === 'k' || e.key === 'K' || e.key === 'ArrowUp') {
            e.preventDefault();
            naviguerQueue(-1);
        } else if (e.key === 'z' || e.key === 'Z') {
            e.preventDefault();
            zoomerSurAnomalieActive();
        }
    });

    // Le guide déplié réduit la hauteur de la carte : Leaflet doit la relire.
    const guide = document.querySelector('details.guide-lire');
    if (guide) guide.addEventListener('toggle', () => map && map.invalidateSize());

    document.getElementById('btn-prev').addEventListener('click', () => naviguerQueue(-1));
    document.getElementById('btn-next').addEventListener('click', () => naviguerQueue(1));

    document.getElementById('btn-force-refresh').addEventListener('click', () => {
        chargerDonneesQualite(true);
    });

    // Filtres réactifs — « Bassin » recalcule aussi les KPIs en mode
    // vue bassin (dimensions + compteurs d'anomalies du bassin).
    ['filter-bassin', 'filter-categorie', 'filter-severite', 'filter-statut'].forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;
        el.addEventListener('change', () => {
            // En mode bassin, les compteurs KPI suivent les filtres :
            // majKpisBassin recompte avec les mêmes critères que la file.
            if (id === 'filter-bassin' || _bassinSelectionne()) majKpisBassin();
            filtrerEtMettreAJourCarte();
        });
    });

    document.getElementById('chk-toggle-n3').addEventListener('change', () => {
        const inclureN3 = document.getElementById('chk-toggle-n3').checked;
        // Si l'utilisateur active N3 et qu'on n'a pas encore téléchargé les données manquantes, on recharge le GeoJSON complet
        const aDonneesManquantes = currentAnomaliesGeoJSON?.features?.some(f => f.properties?.categorie === 'donnees_manquantes');
        if (inclureN3 && !aDonneesManquantes) {
            chargerDonneesQualite(false);
        } else {
            filtrerEtMettreAJourCarte();
        }
    });
}

// 3. Récupération des Données (Synthèse + GeoJSON)
async function chargerDonneesQualite(forceRefresh = false) {
    afficherLoading(true, forceRefresh ? 'Recalcul complet sans cache...' : 'Chargement de la qualité V2.1...');
    try {
        const token = localStorage.getItem('swmm_access_token');
        const headers = token ? { 'Authorization': `Bearer ${token}` } : {};

        // P0-19 : une organisation sans réseau actif n'a pas d'audit qualité
        // (le serveur répond 404, sans jamais servir celui d'une autre
        // organisation) — état vide explicite au lieu de 3 requêtes en échec.
        if (!(await organisationAReseauActif(headers))) {
            afficherEtatSansReseau();
            return;
        }

        // Les 3 requêtes sont indépendantes : on les lance EN PARALLÈLE
        // (avant, elles étaient séquentielles → temps d'attente doublé
        // sur un réseau de plusieurs milliers d'anomalies).
        const inclureN3 = document.getElementById('chk-toggle-n3')?.checked || false;
        const synUrl = `${API_BASE}/synthese${forceRefresh ? '?force_refresh=true' : ''}`;
        const geoUrl = `${API_BASE}/anomalies.geojson?inclure_manquants=${inclureN3}${forceRefresh ? '&force_refresh=true' : ''}`;

        const promesseSynthese = fetch(synUrl, { headers, credentials: 'include' });
        const promesseGeojson = fetch(geoUrl, { headers, credentials: 'include' });
        const promesseOrphelins = fetch('/api/v1/network/orphelins', { headers, credentials: 'include' })
            .then(r => (r.ok ? r.json() : null)).catch(() => null);
        // Mode (projeté ou sans projection) et emprise du réseau : la carte
        // doit être dans le bon repère AVANT de poser les anomalies.
        const promesseReseau = qualiteChargerReseau(headers);

        // A. Synthèse immédiate (KPIs affichés sans attendre la cartographie)
        const respSyn = await promesseSynthese;
        if (!respSyn.ok) {
            const errPayload = await respSyn.json().catch(() => ({}));
            const detail = errPayload.detail || `HTTP ${respSyn.status}`;
            throw new Error(`Erreur synthèse (${detail})`);
        }
        currentSynthese = await respSyn.json();
        afficherSynthese(currentSynthese);
        if (typeof majBadgeConfigQualite === 'function') majBadgeConfigQualite();

        // Scores par bassin (filtre « Bassin » + KPIs par bassin) —
        // endpoint léger, repli cache disque : pas de recalcul.
        chargerScoresBassins(headers);

        // B. GeoJSON ciblé (par défaut ~180 Ko au lieu de 5 Mo si N3 désactivé)
        const respGeo = await promesseGeojson;
        if (!respGeo.ok) {
            const errPayload = await respGeo.json().catch(() => ({}));
            const detail = errPayload.detail || `HTTP ${respGeo.status}`;
            throw new Error(`Erreur GeoJSON (${detail})`);
        }
        currentAnomaliesGeoJSON = await respGeo.json();
        qualiteAppliquerReseau(await promesseReseau);

        // C. Orphelins réseau (regards isolés + tronçons hors graphe) —
        // endpoint /api/v1/network/orphelins, fusionnés en pseudo-anomalies
        // pour rejoindre la file et les compteurs topologiques.
        // La réponse a été demandée en parallèle : on la transmet à la
        // fonction de fusion (qui refait un fetch si absente).
        await chargerEtFusionnerOrphelins(headers, await promesseOrphelins);

        // Filtrage et affichage initial
        filtrerEtMettreAJourCarte();

    } catch (err) {
        console.error('[QUALITE] Erreur chargement:', err);
        const ficheEl = document.getElementById('fiche-container');
        if (ficheEl) {
            ficheEl.innerHTML = `
                <div style="background: rgba(239, 68, 68, 0.1); border: 1px solid rgba(239, 68, 68, 0.3); border-radius: 8px; padding: 20px; margin: 15px; text-align: center;">
                    <div style="font-size: 1.5rem; margin-bottom: 8px;">⚠️</div>
                    <h4 style="color: #f87171; margin-bottom: 8px; font-size: 1rem;">Impossible de charger les données qualité</h4>
                    <p style="color: var(--text-muted); font-size: 0.85rem; margin-bottom: 15px;">${err.message}</p>
                    <button onclick="chargerDonneesQualite(true)" class="btn-refresh" style="display: inline-flex; margin: 0 auto;">
                        <span>↻</span> Réessayer l'analyse
                    </button>
                </div>
            `;
        }
    } finally {
        afficherLoading(false);
    }
}

// 3bis. Orphelins réseau → pseudo-anomalies dans la file qualité
// (mapping conservé de l'ancien /carte décommissionné : orphelins_regards / orphelins_troncons).
// cle_anomalie préfixé « orphelin_ » → statut géré localement (ces
// éléments n'appartiennent pas au moteur d'anomalies persisté).
async function chargerEtFusionnerOrphelins(headers, orpFournie) {
    _orphelinsStats = null;
    try {
        // orpFournie === undefined → fetch interne (appel direct) ;
        // null → la requête parallèle a déjà échoué, on ne retente pas.
        let orp = orpFournie;
        if (orp === undefined) {
            const resp = await fetch('/api/v1/network/orphelins', { headers, credentials: 'include' });
            if (!resp.ok) return;
            orp = await resp.json();
        }
        if (!orp) return;
        _orphelinsStats = orp.stats || null;
        // Compteur topologique : orphelins visibles dans le KPI dédié
        const topoEl = document.getElementById('kpi-topo-detail');
        if (topoEl && _orphelinsStats) {
            const dTopo = ((currentSynthese || {}).scores_detail || {}).topologie || {};
            const resolu = currentSynthese && currentSynthese.connectivite
                ? `Résolu: ${currentSynthese.connectivite.taux_resolution_pct ?? 0}% · ` : '';
            // Deux populations, deux dénominateurs (P2-32).
            topoEl.textContent = `${resolu}Conduites : ${dTopo.conduites_penalisees ?? 0}/${dTopo.conduites_evaluees ?? '--'}`
                + ` · Regards isolés : ${_orphelinsStats.regards_isoles ?? 0}/${_orphelinsStats.regards_total ?? 0}`;
        }
        if (!currentAnomaliesGeoJSON || !Array.isArray(currentAnomaliesGeoJSON.features)) return;

        const base = currentAnomaliesGeoJSON.features.length;
        (orp.noeuds_orphelins || []).forEach((n, i) => {
            if (n.lat == null || n.lng == null) return;
            const details = [n.nom, n.nom_voie, n.commune].filter(v => v && String(v).trim() && String(v).trim().toLowerCase() !== 'nan');
            currentAnomaliesGeoJSON.features.push({
                type: 'Feature',
                geometry: { type: 'Point', coordinates: [n.lng, n.lat] },
                properties: {
                    categorie: 'orphelins_regards',
                    type: 'regard_orphelin',
                    id_conduite: null,
                    id_amont: null,
                    id_aval: null,
                    severite: 'majeure',
                    statut: 'a_traiter',
                    cle_anomalie: `orphelin_regard:${n.id || i}`,
                    description: `Nœud ${String(n.type_noeud || 'noeud').toLowerCase()} « ${n.id} » isolé : aucune conduite ne s'y rattache${details.length ? ' — ' + details.join(' · ') : ''}`,
                    _orphelin: { genre: 'regard', id: n.id, type_noeud: n.type_noeud, resume: details.join(' · ') }
                }
            });
        });
        (orp.troncons_orphelins || []).forEach((t, i) => {
            if (t.lat == null || t.lng == null) return;
            const horsGraphe = t.motif === 'hors_graphe';
            currentAnomaliesGeoJSON.features.push({
                type: 'Feature',
                geometry: { type: 'Point', coordinates: [t.lng, t.lat] },
                properties: {
                    categorie: 'orphelins_troncons',
                    type: 'troncon_orphelin',
                    id_conduite: t.id,
                    id_amont: t.amont,
                    id_aval: t.aval,
                    severite: horsGraphe ? 'majeure' : 'mineure',
                    statut: 'a_traiter',
                    cle_anomalie: `orphelin_troncon:${t.id || i}`,
                    distance_m: t.longueur_m,
                    description: `${t.detail || 'Tronçon orphelin'}${t.type_conduite ? ' · ' + t.type_conduite : ''}${t.longueur_m ? ' · ' + Math.round(t.longueur_m) + ' m' : ''}`,
                    _orphelin: { genre: 'troncon', id: t.id, motif: t.motif, resume: [t.type_conduite, t.longueur_m ? Math.round(t.longueur_m) + ' m' : null].filter(Boolean).join(' · ') }
                }
            });
        });
        currentAnomaliesGeoJSON.nb_features = currentAnomaliesGeoJSON.features.length;
    } catch (e) {
        // Couche complémentaire : un échec ne doit pas bloquer l'audit qualité
        console.warn('[QUALITE] Orphelins réseau indisponibles:', e);
    }
}

// 4. Affichage de la synthèse & KPI
function afficherSynthese(syn) {
    if (!syn) return;

    // En-tête : nom du projet + effectifs du réseau (la version du
    // moteur n'apporte rien à l'utilisateur — badge masqué).
    const _r = syn.reseau || {};
    const _fmt = (n) => (n === null || n === undefined) ? '—' : Number(n).toLocaleString('fr-FR');
    const _nomProjet = syn.nom_projet || 'Projet Actif';
    document.getElementById('header-projet-name').textContent =
        `${_nomProjet} — ${_fmt(_r.nb_conduites)} conduites · ${_fmt(_r.nb_regards)} regards`;
    const _vEl = document.getElementById('header-gpkg-version');
    if (_vEl) _vEl.style.display = 'none';

    // Fraîcheur de l'audit : date de production + badge « obsolète »
    // si le réseau ou la config a changé depuis (empreintes backend).
    const _fraicheurEl = document.getElementById('header-audit-fraicheur');
    if (_fraicheurEl) {
        if (syn.date_analyse) {
            const d = new Date(syn.date_analyse);
            const txtDate = isNaN(d) ? String(syn.date_analyse)
                : d.toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
            if (syn.obsolete === true) {
                _fraicheurEl.textContent = `⚠ Audit obsolète — analysé le ${txtDate} (réseau modifié depuis)`;
                _fraicheurEl.style.display = 'inline-flex';
                _fraicheurEl.style.background = 'rgba(251,191,36,0.15)';
                _fraicheurEl.style.color = '#fbbf24';
                _fraicheurEl.style.border = '1px solid rgba(251,191,36,0.45)';
            } else {
                _fraicheurEl.textContent = `Analysé le ${txtDate}`;
                _fraicheurEl.style.display = 'inline-flex';
                _fraicheurEl.style.background = '';
                _fraicheurEl.style.color = '';
                _fraicheurEl.style.border = '';
            }
        } else {
            _fraicheurEl.style.display = 'none';
        }
    }

    // Verdict
    const elVerdict = document.getElementById('kpi-verdict');
    elVerdict.textContent = syn.verdict ? syn.verdict.toUpperCase().replace('_', ' ') : 'INCONNU';
    if (syn.verdict === 'conforme') elVerdict.className = 'kpi-pill pill-success';
    else if (syn.verdict === 'a_surveiller') elVerdict.className = 'kpi-pill pill-warning';
    else elVerdict.className = 'kpi-pill pill-danger';

    // Scores — dénominateur visible (spec §5.3 : « X % — n pénalisés / N évalués »)
    const scores = syn.scores || {};
    const detail = syn.scores_detail || {};
    const _fmtDenom = (dim) => {
        const d = detail[dim] || {};
        if (d.elements_penalises == null || d.elements_evalues == null) return '';
        return ` — ${_fmt(d.elements_penalises)} pénalisés / ${_fmt(d.elements_evalues)} évalués`;
    };
    // Topologie : deux populations distinctes (conduites et regards isolés),
    // chacune rapportée à son propre dénominateur (P2-32).
    const _fmtTopo = () => {
        const d = detail.topologie || {};
        if (d.conduites_evaluees == null && d.regards_evalues == null) return '';
        return ` · Conduites : ${_fmt(d.conduites_penalisees ?? 0)}/${_fmt(d.conduites_evaluees ?? 0)}`
            + ` · Regards isolés : ${_fmt(d.regards_penalises ?? 0)}/${_fmt(d.regards_evalues ?? 0)}`;
    };
    document.getElementById('kpi-score-topo').textContent = `${scores.topologie ?? '--'}%`;
    const topoDetail = document.getElementById('kpi-topo-detail');
    if (syn.connectivite) {
        topoDetail.textContent = `Résolu: ${syn.connectivite.taux_resolution_pct ?? 0}%` + _fmtTopo();
    } else {
        topoDetail.textContent = _fmtTopo().replace(/^ · /, '');
    }

    const alti = syn.altimetrie || {};
    document.getElementById('kpi-score-alti').textContent = `${alti.score_qualite ?? '--'}%`;
    const altiCov = alti.couverture_pct != null ? ` · Couverture: ${alti.couverture_pct}%` : '';
    document.getElementById('kpi-alti-detail').textContent =
        `À compléter: ${alti.nb_donnees_manquantes ?? 0}${altiCov}` + _fmtDenom('altimetrie');

    // Anomalies — nb_a_traiter (statut) est le vrai compteur « actives » ;
    // la somme par sévérité incluait les anomalies revues/corrigées.
    const anom = syn.anomalies || {};
    const ouvertes = anom.nb_a_traiter ??
        ((anom.par_severite?.critique || 0) + (anom.par_severite?.majeure || 0) + (anom.par_severite?.mineure || 0));
    document.getElementById('kpi-anom-ouvertes').textContent = ouvertes;
    const nbInfo = anom.nb_informatif ?? (anom.par_severite?.informatif || 0);
    document.getElementById('kpi-anom-total').textContent =
        `Total: ${anom.total ?? 0} · À traiter: ${anom.nb_a_traiter ?? 0} · Info: ${nbInfo}`;

    // Top action globale (secours quand aucune anomalie n'est affichée)
    const topActions = syn.top_actions || [];
    const hintEl = document.getElementById('top-action-hint');
    if (topActions.length > 0) {
        _topActionGlobalHtml = `<strong>Action prioritaire :</strong> ${topActions[0].libelle} (${topActions[0].nb_ouvertes} cas)`;
    } else {
        _topActionGlobalHtml = null;
    }
    if (hintEl) {
        hintEl.innerHTML = _topActionGlobalHtml || '';
    }
}

// 5. Filtrage et mise à jour de la carte + file
// Deux passes : (1) filtrage + tri + rendu de la liste/fiches, instantané ;
// (2) création des markers Leaflet par lots asynchrones — sinon des
// milliers de popup/tooltip figeaient l'UI plusieurs secondes avant
// même que la liste n'apparaisse.
let _filtreReq = 0; // jeton d'annulation : un nouveau filtrage invalide les lots en vol

function filtrerEtMettreAJourCarte() {
    if (!currentAnomaliesGeoJSON || !currentAnomaliesGeoJSON.features) return;

    const catFiltre = document.getElementById('filter-categorie').value;
    const sevFiltre = document.getElementById('filter-severite').value;
    const statFiltre = document.getElementById('filter-statut').value;
    const inclureN3 = document.getElementById('chk-toggle-n3').checked;
    const _req = ++_filtreReq;

    clusterGroup.clearLayers();
    currentQueueList = [];

    const bounds = L.latLngBounds([]);

    // Passe 1 — filtrage (léger, synchrone)
    currentAnomaliesGeoJSON.features.forEach(feat => {
        const p = feat.properties;
        const coords = feat.geometry?.coordinates;
        if (!coords || coords.length < 2) return;

        // Filtres
        // catFiltre accepte une liste « a,b » pour regrouper des catégories
        // homonymes (ex. tronçons orphelins moteur + hors graphe topologie)
        const estN3 = p.categorie === 'donnees_manquantes';
        if (catFiltre && !catFiltre.split(',').includes(p.categorie)) return;
        // N3 « données manquantes » : jamais anomalie — masquées par
        // défaut ; la case dédiée les affiche même si le filtre
        // sévérité est restrictif (sinon la case semblait sans effet).
        if (estN3 && !inclureN3 && !catFiltre && sevFiltre !== 'informatif') {
            return;
        }
        if (sevFiltre && p.severite !== sevFiltre && !(estN3 && inclureN3)) return;
        if (statFiltre && (p.statut || 'a_traiter') !== statFiltre) return;

        // Filtre bassin : seules les anomalies rattachées au bassin
        // sélectionné (par cle_anomalie) restent visibles.
        if (_clesBassinActif &&
            (!p.cle_anomalie || !_clesBassinActif.has(p.cle_anomalie))) {
            return;
        }

        const latLng = L.latLng(coords[1], coords[0]);
        bounds.extend(latLng);
        currentQueueList.push({ feature: feat, marker: null, properties: p, _latlng: latLng });
    });

    // Tri de la file : SÉVÉRITÉ d'abord (critique → informatif), puis
    // IDENTIFIANT alphabétique — ordre de lecture prévisible. La
    // criticité tronçon (scores hétérogènes) ne sert plus que de
    // dernier départage : elle donnait une file en apparence
    // aléatoire alors que la sévérité était déjà filtrée.
    const criticite = (currentSynthese && currentSynthese.criticite_troncons) || {};
    const _poidsSev = { critique: 4, majeure: 3, mineure: 1, informatif: 0 };
    const _cleTri = (it) => String(it.properties.id_conduite || it.properties.cle_anomalie || '');
    currentQueueList.sort((a, b) => {
        const sa = _poidsSev[a.properties.severite] || 0;
        const sb = _poidsSev[b.properties.severite] || 0;
        if (sb !== sa) return sb - sa;
        const ka = _cleTri(a), kb = _cleTri(b);
        const cmp = ka.localeCompare(kb, 'fr', { numeric: true });
        if (cmp !== 0) return cmp;
        const ca = (criticite[a.properties.id_conduite] || {}).score || 0;
        const cb = (criticite[b.properties.id_conduite] || {}).score || 0;
        return cb - ca;
    });

    // Compteur « visibles / total » sur l'option du bassin actif :
    // rend visible ce que les filtres masquent (ex. « 34/44 » au lieu
    // du « 44 » du dropdown qui semblait contredire la file).
    _majCompteurBassinVisible();

    // Rendu immédiat de la file : fiche, compteur, tableau — la liste
    // n'attend plus la création des markers.
    currentQueueIndex = 0;
    if (currentQueueList.length > 0) {
        afficherFicheAnomalie(currentQueueList[0], false);
    } else {
        if (highlightMarker) {
            map.removeLayer(highlightMarker);
            highlightMarker = null;
        }
        effacerContexteReseau();
        const hintElVide = document.getElementById('top-action-hint');
        if (hintElVide) hintElVide.innerHTML = _topActionGlobalHtml || '';
        document.getElementById('fiche-container').innerHTML = `
            <div style="color:var(--text-muted); text-align:center; padding:40px 10px;">
                Aucune anomalie ne correspond aux filtres sélectionnés.
            </div>
        `;
    }
    mettreAJourCompteurQueue();
    remplirTableauRecapitulatif();

    // Passe 2 — markers par lots de 400 (setTimeout laisse respirer
    // l'UI entre les lots). fitBounds en tout dernier, sans animation :
    // fitBounds animé + markercluster en vol = crash interne
    // hasLayer(undefined).
    const file = currentQueueList;
    const LOT = 400;
    let i = 0;
    const suite = () => {
        if (_req !== _filtreReq) return; // filtrage plus récent en cours
        const fin = Math.min(i + LOT, file.length);
        const lot = [];
        for (; i < fin; i++) {
            const m = creerMarqueurAnomalie(file[i]);
            file[i].marker = m;
            lot.push(m);
        }
        if (lot.length) clusterGroup.addLayers(lot);
        if (i < file.length) {
            setTimeout(suite, 0);
        } else if (bounds.isValid() && file.length > 0) {
            globalBoundsReseau = qualiteEmpriseReseau() || bounds;
            map.fitBounds(bounds, { padding: [30, 30], maxZoom: zoomCarte(16), animate: false });
        }
    };
    suite();
}

// 6. Navigation dans la file

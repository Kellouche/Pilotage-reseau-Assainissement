/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-14
 * Objet : Utilitaires de formatage monétaire DZD, cockpit view, overlays et menus navbar
 * ================================================================================
 */

// ==============================================================================
        // GARDE DE SESSION GLOBALE — sur 401 d'un endpoint /api/ (hors /auth/) :
        // 1. tentative de refresh transparent via /api/v1/auth/refresh (refresh_token
        //    valable 30 j alors que l'access_token expire après 7 j) ;
        // 2. si le refresh échoue, purge des jetons et redirection /login —
        //    au lieu d'erreurs « Erreur 401 » cryptiques dans les modules.
        // ==============================================================================
        (function() {
            var _fetchNatif = window.fetch;
            var _refreshEnCours = null;

            function _urlDe(input) {
                return typeof input === 'string' ? input : ((input && input.url) || '');
            }

            function _purgerSession() {
                localStorage.removeItem('swmm_access_token');
                localStorage.removeItem('swmm_refresh_token');
                document.cookie = 'access_token=; path=/; max-age=0';
                document.cookie = 'refresh_token=; path=/; max-age=0';
            }

            function _refreshSession() {
                if (!_refreshEnCours) {
                    var rt = localStorage.getItem('swmm_refresh_token');
                    _refreshEnCours = _fetchNatif('/api/v1/auth/refresh', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        credentials: 'include',
                        body: JSON.stringify(rt ? { refresh_token: rt } : {})
                    }).then(function(r) {
                        if (!r.ok) return false;
                        return r.json().then(function(d) {
                            if (!d || !d.access_token) return false;
                            localStorage.setItem('swmm_access_token', d.access_token);
                            if (d.refresh_token) localStorage.setItem('swmm_refresh_token', d.refresh_token);
                            document.cookie = 'access_token=' + d.access_token + '; path=/; max-age=604800; SameSite=Lax';
                            return true;
                        });
                    }).catch(function() { return false; })
                      .then(function(ok) { _refreshEnCours = null; return ok; });
                }
                return _refreshEnCours;
            }

            function _redirectLogin() {
                if (!window.__sessionRedirectEnCours) {
                    window.__sessionRedirectEnCours = true;
                    _purgerSession();
                    window.location.href = '/login';
                }
            }

            function _avecNouveauJeton(input, init) {
                var token = localStorage.getItem('swmm_access_token');
                if (!token) return null;
                var init2 = {};
                if (init) { for (var k in init) init2[k] = init[k]; }
                var h = new Headers(init2.headers || (input && input.headers) || {});
                h.set('Authorization', 'Bearer ' + token);
                init2.headers = h;
                return [input, init2];
            }

            function _csrfDepuisCookie() {
                var m = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
                return m ? decodeURIComponent(m[1]) : null;
            }

            function _injecterCsrf(input, init) {
                // P0-06 : les requêtes mutantes /api/ renvoient le jeton CSRF
                // (double-submit cookie) — exigé par le middleware quand
                // l'auth passe par cookie. Sans effet pour les appels Bearer.
                try {
                    var url = _urlDe(input);
                    var methode = ((init && init.method) ||
                                   (input && input.method) || 'GET').toUpperCase();
                    if (url.indexOf('/api/') === -1 ||
                        ['GET', 'HEAD', 'OPTIONS'].indexOf(methode) !== -1) {
                        return [input, init];
                    }
                    var jeton = _csrfDepuisCookie();
                    if (!jeton) return [input, init];
                    var init2 = {};
                    if (init) { for (var k in init) init2[k] = init[k]; }
                    var h = new Headers(init2.headers || (input && input.headers) || {});
                    if (!h.has('X-CSRF-Token')) h.set('X-CSRF-Token', jeton);
                    init2.headers = h;
                    return [input, init2];
                } catch (e) {
                    return [input, init];
                }
            }

            window.fetch = function(input, init) {
                var inj = _injecterCsrf(input, init);
                input = inj[0]; init = inj[1];
                return _fetchNatif.call(this, input, init).then(function(reponse) {
                    try {
                        var url = _urlDe(input);
                        if (reponse.status !== 401 ||
                            url.indexOf('/api/') === -1 ||
                            url.indexOf('/api/v1/auth/') !== -1) {
                            return reponse;
                        }
                        return _refreshSession().then(function(ok) {
                            if (!ok) { _redirectLogin(); return reponse; }
                            var retry = _avecNouveauJeton(input, init);
                            if (!retry) { _redirectLogin(); return reponse; }
                            return _fetchNatif(retry[0], retry[1]);
                        });
                    } catch (e) {
                        return reponse;
                    }
                });
            };
        })();

// ==============================================================================
        // FONCTIONS UTILITAIRES DE FORMATAGE HYDRAULIQUE & COMPTABLE (RÉFÉRENTIELS TECHNIQUES)
        // ==============================================================================
        window.formaterNombre = function(val, decimales = 3) {
            if (val === null || val === undefined || isNaN(Number(val))) {
                return (0).toFixed(decimales).replace('.', ',');
            }
            const num = Number(val);
            return num.toLocaleString('fr-FR', {
                minimumFractionDigits: decimales,
                maximumFractionDigits: decimales
            });
        };

        window.formaterCoutDZD = function(val, avecDecimales = true) {
            if (val === null || val === undefined || isNaN(Number(val))) {
                return avecDecimales ? '0,00 DA' : '0 DA';
            }
            const num = Number(val);
            const s = num.toLocaleString('fr-FR', {
                minimumFractionDigits: avecDecimales ? 2 : 0,
                maximumFractionDigits: avecDecimales ? 2 : 0
            });
            return `${s} DA`;
        };

        // Montant numérique sans unité : l'unité doit figurer dans l'en-tête de colonne
        window.formaterMontant = function(val, decimales = 2) {
            const num = Number(val || 0);
            return num.toLocaleString('fr-FR', {
                minimumFractionDigits: decimales,
                maximumFractionDigits: decimales
            });
        };

        // Pré-cadrage instantané : utiliser la dernière emprise réseau mémorisée pour éviter
        // l'affichage transitoire de la carte à zoom 13 avec grandes écritures régionales OSM.
        let savedBbox = null;
        try {
            const rawBbox = localStorage.getItem('swmm_last_bbox');
            if (rawBbox) {
                const parsed = JSON.parse(rawBbox);
                if (Array.isArray(parsed) && parsed.length === 2 && Array.isArray(parsed[0]) && Array.isArray(parsed[1])) {
                    savedBbox = parsed;
                }
            }
        } catch (_) {}

        let carte = L.map('map', {
            maxZoom: 22,
            zoomSnap: 0.5,
            zoomDelta: 0.5
        });
        if (savedBbox) {
            carte.fitBounds(savedBbox);
        } else {
            carte.setView([36.15, 1.33], 15);
        }
        window.carte = carte;
        window._fondOSM = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap',
            maxZoom: 22,
            maxNativeZoom: 19
        }).addTo(carte);
        if (carte.attributionControl) {
            carte.attributionControl.setPosition('bottomleft');
        }

        // Hiérarchie cartographique des Panes Leaflet (z-index)
        // 1. Sous-bassins versants Voronoï (fond géométrique)
        if (!carte.getPane('voronoiPane')) {
            const p = carte.createPane('voronoiPane');
            p.style.zIndex = 410;
        }
        // 2. Bassins Versants (Prend le dessus sur les Voronoï)
        if (!carte.getPane('bassinsPane')) {
            const p = carte.createPane('bassinsPane');
            p.style.zIndex = 430;
        }
        // 3. Réseau physique brut : Conduites
        if (!carte.getPane('pipesPane')) {
            const p = carte.createPane('pipesPane');
            p.style.zIndex = 450;
        }
        // 4. Réseau physique brut : Regards et Ouvrages
        if (!carte.getPane('nodesPane')) {
            const p = carte.createPane('nodesPane');
            p.style.zIndex = 470;
        }
        // 5. Résultats SWMM 5.2 : Conduites simulées
        if (!carte.getPane('swmmResultsPane')) {
            const p = carte.createPane('swmmResultsPane');
            p.style.zIndex = 620;
        }
        // 6. Résultats SWMM 5.2 : Regards simulés (surcharges orange & débordements rouge)
        if (!carte.getPane('swmmNodesPane')) {
            const p = carte.createPane('swmmNodesPane');
            p.style.zIndex = 650;
        }
        // 7. Infobulles et survol interactif au 1er plan absolu
        if (carte.getPane('tooltipPane')) {
            carte.getPane('tooltipPane').style.zIndex = 1000;
        }
        if (carte.getPane('popupPane')) {
            carte.getPane('popupPane').style.zIndex = 1100;
        }

        // Les couches « Conduites » et « Regards de visite » respectent
        // l'état décoché par défaut des cases de la sidebar : le groupe
        // n'est ajouté à la carte que si la case est cochée.
        const _coucheInitVisible = (id) => {
            const el = document.getElementById(id);
            return el ? el.checked : true;
        };
        let couches = {
            conduites: (_coucheInitVisible('f-conduites') ? L.layerGroup().addTo(carte) : L.layerGroup()),
            regards: (_coucheInitVisible('f-regards') ? L.layerGroup().addTo(carte) : L.layerGroup()),
            rejets: L.layerGroup().addTo(carte),
            stations: L.layerGroup().addTo(carte),
            step: L.layerGroup().addTo(carte),
            ouvrages: L.layerGroup().addTo(carte),
            bassins: L.layerGroup().addTo(carte),
            orphelins: L.layerGroup(),
            incidents: L.layerGroup().addTo(carte),
            subcatchments: L.layerGroup().addTo(carte),
            res_conduites: L.featureGroup().addTo(carte),
            res_regards: L.featureGroup().addTo(carte),
            sens_ecoulement: L.layerGroup()
        };
        window.couches = couches;

        // ============================================================
        // MODE LOCAL — réseau sans projection (coords X/Y brutes)
        // ============================================================
        // Leaflet fige le CRS à l'instanciation, mais map.options.crs est
        // relu à chaque projection : on permute EPSG:3857 ↔ CRS.Simple à
        // chaud — tuiles OSM ↔ grille X/Y + échelle custom, badge dédié.
        window._carteModeLocal = false;
        window._uniteReseau = 'm';

        function _lireBboxMode(local) {
            try {
                const raw = localStorage.getItem(local ? 'swmm_last_bbox_local' : 'swmm_last_bbox');
                const p = raw ? JSON.parse(raw) : null;
                return (Array.isArray(p) && p.length === 2) ? p : null;
            } catch (_) { return null; }
        }

        function _pasGrilleNice(brut) {
            if (!(brut > 0) || !isFinite(brut)) return 100;
            const p = Math.pow(10, Math.floor(Math.log10(brut)));
            const r = brut / p;
            return (r < 1.5 ? 1 : (r < 3.5 ? 2 : (r < 7.5 ? 5 : 10))) * p;
        }

        function _fmtCoordLocale(v) {
            const a = Math.abs(v);
            if (a >= 10000) return Math.round(v).toString();
            if (a >= 100) return v.toFixed(0);
            if (a >= 1) return v.toFixed(1);
            return v.toPrecision(2);
        }

        // Grille X/Y : lignes + étiquettes de coordonnées dans chaque tuile.
        // NB : createTile est une MÉTHODE (pas une option) → GridLayer.extend.
        function _creerGrilleLocale(carteRef) {
            return new (L.GridLayer.extend({
                options: { tileSize: 256, updateWhenZooming: false, keepBuffer: 1, minZoom: -12, maxZoom: 24 }, // zoom < 0 (P6-10)
                createTile: function (coords) {
                    const tile = document.createElement('div');
                    tile.style.cssText = 'width:256px;height:256px;'; // position : .leaflet-tile (absolute)
                    const z = coords.z;
                    const nw = carteRef.unproject([coords.x * 256, coords.y * 256], z);
                    const se = carteRef.unproject([(coords.x + 1) * 256, (coords.y + 1) * 256], z);
                    const x0 = Math.min(nw.lng, se.lng), x1 = Math.max(nw.lng, se.lng);
                    const y0 = Math.min(nw.lat, se.lat), y1 = Math.max(nw.lat, se.lat);
                    const pa = carteRef.project(L.latLng(0, 0), z);
                    const pb = carteRef.project(L.latLng(0, 1), z);
                    const pxUnite = Math.abs(pb.x - pa.x) || 1;
                    const pas = _pasGrilleNice(80 / pxUnite);
                    const NS = 'http://www.w3.org/2000/svg';
                    const svg = document.createElementNS(NS, 'svg');
                    svg.setAttribute('width', '256'); svg.setAttribute('height', '256');
                    svg.setAttribute('viewBox', '0 0 256 256');
                    svg.style.cssText = 'position:absolute;inset:0;pointer-events:none;';
                    const dLignes = [];
                    const etiquette = (gx, gy, txt, ancres) => {
                        const t = document.createElementNS(NS, 'text');
                        t.setAttribute('x', gx); t.setAttribute('y', gy);
                        t.setAttribute('fill', '#94a3b8'); t.setAttribute('font-size', '9');
                        t.setAttribute('font-family', 'monospace'); t.setAttribute('opacity', '0.85');
                        t.textContent = txt; svg.appendChild(t);
                    };
                    // Graduations X (lignes verticales)
                    for (let x = Math.ceil(x0 / pas) * pas; x <= x1 + pas * 1e-6; x += pas) {
                        const pH = carteRef.project(L.latLng(y0, x), z);
                        const pB = carteRef.project(L.latLng(y1, x), z);
                        const vx = pH.x - coords.x * 256;
                        if (vx < -2 || vx > 258) continue;
                        dLignes.push(`M${vx.toFixed(1)},${(pH.y - coords.y * 256).toFixed(1)} L${vx.toFixed(1)},${(pB.y - coords.y * 256).toFixed(1)}`);
                        etiquette(vx + 2, 10, 'X=' + _fmtCoordLocale(x));
                    }
                    // Graduations Y (lignes horizontales)
                    for (let y = Math.ceil(y0 / pas) * pas; y <= y1 + pas * 1e-6; y += pas) {
                        const pG = carteRef.project(L.latLng(y, x0), z);
                        const pD = carteRef.project(L.latLng(y, x1), z);
                        const hy = pG.y - coords.y * 256;
                        if (hy < -2 || hy > 258) continue;
                        dLignes.push(`M${(pG.x - coords.x * 256).toFixed(1)},${hy.toFixed(1)} L${(pD.x - coords.x * 256).toFixed(1)},${hy.toFixed(1)}`);
                        etiquette(2, hy - 2, 'Y=' + _fmtCoordLocale(y));
                    }
                    if (dLignes.length) {
                        const path = document.createElementNS(NS, 'path');
                        path.setAttribute('d', dLignes.join(' '));
                        path.setAttribute('stroke', 'rgba(100,116,139,0.35)');
                        path.setAttribute('stroke-width', '1');
                        path.setAttribute('fill', 'none');
                        svg.appendChild(path);
                    }
                    tile.appendChild(svg);
                    return tile;
                }
            }))();
        }

        // Échelle custom : CRS.Simple rend map.distance() inexploitable —
        // on mesure les px/unité via project() et on choisit une distance
        // « ronde » proche de 100 px.
        function _controleEchelleLocale() {
            const ctrl = L.control({ position: 'bottomleft' });
            ctrl.onAdd = function (map) {
                const div = L.DomUtil.create('div', 'echelle-locale');
                div.style.cssText = 'background:rgba(255,255,255,.88);padding:2px 9px;' +
                    'font:600 11px monospace;color:#334155;border-radius:4px;' +
                    'border:1px solid rgba(100,116,139,.4);pointer-events:none;';
                const maj = () => {
                    try {
                        const c = map.getCenter(), z = map.getZoom();
                        const p1 = map.project(L.latLng(c.lat, c.lng), z);
                        const p2 = map.project(L.latLng(c.lat, c.lng + 1), z);
                        const pxUnite = Math.abs(p2.x - p1.x) || 1;
                        const pas = _pasGrilleNice(100 / pxUnite);
                        const u = (window._uniteReseau === 'ft') ? 'ft' : 'm';
                        div.textContent = _fmtCoordLocale(pas) + ' ' + u;
                        div.title = 'Échelle indicative — réseau non géoréférencé';
                    } catch (_) {}
                };
                map.on('zoomend moveend resize', maj);
                setTimeout(maj, 0);
                return div;
            };
            return ctrl;
        }

        function _badgeModeLocal(actif) {
            let b = document.getElementById('badge-mode-local');
            if (actif && !b) {
                b = document.createElement('span');
                b.id = 'badge-mode-local';
                b.textContent = ' non géoréférencé';
                b.style.cssText = 'background:rgba(245,158,11,.18);color:#fbbf24;' +
                    'border:1px solid rgba(245,158,11,.5);border-radius:10px;' +
                    'padding:1px 8px;font-size:0.72rem;font-weight:600;' +
                    'margin-left:8px;white-space:nowrap;';
                b.title = 'Réseau sans projection : coordonnées locales, fond de carte désactivé';
                const lbl = document.getElementById('topbar-project-label');
                (lbl && lbl.parentNode ? lbl.parentNode : document.body).appendChild(b);
            } else if (!actif && b) {
                b.remove();
            }
        }

        // Bascule à chaud EPSG:3857 ↔ CRS.Simple (voir note ci-dessus).
        window.basculerModeReseauLocal = function (actif, unite, bbox) {
            actif = !!actif;
            if (unite === 'ft' || unite === 'm') window._uniteReseau = unite;
            if (window._carteModeLocal === actif) return;
            window._carteModeLocal = actif;
            try {
                if (actif) {
                    if (window._fondOSM && carte.hasLayer(window._fondOSM)) {
                        carte.removeLayer(window._fondOSM);
                    } // Mention OSM comptée deux fois à l'init : la retirer sans fond (P6-10).
                    if (carte.attributionControl) carte.attributionControl.removeAttribution('© OpenStreetMap');
                    carte.options.crs = L.CRS.Simple;
                    if (!window._grilleLocale) window._grilleLocale = _creerGrilleLocale(carte);
                    if (!carte.hasLayer(window._grilleLocale)) window._grilleLocale.addTo(carte);
                    if (!window._ctrlEchelleLocale) {
                        window._ctrlEchelleLocale = _controleEchelleLocale();
                        window._ctrlEchelleLocale.addTo(carte);
                    }
                } else {
                    if (window._grilleLocale && carte.hasLayer(window._grilleLocale)) {
                        carte.removeLayer(window._grilleLocale);
                    }
                    if (window._ctrlEchelleLocale) {
                        carte.removeControl(window._ctrlEchelleLocale);
                        window._ctrlEchelleLocale = null;
                    }
                    carte.options.crs = L.CRS.EPSG3857;
                    if (window._fondOSM && !carte.hasLayer(window._fondOSM)) {
                        window._fondOSM.addTo(carte);
                    }
                }
                _badgeModeLocal(actif);
                // P6-10 — reset:true : origine pixel de l'ancien CRS périmée (grille partielle).
                const bb = (Array.isArray(bbox) && bbox.length === 2) ? bbox : _lireBboxMode(actif);
                const b = bb ? L.latLngBounds(bb) : null;
                carte.setView(b ? b.getCenter() : (actif ? [0, 0] : [36.15, 1.33]), b ? Math.min(carte.getBoundsZoom(
                    b, false, L.point(80, 80)), actif ? 20 : 17) : (actif ? 2 : 15), { reset: true });
                setTimeout(() => { try { carte.invalidateSize(); } catch (_) {} }, 60);
            } catch (e) {
                console.warn('[carte] bascule mode local impossible :', e);
            }
        };

        // Fonction certifiée de calcul du rayon des ouvrages spéciaux et orphelins proportionnel au niveau de zoom
        function calculerRayonOuvrageSpecial(zoom) {
            if (zoom <= 13) return 4.5;
            if (zoom <= 15) return 6.0;
            if (zoom <= 17) return 8.0;
            if (zoom <= 19) return 10.0;
            return 12.0;
        }
        window.calculerRayonOuvrageSpecial = calculerRayonOuvrageSpecial;

        // Écouteur de zoom pour ajuster dynamiquement la taille des ouvrages orphelins et connectés
        carte.on('zoomend', function() {
            const z = carte.getZoom();
            const r = calculerRayonOuvrageSpecial(z);
            carte.eachLayer(function(l) {
                if (l.options && l.options.className === 'orphan-zoom-marker' && typeof l.setRadius === 'function') {
                    l.setRadius(r);
                }
            });
        });

        // ============================================================
        // GESTIONNAIRE STRICT D'INFOBULLE UNIQUE (ANTI-CHEVAUCHEMENT LEAFLET SANS CASSE DU DOM)
        // ============================================================
        let _activeGlobalTooltip = null;

        carte.on('tooltipopen', function(e) {
            // S'il y a déjà une infobulle ouverte différente, on la ferme proprement via l'API Leaflet
            if (_activeGlobalTooltip && _activeGlobalTooltip !== e.tooltip) {
                try {
                    if (_activeGlobalTooltip._source && typeof _activeGlobalTooltip._source.closeTooltip === 'function') {
                        _activeGlobalTooltip._source.closeTooltip();
                    } else if (typeof _activeGlobalTooltip.close === 'function') {
                        _activeGlobalTooltip.close();
                    }
                } catch(_) {}
            }
            _activeGlobalTooltip = e.tooltip;

            // Garantir que le tooltip actif est bien visible sans style display parasite
            if (e.tooltip && e.tooltip._container) {
                e.tooltip._container.style.display = '';
            }
        });

        carte.on('tooltipclose', function(e) {
            if (_activeGlobalTooltip === e.tooltip) {
                _activeGlobalTooltip = null;
            }
        });

        // Fermer proprement toutes les infobulles lors des déplacements cartographiques ou clics via l'API Leaflet
        carte.on('zoomstart movestart dragstart click', function() {
            _activeGlobalTooltip = null;
            carte.eachLayer(function(l) {
                if (typeof l.closeTooltip === 'function') {
                    try { l.closeTooltip(); } catch(e) {}
                }
            });
        });

        function basculerCoucheBassins(checked) {
            if (checked) couches.bassins.addTo(carte);
            else carte.removeLayer(couches.bassins);
        }

        function basculerCoucheOrphelins(checked) {
            if (checked) couches.orphelins.addTo(carte);
            else carte.removeLayer(couches.orphelins);
        }

        // Couche pour les clusters détectés
        let clusterCouche = L.layerGroup().addTo(carte);
        
        // Référence globale vers le layer Leaflet des clusters (pour synchro dropdown)
        let _activeClusterLayer = null;
        let _selectedClusterId = null;
        // Map clusterId -> bounds du bassin
        let _bassinBounds = {};

        ['conduites', 'regards', 'rejets', 'stations', 'step', 'ouvrages', 'bassins', 'incidents'].forEach(type => {
            const el = document.getElementById('f-' + type);
            if (el) {
                el.onchange = (e) => {
                    const chk = e.target.checked;
                    if (couches[type]) {
                        if (chk && !carte.hasLayer(couches[type])) couches[type].addTo(carte);
                        else if (!chk && carte.hasLayer(couches[type])) carte.removeLayer(couches[type]);
                    }
                };
            }
        });

        // ==========================================
        // LÉGENDE INTERACTIVE CARTE SWMM 5.2 (POINT 1)
        // ==========================================
        let simulationLegendControl = L.control({ position: 'bottomright' });

        simulationLegendControl.onAdd = function(map) {
            const div = L.DomUtil.create('div', 'sim-legend-container');
            div.id = 'sim-floating-legend';
            div.style.display = 'none'; // Masqué par défaut : n'apparaît que suite à une simulation
            div.innerHTML = `
                <div style="background: rgba(15, 23, 42, 0.92); backdrop-filter: blur(8px); border: 1px solid rgba(255, 255, 255, 0.15); border-radius: 10px; padding: 10px 14px; color: #f8fafc; font-family: inherit; font-size: 11px; width: 235px; box-shadow: 0 10px 25px rgba(0,0,0,0.5);">
                    <div style="display: flex; align-items: center; justify-content: space-between; font-weight: 800; font-size: 11.5px; color: #38bdf8; border-bottom: 1px solid rgba(255,255,255,0.1); padding-bottom: 5px; margin-bottom: 8px;">
                        <span><i class="fas fa-layer-group me-1"></i> Légende SWMM 5.2</span>
                        <button onclick="basculerAffichageLegende(event)" id="btn-toggle-legend" style="background: transparent; border: none; color: #94a3b8; cursor: pointer; font-size: 12px; font-weight: bold; padding: 0 4px;" title="Réduire / Agrandir">—</button>
                    </div>
                    <div id="sim-legend-body">
                        <!-- Taux de charge conduites -->
                        <div style="font-weight: 700; color: #cbd5e1; margin-bottom: 4px;">Charge Conduites (Q / Qmax) :</div>
                        <div style="display: flex; align-items: center; gap: 7px; margin-bottom: 2px;"><span style="display:inline-block; width:14px; height:4px; background:#06b6d4; border-radius:2px;"></span> &lt; 50% (Normal / Libre)</div>
                        <div style="display: flex; align-items: center; gap: 7px; margin-bottom: 2px;"><span style="display:inline-block; width:14px; height:4px; background:#10b981; border-radius:2px;"></span> 50 - 80% (Modéré)</div>
                        <div style="display: flex; align-items: center; gap: 7px; margin-bottom: 2px;"><span style="display:inline-block; width:14px; height:4px; background:#f59e0b; border-radius:2px;"></span> 80 - 100% (Critique)</div>
                        <div style="display: flex; align-items: center; gap: 7px; margin-bottom: 8px;"><span style="display:inline-block; width:14px; height:4px; background:#ef4444; border-radius:2px;"></span> ≥ 100% (Surcharge / sous pression)</div>

                        <!-- Comportement des Regards -->
                        <div style="font-weight: 700; color: #cbd5e1; margin-bottom: 4px;">Regards de Visite :</div>
                        <div style="display: flex; align-items: center; gap: 7px; margin-bottom: 3px;"><span style="display:inline-block; width:11px; height:11px; background:#ea580c; border-radius:50%; border:2px solid #ffffff;"></span> Surcharge (dans la cheminée)</div>
                        <div style="display: flex; align-items: center; gap: 7px; margin-bottom: 8px;"><span style="display:inline-block; width:11px; height:11px; background:#dc2626; border-radius:50%; border:2px solid #ffffff;"></span> Débordement (eau déversée au sol)</div>
                        <div id="sim-legend-dwf-marker-row" style="display:none; align-items: center; gap: 7px; margin-bottom: 8px;"><span style="display:inline-block; width:11px; height:11px; background:#0284c7; border-radius:50%; border:2px solid #06b6d4; box-shadow:0 0 5px #06b6d4;"></span> Regard avec apport DWF</div>

                        <!-- LOT P1.5.3 — traçabilité des apports DWF injectés -->
                        <div id="sim-legend-dwf-info" style="display:none; margin-top: 8px; padding-top: 6px; border-top: 1px solid rgba(52,211,153,0.3); font-size: 10.5px; color: #6ee7b7;"></div>
                    </div>
                </div>
            `;
            return div;
        };

        simulationLegendControl.addTo(carte);
        if (typeof window.actualiserLegendeDwf === 'function' && window._dernierResultatSimulation) {
            window.actualiserLegendeDwf(window._dernierResultatSimulation);
        }

        // ==========================================
        // BARRE D'OUTILS D'ÉDITION HYDRAULIQUE (CONTRÔLE LEAFLET INTÉGRÉ)
        // Ancrée en haut à droite (topright)
        // ==========================================
        let editToolbarControl = L.control({ position: 'topright' });

        editToolbarControl.onAdd = function(map) {
            const tb = document.getElementById('main-edit-toolbar');
            if (tb) {
                L.DomEvent.disableClickPropagation(tb);
                L.DomEvent.disableScrollPropagation(tb);
                return tb;
            }
            const div = L.DomUtil.create('div', 'edit-toolbar');
            div.id = 'main-edit-toolbar';
            return div;
        };

        editToolbarControl.addTo(carte);

        window.basculerAffichageLegende = function(e) {
            if (e) e.stopPropagation();
            const body = document.getElementById('sim-legend-body');
            const btn = document.getElementById('btn-toggle-legend');
            if (body && btn) {
                if (body.style.display === 'none') {
                    body.style.display = 'block';
                    btn.innerText = '—';
                } else {
                    body.style.display = 'none';
                    btn.innerText = '+';
                }
            }
        };

        setTimeout(() => {
            const legEl = document.getElementById('sim-floating-legend');
            if (legEl) L.DomEvent.disableClickPropagation(legEl);
        }, 500);

        // Fonction pour afficher/masquer l'overlay de chargement avec timeout de sécurité.
        // timeoutMs : durée avant masquage automatique en cas de blocage
        // (25 s par défaut ; le chargement projet/sectorisation passe une
        // durée longue — l'overlay doit rester jusqu'à la fin réelle).
        function montrerChargement(afficher, message = 'Chargement des données...', timeoutMs = 25000) {
            const overlay = document.getElementById('loading-overlay');
            if (!overlay) return;
            const txtEl = document.getElementById('loading-overlay-text');
            if (txtEl && message) txtEl.textContent = message;
            if (afficher) {
                overlay.style.display = 'flex';
                if (window._loadingSafetyTimer) clearTimeout(window._loadingSafetyTimer);
                window._loadingSafetyTimer = setTimeout(() => {
                    if (overlay && overlay.style.display === 'flex') {
                        overlay.style.display = 'none';
                        console.warn('Timeout de sécurité : overlay de chargement masqué automatiquement.');
                    }
                }, timeoutMs);
            } else {
                if (window._loadingSafetyTimer) clearTimeout(window._loadingSafetyTimer);
                overlay.style.display = 'none';
                if (window.carte) {
                    setTimeout(() => { try { window.carte.invalidateSize(); } catch(e) {} }, 50);
                }
            }
        }

        // Met à jour uniquement le message de l'overlay visible, sans
        // réarmer le minuteur de sécurité ni changer la visibilité.
        window.majMessageChargement = function(message) {
            const txtEl = document.getElementById('loading-overlay-text');
            const overlay = document.getElementById('loading-overlay');
            if (txtEl && overlay && overlay.style.display === 'flex' && message) {
                txtEl.textContent = message;
            }
        };

        // Restauration instantanée depuis le cache mémoire du navigateur (bfcache) sans recharger
        window.addEventListener('pageshow', (event) => {
            if (event.persisted) {
                montrerChargement(false);
            }
        });

        // ============================================================
        // BASCULE DE VUES DU COCKPIT (CARTO <-> QUALITÉ SANS RECHARGEMENT)
        // ============================================================
        window.basculerVueCockpit = function(vue) {
            const tabCarto = document.getElementById('tab-nav-carto');
            const tabQualite = document.getElementById('tab-nav-qualite');
            const workspace = document.getElementById('app-workspace');
            const containerQ = document.getElementById('container-qualite-cockpit');
            const iframeQ = document.getElementById('iframe-qualite');

            if (vue === 'qualite') {
                const topbar = document.getElementById('saas-topbar');
                if (topbar) topbar.style.display = 'none';

                if (tabCarto) {
                    tabCarto.style.color = '#cbd5e1';
                    tabCarto.style.background = 'transparent';
                    tabCarto.style.borderColor = 'transparent';
                }
                if (tabQualite) {
                    tabQualite.style.color = '#38bdf8';
                    tabQualite.style.background = 'rgba(56, 189, 248, 0.15)';
                    tabQualite.style.borderColor = 'rgba(56, 189, 248, 0.3)';
                }
                if (workspace) workspace.style.display = 'none';
                if (typeof montrerModalProjet === 'function') {
                    montrerModalProjet(false);
                }
                if (containerQ) {
                    containerQ.style.display = 'block';
                    containerQ.style.height = '100vh';
                    if (iframeQ && (!iframeQ.src || iframeQ.src === 'about:blank' || !iframeQ.src.includes('/qualite'))) {
                        // L'analyse qualité peut être longue (audit complet du
                        // réseau) : overlay de chargement jusqu'au load de l'iframe.
                        if (typeof montrerChargement === 'function') {
                            montrerChargement(true, 'Analyse qualité du réseau en cours…', 15 * 60 * 1000);
                            iframeQ.onload = function () {
                                if (typeof montrerChargement === 'function') montrerChargement(false);
                            };
                        }
                        iframeQ.src = '/qualite';
                    }
                }
                if (window.history && window.history.pushState) {
                    window.history.pushState({ tab: 'qualite' }, '', '/map?tab=qualite');
                }
            } else {
                const topbar = document.getElementById('saas-topbar');
                if (topbar) topbar.style.display = 'flex';

                if (tabCarto) {
                    tabCarto.style.color = '#38bdf8';
                    tabCarto.style.background = 'rgba(56, 189, 248, 0.15)';
                    tabCarto.style.borderColor = 'rgba(56, 189, 248, 0.3)';
                }
                if (tabQualite) {
                    tabQualite.style.color = '#cbd5e1';
                    tabQualite.style.background = 'transparent';
                    tabQualite.style.borderColor = 'transparent';
                }
                if (containerQ) {
                    containerQ.style.display = 'none';
                    containerQ.style.height = 'calc(100vh - 52px)';
                }
                if (workspace) {
                    workspace.style.display = 'flex';
                    if (typeof carte !== 'undefined' && carte) {
                        setTimeout(() => carte.invalidateSize(), 60);
                    }
                }
                if (window.history && window.history.pushState) {
                    window.history.pushState({ tab: 'carto' }, '', '/map');
                }
            }
        };

        window.addEventListener('popstate', (e) => {
            const params = new URLSearchParams(window.location.search);
            if (params.get('tab') === 'qualite') {
                basculerVueCockpit('qualite');
            } else {
                basculerVueCockpit('carto');
            }
        });

        if (window.location.search.includes('tab=qualite')) {
            setTimeout(() => basculerVueCockpit('qualite'), 100);
        }

// ==========================================
// PANNEAU D'INGÉNIERIE PLIABLE (style tiroir)
// ==========================================
window.basculeSidebarIngenierie = function() {
    const ws = document.getElementById('app-workspace');
    if (!ws) return;
    const replie = ws.classList.toggle('sidebar-collapsed');
    try { localStorage.setItem('drainpilot_sidebar_plie', replie ? '1' : '0'); } catch (e) {}
    // Laisser la transition CSS se terminer avant de recalculer la carte
    setTimeout(() => {
        try { if (window.carte && window.carte.invalidateSize) window.carte.invalidateSize(true); } catch (e) {}
        try { document.dispatchEvent(new Event('resize')); } catch (e) {}
        // Recentrer le panneau d'évolution hydraulique si l'utilisateur
        // ne l'a pas positionné manuellement
        try { if (window.recentrerTimeSliderSiNecessaire) window.recentrerTimeSliderSiNecessaire(); } catch (e) {}
    }, 300);
};

function _initialiserSidebarIngenierie() {
    try {
        if (localStorage.getItem('drainpilot_sidebar_plie') === '1') {
            const ws = document.getElementById('app-workspace');
            if (ws) {
                ws.classList.add('sidebar-collapsed');
                // La carte doit se recalculer sur la largeur libérée
                setTimeout(() => {
                    try { if (window.carte && window.carte.invalidateSize) window.carte.invalidateSize(true); } catch (e) {}
                }, 350);
            }
        }
    } catch (e) {}
}
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _initialiserSidebarIngenierie);
} else {
    _initialiserSidebarIngenierie();
}

// ==========================================
// EXCLUSION MUTUELLE DES MENUS TOPBAR
// (Bassin, Actions, Aide/Ressources, Profil connecté, BMS)
// ==========================================
window.fermerTousLesMenusTopbar = function(sauf) {
    // 1. Menu dynamique du bassin
    if (sauf !== 'bassin' && typeof window.fermerMenuBassin === 'function') {
        window.fermerMenuBassin();
    }
    // 2. Menu Actions & simulation
    if (sauf !== 'actions') {
        const d = document.getElementById('actions-dropdown');
        if (d) d.style.display = 'none';
    }
    // 3. Menu Aide & ressources
    if (sauf !== 'ressources') {
        const d = document.getElementById('resources-dropdown');
        if (d) d.style.display = 'none';
    }
    // 4. Menu Profil utilisateur connecté
    if (sauf !== 'profil') {
        const d = document.getElementById('user-profile-dropdown');
        if (d) d.style.display = 'none';
    }
    // 5. Infobulle/Popover BMS (alerte météo)
    if (sauf !== 'bms') {
        const pop = document.getElementById('topbar-bms-popover');
        if (pop) pop.style.display = 'none';
    }
};

// Fermeture centralisée de tous les menus lors d'un clic en dehors
document.addEventListener('click', function(e) {
    const cibles = [
        { btn: 'topbar-bassin-pill', menu: 'topbar-bassin-dropdown' },
        { btn: 'btn-actions-menu', menu: 'actions-dropdown' },
        { btn: 'btn-resources-menu', menu: 'resources-dropdown' },
        { btn: 'btn-user-profile-menu', menu: 'user-profile-dropdown' },
        { btn: 'topbar-bms-pill', menu: 'topbar-bms-popover' }
    ];

    let cliquDansUnMenu = false;
    for (let i = 0; i < cibles.length; i++) {
        const btn = document.getElementById(cibles[i].btn);
        const menu = document.getElementById(cibles[i].menu);
        if ((btn && btn.contains(e.target)) || (menu && menu.contains(e.target))) {
            cliquDansUnMenu = true;
            break;
        }
    }

    if (!cliquDansUnMenu && typeof window.fermerTousLesMenusTopbar === 'function') {
        window.fermerTousLesMenusTopbar(null);
    }
});

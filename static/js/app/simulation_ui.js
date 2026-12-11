/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-11 (P3-37 : ouvrage « déjà en place » au droit d'un regard)
 * Objet : Modale de simulation SWMM, sélection pluviométrique et raccordements orphelins
 * ================================================================================
 */

// P3-37 — libellés d'un ouvrage proche : « déjà en place » s'il est implanté
// au droit du regard (< 1 m, même seuil que la détection), sinon raccordement.
window._libelleRaccordementOuvrage = function(o) {
    const d = Number(o.distance_m);
    const enPlace = o.deja_en_place === true || (o.deja_en_place === undefined && Number.isFinite(d) && d < 1.0);
    const regard = o.regard_proche_id || '?';
    return {
        enPlace,
        position: enPlace ? `Au droit du regard ${regard} (déjà en place)`
            : `Distance : ${Number.isFinite(d) ? d.toLocaleString('fr-FR', { maximumFractionDigits: 1 }) : 'n.c.'} m du regard ${regard}`,
        cout: enPlace ? 'Activation sans travaux' : `Coût estimé : ${window.formaterCoutDZD(o.cout_estime_dzd)}`,
    };
};


window.dessinerRaccordementsOrphelinsSurCarte = function() {
            if (!window.carte) return;
            if (window._coucheRaccordementsOrphelins) {
                window.carte.removeLayer(window._coucheRaccordementsOrphelins);
            }
            window._coucheRaccordementsOrphelins = L.featureGroup();

            const chks = document.querySelectorAll('.sim-chk-ouvrage-orphelin');
            const candidats = window._ouvragesOrphelinsCandidats || [];
            let countActive = 0;

            chks.forEach(chk => {
                if (chk.checked) {
                    const idx = parseInt(chk.getAttribute('data-index'), 10);
                    const o = candidats[idx];
                    if (o && o.regard_coord_wgs84 && o.ouvrage_coord_wgs84) {
                        countActive++;
                        const rPt = o.regard_coord_wgs84; // [lat, lon]
                        const oPt = o.ouvrage_coord_wgs84; // [lat, lon]

                        // Ligne en tireté cyan vive représentant le raccordement physique projeté
                        const poly = L.polyline([rPt, oPt], {
                            color: '#06b6d4',
                            weight: 5,
                            dashArray: '8, 8',
                            opacity: 1.0,
                            pane: window.carte.getPane('swmmNodesPane') ? 'swmmNodesPane' : 'overlayPane'
                        });
                        const ro = window._libelleRaccordementOuvrage(o);
                        poly.bindTooltip(
                            `<b>${ro.enPlace ? 'Ouvrage existant déjà en place' : 'Variante 0 : raccordement opportuniste'}</b><br>` +
                            `<b>${o.nom}</b><br>${ro.position}<br>${ro.cout}`,
                            { sticky: true }
                        );

                        // Marqueur stylisé sur l'ouvrage orphelin avec dimensionnement dynamique ajusté au zoom
                        const curZoom = window.carte.getZoom ? window.carte.getZoom() : 15;
                        const rOuv = calculerRayonOuvrageSpecial(curZoom);
                        const markerOuv = L.circleMarker(oPt, { 
                            pane: window.carte.getPane('swmmNodesPane') ? 'swmmNodesPane' : 'overlayPane',
                            radius: rOuv,
                            color: '#ffffff',
                            fillColor: o.badge_color || '#a855f7',
                            weight: 2.5,
                            opacity: 1.0,
                            fillOpacity: 0.95,
                            className: 'orphan-zoom-marker'
                        });
                        markerOuv.bindTooltip(`<b>${o.nom}</b><br>${window._libelleRaccordementOuvrage(o).position}`, { direction: 'top', offset: [0, -6] });

                        window._coucheRaccordementsOrphelins.addLayer(poly);
                        window._coucheRaccordementsOrphelins.addLayer(markerOuv);
                    }
                }
            });

            if (countActive > 0) {
                window._coucheRaccordementsOrphelins.addTo(window.carte);
            }
        };

        window.chargerOuvragesOrphelinsProches = function(clusterId) {
            const orphSection = document.getElementById('sim-ouvrages-orphelins-section');
            const orphListe = document.getElementById('sim-ouvrages-liste');
            const countBadge = document.getElementById('sim-ouvrages-count-badge');
            if (!orphSection || !orphListe) return;

            if (!clusterId) {
                orphSection.style.display = 'none';
                if (window._coucheRaccordementsOrphelins && window.carte) {
                    window.carte.removeLayer(window._coucheRaccordementsOrphelins);
                }
                return;
            }

            orphListe.innerHTML = '<div style="font-size:0.75rem; color:#94a3b8;"><i class="fas fa-circle-notch fa-spin me-1"></i> Détection spatiale des ouvrages orphelins à proximité...</div>';
            orphSection.style.display = 'block';

            const token = localStorage.getItem('swmm_access_token');
            const headers = {};
            if (token) headers['Authorization'] = `Bearer ${token}`;

            fetch(`/api/v1/clusters/${clusterId}/ouvrages-proches?rayon_m=45`, { headers: headers, credentials: 'include' })
            .then(r => r.json())
            .then(data => {
                const ouvrages = data.ouvrages || [];
                window._ouvragesOrphelinsCandidats = ouvrages;

                if (ouvrages.length === 0) {
                    window._ouvragesOrphelinsCandidatsSelectionnes = [];
                    if (countBadge) {
                        countBadge.textContent = '0 ouvrage adjacent';
                    }
                    orphListe.innerHTML = '<div style="font-size:0.75rem; color:#94a3b8; padding: 6px 2px;"><i class="fas fa-info-circle me-1 text-info"></i> Aucun ouvrage spécial adjacent (&le; 45 m) pour ce bassin. Le modèle simulera l\'écoulement gravitaire pur sans dérivation artificielle.</div>';
                    orphSection.style.display = 'block';
                    if (window._coucheRaccordementsOrphelins && window.carte) {
                        window.carte.removeLayer(window._coucheRaccordementsOrphelins);
                    }
                    return;
                }

                if (countBadge) {
                    countBadge.textContent = `${ouvrages.length} ouvrage(s) détecté(s)`;
                }

                let html = '';
                ouvrages.forEach((o, i) => {
                    const ro = window._libelleRaccordementOuvrage(o);
                    html += `
                    <div style="background: rgba(30, 41, 59, 0.7); border: 1px solid rgba(148, 163, 184, 0.25); border-radius: 8px; padding: 9px 12px; transition: all 0.2s;">
                        <label style="display: flex; align-items: flex-start; gap: 10px; cursor: pointer; margin-bottom: 0;">
                            <input type="checkbox" class="sim-chk-ouvrage-orphelin" data-index="${i}" checked style="accent-color: #06b6d4; width: 17px; height: 17px; margin-top: 2px; cursor: pointer;">
                            <div style="flex: 1;">
                                <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                                    <span class="badge" style="background: ${o.badge_color}; color: #fff; font-size: 0.68rem; font-weight: 600;">${o.type_label}</span>
                                    <strong style="color: #f8fafc; font-size: 0.82rem;">${o.nom}</strong>
                                    <span style="color: #38bdf8; font-size: 0.74rem; font-weight: 600;">— ${ro.position}</span>
                                </div>
                                <div style="font-size: 0.72rem; color: #94a3b8; margin-top: 3px; display: flex; gap: 12px; flex-wrap: wrap;">
                                    ${ro.enPlace ? '' : '<span><i class="fas fa-arrows-alt-h me-1 text-info"></i> DN 600 mm recommandé</span>'}
                                    <span><i class="fas fa-coins me-1 text-warning"></i> <b style="color: #fbbf24;">${ro.cout}</b></span>
                                    <span style="color: #4ade80; font-weight: 600;"><i class="fas fa-shield-alt me-1"></i> Soulagement immédiat</span>
                                </div>
                            </div>
                        </label>
                    </div>`;
                });

                orphListe.innerHTML = html;
                orphSection.style.display = 'block';

                // Écouter les cases à cocher pour actualiser dynamiquement la carte
                document.querySelectorAll('.sim-chk-ouvrage-orphelin').forEach(input => {
                    input.addEventListener('change', () => {
                        window.dessinerRaccordementsOrphelinsSurCarte();
                    });
                });

                // Dessiner immédiatement les tracés en tiretés sur Leaflet
                window.dessinerRaccordementsOrphelinsSurCarte();
            })
            .catch(err => {
                console.warn('[Ouvrages orphelins] Erreur fetch:', err);
                orphSection.style.display = 'none';
            });
        };

        window.actualiserAlerteOuvrageDeporte = function(clusterId) {
            // 1. Détection intelligente des ouvrages orphelins proches (< 120 m)
            window.chargerOuvragesOrphelinsProches(clusterId);

            // 2. Gestion de l'exutoire déporté propre au cluster (fallback rétrocompatible)
            const box = document.getElementById('sim-deporte-box');
            if (!box) return;
            if (!clusterId || !window._clustersData || !window._clustersData.features) {
                box.style.display = 'none';
                return;
            }
            const f = window._clustersData.features.find(feat => 
                feat.properties && String(feat.properties.cluster_id) === String(clusterId) && (feat.properties.type === 'bassin_urbain' || feat.properties.type === 'exutoire')
            );
            if (f && f.properties && f.properties.est_deporte) {
                const p = f.properties;
                const dist = p.distance_regard_proche_m !== undefined ? p.distance_regard_proche_m + ' m' : 'quelques mètres';
                const regId = p.regard_proche_id || 'regard le plus proche';
                const nomOuv = p.nom || `Bassin ${clusterId}`;
                document.getElementById('sim-deporte-titre').innerHTML = `<i class="fas fa-exclamation-triangle me-1"></i> Ouvrage spécial déporté : ${nomOuv} (${dist})`;
                document.getElementById('sim-deporte-desc').innerHTML = `L'ouvrage <b>${nomOuv}</b> est géométriquement situé à <b>${dist}</b> du regard collecteur <b>${regId}</b> (distance supérieure au seuil topographique standard de 1.0 m).`;
                document.getElementById('sim-deporte-label-chk').innerHTML = `<b>Valider le raccordement hydraulique au regard amont ${regId}</b>`;
                document.getElementById('sim-chk-valider-raccordement').checked = true;
                box.style.display = 'block';
            } else {
                box.style.display = 'none';
            }
        };

        window.fermerModalSimulation = function() {
            const m = document.getElementById('modal-simulation');
            if (m) m.style.display = 'none';
            if (window.carte) {
                // S'assurer que le calque de résultats est bien affiché et les couches physiques masquées
                if (typeof clusterCouche !== 'undefined' && clusterCouche && carte.hasLayer(clusterCouche)) {
                    carte.removeLayer(clusterCouche);
                }
                if (carte.hasLayer(couches.conduites)) carte.removeLayer(couches.conduites);
                if (carte.hasLayer(couches.regards)) carte.removeLayer(couches.regards);
                if (!carte.hasLayer(couches.res_conduites)) couches.res_conduites.addTo(carte);
                if (!carte.hasLayer(couches.res_regards)) couches.res_regards.addTo(carte);

                // Afficher la légende interactive
                const leg = document.getElementById('sim-floating-legend');
                if (leg && window._dernierResultatSimulation) {
                    leg.classList.add('active-legend');
                    leg.style.display = 'block';
                    if (typeof window.actualiserLegendeDwf === 'function') {
                        window.actualiserLegendeDwf(window._dernierResultatSimulation);
                    }
                }

                // Déclencher un recentrage et zoom fluide précis sur la zone simulée
                setTimeout(() => {
                    carte.invalidateSize(true);
                    if (window._dernierResultatSimulation) {
                        if (typeof window.zoomerSurZoneSimulee === 'function') {
                            window.zoomerSurZoneSimulee(window._dernierResultatSimulation, 19);
                        } else {
                            zoomerSurZoneSimulee(window._dernierResultatSimulation);
                        }
                        mettreAJourIHMZoneSimulee(window._dernierResultatSimulation);
                    } else if (window._lastSimBounds && window._lastSimBounds.isValid && window._lastSimBounds.isValid()) {
                        carte.flyToBounds(window._lastSimBounds, {
                            padding: [35, 35],
                            maxZoom: 19,
                            duration: 1.0,
                            easeLinearity: 0.25
                        });
                    }
                }, 50);
            }
        };

        // ==========================================
        // GESTION DYNAMIQUE DE LA PLUVIOMÉTRIE (Référentiel ANRH / UHBC Chlef)
        // ==========================================
        // ATTENTION : `imax` = pic de l'HYÉTogramME (intensite_max_defaut du
        // scénario, valeur transmise comme intensite_max_mmh au moteur qui
        // recale la série dessus) — PAS l'i_max_15min IDF. Les anciennes
        // valeurs (74.9, 45.0…) étaient les ordinates IDF 15 min et
        // multipliaient la hauteur de pluie totale (ex. biennale ×2,7).
        // Ce dictionnaire n'est qu'un placeholder : onChangementStationPluie
        // le remplace par les valeurs de l'API à chaque ouverture de modale.
        window._scenariosPluieInfo = {
            'pluie_decennale': {
                imax: 60.23,
                station: 'Station ANRH Chlef Siège (010501)',
                duree: 4.0,
                note: 'Paramétrage ANRH Chlef Siège (UHBC) : Formule Montana I(t) = 9.334 · t⁻⁰·⁷⁴⁵ &bull; Hyétogramme Chicago centré (tc = 15 min) &bull; P₂₄ = 56.0 mm &bull; Hauteur cumulée P = 42.8 mm [Scénario de référence].'
            },
            'pluie_cinquantennale': {
                imax: 45.62,
                station: 'Station ANRH Chlef Siège (010501)',
                duree: 4.0,
                note: 'Crise Majeure Cinquantennale ANRH Chlef : Formule Montana I(t) = 15.795 · t⁻⁰·⁷⁶⁰ &bull; P₂₄ = 81.0 mm &bull; Hauteur cumulée P = 67.5 mm.'
            },
            'pluie_centennale': {
                imax: 55.0,
                station: 'Station ANRH Chlef Siège (010501)',
                duree: 4.0,
                note: 'Crue Historique Centennale ANRH Chlef : Formule Montana I(t) = 19.338 · t⁻⁰·⁷⁶⁴ &bull; P₂₄ = 94.0 mm &bull; Hauteur cumulée P = 81.0 mm.'
            },
            'pluie_biennale': {
                imax: 16.79,
                station: 'Station ANRH Chlef Siège (010501)',
                duree: 4.0,
                note: 'Pluie Courante Biennale ANRH Chlef : Formule Montana I(t) = 5.250 · t⁻⁰·⁷²⁰ &bull; P₂₄ = 34.0 mm &bull; Hauteur cumulée P = 26.0 mm.'
            },
            'pluie_orage_2h': {
                imax: 108.82,
                station: 'Station ANRH Chlef Siège (010501)',
                duree: 2.0,
                note: 'Orage d\'été brutal méditerranéen convectif concentré sur 60 min &bull; pic hyétogramme ≈ 108.8 mm/h (T ≈ 20 ans) &bull; cumul = 45 mm.'
            },
            'temps_sec_pur': {
                imax: 0.0,
                station: 'Régime d\'Étiage Sans Pluie',
                duree: 24.0,
                note: 'Temps Sec Pur : Transit exclusif du débit d\'étiage des eaux usées (DWF) sans apport pluvial &bull; I = 0 mm/h.'
            },
            'personnalise': {
                imax: 60.23,
                station: 'Profil Saisi par l\'Utilisateur',
                duree: 4.0,
                note: 'Pluie personnalisée proportionnelle : l\'hyétogramme est généré d\'après l\'intensité de pointe spécifiée par l\'ingénieur.'
            }
        };

        window.onChangementStationPluie = function(stationId) {
            const badge = document.getElementById('sim-pluvio-station-badge');
            if (badge) badge.innerText = 'Chargement station...';
            
            fetch(`/api/v1/simulations/scenarios?station_id=${encodeURIComponent(stationId)}`)
                .then(r => r.ok ? r.json() : null)
                .then(data => {
                    if (data && data.scenarios) {
                        const newScenInfo = {};
                        const stName = (data.station && data.station.nom) ? data.station.nom : stationId;
                        const stCode = (data.station && data.station.code_anrh) ? `(${data.station.code_anrh})` : '';
                        
                        data.scenarios.forEach(sc => {
                            // Ne pas utiliser `||` : intensite_max_defaut = 0
                            // (temps_sec_pur) est falsy et retomberait sur un
                            // défaut pluvieux — exactement le type de valeur
                            // fantôme que ce chantier élimine.
                            const _imaxApi = sc.intensite_max_defaut;
                            newScenInfo[sc.key] = {
                                imax: (_imaxApi === undefined || _imaxApi === null)
                                    ? ((((window._scenariosPluieInfo || {})[sc.key]) || {}).imax || 0)
                                    : _imaxApi,
                                station: `${stName} ${stCode}`,
                                duree: sc.duree_heures || 4.0,
                                note: sc.description || (sc.formule_montana ? `Formule Montana : ${sc.formule_montana}` : '')
                            };
                        });
                        window._scenariosPluieInfo = newScenInfo;

                        const scenSel = document.getElementById('sim-select-scenario');
                        const curVal = scenSel ? scenSel.value : 'pluie_decennale';
                        // Une intensité explicitement restaurée (Modifier sur
                        // une sim historique) ne doit pas être écrasée par le
                        // défaut du scénario — le flag est consommé une fois.
                        // Idem pour une intensité saisie par l'ingénieur
                        // (scénario « personnalise ») avant le retour de cette
                        // requête : sans cela la simulation partait avec le
                        // défaut 60.23 mm/h au lieu de la valeur saisie.
                        const _preserveImax = !!window._imaxPersonnaliseActif || curVal === 'personnalise';
                        window._imaxPersonnaliseActif = false;
                        window.onChangementScenarioPluie(curVal, _preserveImax);
                    }
                })
                .catch(err => {
                    console.warn("Erreur chargement scénarios station:", err);
                });
        };

        window.onChangementScenarioPluie = function(scenKey, preserveImax) {
            if (scenKey === 'bms_onm') {
                window.basculerModePluie('bms');
                return;
            }
            if (window._modePluieActif === 'bms') {
                window.basculerModePluie('projet');
            }
            const info = window._scenariosPluieInfo[scenKey] || window._scenariosPluieInfo['pluie_decennale'];
            const inp = document.getElementById('sim-input-intensite-max');
            // preserveImax : ne pas écraser une intensité explicitement
            // restaurée (ex. « Modifier » d'une sim historique) lors du
            // rechargement async des scénues depuis l'API.
            if (inp && !preserveImax) inp.value = info.imax;
            const badge = document.getElementById('sim-pluvio-station-badge');
            if (badge) badge.innerText = info.station;
            const noteText = document.getElementById('sim-pluvio-note-text');
            if (noteText) noteText.innerHTML = info.note;
            const dureeSel = document.getElementById('sim-select-duree');
            if (dureeSel && info.duree) {
                // Comparaison numérique : String(4) === "4" ne correspond pas
                // à <option value="4.0"> et viderait le select.
                const nD = parseFloat(info.duree);
                const optD = Array.from(dureeSel.options)
                    .find(o => Math.abs(parseFloat(o.value) - nD) < 1e-6);
                if (optD) dureeSel.value = optD.value;
            }
        };

        window.onChangementIntensitePluie = function(valStr) {
            const val = parseFloat(String(valStr).replace(',', '.'));
            const scenSel = document.getElementById('sim-select-scenario');
            const noteText = document.getElementById('sim-pluvio-note-text');
            const badge = document.getElementById('sim-pluvio-station-badge');
            if (isNaN(val) || val < 0) return;

            let matchedKey = null;
            for (const [k, s] of Object.entries(window._scenariosPluieInfo)) {
                if (k !== 'personnalise' && Math.abs(s.imax - val) < 0.05) {
                    matchedKey = k;
                    break;
                }
            }
            if (matchedKey && scenSel) {
                scenSel.value = matchedKey;
                const info = window._scenariosPluieInfo[matchedKey];
                if (badge) badge.innerText = info.station;
                if (noteText) noteText.innerHTML = info.note;
            } else if (scenSel) {
                scenSel.value = 'personnalise';
                if (badge) badge.innerText = 'Saisie Manuelle Utilisateur';
                if (noteText) noteText.innerHTML = `✏️ <b>Intensité personnalisée :</b> $I_{max} = ${val.toFixed(1)}\\text{ mm/h}$ &bull; Hyétogramme SWMM proportionnel &bull; Débit rationnel attendu $Q_{rat} = \\frac{C \\cdot I \\cdot A}{360}$.`;
            }
        };

        // ==========================================
        // RÉFÉRENTIELS DYNAMIQUES (stations pluvio & typologies de sol)
        // ==========================================
        // Les sélecteurs sont peuplés depuis l'API : une option codée en
        // dur peut diverger du référentiel moteur — ex. un id de station
        // inconnu fait retomber silencieusement le calcul sur Chlef Siège
        // tout en affichant le nom choisi (valeur fantôme).
        window._typoMapImperv = {
            'centre_urbain_dense': 85, 'habitat_collectif': 75,
            'habitat_mixte': 65, 'habitat_individuel': 50,
            'zone_activites_indus': 80, 'periurbain_semi_rural': 35,
            'espaces_verts_friches': 15
        };
        // Alias des anciens ids de stations (interface < référentiel) →
        // ids canoniques. Permet aussi de « Modifier » une simulation
        // historique lancée avec un id obsolète.
        const _STATION_ID_ALIASES = {
            'ain_defla_khemis': 'khemis_miliana_anrh',
            'mascara_ghriss': 'mascara_ghriss_anrh',
            'alger_port': 'alger_dar_el_beida',
            'oran_senia': 'oran_es_senia',
            'constantine_aeroport': 'constantine_ain_el_bey'
        };

        window.chargerStationsPluie = function() {
            const sel = document.getElementById('sim-select-station');
            if (!sel) return Promise.resolve();
            const token = localStorage.getItem('swmm_access_token');
            const headers = {};
            if (token) headers['Authorization'] = `Bearer ${token}`;
            return fetch('/api/v1/simulations/pluviometrie/stations', { headers: headers, credentials: 'include' })
                .then(r => r.ok ? r.json() : null)
                .then(data => {
                    const stations = (data && Array.isArray(data.stations)) ? data.stations : [];
                    if (!stations.length) return;
                    const canon = _STATION_ID_ALIASES[sel.value] || sel.value || 'chlef_anrh_siege';
                    // Regrouper par wilaya : Chlef en premier, puis ordre alpha.
                    const parWilaya = {};
                    stations.forEach(st => {
                        const wk = st.wilaya_key || st.wilaya_nom || 'autres';
                        const wn = st.wilaya_nom || wk;
                        if (!parWilaya[wk]) parWilaya[wk] = { nom: wn, liste: [] };
                        parWilaya[wk].liste.push(st);
                    });
                    const cles = Object.keys(parWilaya).sort((a, b) => {
                        const aCh = /chlef/i.test(parWilaya[a].nom) ? 0 : 1;
                        const bCh = /chlef/i.test(parWilaya[b].nom) ? 0 : 1;
                        return aCh - bCh || parWilaya[a].nom.localeCompare(parWilaya[b].nom, 'fr');
                    });
                    let html = '<option value="" disabled>-- Sélectionnez une station hydro-météo --</option>';
                    cles.forEach(wk => {
                        const g = parWilaya[wk];
                        const estChlef = /chlef/i.test(g.nom);
                        const lbl = estChlef
                            ? `${g.nom} (Bassin Versant 01 - Chélif) [ANRH / UHBC]`
                            : g.nom;
                        html += `<optgroup label="${estChlef ? '📍 ' : '🌍 '}${lbl}">`;
                        g.liste.forEach(st => {
                            const label = `Station ${st.nom}` +
                                (st.code_anrh ? ` [Code ${st.code_anrh}]` : '') +
                                (st.commune ? ` - ${st.commune}` : '');
                            html += `<option value="${st.id}">${label}</option>`;
                        });
                        html += '</optgroup>';
                    });
                    sel.innerHTML = html;
                    const opt = Array.from(sel.options).find(o => o.value === canon);
                    sel.value = opt ? canon : stations[0].id;
                })
                .catch(err => console.warn('[Stations pluie] référentiel indisponible :', err));
        };

        window.chargerTypologiesSol = function() {
            const sel = document.getElementById('sim-select-typologie-sol');
            if (!sel) return Promise.resolve();
            const token = localStorage.getItem('swmm_access_token');
            const headers = {};
            if (token) headers['Authorization'] = `Bearer ${token}`;
            return fetch('/api/v1/simulations/typologies-sol', { headers: headers, credentials: 'include' })
                .then(r => r.ok ? r.json() : null)
                .then(data => {
                    const typos = (data && Array.isArray(data.typologies)) ? data.typologies : [];
                    if (!typos.length) return;
                    const actuelle = sel.value || data.default || 'habitat_mixte';
                    const map = {};
                    let html = '';
                    typos.forEach(t => {
                        map[t.key] = t.imperv_pct;
                        const suffix = (t.nom && /\(\d+%\)/.test(t.nom)) ? '' : (t.imperv_pct !== undefined ? ` (${t.imperv_pct}%)` : '');
                        html += `<option value="${t.key}">${t.nom || t.key}${suffix}</option>`;
                    });
                    window._typoMapImperv = map;
                    sel.innerHTML = html;
                    sel.value = Array.from(sel.options).some(o => o.value === actuelle)
                        ? actuelle : (data.default || typos[0].key);
                })
                .catch(err => console.warn('[Typologies sol] référentiel indisponible :', err));
        };

        // ==========================================
        // GESTION DU MODULE BMS (Bulletin Météorologique Spécial - ONM Algérie)
        // ==========================================
        window._modePluieActif = 'projet';

        // ==========================================
        // LOT P1.5.3 — APPORTS DWF DANS LE LANCEMENT
        // ==========================================
        // Les compteurs proviennent des API existantes (/network/datasets,
        // /apports?actif_seulement, /apports/a-reconcilier) : aucune règle
        // de compatibilité n'est dupliquée côté client.
        window._dwfSimulationInfo = { charge: false, actifs: 0, compatibles: 0, incompatibles: 0, projetId: null };

        window.chargerInfosDwfSimulation = async function(clusterIdParam) {
            const section = document.getElementById('sim-dwf-section');
            const stats = document.getElementById('sim-dwf-stats');
            const chk = document.getElementById('sim-chk-dwf-actif');
            const alerte = document.getElementById('sim-dwf-alerte-incompat');
            const alerteTxt = document.getElementById('sim-dwf-alerte-texte');
            // Garde : _dwfSimulationInfo peut être null si un reset
            // d'état réseau est passé par là — on réinitialise la forme.
            const info = window._dwfSimulationInfo
                || (window._dwfSimulationInfo = { charge: false, actifs: 0, compatibles: 0, incompatibles: 0, projetId: null });
            info.charge = false;
            if (!section || !stats) return;

            const simBassinEl = document.getElementById('sim-select-bassin');
            const cidRaw = (clusterIdParam !== undefined && clusterIdParam !== null)
                ? clusterIdParam
                : (simBassinEl ? simBassinEl.value : (window._selectedClusterId || ''));
            const cidClean = String(cidRaw || '').trim();
            const cidQuery = (cidClean && cidClean.toLowerCase() !== 'tous') ? `&cluster_id=${encodeURIComponent(cidClean)}` : '';

            const token = localStorage.getItem('swmm_access_token');
            const headers = {};
            if (token) headers['Authorization'] = `Bearer ${token}`;
            const j = { headers: headers, credentials: 'include' };

            try {
                const ds = await fetch('/api/v1/network/datasets?_t=' + Date.now(), j).then(r => r.ok ? r.json() : null);
                const ap = ds && ds.active_project;
                if (!ap || !ap.id) {
                    section.style.display = 'block';
                    stats.innerHTML = '<i class="fas fa-info-circle me-1" style="color:#94a3b8;"></i> Aucun projet actif : les apports DWF ne sont pas évalués.';
                    if (chk) { chk.checked = false; chk.disabled = true; }
                    if (alerte) alerte.style.display = 'none';
                    return;
                }
                info.projetId = ap.id;
                const pid = `project_id=${encodeURIComponent(ap.id)}`;
                const [apports, recon] = await Promise.all([
                    fetch((typeof window._urlAvecSnapshot === 'function' ? window._urlAvecSnapshot(`/api/v1/apports?${pid}&actif_seulement=true${cidQuery}`) : `/api/v1/apports?${pid}&actif_seulement=true${cidQuery}`), j).then(r => r.ok ? r.json() : []),
                    fetch(`/api/v1/apports/a-reconcilier?${pid}${cidQuery}`, j).then(r => r.ok ? r.json() : null),
                ]);
                const actifs = Array.isArray(apports) ? apports : [];
                const incompatibles = (recon && Array.isArray(recon.incompatibles)) ? recon.incompatibles : [];
                const nIncompat = (recon && typeof recon.count === 'number') ? recon.count : incompatibles.length;
                info.actifs = actifs.length;
                info.incompatibles = nIncompat;
                info.compatibles = Math.max(0, actifs.length - nIncompat);
                info.charge = true;

                section.style.display = 'block';
                if (chk) chk.disabled = false;

                const scopeLib = cidQuery ? 'sur ce bassin' : 'pour ce projet';
                if (actifs.length === 0) {
                    stats.innerHTML = `<i class="fas fa-info-circle me-1" style="color:#6ee7b7;"></i> <b>0 apport DWF actif</b> ${scopeLib} — comportement historique inchangé.`;
                    if (chk) chk.checked = false;
                } else {
                    stats.innerHTML =
                        `<b style="color:#34d399;">${actifs.length} apport(s) actif(s)</b> ${scopeLib} — ` +
                        `<b style="color:#6ee7b7;">${info.compatibles} compatible(s)</b> avec le réseau courant — ` +
                        `<b style="color:${nIncompat > 0 ? '#fbbf24' : '#6ee7b7'};">${nIncompat} incompatible(s)</b>.` +
                        (nIncompat > 0 ? ' La simulation sera refusée tant que les apports incompatibles ne sont pas réconciliés.' : '');
                    if (chk) chk.checked = (info.compatibles > 0 || nIncompat === 0);
                }

                if (alerte && alerteTxt) {
                    if (nIncompat > 0) {
                        alerteTxt.textContent = `${nIncompat} apport(s) DWF incompatible(s) avec la version du réseau — réconciliation requise avant injection.`;
                        alerte.style.display = 'block';
                    } else {
                        alerte.style.display = 'none';
                    }
                }
            } catch (err) {
                console.warn('[DWF] Évaluation des apports impossible :', err);
                section.style.display = 'block';
                stats.innerHTML = '<i class="fas fa-exclamation-triangle me-1" style="color:#fbbf24;"></i> Apports DWF non évalués (API indisponible) — le comportement par défaut du serveur s\'applique.';
                if (chk) { chk.checked = false; chk.disabled = false; }
                if (alerte) alerte.style.display = 'none';
            }
        };

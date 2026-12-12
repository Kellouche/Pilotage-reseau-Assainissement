/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-12
 * Objet : Réinitialisation de la simulation, masquage des couches et restitution au chargement
 * ================================================================================
 */

window.reinitialiserAffichageSimulation = function() {
            if (couches.res_conduites) couches.res_conduites.clearLayers();
            if (couches.res_regards) couches.res_regards.clearLayers();
            if (couches.sens_ecoulement) couches.sens_ecoulement.clearLayers();
            // Contexte « infobulles » : la simulation n'est plus affichée
            window._simCtxActif = false;
            window._simTipLayers = [];
            const _topbarDwf = document.getElementById('topbar-dwf-pill');
            if (_topbarDwf) _topbarDwf.style.display = 'none';
            if (window._menuInfobullesSim) {
                if (window._menuInfobullesSim._escHandler) {
                    document.removeEventListener('keydown', window._menuInfobullesSim._escHandler);
                }
                window._menuInfobullesSim.remove();
                window._menuInfobullesSim = null;
            }
            if (window._coucheRaccordementsOrphelins) {
                window._coucheRaccordementsOrphelins.clearLayers();
                if (window.carte && window.carte.hasLayer(window._coucheRaccordementsOrphelins)) {
                    window.carte.removeLayer(window._coucheRaccordementsOrphelins);
                }
            }

            // Conduites / regards : restaurer le style standard du réseau
            // (refoulements/pompage en rouge pointillé = réseau sous pression)
            const _estRefoulementCouche = (props) => {
                const f = String((props && (props.FONCTIONMT || props.fonctionmt || props.FonctionMT || props.FONCTION)) || '').toLowerCase();
                return f.includes('refoul') || f.includes('pompage');
            };
            // Les couches contiennent des FeatureGroup imbriqués : il faut
            // descendre jusqu'aux tronçons (Path) pour lire feature.properties.
            const _restylerConduite = function(layer) {
                if (!layer) return;
                if (layer._layers && typeof layer.eachLayer === 'function') {
                    Object.keys(layer._layers).forEach(k => _restylerConduite(layer._layers[k]));
                    return;
                }
                if (typeof layer.setStyle !== 'function') return;
                const f = (layer.feature && layer.feature.properties) || {};
                if (_estRefoulementCouche(f)) {
                    layer.setStyle({ color: '#dc2626', weight: 4, opacity: 0.95, dashArray: '7 4' });
                } else {
                    layer.setStyle({ color: '#38bdf8', weight: 2.5, opacity: 1.0, dashArray: null });
                }
            };
            if (couches.conduites) {
                Object.keys(couches.conduites._layers || {}).forEach(k => _restylerConduite(couches.conduites._layers[k]));
                if (!couches.conduites._layers) {
                    couches.conduites.eachLayer(_restylerConduite);
                }
            }
            if (couches.regards) {
                couches.regards.eachLayer(function(l) {
                    if (l && typeof l.setStyle === 'function') {
                        l.setStyle({ radius: 2.5, color: '#2c3e50', fillColor: '#2c3e50', opacity: 0.9, fillOpacity: 0.8 });
                    }
                });
            }

            // Restaurer les couches physiques actives avant la simulation
            if (window._etatCouchesAvantSimulation) {
                const _etat = window._etatCouchesAvantSimulation;
                Object.keys(_etat).forEach(t => {
                    const checked = _etat[t];
                    const el = document.getElementById('f-' + t);
                    if (el) el.checked = checked;
                    const prop = t.replace('-', '_');
                    if (couches && couches[prop]) {
                        if (checked && !carte.hasLayer(couches[prop])) {
                            couches[prop].addTo(carte);
                        } else if (!checked && carte.hasLayer(couches[prop])) {
                            carte.removeLayer(couches[prop]);
                        }
                    }
                });
                window._etatCouchesAvantSimulation = null;
            } else {
                ['rejets', 'stations', 'step', 'ouvrages', 'bassins'].forEach(t => {
                    const el = document.getElementById('f-' + t);
                    if (el && el.checked && couches[t] && !carte.hasLayer(couches[t])) {
                        couches[t].addTo(carte);
                    }
                });
            }

            // Rétablir la couche de clusters sectorisés
            if (typeof clusterCouche !== 'undefined' && clusterCouche && !carte.hasLayer(clusterCouche)) {
                clusterCouche.addTo(carte);
            }

            // Rétablir l'opacité normale des lignes de cluster
            if (window._activeClusterLayer) {
                window._activeClusterLayer.eachLayer(l => {
                    if (l instanceof L.Polyline && !(l instanceof L.Polygon)) {
                        l.setStyle({ opacity: 0.85 });
                    }
                });
            }

            const elSens = document.getElementById('f-sens-ecoulement');
            if (elSens) elSens.checked = false;

            // Masquer la légende flottante de simulation
            const leg = document.getElementById('sim-floating-legend');
            if (leg) {
                leg.classList.remove('active-legend');
                leg.style.display = 'none';
            }

            // Masquer la carte de résultats et réinitialiser les KPIs
            const resCard = document.getElementById('sim-results-card');
            if (resCard) resCard.style.display = 'none';
            const dwfBox = document.getElementById('sim-dwf-resultats-box');
            if (dwfBox) { dwfBox.style.display = 'none'; dwfBox.innerHTML = ''; }

            const statusMsg = document.getElementById('sim-status-message');
            if (statusMsg) statusMsg.style.display = 'none';

            const kpiContinuity = document.getElementById('kpi-continuity');
            if (kpiContinuity) kpiContinuity.innerText = '--';
            const kpiPeak = document.getElementById('kpi-peak-outflow');
            if (kpiPeak) kpiPeak.innerText = '--';
            const kpiFlooded = document.getElementById('kpi-flooded-count');
            if (kpiFlooded) kpiFlooded.innerText = '--';
            const kpiSub = document.getElementById('kpi-subcatchments');
            if (kpiSub) kpiSub.innerText = '--';

            // Rétablir les statistiques globales du Panneau d'Ingénierie
            if (window._rawNetworkData && window._rawNetworkData.compteurs) {
                const c = window._rawNetworkData.compteurs;
                const pName = window._rawNetworkData.project_name || 'Réseau Actif';
                const miniStatsEl = document.getElementById('mini-stats');
                if (miniStatsEl) {
                    miniStatsEl.innerHTML = `<span style="color: #38bdf8; font-weight: 700;">Réseau : ${pName}</span> | Conduites: <b>${c.conduites || 0}</b> | Regards: <b>${c.regards || 0}</b>`;
                    miniStatsEl.style.background = 'rgba(255,255,255,0.06)';
                    miniStatsEl.style.border = 'none';
                    miniStatsEl.style.color = '#94a3b8';
                }
            }

            // Rétablir le badge et la légende des sous-bassins
            const badgeSb = document.getElementById('badge-subcatchments-count');
            if (badgeSb && window._rawNetworkData && window._rawNetworkData.compteurs) {
                const nbBv = (window._clustersData && (window._clustersData.clusters_crees || (window._clustersData.resultats && window._clustersData.resultats.length))) || null;
                const bvStr = nbBv ? `${nbBv} BV &bull; ` : '';
                badgeSb.innerHTML = `${bvStr}${window._rawNetworkData.compteurs.regards || 0} SB`;
                badgeSb.style.background = '';
                badgeSb.style.color = '';
            }

            // Rétablir le style uniforme et infobulles initiales des sous-bassins Voronoï
            if (couches.subcatchments) {
                couches.subcatchments.eachLayer(layer => {
                    layer.setStyle({
                        color: '#059669',
                        fillColor: '#10b981',
                        fillOpacity: 0.18,
                        weight: 1.5,
                        opacity: 0.85
                    });
                    if (window._simTipLayers) {
                        window._simTipLayers = window._simTipLayers.filter(e => e.layer !== layer);
                    }
                    if (layer._originalTooltip) {
                        layer.unbindTooltip();
                        layer.bindTooltip(layer._originalTooltip, { sticky: true, opacity: 0.95 });
                        layer._originalTooltip = null;
                    }
                });
            }

            // Rétablir les infobulles initiales des bassins
            const restoreBassinTooltip = (layer) => {
                layer._isSimulatedBassin = false;
                if (layer._simBassinHandlers) {
                    layer.off('mouseover', layer._simBassinHandlers.over);
                    layer.off('mouseout', layer._simBassinHandlers.out);
                    layer._simBassinHandlers = null;
                }
                if (window._simTipLayers) {
                    window._simTipLayers = window._simTipLayers.filter(e => e.layer !== layer);
                }
                const f = layer.feature;
                if (f && f.properties && f.properties.type === 'bassin_urbain') {
                    const baseTip = window.genererTooltipBassinVersantHtml ? window.genererTooltipBassinVersantHtml(f.properties, null) : layer._originalTooltip;
                    if (baseTip) {
                        layer.unbindTooltip();
                        layer.bindTooltip(baseTip, {
                            sticky: true,
                            direction: 'left',
                            offset: [-15, 0],
                            opacity: 0.98,
                            className: 'sim-bassin-tooltip'
                        });
                        try { layer.unbindPopup(); } catch(_) {}
                    }
                    layer._originalTooltip = null;
                } else if (layer._originalTooltip) {
                    layer.unbindTooltip();
                    layer.bindTooltip(layer._originalTooltip, { sticky: true });
                    layer._originalTooltip = null;
                }
            };
            if (couches.bassins) couches.bassins.eachLayer(restoreBassinTooltip);
            if (window._activeClusterLayer) window._activeClusterLayer.eachLayer(restoreBassinTooltip);

            // Rétablir le titre de la légende flottante
            const legTitle = document.querySelector('#sim-floating-legend span');
            if (legTitle) legTitle.innerHTML = `<i class="fas fa-layer-group me-1"></i> Légende SWMM 5.2`;

            window._dernierResultatSimulation = null;
            window._lastSimBounds = null;
            if (typeof activerActionsSimulation === 'function') {
                activerActionsSimulation(false);
            }
        };

        // ==========================================
        // POINT 3 : PERSISTANCE & RE-AFFICHAGE SANS RECALCUL
        // ==========================================
        window.chargerDerniereSimulation = function() {
            // Pendant une bascule de snapshot (vue archive), ne pas
            // restaurer la « dernière » simulation : le résultat affiché
            // est celui explicitement choisi par l'utilisateur — le laisser
            // faire rebouclerait carte ↔ résultats entre deux versions.
            if (window._chargementSnapshotEnCours) return;
            const token = localStorage.getItem('swmm_access_token');
            const headers = token ? { 'Authorization': `Bearer ${token}` } : {};

            var _urlLatest = '/api/v1/simulations/latest';
            if (typeof window._urlAvecSnapshot === 'function') {
                _urlLatest = window._urlAvecSnapshot(_urlLatest);
            }
            // Promesse rendue : le chargement du projet garde son voile jusqu'à l'affichage (P3-48)
            return fetch(_urlLatest, { headers, credentials: 'include' })
                .then(r => r.json())
                .then(data => {
                    // La « dernière simulation » peut être estampillée sur
                    // une ANCIENNE version du GPKG (re-upload .inp/.gpkg,
                    // cluster_id recyclés) : la restaurer afficherait les
                    // résultats d'un autre réseau sous le nom d'un bassin
                    // sans rapport — et figerait la topbar sur l'ancien
                    // projet. On refuse l'auto-restauration ; la sim reste
                    // consultable explicitement depuis l'historique.
                    if (data && data.meta && data.meta.gpkg_version_mismatch === true) {
                        console.info('Dernière simulation ignorée : estampillée sur une autre version du réseau (gpkg_version_mismatch).');
                        return;
                    }
                    if (data && data.status === 'success' && data.conduit_results && Object.keys(data.conduit_results).length > 0) {
                        window._dernierResultatSimulation = data;
                        if (!window._simulationsCache) window._simulationsCache = {};
                        if (data.meta && data.meta.cluster_id) {
                            window._simulationsCache[String(data.meta.cluster_id)] = data;
                        }
                        if (data.meta && data.meta.bassin_nom) {
                            window._simulationsCache[String(data.meta.bassin_nom)] = data;
                        }
                        if (data.meta && data.meta.cluster_nom) {
                            window._simulationsCache[String(data.meta.cluster_nom)] = data;
                        }
                        if (typeof activerActionsSimulation === 'function') {
                            activerActionsSimulation(true);
                        }
                        if (data.meta && data.meta.cluster_id && typeof window.mettreAJourIndicateurBassin === 'function') {
                            window.mettreAJourIndicateurBassin(data.meta.cluster_id, {
                                status: 'simulated',
                                ...(data.kpis || {})
                            });
                        }
                        // Synchroniser la sélection de bassin sur l'identité
                        // RÉELLE de la simulation restaurée : meta.cluster_id
                        // peut être dans l'espace exutoire (ex.
                        // « 0_rejets_346980 ») — on le traduit en cluster_id
                        // positionnel via les data-* du dropdown. Sans cela,
                        // le bassin précédemment sélectionné (ex. petit
                        // « Chorfa » 0,63 ha) garderait les étiquettes d'un
                        // autre bassin que celui dont les couches sont
                        // affichées.
                        const _cidSim = (typeof window._optionBassinPourMetaSim === 'function')
                            ? window._optionBassinPourMetaSim(data.meta) : null;
                        if (_cidSim) {
                            if (typeof highlightCluster === 'function') {
                                highlightCluster(_cidSim, window._activeClusterLayer || (typeof couches !== 'undefined' ? couches.bassins : null));
                            }
                            if (typeof afficherResultatsSimulation === 'function') {
                                afficherResultatsSimulation(data);
                            }
                        }
                    } else {
                        reinitialiserAffichageSimulation();
                    }
                })
                .catch(e => {
                    console.warn('Simulation précédente indisponible:', e);
                    reinitialiserAffichageSimulation();
                });
        };

        // ==========================================
        // MODALE DE SIMULATION & DÉCLENCHEMENT SWMM
        // ==========================================
        window.ouvrirModalSimulation = function(forceOpen = false) {
            // Vérifier si des bassins sont disponibles ET effectivement dessinés sur la carte
            const mainBassinSel = document.getElementById('bassin-select');
            const simBassinSel = document.getElementById('sim-select-bassin');
            const hasOptions = (mainBassinSel && mainBassinSel.options.length > 1) || 
                               (simBassinSel && simBassinSel.options.length > 1);
            const hasLayersDrawn = (typeof couches !== 'undefined' && couches.bassins && couches.bassins.getLayers().length > 0) ||
                                  (window._activeClusterLayer && window._activeClusterLayer.getLayers && window._activeClusterLayer.getLayers().length > 0);

            const isSectorise = (forceOpen === true) || (hasOptions && hasLayersDrawn);

            if (!isSectorise) {
                if (window._isPartitioningInProgress) {
                    console.log("[Simulation] Partitionnement des bassins déjà en cours, attente du tracé...");
                    montrerChargement(true, 'Règle hydraulique : Partitionnement et tracé des bassins en cours...', 15 * 60 * 1000);
                    if (!window._partitioningCallbacks) window._partitioningCallbacks = [];
                    window._partitioningCallbacks.push(function() {
                        montrerChargement(false);
                        window.ouvrirModalSimulation(true);
                    });
                    return;
                }
                window.lancerPartitionnementBassins(function() {
                    window.ouvrirModalSimulation(true);
                }, 'Règle hydraulique : Partitionnement automatique des bassins versants...', true, false);
                return;
            }

            const m = document.getElementById('modal-simulation');
            if (m) {
                // Synchroniser les options de bassin depuis #bassin-select ou window._clustersData
                const simBassinSel = document.getElementById('sim-select-bassin');
                const mainBassinSel = document.getElementById('bassin-select');
                if (simBassinSel) {
                    if (mainBassinSel && mainBassinSel.options.length > 1) {
                        simBassinSel.innerHTML = mainBassinSel.innerHTML;
                        if (simBassinSel.options.length > 0) {
                            simBassinSel.options[0].textContent = '-- Sélectionnez un bassin versant sectorisé --';
                            simBassinSel.options[0].disabled = true;
                        }
                        const cidStr = _selectedClusterId ? String(_selectedClusterId) : null;
                        const isIsole = cidStr && window._bassinsIsoleIds && window._bassinsIsoleIds.has(cidStr);
                        if (cidStr && !isIsole) {
                            simBassinSel.value = cidStr;
                        } else if (simBassinSel.options.length > 1) {
                            simBassinSel.selectedIndex = 1;
                        }
                    } else if (window._clustersData && window._clustersData.resultats && window._clustersData.resultats.length > 0) {
                        simBassinSel.innerHTML = '<option value="" disabled selected>-- Sélectionnez un bassin versant sectorisé --</option>';
                        window._clustersData.resultats.forEach(res => {
                            const cl = res.cluster || {};
                            const cid = cl.id !== undefined ? cl.id : (res.cluster_id || '');
                            if (window._bassinsIsoleIds && window._bassinsIsoleIds.has(String(cid))) return;
                            const nom = cl.nom || res.nom || `Bassin ${cid}`;
                            const surf = cl.surface_ha ? ` (${Number(cl.surface_ha).toFixed(1)} ha)` : '';
                            const newOpt = document.createElement('option');
                            newOpt.value = cid;
                            // Étape 3A : référence métier du bassin si disponible
                            if (cl.bassin_ref) newOpt.dataset.bassinRef = cl.bassin_ref;
                            if (cl.exutoire_noeud) newOpt.dataset.exutoireId = cl.exutoire_noeud;
                            newOpt.textContent = `${nom}${surf}`;
                            simBassinSel.appendChild(newOpt);
                        });
                        const cidStr = _selectedClusterId ? String(_selectedClusterId) : null;
                        const isIsole = cidStr && window._bassinsIsoleIds && window._bassinsIsoleIds.has(cidStr);
                        if (cidStr && !isIsole) {
                            simBassinSel.value = cidStr;
                        } else if (simBassinSel.options.length > 1) {
                            simBassinSel.selectedIndex = 1;
                        }
                    } else if (window._bassinNoms && Object.keys(window._bassinNoms).length > 0) {
                        simBassinSel.innerHTML = '<option value="" disabled selected>-- Sélectionnez un bassin versant sectorisé --</option>';
                        Object.keys(window._bassinNoms).forEach(cid => {
                            if (window._bassinsIsoleIds && window._bassinsIsoleIds.has(String(cid))) return;
                            const newOpt = document.createElement('option');
                            newOpt.value = cid;
                            newOpt.textContent = `${window._bassinNoms[cid]}`;
                            simBassinSel.appendChild(newOpt);
                        });
                        const cidStr = window._selectedClusterId ? String(window._selectedClusterId) : null;
                        const isIsole = cidStr && window._bassinsIsoleIds && window._bassinsIsoleIds.has(cidStr);
                        if (cidStr && !isIsole) {
                            simBassinSel.value = cidStr;
                        } else if (simBassinSel.options.length > 1) {
                            simBassinSel.selectedIndex = 1;
                        }
                    }
                    simBassinSel.onchange = function() {
                        if (this.value) {
                            _selectedClusterId = this.value;
                            if (mainBassinSel) mainBassinSel.value = this.value;
                            highlightCluster(this.value, window._activeClusterLayer || couches.bassins);
                            afficherInfoBassin(this.value);
                            actualiserAlerteOuvrageDeporte(this.value);
                            zoomerSurBassin(this.value, window._activeClusterLayer || couches.bassins);
                            if (typeof window.mettreAJourIndicateurBassin === 'function') {
                                window.mettreAJourIndicateurBassin(this.value);
                            }
                        }
                    };
                    actualiserAlerteOuvrageDeporte(simBassinSel.value);
                    if (simBassinSel.value) {
                        zoomerSurBassin(simBassinSel.value, window._activeClusterLayer || couches.bassins);
                    }

                    // Configuration du sélecteur d'occupation du sol et % imperv (Palier 1)
                    const typoSolSel = document.getElementById('sim-select-typologie-sol');
                    const impervInp = document.getElementById('sim-imperv-pct');
                    if (typoSolSel && impervInp) {
                        // Source de vérité : window._typoMapImperv rempli par
                        // chargerTypologiesSol() depuis /typologies-sol ; la
                        // table ci-dessous n'est qu'un repli si l'API échoue.
                        typoSolSel.onchange = function() {
                            const map = (window._typoMapImperv && Object.keys(window._typoMapImperv).length)
                                ? window._typoMapImperv
                                : {
                                    'centre_urbain_dense': 85,
                                    'habitat_collectif': 75,
                                    'habitat_mixte': 65,
                                    'habitat_individuel': 50,
                                    'zone_activites_indus': 80,
                                    'periurbain_semi_rural': 35,
                                    'espaces_verts_friches': 15
                                };
                            if (map[this.value] !== undefined) {
                                impervInp.value = map[this.value];
                            }
                        };
                    }

                    // Initialiser le scénario et l'intensité pluviométrique par défaut
                    const scenSel = document.getElementById('sim-select-scenario');
                    const imaxInp = document.getElementById('sim-input-intensite-max');
                    if (scenSel && imaxInp && (!imaxInp.value || imaxInp.value === '')) {
                        if (typeof window.onChangementScenarioPluie === 'function') {
                            window.onChangementScenarioPluie(scenSel.value || 'pluie_decennale');
                        }
                    }
                    // Recharge systématique des scénarios depuis l'API : le
                    // dictionnaire codé en dur de simulation_ui.js ne doit
                    // être qu'un placeholder — ses anciens imax (= i_max_15min
                    // IDF) rescaleaient les hyétogrammes et faussaient les
                    // hauteurs de pluie simulées.
                    // La liste des stations et des typologies est d'abord
                    // reconstruite depuis les référentiels API : une option
                    // codée en dur peut pointer vers un id inconnu qui
                    // retombe silencieusement sur Chlef Siège côté serveur.
                    const _stationSel = document.getElementById('sim-select-station');
                    const _apresReferentiels = () => {
                        if (_stationSel && typeof window.onChangementStationPluie === 'function') {
                            window.onChangementStationPluie(_stationSel.value || 'chlef_anrh_siege');
                        }
                    };
                    if (typeof window.chargerTypologiesSol === 'function') {
                        window.chargerTypologiesSol();
                    }
                    if (typeof window.chargerStationsPluie === 'function') {
                        window.chargerStationsPluie().then(_apresReferentiels, _apresReferentiels);
                    } else {
                        _apresReferentiels();
                    }
                }
                m.style.display = 'flex';
                // LOT P1.5.3 — évaluer les apports DWF du bassin actif à chaque
                // ouverture (compteurs + défaut de l'interrupteur).
                if (typeof window.chargerInfosDwfSimulation === 'function') {
                    const _selB = document.getElementById('sim-select-bassin');
                    const _cidDwf = (_selB && _selB.value) ? _selB.value : (window._selectedClusterId || '');
                    window.chargerInfosDwfSimulation(_cidDwf);
                }
            }
        };

/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-24
 * Date de modification : 2026-12-15 (P6-10 : seuils de zoom convertis pour la grille X/Y d'un réseau sans projection)
 * Objet : File de navigation, contexte réseau fin, fiche anomalie, zoom, changement de statut — extrait de templates/qualite.html (découpage 600 lignes)
 * ================================================================================
 */

function naviguerQueue(delta) {
    if (currentQueueList.length === 0) return;
    currentQueueIndex = Math.max(0, Math.min(currentQueueList.length - 1, currentQueueIndex + delta));
    afficherFicheAnomalie(currentQueueList[currentQueueIndex], true);
    mettreAJourCompteurQueue();
}

function mettreAJourCompteurQueue() {
    const el = document.getElementById('queue-counter');
    const btnPrev = document.getElementById('btn-prev');
    const btnNext = document.getElementById('btn-next');

    if (currentQueueList.length === 0) {
        el.textContent = '0 anomalie';
        btnPrev.disabled = true;
        btnNext.disabled = true;
    } else {
        el.textContent = `Anomalie ${currentQueueIndex + 1} sur ${currentQueueList.length}`;
        btnPrev.disabled = (currentQueueIndex === 0);
        btnNext.disabled = (currentQueueIndex === currentQueueList.length - 1);
    }

    // KPI cohérent avec la file filtrée : la valeur suit les filtres actifs
    // (avant : totaux bruts de la synthèse, source de confusion avec le
    // compteur « Anomalie X sur Y »). La pastille garde le contexte global.
    const kpiOuvertes = document.getElementById('kpi-anom-ouvertes');
    const kpiTotal = document.getElementById('kpi-anom-total');
    if (kpiOuvertes) kpiOuvertes.textContent = currentQueueList.length;
    if (kpiTotal) {
        // Mode bassin : conserver les totaux du bassin (calculés par
        // majKpisBassin avec les mêmes filtres) — sinon cette pastille
        // réaffichait les totaux GLOBAUX de la synthèse.
        if (_clesBassinActif && typeof _kpiBassinTotalTexte === 'string') {
            kpiTotal.textContent = _kpiBassinTotalTexte;
        } else if (currentSynthese) {
            const anom = currentSynthese.anomalies || {};
            const nbInfo = anom.nb_informatif ?? (anom.par_severite?.informatif || 0);
            kpiTotal.textContent = `Total: ${anom.total ?? 0} · À traiter: ${anom.nb_a_traiter ?? 0} · Info: ${nbInfo}`;
        }
    }
}

// 6bis. « Fine réseau » volatile — contexte local du tronçon suspect
// Rayon adapté à l'échelle : très resserré en zoom fort, plus large
// quand la carte est dézoomée pour garder un contexte lisible.
function rayonContexteReseau() {
    const z = zoomWebEquivalent(); // seuils pensés pour la carte web (P6-10)
    if (z >= 17) return 20;
    if (z >= 15) return 40;
    return 80;
}

function effacerContexteReseau() {
    _fineReseauReq++;  // invalide tout fetch encore en vol
    if (fineNetworkGroup) fineNetworkGroup.clearLayers();
}

async function chargerContexteReseauFin(idConduite) {
    const reqId = ++_fineReseauReq;
    if (fineNetworkGroup) fineNetworkGroup.clearLayers();
    if (!idConduite) return;
    try {
        const token = localStorage.getItem('swmm_access_token');
        const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
        const rayon = rayonContexteReseau();
        const resp = await fetch(`${API_BASE}/conduites/${encodeURIComponent(idConduite)}/contexte-reseau?rayon_m=${rayon}`, { headers, credentials: 'include' });
        if (!resp.ok) return;
        const data = await resp.json();
        if (reqId !== _fineReseauReq) return; // une anomalie plus récente a pris le relais
        afficherContexteReseau(data);
    } catch (e) {
        // Couche volatile : un échec réseau ne doit jamais casser la fiche
    }
}

function afficherContexteReseau(data) {
    if (!fineNetworkGroup || !data || !Array.isArray(data.features)) return;
    const features = data.features;

    // 1. Périmètre de recherche (sous les conduites)
    features.filter(f => f.properties && f.properties.type_feature === 'zone_recherche').forEach(f => {
        L.geoJSON(f, {
            style: { color: '#94a3b8', weight: 1, dashArray: '4 4', fillOpacity: 0.04, opacity: 0.7 },
            interactive: false
        }).addTo(fineNetworkGroup);
    });

    // 2. Conduites : suspect en orange épais, voisines en gris
    features.filter(f => f.properties && f.properties.type_feature === 'conduite').forEach(f => {
        const p = f.properties;
        const suspect = !!p.suspect;
        const style = suspect
            ? { color: '#f97316', weight: 5, opacity: 1 }
            : { color: '#64748b', weight: 2, opacity: 0.7 };
        const layer = L.geoJSON(f, { style }).addTo(fineNetworkGroup);
        const info = suspect
            ? `<b>TRONÇON SUSPECT ${p.id_conduite}</b><br>Amont: ${p.id_amont || '?'} · Aval: ${p.id_aval || '?'}<br>Longueur: ${p.longueur_m != null ? p.longueur_m + ' m' : '?'}<br><i>Rayon: ${data.rayon_m} m</i>`
            : `Conduite ${p.id_conduite}<br>${p.id_amont || '?'} → ${p.id_aval || '?'}`;
        layer.eachLayer(l => { if (l.bindPopup) l.bindPopup(`<div style="font-size:12px;">${info}</div>`); });
    });

    // 3. Nœuds : regards bleus, rejets/exutoires verts
    features.filter(f => f.properties && f.properties.type_feature === 'noeud').forEach(f => {
        const p = f.properties;
        const coords = f.geometry && f.geometry.coordinates;
        if (!coords || coords.length < 2) return;
        const col = p.kind_noeud === 'rejet' ? '#22c55e' : '#3b82f6';
        const label = p.kind_noeud === 'rejet' ? 'Rejet / Exutoire' : 'Regard';
        L.circleMarker([coords[1], coords[0]], {
            radius: 5, fillColor: col, color: '#ffffff', weight: 1.2, fillOpacity: 0.95
        }).bindPopup(`<div style="font-size:12px;"><b>${label}</b> ${p.id_noeud || ''}</div>`)
          .addTo(fineNetworkGroup);
    });
}

// 6bis. « Fine réseau » pour un nœud isolé : conduites dans un rayon de
// 30 m + nœud connecté le plus proche — distingue quasi-connexion et
// isolation réelle. Couche volatile, même contrat que le contexte conduite.
let _orphelinReq = 0;

async function chargerContexteOrphelinFin(noeudId) {
    const reqId = ++_orphelinReq;
    if (!noeudId) return;
    try {
        const token = localStorage.getItem('swmm_access_token');
        const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
        const resp = await fetch(`/api/v1/network/orphelins/noeud/${encodeURIComponent(noeudId)}/contexte?rayon_m=10`, { headers, credentials: 'include' });
        if (!resp.ok) return;
        const data = await resp.json();
        if (reqId !== _orphelinReq) return;
        afficherContexteOrphelin(data);
        remplirInfoProximiteOrphelin(data);
    } catch (e) {
        // Couche volatile : un échec réseau ne doit jamais casser la fiche
    }
}

function remplirInfoProximiteOrphelin(data) {
    const el = document.getElementById('orphelin-proximite-info');
    if (!el || !data) return;
    const proche = data.noeud_proche;
    const nb = data.nb_conduites_voisines ?? 0;
    const nbN = data.nb_noeuds_riverains ?? 0;
    const nbEcartees = data.nb_conduites_ecartees_pente ?? 0;
    const suffixe = ` · ${nb} tronçon(s) à pente compatible, ${nbN} nœud(s) dans un rayon de ${data.rayon_m} m${nbEcartees ? ` (${nbEcartees} écarté(s) : pente incompatible)` : ''}`;
    if (proche) {
        el.innerHTML = `<i class="fa-solid fa-ruler-combined"></i> Nœud connecté le plus proche : <strong>${proche.id}</strong> à <strong>${proche.distance_m} m</strong>${suffixe}`;
        el.style.color = proche.distance_m <= (data.rayon_m || 30) ? '#b45309' : 'var(--text-muted)';
    } else {
        el.innerHTML = `<i class="fa-solid fa-circle-info"></i> Aucun nœud connecté trouvé à proximité${suffixe}`;
    }
    // Candidats de raccordement manuel (module qualite_orphelin_raccordement.js)
    if (typeof rendreCandidatsRaccordementOrphelin === 'function') {
        rendreCandidatsRaccordementOrphelin(data);
    }
}

function afficherContexteOrphelin(data) {
    if (!fineNetworkGroup || !data || !Array.isArray(data.features)) return;

    data.features.forEach(f => {
        const p = f.properties || {};
        const coords = f.geometry && f.geometry.coordinates;
        if (!coords) return;

        if (p.type_feature === 'zone_recherche') {
            L.geoJSON(f, {
                style: { color: '#94a3b8', weight: 1, dashArray: '4 4', fillOpacity: 0.04, opacity: 0.7 },
                interactive: false
            }).addTo(fineNetworkGroup);
            return;
        }
        if (p.type_feature === 'conduite') {
            const verifiable = p.pente_compatible !== null && p.pente_compatible !== undefined;
            const compatible = p.pente_compatible === true;
            const couleur = verifiable ? (compatible ? '#f59e0b' : '#94a3b8') : '#94a3b8';
            const poids = verifiable && compatible ? 3.5 : 2;
            let infoPente = '';
            if (verifiable && compatible) {
                const roleLbl = { amont: 'en amont', aval: 'en aval', insertion: 'en insertion', pente_inversee: '' }[p.pente_role] || '';
                infoPente = `<br><span style="color:#b45309;"><b>Pente compatible</b>${roleLbl ? ' — raccord possible ' + roleLbl : ''}</span>`;
            } else if (verifiable && !compatible) {
                infoPente = `<br><span style="color:#64748b;">Pente non compatible (écartée)</span>`;
            } else {
                infoPente = `<br><span style="color:#64748b;">Pente non vérifiable (cotes manquantes${p.pente_source ? '' : ' ou sources mixtes'})</span>`;
            }
            const info = `Conduite ${p.id_conduite || '?'}${p.id_amont ? ' · ' + p.id_amont + ' → ' + p.id_aval : ''}${p.distance_m != null ? '<br>À ' + p.distance_m + ' m du nœud isolé' : ''}${infoPente}`;
            const layer = L.geoJSON(f, { style: { color: couleur, weight: poids, opacity: 0.95 } }).addTo(fineNetworkGroup);
            layer.eachLayer(l => { if (l.bindPopup) l.bindPopup(`<div style="font-size:12px;">${info}</div>`); });
            return;
        }
        if (p.type_feature === 'noeud') {
            if (coords.length < 2) return;
            const col = p.kind_noeud === 'rejet' ? '#22c55e' : '#3b82f6';
            const label = p.kind_noeud === 'rejet' ? 'Rejet / Exutoire' : 'Regard';
            L.circleMarker([coords[1], coords[0]], {
                radius: 5, fillColor: col, color: '#ffffff', weight: 1.2, fillOpacity: 0.95
            }).bindPopup(`<div style="font-size:12px;"><b>${label}</b> ${p.id_noeud || ''}<br><em>${p.role === 'aval+amont' ? 'Extrémité partagée' : (p.role === 'amont' ? 'Extrémité amont' : 'Extrémité aval')}</em></div>`)
              .addTo(fineNetworkGroup);
            return;
        }
        if (p.type_feature === 'noeud_proche') {
            if (coords.length < 2) return;
            L.circleMarker([coords[1], coords[0]], {
                radius: 6, fillColor: '#3b82f6', color: '#ffffff', weight: 1.5, fillOpacity: 0.95
            }).bindPopup(`<div style="font-size:12px;"><b>Nœud connecté le plus proche</b><br>${p.id_noeud || ''}<br><em>À ${p.distance_m ?? '?'} m</em></div>`)
              .addTo(fineNetworkGroup);
            return;
        }
        if (p.type_feature === 'noeud_isole') {
            if (coords.length < 2) return;
            const proche = data.noeud_proche;
            const infoProche = proche ? `<br>Nœud connecté le plus proche : <b>${proche.id}</b> à ${proche.distance_m} m` : '';
            L.circleMarker([coords[1], coords[0]], {
                radius: 8, fillColor: '#ef4444', color: '#ffffff', weight: 2, fillOpacity: 0.95
            }).bindPopup(`<div style="font-size:12px;"><b>Nœud isolé</b> ${p.id_noeud || ''}<br>${p.type_noeud || ''}${p.nom ? ' · ' + p.nom : ''}<br><em>${data.nb_conduites_voisines ?? 0} conduite(s) à moins de ${data.rayon_m} m</em>${infoProche}</div>`)
              .addTo(fineNetworkGroup);
        }
    });
}

// 7. Affichage détaillé de la fiche actionnable (Panneau de Résolution Unifié)
function afficherFicheAnomalie(item, centrerCarte = false) {
    if (!item) return;
    const p = item.properties;
    const container = document.getElementById('fiche-container');

    // « Fine réseau » : recharger le contexte local du tronçon
    // (volatile — disparaît dès que l'anomalie change ou n'a pas de
    // conduite associée). Les pseudo-anomalies orphelins ont leur propre
    // contexte (nœud isolé : conduites 10 m + nœud connecté le plus proche)
    // — leurs id (ligne_xxx) ne sont pas des conduites interrogeables.
    if (p._orphelin) {
        if (p._orphelin.genre === 'regard') {
            chargerContexteOrphelinFin(p._orphelin.id);
        }
    } else {
        chargerContexteReseauFin(p.id_conduite || null);
    }

    // Hint contextuel : l'action recommandée suit la catégorie de
    // l'anomalie affichée (le top global ne doit pas masquer les autres).
    const hintEl = document.getElementById('top-action-hint');
    if (hintEl) {
        const libAction = ACTION_PAR_CATEGORIE[p.categorie];
        hintEl.innerHTML = libAction
            ? `<strong>Action recommandée :</strong> ${libAction}`
            : (_topActionGlobalHtml || '');
    }

    // Métriques physiques
    let metricsHtml = '';
    if (p.ecart_terrain_m !== undefined && p.ecart_terrain_m !== null) {
        metricsHtml += `<li><span>Dénivelée terrain observée :</span> <strong>+${p.ecart_terrain_m} m</strong></li>`;
    }
    if (p.pente_contre_pct !== undefined && p.pente_contre_pct !== null) {
        metricsHtml += `<li><span>Contre-pente mesurée :</span> <strong style="color:var(--sev-critique); font-weight:700;">${p.pente_contre_pct} %</strong></li>`;
    }
    if (p.distance_m !== undefined && p.distance_m !== null) {
        metricsHtml += `<li><span>Longueur tronçon :</span> <strong>${p.distance_m} m</strong></li>`;
    }
    if (p.confiance) {
        metricsHtml += `<li><span>Fiabilité MNT altimétrique :</span> <strong style="color:var(--accent-purple);">${p.confiance.toUpperCase()}</strong></li>`;
    }
    // Criticité tronçon V2.2 : score agrégé des anomalies du même tronçon
    const critTroncon = (p.id_conduite && currentSynthese && currentSynthese.criticite_troncons)
        ? currentSynthese.criticite_troncons[p.id_conduite] : null;
    if (critTroncon) {
        metricsHtml += `<li><span>Criticité tronçon (audit V2.2) :</span> <strong>${critTroncon.score} — ${critTroncon.nb_anomalies} anomalie(s), sévérité max ${critTroncon.severite_max}</strong></li>`;
    }

    const isContrePente = (p.categorie === 'inversions_sens_ecoulement' || p.categorie === 'sens_ecoulement' || (p.id_amont && p.id_aval && p.pente_contre_pct !== undefined));
    const isDeconnexion = (p.categorie === 'deconnexions_spatiales' || p.categorie === 'conduites_sans_regards' || p.categorie === 'troncons_orphelins' || p.categorie === 'orphelins_troncons');
    const isRegardOrphelin = (p.categorie === 'orphelins_regards');
    const isAttributsManquants = (p.categorie === 'champs_manquants');
    const isPenteOuAlti = (p.categorie === 'pentes_suspectes' || p.categorie === 'donnees_manquantes');
    const sevIcon = (p.severite === 'critique' || p.severite === 'majeure') ? 'fa-triangle-exclamation' : 'fa-circle-info';

    let titreResolution = 'Résolution & Actions';
    let actionsButtonsHtml = '';
    let derogationLabel = 'Dérogation terrain';

    if (isRegardOrphelin) {
        titreResolution = 'Nœud isolé du graphe hydraulique';
        derogationLabel = 'Dérogation terrain (Ouvrage sans réseau raccordé)';
        // Le constat hydraulique et les candidats de raccordement (contexte
        // proximité) suffisent — pas de paragraphe explicatif redondant.
        actionsButtonsHtml = '';
    } else if (isDeconnexion) {
        titreResolution = 'Raccordement Topologique (Nœuds Extrémités)';
        derogationLabel = 'Dérogation terrain (Rejet libre / Antenne)';
        actionsButtonsHtml = `
            <button class="btn-primary-action btn-connect" onclick="ouvrirModalRaccordementNoeuds('${p.id_conduite || ''}', '${p.cle_anomalie || ''}', '${p.id_amont || ''}', '${p.id_aval || ''}')">
                <i class="fa-solid fa-link"></i> Raccorder les nœuds (Amont / Aval)
            </button>
            <div class="action-help-text">Assigne les identifiants de regards amont/aval ou snappe sur les nœuds détectés les plus proches.</div>
        `;
    } else if (isContrePente) {
        titreResolution = 'Résolution Hydraulique (Sens d\'Écoulement)';
        derogationLabel = 'Dérogation terrain (Refoulement / Siphon)';
        actionsButtonsHtml = `
            <button class="btn-primary-action btn-reverse" onclick="inverserSensEcoulement('${p.id_conduite || ''}', '${p.cle_anomalie || ''}', '${p.id_amont || ''}', '${p.id_aval || ''}')">
                <i class="fa-solid fa-arrows-rotate"></i> Inverser le sens de pose (${p.id_aval || 'Aval'} ➔ ${p.id_amont || 'Amont'})
            </button>
            <div class="action-help-text">Rétablit l'écoulement gravitaire amont ➔ aval dans le GeoPackage et résout l'anomalie.</div>
            <button class="btn-secondary-action" onclick="ouvrirModalCotesAlti('${p.id_conduite || ''}', '${p.cle_anomalie || ''}', ${p.prof_fe_am || 'null'}, ${p.prof_fe_av || 'null'})" style="margin-top:4px;">
                <i class="fa-solid fa-ruler-vertical"></i> Corriger les profondeurs de fil d'eau (si sens physique correct)
            </button>
        `;
    } else if (isAttributsManquants) {
        titreResolution = 'Complétude des Attributs Physiques SWMM';
        derogationLabel = 'Dérogation terrain (Ouvrage particulier)';
        actionsButtonsHtml = `
            <button class="btn-primary-action btn-edit btn-edit-attr" onclick="ouvrirModalEditionAttributs('${p.id_conduite || ''}', '${p.cle_anomalie || ''}', ${p.diametre || 'null'}, '${p.materiau || ''}', ${p.distance_m || 'null'})">
                <i class="fa-solid fa-pen-to-square"></i> Renseigner les attributs de section (Diamètre, Matériau)
            </button>
            <div class="action-help-text">Définit la section hydraulique et la rugosité de Manning indispensables à SWMM.</div>
        `;
    } else if (isPenteOuAlti) {
        titreResolution = 'Rectification Altimétrique & Pente';
        derogationLabel = 'Dérogation terrain (Pente conforme au site)';
        actionsButtonsHtml = `
            <button class="btn-primary-action btn-edit-cotes" onclick="ouvrirModalCotesAlti('${p.id_conduite || ''}', '${p.cle_anomalie || ''}', ${p.prof_fe_am || 'null'}, ${p.prof_fe_av || 'null'})">
                <i class="fa-solid fa-ruler-vertical"></i> Ajuster les profondeurs de fil d'eau / cotes radier
            </button>
            <div class="action-help-text">Modifie les profondeurs d'enfouissement amont/aval pour recalculer la pente hydraulique.</div>
        `;
    } else {
        actionsButtonsHtml = `
            <button class="btn-primary-action btn-connect" onclick="ouvrirModalRaccordementNoeuds('${p.id_conduite || ''}', '${p.cle_anomalie || ''}', '${p.id_amont || ''}', '${p.id_aval || ''}')">
                <i class="fa-solid fa-link"></i> Vérifier le raccordement topologique
            </button>
            <button class="btn-secondary-action" onclick="ouvrirModalEditionAttributs('${p.id_conduite || ''}', '${p.cle_anomalie || ''}', ${p.diametre || 'null'}, '${p.materiau || ''}', ${p.distance_m || 'null'})" style="margin-top:6px;">
                <i class="fa-solid fa-pen-to-square"></i> Modifier les attributs physiques
            </button>
        `;
    }

    container.innerHTML = `
        <div class="anomalie-card-actionable">
            <div class="card-header-bar">
                <div style="display:flex; align-items:center; gap:8px;">
                    <span class="badge-sev badge-${p.severite}"><i class="fa-solid ${sevIcon}"></i> ${p.severite}</span>
                    <span style="font-size:11px; font-weight:700; color:var(--text-muted); text-transform:uppercase;">
                        ${libelleCategorie(p.categorie)}
                    </span>
                </div>
                <button class="btn-zoom-anom" onclick="zoomerSurAnomalieActive()" title="Centrer et zoomer la carte sur cette anomalie (Touche Z)">
                    <i class="fa-solid fa-crosshairs"></i> Centrer <span class="kbd-badge">Z</span>
                </button>
            </div>

            <div class="card-body">
                <!-- Identité hydraulique -->
                <div class="card-meta-grid">
                    <div>
                        <div class="meta-cell-label">${p._orphelin && p._orphelin.genre === 'regard' ? 'Nœud isolé' : 'Tronçon / Conduite'}</div>
                        <div class="meta-cell-val"><span class="monospace-tag">${p.id_conduite || (p._orphelin ? p._orphelin.id : 'N/A')}</span></div>
                    </div>
                    <div>
                        <div class="meta-cell-label">${p._orphelin && p._orphelin.genre === 'regard' ? 'Type de nœud' : 'Sens de pose (Amont ➔ Aval)'}</div>
                        <div class="meta-cell-val" style="display:flex; align-items:center; gap:4px;">
                            ${p._orphelin && p._orphelin.genre === 'regard'
                                ? `<span class="monospace-tag">${p._orphelin.type_noeud || 'noeud'}</span>`
                                : `<span class="monospace-tag">${p.id_amont || '?'}</span>
                                   <i class="fa-solid fa-arrow-right-long" style="color:#64748b; font-size:12px;"></i>
                                   <span class="monospace-tag">${p.id_aval || '?'}</span>`}
                        </div>
                    </div>
                </div>

                <!-- Diagnostic & Constat technique -->
                <div class="diagnostic-box">
                    <div class="diagnostic-title"><i class="fa-solid fa-circle-exclamation"></i> Constat Hydraulique</div>
                    <div class="diagnostic-desc">${p.description || 'Anomalie détectée sur ce tronçon.'}</div>
                    ${metricsHtml ? `
                    <div class="metrics-list">
                        <ul>${metricsHtml}</ul>
                    </div>` : ''}
                    ${p._orphelin && p._orphelin.genre === 'regard' ? `
                    <div id="orphelin-proximite-info" style="margin-top:8px; font-size:12px; color:var(--text-muted);">
                        <i class="fa-solid fa-spinner fa-spin"></i> Calcul du contexte de proximité (10 m)…
                    </div>` : ''}
                </div>

                <!-- Panneau de Résolution Unifié Métier -->
                <div class="resolution-panel">
                    <div class="resolution-header">
                        <i class="fa-solid fa-wrench"></i> ${titreResolution}
                    </div>

                    <div class="action-buttons-stack">
                        ${actionsButtonsHtml}
                    </div>

                    ${p._orphelin && p._orphelin.genre === 'regard' ? '<div id="orphelin-raccordement"></div>' : ''}

                    <!-- Validation comme dérogation terrain ou statut -->
                    <div class="derogation-bar">
                        <button class="btn-derogation ${p.statut === 'revu' ? 'active' : ''}" onclick="changerStatutAnomalie('${p.cle_anomalie}', 'revu')" title="Valider cet ouvrage tel quel si conforme sur site (dérogation terrain)">
                            <i class="fa-solid fa-clipboard-check"></i> ${derogationLabel}
                        </button>
                        <div>
                            ${p.statut === 'corrige' ? `
                                <span class="status-tag status-corrected"><i class="fa-solid fa-check"></i> Résolu / Corrigé</span>
                            ` : (p.statut === 'revu' ? `
                                <span class="status-tag" style="background:#eff6ff; color:#1d4ed8; border:1px solid #bfdbfe;"><i class="fa-solid fa-shield-halved"></i> Dérogation active</span>
                            ` : `
                                <span class="status-tag" style="background:#fef2f2; color:#b91c1c; border:1px solid #fecaca;"><i class="fa-solid fa-clock"></i> À traiter</span>
                            `)}
                        </div>
                    </div>
                </div>

                <!-- Trace d'intégrité discrète en pied de fiche -->
                <div class="card-footer-trace">
                    <span>Réf. intégrité SHA-1</span>
                    <code>${p.cle_anomalie || 'N/A'}</code>
                </div>

            </div>
        </div>
    `;

    // Mettre en surbrillance systématiquement sur la carte
    mettreEnSurbrillance(item);

    if (centrerCarte) {
        zoomerSurAnomalieActive();
    }
}

// Fonctions de Zoom et Surbrillance Cartographique
function zoomerVueGlobale() {
    if (globalBoundsReseau && globalBoundsReseau.isValid()) {
        map.fitBounds(globalBoundsReseau, { padding: [30, 30], maxZoom: zoomCarte(16), animate: false });
    }
}

function zoomerSurAnomalieActive() {
    if (currentQueueList.length === 0 || currentQueueIndex < 0) return;
    const item = currentQueueList[currentQueueIndex];
    if (!item) return;

    const coords = item.feature?.geometry?.coordinates;
    if (!coords || coords.length < 2) return;
    const latLng = L.latLng(coords[1], coords[0]);

    mettreEnSurbrillance(item);

    // Le marqueur peut avoir été recréé par un changement de filtre pendant
    // qu'un zoom précédent animait : zoomToShowLayer sur une couche sortie
    // du cluster provoque un crash interne markercluster — on vérifie.
    const _marqueurDansCluster = item.marker && clusterGroup &&
        (typeof clusterGroup.hasLayer !== 'function' || clusterGroup.hasLayer(item.marker));
    if (item.marker && clusterGroup && _marqueurDansCluster) {
        try {
            clusterGroup.zoomToShowLayer(item.marker, () => {
                map.flyTo(latLng, Math.max(map.getZoom(), zoomCarte(18)), { duration: 0.6 });
                try { item.marker.openPopup(); } catch (e) { /* marqueur re-clus* */ }
            });
        } catch (e) {
            // Marqueur sorti du cluster (filtre changé pendant l'animation)
            map.flyTo(latLng, Math.max(map.getZoom(), zoomCarte(18)), { duration: 0.6 });
        }
    } else {
        map.flyTo(latLng, Math.max(map.getZoom(), zoomCarte(18)), { duration: 0.6 });
    }
}

function mettreEnSurbrillance(item) {
    if (!item) return;
    const coords = item.feature?.geometry?.coordinates;
    if (!coords || coords.length < 2) return;
    const latLng = L.latLng(coords[1], coords[0]);

    if (highlightMarker) {
        map.removeLayer(highlightMarker);
        highlightMarker = null;
    }

    const pulseIcon = L.divIcon({
        className: 'anomalie-pulse-container',
        html: '<div class="anomalie-pulse-circle"></div>',
        iconSize: [26, 26],
        iconAnchor: [13, 13]
    });

    highlightMarker = L.marker(latLng, {
        icon: pulseIcon,
        zIndexOffset: 1200
    }).addTo(map);
}

// 8. Envoi de l'action de statut vers l'API
async function changerStatutAnomalie(cleAnomalie, nouveauStatut) {
    if (!cleAnomalie) return;

    // Orphelins réseau : pseudo-anomalies sans persistance côté moteur —
    // le statut est appliqué localement à la session courante uniquement.
    const estOrphelin = String(cleAnomalie).startsWith('orphelin_');

    const commentaire = document.getElementById('statut-comment')?.value || '';
    afficherLoading(true, 'Enregistrement du statut...');

    try {
        if (!estOrphelin) {
            const token = localStorage.getItem('swmm_access_token');
            const headers = {
                'Content-Type': 'application/json',
                ...(token ? { 'Authorization': `Bearer ${token}` } : {})
            };

            const resp = await fetch(`${API_BASE}/anomalies/${cleAnomalie}/statut`, {
                method: 'POST',
                headers: headers,
                credentials: 'include',
                body: JSON.stringify({
                    statut: nouveauStatut,
                    commentaire: commentaire
                })
            });

            if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        }

        // Mise à jour locale dans le GeoJSON en mémoire
        const item = currentQueueList.find(x => x.properties.cle_anomalie === cleAnomalie);
        if (item) {
            item.properties.statut = nouveauStatut;
        }

        // Rafraîchir l'affichage
        afficherFicheAnomalie(currentQueueList[currentQueueIndex], false);
        remplirTableauRecapitulatif();

    } catch (err) {
        console.error('[QUALITE] Erreur statut:', err);
        alert(`Erreur lors du changement de statut: ${err.message}`);
    } finally {
        afficherLoading(false);
    }
}

// 9. Remplissage du tableau récapitulatif

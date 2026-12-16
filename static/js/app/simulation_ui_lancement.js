/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-27
 * Date de modification : 2026-12-16
 * Objet : Declenchement de la simulation SWMM et gestion DWF dans le lancement (extrait de static/js/app/simulation_ui.js)
 * ================================================================================
 */

        window.declencherSimulationSWMM = function() {
            // P3-53 : mode express lu au lancement (le drapeau est remis à
            // false dès le retour synchrone, avant la fin du calcul).
            const _modeExpress = !!window._lancementExpressActif;
            const scen = document.getElementById('sim-select-scenario').value;
            const duree = parseFloat(document.getElementById('sim-select-duree').value);
            const pasRoutage = parseInt(document.getElementById('sim-select-step').value);
            const penteInput = document.getElementById('sim-pente-moyenne');
            let penteVal = null;
            if (penteInput && penteInput.value !== undefined && penteInput.value !== '') {
                penteVal = parseFloat(String(penteInput.value).replace(',', '.'));
            }
            if (isNaN(penteVal) || penteVal === null) penteVal = 1.0;
            const simBassinSel = document.getElementById('sim-select-bassin');
            const simBassinVal = simBassinSel ? simBassinSel.value : '';
            const clusterId = (simBassinVal && !isNaN(Number(simBassinVal))) ? parseInt(simBassinVal, 10) : (simBassinVal || null);
            // Étape 3A : la référence métier `bassin_ref` est la valeur principale
            // transmise ; l'identifiant ordinal reste envoyé pour compatibilité.
            const simOpt = simBassinSel && simBassinSel.selectedOptions ? simBassinSel.selectedOptions[0] : null;
            const bassinRef = (simOpt && simOpt.dataset && simOpt.dataset.bassinRef) ? simOpt.dataset.bassinRef : null;

            if (!clusterId) {
                const statusDiv = document.getElementById('sim-status-message');
                if (statusDiv) {
                    statusDiv.style.display = 'block';
                    statusDiv.innerHTML = '<span style="color:#ef4444;"><i class="fas fa-exclamation-triangle me-1"></i> <b>Règle hydraulique :</b> Veuillez sélectionner un bassin versant sectorisé avant de lancer la simulation.</span>';
                }
                return;
            }

            const chkDeporte = document.getElementById('sim-chk-valider-raccordement');
            const validerRaccord = chkDeporte ? chkDeporte.checked : true;

            const typoSolVal = document.getElementById('sim-select-typologie-sol') ? document.getElementById('sim-select-typologie-sol').value : 'habitat_mixte';
            const impervInpEl = document.getElementById('sim-imperv-pct');
            let impervVal = null;
            if (impervInpEl && impervInpEl.value !== undefined && impervInpEl.value !== '') {
                impervVal = parseFloat(String(impervInpEl.value).replace(',', '.'));
            }
            if (isNaN(impervVal) || impervVal === null || impervVal <= 0) impervVal = null;

            const intensiteInp = document.getElementById('sim-input-intensite-max');
            let intensiteVal = null;
            if (intensiteInp && intensiteInp.value !== undefined && intensiteInp.value !== '') {
                intensiteVal = parseFloat(String(intensiteInp.value).replace(',', '.'));
            }
            if (isNaN(intensiteVal) || intensiteVal === null || intensiteVal < 0) intensiteVal = null;

            const btn = document.getElementById('btn-run-sim-action');
            const statusDiv = document.getElementById('sim-status-message');
            const resultsCard = document.getElementById('sim-results-card');

            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-circle-notch fa-spin me-2"></i> Calcul Saint-Venant en cours...';
            statusDiv.style.display = 'block';
            statusDiv.innerHTML = '⚡ <b>Résolution hydrodynamique EPA SWMM 5.2 en cours...</b><br><small style="color: #94a3b8;">Génération .inp &bull; Équations 1D DYNWAVE &bull; Infiltration Horton</small>';
            resultsCard.style.display = 'none';

            // Activer l'overlay de verrouillage complet et démarrer le chronomètre
            const overlay = document.getElementById('sim-blocking-overlay');
            const chronoEl = document.getElementById('sim-chrono-display');
            const phaseEl = document.getElementById('sim-blocking-phase');
            const btnAnnulerEl = document.getElementById('sim-blocking-annuler');
            if (overlay) overlay.style.display = 'flex';
            // L'overlay est réutilisé entre calculs : ré-armer le bouton
            // d'annulation (désactivé après un premier usage).
            if (btnAnnulerEl) { btnAnnulerEl.disabled = false; btnAnnulerEl.style.opacity = '1'; }
            if (chronoEl) chronoEl.textContent = '00:00.0';
            const simStartTime = Date.now();
            const simChronoInterval = setInterval(() => {
                const elapsedMs = Date.now() - simStartTime;
                const totalSec = Math.floor(elapsedMs / 1000);
                const mins = String(Math.floor(totalSec / 60)).padStart(2, '0');
                const secs = String(totalSec % 60).padStart(2, '0');
                const tenths = Math.floor((elapsedMs % 1000) / 100);
                if (chronoEl) chronoEl.textContent = `${mins}:${secs}.${tenths}`;

            }, 100);

            // P3-49 — la phase affichée est toujours l'étape réelle du job
            // (job.message) : plus de phases déduites du chronomètre.
            if (phaseEl) {
                phaseEl.innerHTML = `<i class="fas fa-circle-notch fa-spin" style="color: #38bdf8;"></i><span>Envoi de la demande de simulation au serveur…</span>`;
            }
            const arreterSondeJob = (typeof window.sonderJobSimulationEnVol === 'function')
                ? window.sonderJobSimulationEnVol({ statusDiv }) : () => {};

            function arreterOverlaySimulation() {
                arreterSondeJob();
                clearInterval(simChronoInterval);
                window._asyncJobEnCours = false;
                if (overlay) overlay.style.display = 'none';
            }

            if (typeof window.mettreAJourIndicateurBassin === 'function') {
                window.mettreAJourIndicateurBassin(clusterId, { status: 'simulating' });
            }

            const token = localStorage.getItem('swmm_access_token');
            const headers = { 'Content-Type': 'application/json' };
            if (token) headers['Authorization'] = `Bearer ${token}`;

            const stSel = document.getElementById('sim-select-station');
            const stationId = stSel ? stSel.value : 'chlef_anrh_siege';

            // Récupérer les raccordements d'ouvrages orphelins cochés
            const raccordementsSelectionnes = [];
            const chksOrph = document.querySelectorAll('.sim-chk-ouvrage-orphelin');
            const candidatsOrph = window._ouvragesOrphelinsCandidats || [];
            chksOrph.forEach(chk => {
                if (chk.checked) {
                    const idx = parseInt(chk.getAttribute('data-index'), 10);
                    if (candidatsOrph[idx]) {
                        raccordementsSelectionnes.push(candidatsOrph[idx]);
                    }
                }
            });
            window._ouvragesOrphelinsCandidatsSelectionnes = raccordementsSelectionnes;

            const isBms = (window._modePluieActif === 'bms');
            let bmsVigilance = 'orange';
            let bmsCumul = 30.0;
            let bmsHDeb = '07:00';
            let bmsHFin = '21:00';
            let bmsProfil = 'cloche';
            let bmsDate = null;

            if (isBms) {
                const inputVig = document.querySelector('input[name="bms-vigilance"]:checked');
                bmsVigilance = inputVig ? inputVig.value : 'orange';
                bmsCumul = parseFloat((document.getElementById('sim-bms-cumul-mm') && document.getElementById('sim-bms-cumul-mm').value) || 30.0);
                bmsHDeb = document.getElementById('sim-bms-heure-debut') ? document.getElementById('sim-bms-heure-debut').value : '07:00';
                bmsHFin = document.getElementById('sim-bms-heure-fin') ? document.getElementById('sim-bms-heure-fin').value : '21:00';
                bmsProfil = document.getElementById('sim-bms-profil') ? document.getElementById('sim-bms-profil').value : 'cloche';
                const bmsDateEl = document.getElementById('sim-bms-date');
                bmsDate = (bmsDateEl && bmsDateEl.value) ? bmsDateEl.value : null;
            }

            // LOT P1.5.3 — DWF : la valeur de l'interrupteur est transmise
            // explicitement (true/false) ; null si la section n'a pas pu
            // être évaluée → le serveur applique sa règle par défaut.
            const chkDwf = document.getElementById('sim-chk-dwf-actif');
            const dwfActif = (chkDwf && !chkDwf.disabled) ? chkDwf.checked : null;

            // Option C (SHP.md §7bis) — altimétrie terrain : opt-in explicite.
            const chkAlt = document.getElementById('sim-chk-altimetrie-terrain');
            const altimetrieTerrain = chkAlt ? chkAlt.checked : false;

            // P2-15 — imperméabilisation par occupation du sol : opt-in.
            const chkOcc = document.getElementById('sim-chk-occupation-sol');
            const occupationSol = chkOcc ? chkOcc.checked : false;

            // P2-16 — pente des sous-bassins depuis le MNT : opt-in.
            const chkPente = document.getElementById('sim-chk-pente-mnt');
            const penteMnt = chkPente ? chkPente.checked : false;

            // P2-17 — seuils du bilan de continuité (optionnel).
            const _avert = parseFloat((document.getElementById('sim-seuil-cont-avert') || {}).value);
            const _bloq = parseFloat((document.getElementById('sim-seuil-cont-bloq') || {}).value);
            const seuilsContinuite = (!isNaN(_avert) || !isNaN(_bloq))
                ? { avertissement_pct: isNaN(_avert) ? undefined : _avert,
                    bloquant_pct: isNaN(_bloq) ? undefined : _bloq }
                : null;

            // P2-20 — comparaison Avant/Après curage : opt-in.
            const chkCompEtat = document.getElementById('sim-chk-comparaison-etat');
            const comparaisonEtat = chkCompEtat ? chkCompEtat.checked : false;

            const payloadBody = {
                scenario_key: isBms ? 'bms_alerte' : scen,
                dwf_actif: dwfActif,
                altimetrie_terrain: altimetrieTerrain,
                occupation_sol: occupationSol,
                pente_mnt: penteMnt,
                seuils_continuite: seuilsContinuite,
                comparaison_etat: comparaisonEtat,
                duree_heures: duree,
                pas_routage_sec: pasRoutage,
                pente_moyenne_pct: penteVal,
                cluster_id: clusterId,
                bassin_ref: bassinRef,
                // null quand aucun buffer n'a été choisi explicitement
                // (analyse de sensibilité) : le serveur applique alors la
                // config projet / les défauts moteur — envoyer 35.0 en dur
                // rendait le champ « buffer_m » du panneau hydro P2-14 mort.
                buffer_m: (window._activeBufferM && window._activeBufferM > 0) ? window._activeBufferM : null,
                valider_raccordement: validerRaccord,
                typologie_sol: typoSolVal,
                imperv_pct: impervVal,
                intensite_max_mmh: isBms ? null : intensiteVal,
                station_id: stationId,
                raccordements_orphelins: raccordementsSelectionnes,
                bms_mode: isBms,
                bms_vigilance: bmsVigilance,
                bms_cumul_mm: bmsCumul,
                bms_heure_debut: bmsHDeb,
                bms_heure_fin: bmsHFin,
                bms_profil: bmsProfil,
                bms_date: bmsDate,
                // Traçabilité du mode de lancement : 'express_defauts'
                // quand la simulation part du bouton « Simulation
                // express » — persisté dans parameters (badge historique).
                mode_lancement: window._lancementExpressActif ? 'express_defauts' : null,
                etat_reseau: (typeof window.lireConfigurationEtatReseau === 'function') ? window.lireConfigurationEtatReseau() : null
            };

            fetch('/api/v1/simulations/run', {
                method: 'POST',
                headers: headers,
                credentials: 'include',
                body: JSON.stringify(payloadBody)
            })
            .then(async r => {
                if (!r.ok) {
                    let errMsg = `Erreur ${r.status}`;
                    let errDwfIncompatibles = null;
                    try {
                        const rawText = await r.text();
                        try {
                            const errData = JSON.parse(rawText);
                            // LOT P1.5.3 — 422 compatibilité DWF : le detail
                            // est un objet {message, apports_incompatibles}.
                            if (errData && errData.detail && typeof errData.detail === 'object') {
                                if (Array.isArray(errData.detail.apports_incompatibles)) {
                                    errDwfIncompatibles = errData.detail.apports_incompatibles;
                                }
                                errMsg = errData.detail.message || errMsg;
                            } else {
                                errMsg = (errData && (errData.detail || errData.message)) || errMsg;
                            }
                        } catch (_) {
                            if (rawText && rawText.length < 250) errMsg = rawText;
                        }
                    } catch (__) {}
                    if (r.status === 401 || r.status === 403) {
                        errMsg = "Session expirée. Veuillez rafraîchir la page ou vous reconnecter.";
                    } else if (r.status === 500 && (!errMsg || errMsg === 'Erreur 500')) {
                        errMsg = "Erreur interne 500 du serveur lors du calcul SWMM 5.2.";
                    }
                    const err = new Error(errMsg);
                    err.dwfIncompatibles = errDwfIncompatibles;
                    throw err;
                }
                // LOT P1-39 — POST /run est asynchrone par défaut : 202 +
                // job_id. Le suivi du job (progression, résultat) est
                // délégué à simulation_ui_async.js qui renvoie le même
                // payload résultat que l'ancien mode synchrone.
                if (r.status === 202) {
                    const accepted = await r.json();
                    statusDiv.innerHTML = '⏳ <b>Simulation acceptée — en file d\'attente de calcul...</b>';
                    window._asyncJobEnCours = true;
                    if (typeof window.suivreJobSimulationAsync === 'function') {
                        return window.suivreJobSimulationAsync(accepted, {
                            statusDiv: statusDiv,
                            clusterId: clusterId
                        });
                    }
                    throw new Error('Module de suivi asynchrone indisponible.');
                }
                return r.json();
            })
            .then(data => {
                arreterOverlaySimulation();
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-redo me-2"></i> Relancer la simulation';
                if (data && data.cached) {
                    statusDiv.style.display = 'block';
                    statusDiv.innerHTML = '<span style="color: #10b981; font-weight: 600;"><i class="fas fa-bolt me-1"></i> Résultats restaurés depuis la sauvegarde (paramètres inchangés)</span>';
                    setTimeout(() => { if (statusDiv && statusDiv.innerHTML && statusDiv.innerHTML.includes('restaurés')) statusDiv.style.display = 'none'; }, 4500);
                } else {
                    statusDiv.style.display = 'none';
                }

                if (!window._simulationsCache) window._simulationsCache = {};
                if (data && data.meta && data.meta.cluster_id) {
                    window._simulationsCache[String(data.meta.cluster_id)] = data;
                }
                if (data && data.meta && data.meta.bassin_nom) {
                    window._simulationsCache[String(data.meta.bassin_nom)] = data;
                }
                if (data && data.meta && data.meta.cluster_nom) {
                    window._simulationsCache[String(data.meta.cluster_nom)] = data;
                }
                if (clusterId) {
                    window._simulationsCache[String(clusterId)] = data;
                }
                window._dernierResultatSimulation = data;

                // Rafraîchir la fiabilité du bassin dans le sélecteur
                if (window._fiabiliteParBassin && clusterId) {
                    const _cidF = String(data && data.meta && data.meta.cluster_id !== undefined && data.meta.cluster_id !== null ? data.meta.cluster_id : clusterId);
                    window._fiabiliteParBassin[_cidF] = data;
                }
                if (typeof window._decorerOptionsFiabilite === 'function') {
                    window._decorerOptionsFiabilite();
                }

                // Bandeaux d'alerte BMS (modale simulation + topbar) —
                // fonctions partagées de simulation_ui_bms.js, également
                // appelées par le chemin d'affichage des résultats pour
                // couvrir l'historique et le cache.
                const bmsInfo = (typeof window._bmsInfoDeResultat === 'function')
                    ? window._bmsInfoDeResultat(data) : null;
                if (typeof window.remplirBandeauBmsONM === 'function') {
                    window.remplirBandeauBmsONM(
                        document.getElementById('sim-bms-alert-banner'),
                        document.getElementById('bms-banner-title'),
                        document.getElementById('bms-banner-badge'),
                        document.getElementById('bms-banner-desc'),
                        bmsInfo);
                }
                if (typeof window.majBadgeTopbarBms === 'function') {
                    window.majBadgeTopbarBms(data, bmsInfo);
                }
                
                if (typeof window.mettreAJourIndicateurBassin === 'function') {
                    const kp = (data && data.kpis) || {};
                    const qMax = (typeof kp.peak_outflow_m3s === 'number') ? kp.peak_outflow_m3s : 0.0;
                    const qExutoire = (typeof kp.q_exutoire_m3s === 'number') ? kp.q_exutoire_m3s : qMax;
                    const qDerive = (typeof kp.q_derive_m3s === 'number') ? kp.q_derive_m3s : ((typeof kp.q_deleste_m3s === 'number') ? kp.q_deleste_m3s : 0.0);
                    const qGenere = (typeof kp.q_genere_m3s === 'number') ? kp.q_genere_m3s : (qExutoire + qDerive);
                    const nbRacc = kp.nb_ouvrages_raccordes || 0;
                    const tauxDerive = (typeof kp.taux_derive_pct === 'number') ? kp.taux_derive_pct : (qGenere > 0 ? ((qDerive / qGenere) * 100.0) : 0.0);
                    const tauxExutoire = (typeof kp.taux_exutoire_pct === 'number') ? kp.taux_exutoire_pct : Math.max(0, 100.0 - tauxDerive);

                    window.mettreAJourIndicateurBassin(clusterId, { 
                        status: 'simulated', 
                        peak_flow: qMax,
                        q_exutoire_m3s: qExutoire,
                        q_derive_m3s: qDerive,
                        q_genere_m3s: qGenere,
                        taux_derive_pct: tauxDerive,
                        taux_exutoire_pct: tauxExutoire,
                        nb_ouvrages_raccordes: nbRacc,
                        provenance: data.provenance,
                        kpis: data.kpis,
                        meta: data.meta
                    });
                }

                // L'ouverture automatique des résultats ne doit pas afficher
                // la carte thématique avant la modale.
                const autoOpenPref = localStorage.getItem('swmm_auto_open_results');
                const ouvrirResultatsAuto = autoOpenPref !== 'false'
                    && typeof window.ouvrirModalResultatsSimulation === 'function';
                if (ouvrirResultatsAuto) {
                    window._resultatsCarteEnAttente = data;
                    if (typeof window.activerActionsSimulation === 'function') {
                        window.activerActionsSimulation(true);
                    }
                } else {
                    window._resultatsCarteEnAttente = null;
                    // Forcer le rendu pour contourner la garde anti-doublon
                    // des couches Leaflet quand l'utilisateur explore la carte.
                    afficherResultatsSimulation(data, true);
                }

                // Fermeture automatique de la fenêtre modale de simulation
                if (typeof window.fermerModalSimulation === 'function') {
                    window.fermerModalSimulation();
                }

                // En mode sans ouverture automatique, afficher directement la zone simulée.
                if (!ouvrirResultatsAuto && typeof window.zoomerSurZoneSimulee === 'function') {
                    setTimeout(() => {
                        window.zoomerSurZoneSimulee(data, 19);
                    }, 100);
                }

                // Ouverture automatique de la fenêtre dédiée des résultats si préférence active (par défaut activée)
                if (ouvrirResultatsAuto) {
                    setTimeout(() => {
                        window.ouvrirModalResultatsSimulation();
                    }, 350);
                }
            })
            .catch(err => {
                arreterOverlaySimulation();
                btn.disabled = false;
                btn.innerHTML = '<i class="fas fa-play me-2"></i> Lancer la Simulation SWMM 5.2';
                statusDiv.style.display = 'block';
                if (err && Array.isArray(err.dwfIncompatibles) && err.dwfIncompatibles.length > 0) {
                    // LOT P1.5.3 — incompatibilité DWF : message précis +
                    // accès direct au panneau de réconciliation. Aucune
                    // relance automatique : décision explicite de l'ingénieur.
                    const n = err.dwfIncompatibles.length;
                    const details = err.dwfIncompatibles.slice(0, 4).map(d =>
                        `• apport ${d.apport_id != null ? d.apport_id : '?'} (nœud ${d.node_id || '?'}) : ${d.motif || d.code || 'incompatible'}${d.code ? ' [' + d.code + ']' : ''}`
                    ).join('<br>');
                    const suite = n > 4 ? `<br><small>… et ${n - 4} autre(s)</small>` : '';
                    statusDiv.innerHTML =
                        `<span style="color:#fbbf24;"><i class="fas fa-exclamation-triangle me-1"></i> <b>Apports DWF incompatibles (${n})</b> — la simulation n'a pas été lancée.</span><br>` +
                        `<small style="color:#cbd5e1; display:block; margin:6px 0;">${details}${suite}</small>` +
                        `<button type="button" onclick="ouvrirModalApportsDwf()" style="background: rgba(245,158,11,0.2); border: 1px solid rgba(245,158,11,0.6); color: #fbbf24; border-radius: 6px; padding: 5px 12px; font-size: 0.76rem; font-weight: 700; cursor: pointer;">
                            <i class="fas fa-tools me-1"></i> Ouvrir le panneau de réconciliation DWF
                        </button>`;
                } else if (err && err.cancelled) {
                    // LOT P1-41 — annulation utilisateur : information
                    // neutre, pas une erreur technique.
                    statusDiv.innerHTML = `<span style="color: #fbbf24;"><i class="fas fa-stop-circle me-1"></i> ${err.message || 'Simulation annulée par l\'utilisateur.'}</span>`;
                } else {
                    statusDiv.innerHTML = `<span style="color: #ef4444;"><i class="fas fa-exclamation-triangle me-1"></i> Erreur : ${err.message}</span>`;
                }
                // P3-53 : en mode express la fenêtre de simulation est
                // fermée, l'échec doit s'afficher ailleurs.
                if (_modeExpress && typeof window._signalerEchecExpress === 'function') {
                    window._signalerEchecExpress(err);
                }
                if (typeof window.mettreAJourIndicateurBassin === 'function') {
                    window.mettreAJourIndicateurBassin(clusterId, { status: 'selected' });
                }
            });
        };

        // ==========================================
        // SIMULATION EXPRESS — 100 % paramètres par défaut
        // ==========================================
        // Lance une simulation SWMM sans ouvrir la modale de réglage :
        // bassin = plus grande surface déclarée, scénario = pluie
        // décennale, durée 4 h, pas 5 s, état réseau nominal, toutes les
        // options avancées (DWF/altimétrie/occupation/pente MNT/comparaison)
        // aux défauts moteur. dwf_actif=null → le serveur injecte les
        // apports DWF actifs du projet (règle par défaut).

        function _bassinExpressPlusGrand() {
            const sel = document.getElementById('bassin-select');
            if (!sel) return null;
            let meilleur = null;
            let meilleureSurface = -1;
            for (const opt of sel.options) {
                const cid = String(opt.value || '').trim();
                if (!cid) continue;
                let surf = NaN;
                const props = window._bassinProperties && (window._bassinProperties[cid] || window._bassinProperties[opt.textContent]);
                if (props && props.surface_ha !== undefined && props.surface_ha !== null) {
                    surf = parseFloat(props.surface_ha);
                }
                if (isNaN(surf)) {
                    const m = /([\d]+(?:[.,]\d+)?)\s*ha/i.exec(opt.textContent || '');
                    if (m) surf = parseFloat(m[1].replace(',', '.'));
                }
                if (isNaN(surf)) surf = 0;
                if (surf > meilleureSurface) {
                    meilleureSurface = surf;
                    meilleur = cid;
                }
            }
            return meilleur || (sel.options.length > 1 ? String(sel.options[1].value) : null);
        }

        // Exposé pour le flux « après import .inp » (gestion_projet.js)
        // qui doit retrouver le même bassin que le bouton express.
        window._bassinExpressPlusGrand = _bassinExpressPlusGrand;

        // clusterIdCible : basin explicite (ex. ligne « Simuler » de la
        // fenêtre d'historique) — sinon le bassin actuellement sélectionné
        // s'il est valide, sinon le plus grand. Priorité au choix explicite
        // pour que l'historique d'un bassin ne simule jamais un autre.
        window.lancerSimulationExpress = function(clusterIdCible) {
            const mainSel = document.getElementById('bassin-select');
            const hasOptions = mainSel && mainSel.options.length > 1;
            const hasLayers = (typeof couches !== 'undefined' && couches.bassins && couches.bassins.getLayers().length > 0)
                || (window._activeClusterLayer && window._activeClusterLayer.getLayers && window._activeClusterLayer.getLayers().length > 0);

            if (!hasOptions || !hasLayers) {
                if (window._isPartitioningInProgress) {
                    if (typeof window.showToast === 'function') {
                        window.showToast('Partitionnement des bassins en cours — réessayez dans un instant.', 'warning');
                    }
                    return;
                }
                if (typeof window.lancerPartitionnementBassins === 'function') {
                    if (typeof window.showToast === 'function') {
                        window.showToast('Partitionnement des bassins versants avant simulation express…', 'info');
                    }
                    window.lancerPartitionnementBassins(function() {
                        window.lancerSimulationExpress();
                    }, 'Règle hydraulique : Partitionnement automatique des bassins versants...', true, false);
                }
                return;
            }

            // 1. Resynchroniser les options du select de simulation depuis
            //    la source de vérité #bassin-select (même mécanisme que
            //    ouvrirModalSimulation).
            const simSel = document.getElementById('sim-select-bassin');
            if (simSel && mainSel) {
                simSel.innerHTML = mainSel.innerHTML;
                if (simSel.options.length > 0) {
                    simSel.options[0].textContent = '-- Sélectionnez un bassin versant sectorisé --';
                    simSel.options[0].disabled = true;
                }
            }

            // 2. Choisir le bassin : cible explicite > sélection courante
            //    > plus grande surface déclarée.
            let cid = null;
            const cible = (clusterIdCible === undefined || clusterIdCible === null || String(clusterIdCible).trim() === '')
                ? null : String(clusterIdCible).trim();
            if (cible && Array.from(simSel ? simSel.options : []).some(o => String(o.value) === cible)) {
                cid = cible;
            } else if (window._selectedClusterId && simSel && Array.from(simSel.options).some(o => String(o.value) === String(window._selectedClusterId))
                       && !(window._bassinsIsoleIds && window._bassinsIsoleIds.has(String(window._selectedClusterId)))) {
                cid = String(window._selectedClusterId);
            } else {
                cid = _bassinExpressPlusGrand();
            }
            if (!cid || (simSel && !Array.from(simSel.options).some(o => String(o.value) === String(cid)))) {
                if (typeof window.showToast === 'function') {
                    window.showToast('Aucun bassin versant sectorisé disponible pour la simulation express.', 'warning');
                }
                return;
            }
            if (simSel) {
                simSel.value = cid;
                try { simSel.dispatchEvent(new Event('change')); } catch (_) {}
            }
            try { window._selectedClusterId = cid; } catch (_) {}
            if (mainSel) mainSel.value = cid;

            // P3-53 : apports DWF à réconcilier signalés avant le lancement.
            const _verifier = (typeof window._verifierDwfAvantExpress === 'function')
                ? window._verifierDwfAvantExpress(cid) : Promise.resolve(true);
            _verifier.then(lancer => { if (lancer) _lancerExpressSurBassin(cid); });
        };

        function _lancerExpressSurBassin(cid) {
            // 3. Remettre TOUS les champs de la modale à leurs défauts
            //    (la modale peut contenir des réglages d'une session
            //    antérieure — la promesse « sans régler » doit être vraie).
            window._modePluieActif = 'projet';
            const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
            setVal('sim-select-scenario', 'pluie_decennale');
            try { onChangementScenarioPluie('pluie_decennale'); } catch (_) {}
            setVal('sim-select-duree', '4.0');
            setVal('sim-select-step', '5');
            setVal('sim-select-station', 'chlef_anrh_siege');
            setVal('sim-select-typologie-sol', 'habitat_mixte');
            setVal('sim-input-intensite-max', '');
            setVal('sim-pente-moyenne', '1.0');
            setVal('sim-imperv-pct', '');
            setVal('sim-seuil-cont-avert', '');
            setVal('sim-seuil-cont-bloq', '');
            ['sim-chk-occupation-sol', 'sim-chk-pente-mnt',
             'sim-chk-altimetrie-terrain', 'sim-chk-comparaison-etat'
            ].forEach(id => { const el = document.getElementById(id); if (el) el.checked = false; });
            const chkRac = document.getElementById('sim-chk-valider-raccordement');
            if (chkRac) chkRac.checked = true;
            // État réseau : preset nominal (défaut) même si l'utilisateur
            // avait réglé un autre scénario d'état.
            try { if (typeof window.selectionnerPresetEtatReseau === 'function') window.selectionnerPresetEtatReseau('nominal'); } catch (_) {}
            try { window._activeBufferM = null; } catch (_) {}

            // 4. dwf_actif : forcer null (règle serveur = injecter les
            //    apports actifs) en désactivant temporairement la case —
            //    relue de façon synchrone par declencherSimulationSWMM.
            const chkDwf = document.getElementById('sim-chk-dwf-actif');
            const etaitDesactive = chkDwf ? chkDwf.disabled : false;
            if (chkDwf) chkDwf.disabled = true;
            window._lancementExpressActif = true;
            try {
                declencherSimulationSWMM();
            } finally {
                window._lancementExpressActif = false;
                if (chkDwf) chkDwf.disabled = etaitDesactive;
            }

            const nomBassin = (window._bassinNoms && window._bassinNoms[cid]) || cid;
            if (typeof window.showToast === 'function') {
                window.showToast(`Simulation express lancée sur « ${nomBassin} » — paramètres par défaut du moteur.`, 'success');
            }
        };

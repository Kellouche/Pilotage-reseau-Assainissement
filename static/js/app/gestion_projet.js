/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-14 (onglet EPA masqué sans modèle EPA)
 * Objet : Catalogue des jeux de données, chargement démo, master et import INP/GPKG
 * ================================================================================
 */

// ==========================================
        // GESTION DU PROJET RÉSEAU & OPTION B
        // ==========================================
        function montrerModalProjet(show) {
            const el = document.getElementById('modal-project');
            if (el) {
                el.style.display = show ? 'flex' : 'none';
                if (show) {
                    // Ouverture : positionnée sur « Démos & Réels » avec
                    // recherche vidée — l'utilisateur voit d'abord les
                    // réseaux représentatifs avant les modèles EPA.
                    _catalogueFilterCat = 'demo';
                    const q = document.getElementById('catalogue-search-input');
                    if (q) q.value = '';
                    if (typeof window.setCatalogueFilter === 'function') {
                        window.setCatalogueFilter('demo');
                    }
                    chargerCatalogueDatasets();
                }
            }
        }
        window.montrerModalProjet = montrerModalProjet;

        let _catalogueDatasets = [];
        let _catalogueIsSuperAdmin = false;
        let _catalogueFilterCat = 'demo';

        window.setCatalogueFilter = function(cat, btn) {
            _catalogueFilterCat = cat || 'all';
            document.querySelectorAll('#catalogue-filter-tabs .cat-tab').forEach(el => {
                const active = el.dataset.cat === _catalogueFilterCat;
                el.style.background = active ? '#0284c7' : 'rgba(255,255,255,0.05)';
                el.style.color = active ? 'white' : '#cbd5e1';
                el.style.borderColor = active ? '#38bdf8' : 'rgba(255,255,255,0.1)';
            });
            const dsSec = document.getElementById('catalogue-datasets-section');
            if (dsSec) dsSec.style.display = (_catalogueFilterCat === 'import') ? 'none' : 'block';
            window.filtrerCatalogueDatasets();
        };

        window.filtrerCatalogueDatasets = function() {
            const cont = document.getElementById('container-benchmark-datasets');
            if (!cont) return;
            const q = (document.getElementById('catalogue-search-input')?.value || '').trim().toLowerCase();
            const items = _catalogueDatasets.filter(ds => {
                const estEpa = ds.category === 'epa_certified' || ds.is_official;
                if (_catalogueFilterCat === 'epa' && !estEpa) return false;
                if (_catalogueFilterCat === 'demo' && estEpa) return false;
                if (!q) return true;
                const hay = `${ds.title || ''} ${ds.short_name || ''} ${ds.description || ''} ${ds.badge || ''}`.toLowerCase();
                return hay.includes(q);
            });
            if (items.length === 0) {
                cont.innerHTML = '<div style="text-align:center;color:#94a3b8;font-size:0.8rem;padding:18px;">Aucun réseau ne correspond à votre recherche.</div>';
                return;
            }
            const gabarit = (n) => n >= 500 ? 'Métropole' : (n >= 20 ? 'Quartier' : 'Micro');
            const carteDataset = (ds) => {
                const estEpa = ds.category === 'epa_certified' || ds.is_official;
                const locked = ds.id === 'ville_complete' && !_catalogueIsSuperAdmin;
                const rec = ds.id === 'demo_temoin';
                const icColor = ds.icon_color || (estEpa ? '#34d399' : '#38bdf8');
                const clickAttr = locked ? '' : `onclick="chargerJeuDeDonnees('${ds.id}')"`;
                return `
                    <div ${clickAttr} title="${ds.description || ''}"
                         style="background: ${rec ? 'rgba(2, 132, 199, 0.08)' : 'rgba(255, 255, 255, 0.03)'}; border: 1px solid ${rec ? 'rgba(56, 189, 248, 0.35)' : 'rgba(255, 255, 255, 0.08)'}; border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; cursor: ${locked ? 'not-allowed' : 'pointer'}; opacity: ${locked ? '0.62' : '1'}; transition: all 0.15s ease;"
                         onmouseover="${locked ? '' : "this.style.background='rgba(2,132,199,0.14)';this.style.borderColor='#38bdf8';"}"
                         onmouseout="${locked ? '' : `this.style.background='${rec ? 'rgba(2,132,199,0.08)' : 'rgba(255,255,255,0.03)'}';this.style.borderColor='${rec ? 'rgba(56,189,248,0.35)' : 'rgba(255,255,255,0.08)'}';`}">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <div style="width: 26px; height: 26px; border-radius: 7px; background: rgba(15,23,42,0.7); display: flex; align-items: center; justify-content: center; color: ${icColor}; font-size: 0.8rem; flex-shrink: 0;">
                                <i class="fas ${ds.icon || 'fa-project-diagram'}"></i>
                            </div>
                            <span style="font-weight: 700; color: #f8fafc; font-size: 0.84rem; flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">
                                ${ds.short_name || ds.title}
                            </span>
                            <span style="font-size: 0.58rem; background: ${locked ? 'rgba(245,158,11,0.18)' : (estEpa ? 'rgba(16,185,129,0.16)' : 'rgba(56,189,248,0.16)')}; color: ${locked ? '#fbbf24' : (estEpa ? '#34d399' : '#38bdf8')}; border: 1px solid ${locked ? 'rgba(245,158,11,0.4)' : (estEpa ? 'rgba(16,185,129,0.35)' : 'rgba(56,189,248,0.35)')}; padding: 1px 6px; border-radius: 4px; font-weight: 800; text-transform: uppercase; flex-shrink: 0;">
                                ${locked ? 'SuperAdmin' : (rec ? 'Recommandé' : (estEpa ? 'EPA' : (ds.badge || 'Exemple')))}
                            </span>
                        </div>
                        <div style="font-size: 0.7rem; color: #94a3b8; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;">
                            ${ds.description || ''}
                        </div>
                        <div style="display: flex; align-items: center; justify-content: space-between; margin-top: auto; padding-top: 2px;">
                            <span style="font-size: 0.66rem; color: #64748b;">
                                ${Number(ds.pipes_count || 0).toLocaleString('fr-FR')} cond. &bull; ${Number(ds.nodes_count || 0).toLocaleString('fr-FR')} reg. &bull; <b style="color:#94a3b8;">${gabarit(ds.pipes_count || 0)}</b>
                            </span>
                            <button type="button" ${locked ? 'disabled' : ''} class="btn btn-sm" style="background: ${locked ? '#475569' : '#0284c7'}; color: white; border: none; font-weight: 700; padding: 3px 10px; border-radius: 6px; font-size: 0.7rem; cursor: ${locked ? 'not-allowed' : 'pointer'};">
                                ${locked ? 'Restreint' : 'Charger'}
                            </button>
                        </div>
                    </div>`;
            };

            const epaItems = items.filter(ds => ds.category === 'epa_certified' || ds.is_official);
            const otherItems = items.filter(ds => !(ds.category === 'epa_certified' || ds.is_official));
            let html = '';
            if (epaItems.length > 0) {
                html += `<div style="font-weight:700;font-size:0.7rem;color:#34d399;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:6px;"><i class="fas fa-certificate me-1"></i>Modèles certifiés US EPA (${epaItems.length})</div>`;
                html += `<div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 8px; margin-bottom: 12px;">${epaItems.map(carteDataset).join('')}</div>`;
            }
            if (otherItems.length > 0) {
                html += `<div style="font-weight:700;font-size:0.7rem;color:#38bdf8;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:6px;"><i class="fas fa-city me-1"></i>Réseaux d'exemple &amp; patrimoine (${otherItems.length})</div>`;
                html += `<div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 8px;">${otherItems.map(carteDataset).join('')}</div>`;
            }
            cont.innerHTML = html;
        };

        (function initCatalogueDropzone() {
            document.addEventListener('DOMContentLoaded', () => {
                const dz = document.getElementById('catalogue-dropzone');
                if (!dz) return;
                dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.style.borderColor = '#38bdf8'; dz.style.background = 'rgba(2,132,199,0.12)'; });
                dz.addEventListener('dragleave', () => { dz.style.borderColor = 'rgba(148,163,184,0.3)'; dz.style.background = 'rgba(15,23,42,0.45)'; });
                dz.addEventListener('drop', (e) => {
                    e.preventDefault();
                    dz.style.borderColor = 'rgba(148,163,184,0.3)';
                    dz.style.background = 'rgba(15,23,42,0.45)';
                    const f = e.dataTransfer?.files?.[0];
                    if (f && typeof window.televerserFichierReseau === 'function') {
                        window.televerserFichierReseau({ target: { files: [f], value: '' } });
                    }
                });
            });
        })();

        window.chargerCatalogueDatasets = async function() {
            const cont = document.getElementById('container-benchmark-datasets');
            const activeCont = document.getElementById('container-active-project');
            if (!cont) return;
            try {
                const token = localStorage.getItem('swmm_access_token');
                const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
                const resp = await fetch('/api/v1/network/datasets?_t=' + Date.now(), { headers, credentials: 'include', cache: 'no-store' });
                const res = await resp.json();

                if (activeCont) {
                    if (res && res.active_project) {
                        const ap = res.active_project;
                        activeCont.style.display = 'block';
                        activeCont.innerHTML = `
                            <div style="background: linear-gradient(135deg, rgba(2, 132, 199, 0.2), rgba(15, 23, 42, 0.85)); border: 1px solid #0284c7; border-radius: 10px; padding: 9px 14px; display: flex; align-items: center; justify-content: space-between; gap: 12px;">
                                <div style="flex: 1; min-width: 0;">
                                    <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                                        <span style="font-weight: 700; color: #38bdf8; font-size: 0.86rem;"><i class="fas fa-history me-1"></i> ${ap.name}</span>
                                        <span style="font-size: 0.62rem; background: rgba(56, 189, 248, 0.25); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.5); padding: 1px 6px; border-radius: 4px; font-weight: 800; text-transform: uppercase;">En cours</span>
                                    </div>
                                    <div style="font-size: 0.7rem; color: #94a3b8; margin-top: 2px;">${ap.pipes_count} canalisations &bull; ${ap.nodes_count} regards — reprendre vos travaux</div>
                                </div>
                                <button onclick="reprendreProjetEnCours();" class="btn btn-sm" style="background: #0284c7; color: white; border: none; font-weight: 700; padding: 6px 14px; border-radius: 7px; cursor: pointer; white-space: nowrap; font-size: 0.78rem;">
                                    <i class="fas fa-folder-open me-1"></i> Ouvrir
                                </button>
                            </div>`;
                    } else {
                        activeCont.style.display = 'none';
                        activeCont.innerHTML = '';
                    }
                }

                if (res && res.datasets) {
                    _catalogueDatasets = res.datasets; { const t = document.querySelector('.cat-tab[data-cat="epa"]'); if (t) t.style.display = res.datasets.some(d => d.category === 'epa_certified' || d.is_official) ? '' : 'none'; } // onglet EPA masqué sans modèle EPA (P6-10)
                    _catalogueIsSuperAdmin = Boolean(res.is_superadmin);
                    window.filtrerCatalogueDatasets();
                }
            } catch (e) {
                console.warn('Erreur chargement catalogue datasets:', e);
            }
        };

        window.chargerJeuDeDonnees = async function(datasetId) {
            montrerChargement(true, 'Chargement du jeu de données…', 15 * 60 * 1000);
            try {
                const token = localStorage.getItem('swmm_access_token');
                const headers = { 'Content-Type': 'application/json' };
                if (token) headers['Authorization'] = `Bearer ${token}`;
                const resp = await fetch(`/api/v1/network/load-dataset/${datasetId}`, { method: 'POST', headers, credentials: 'include' });
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.detail || 'Erreur lors du chargement du jeu de données');
                sessionStorage.setItem('projet_charge', 'true');
                montrerModalProjet(false);
                window._modalProjetFermeeExplicite = true;
                chargerDonneesInitiales();
                window.proposerAuditQualiteApresChargement();
            } catch (err) {
                window.dialogueAlerte('Erreur : ' + err.message, 'erreur');
                montrerChargement(false);
            }
        };

        window.chargerReseauDemo = async function() {
            return window.chargerJeuDeDonnees('demo_temoin');
        };

        window.chargerReseauMaster = async function() {
            return window.chargerJeuDeDonnees('ville_complete');
        };

        // Proposition d'audit qualité après chargement d'un réseau :
        // uniquement si aucun audit n'existe pour la version courante
        // (404) ou si l'audit est obsolète (empreinte réseau/config
        // modifiée) — jamais de relance si l'audit est à jour.
        window.proposerAuditQualiteApresChargement = async function() {
            try {
                const r = await fetch('/api/v1/qualite/resume', { credentials: 'include' });
                let besoin = false;
                let obsolete = false;
                if (r.status === 404) {
                    besoin = true;
                } else if (r.ok) {
                    const d = await r.json();
                    obsolete = d.obsolete === true;
                    besoin = obsolete;
                }
                if (!besoin || typeof window.dialogueConfirmer !== 'function') return;
                const ok = await window.dialogueConfirmer({
                    titre: obsolete ? 'Audit qualité obsolète' : 'Audit qualité recommandé',
                    type: 'confirmation',
                    message: obsolete
                        ? "Le réseau a changé depuis le dernier audit qualité. Relancer l'audit (~30 s) pour des scores et une simulation fiables ?"
                        : "Le réseau vient d'être chargé sans audit qualité. Un audit (~30 s) détecte contre-pentes, cotes aberrantes et ruptures — recommandé avant toute simulation.",
                    libelleValider: 'Lancer l\'audit',
                    libelleIgnorer: 'Plus tard'
                });
                if (ok && typeof window.lancerAuditQualiteDepuisSimulation === 'function') {
                    // Audit lancé depuis le prompt post-import : à la fin,
                    // basculer sur la vue Qualité pour montrer les résultats
                    // (contrairement au bouton « Auditer » de la modale
                    // simulation qui reste sur place).
                    await window.lancerAuditQualiteDepuisSimulation();
                    if (typeof window.basculerVueCockpit === 'function') {
                        window.basculerVueCockpit('qualite');
                    }
                }
            } catch (_) { /* silencieux : la proposition ne doit jamais gêner */ }
        };

        // Téléversement réseau avec gestion explicite de la projection :
        // - `crs`      : code EPSG saisi par l'utilisateur ;
        // - `crsMode`  : 'local' = import assumé sans projection (grille X/Y,
        //   pas de fond de carte) ; `unite` = 'm'|'ft' pour les .gpkg.
        // Le repli n'est JAMAIS silencieux : l'utilisateur choisit.
        async function televerserReseauAvecCrs(file, options) {
            options = options || {};
            const ext = (file.name.split('.').pop() || '').toLowerCase();
            const formData = new FormData();
            formData.append('file', file);
            if (options.crs) formData.append('crs', options.crs);
            if (options.crsMode) formData.append('crs_mode', options.crsMode);
            if (options.unite) formData.append('unite', options.unite);
            const token = localStorage.getItem('swmm_access_token');
            const headers = {};
            if (token) headers['Authorization'] = `Bearer ${token}`;
            const resp = await fetch('/api/v1/network/upload', {
                method: 'POST',
                headers,
                credentials: 'include',
                body: formData
            });
            const data = await resp.json().catch(() => ({}));
            // Projection absente ou ambiguë (coords plausibles lat/lon) →
            // choix explicite : mode local ou code EPSG. Jamais de repli
            // silencieux sur une projection.
            if (!resp.ok && resp.status === 400 && !options.crs && !options.crsMode &&
                /crs|projection|mode.?local/i.test(data.detail || '')) {
                const enLocal = window.dialogueConfirmer
                    ? await window.dialogueConfirmer({
                        titre: 'Projection non détectée',
                        message: (data.detail || 'Projection non déclarée.') +
                            '\n\nVoulez-vous importer en MODE LOCAL (sans fond cartographique,' +
                            ' grille de coordonnées X/Y, échelle en unités du fichier) ?',
                        libelleValider: 'Mode local',
                        libelleIgnorer: 'Saisir un EPSG'
                    })
                    : confirm('Importer en mode local (sans projection) ?');
                if (enLocal) {
                    let unite;
                    if (ext === 'gpkg') {
                        unite = (window.dialogueConfirmer
                            ? await window.dialogueConfirmer({
                                titre: 'Unité de longueur',
                                message: 'Le .gpkg n\'a pas de projection. Les coordonnées sont supposées en\n' +
                                    'MÈTRES par défaut. Sélectionnez « pieds » uniquement si le fichier\n' +
                                    'utilise des pieds (unités US).',
                                libelleValider: 'Mètres (m)',
                                libelleIgnorer: 'Pieds (ft)'
                            })
                            : confirm('Coordonnées en mètres ? (OK=m, Annuler=pieds)')) ? 'm' : 'ft';
                    }
                    return televerserReseauAvecCrs(file, { crsMode: 'local', unite: unite });
                }
                const saisie = window.prompt(
                    'Projection (CRS) non déclarée dans ce fichier.\n' +
                    'Saisissez le code EPSG de la projection source\n' +
                    '(ex. EPSG:32631 pour l\'UTM 31N Algérie) :',
                    'EPSG:32631');
                if (saisie && saisie.trim()) {
                    return televerserReseauAvecCrs(file, { crs: saisie.trim() });
                }
                throw new Error(data.detail || 'Projection requise.');
            }
            // .gpkg accepté en mode local avec l'unité par défaut (mètres) :
            // proposer une bascule en pieds — le choix reste à l'utilisateur.
            // Le ré-import éventuel est retourné à la place (nouvelle version).
            if (resp.ok && data && data.mode_local && ext === 'gpkg' &&
                !options.unite && !options.crsMode) {
                const enPieds = window.dialogueConfirmer
                    ? !(await window.dialogueConfirmer({
                        titre: 'Mode local — vérification des unités',
                        message: 'Réseau importé SANS projection. Les coordonnées sont supposées en\n' +
                            'MÈTRES. Si le fichier utilise des pieds (unités US), choisissez\n' +
                            '« Réimporter en pieds » pour des mesures correctes.',
                        libelleValider: 'Garder les mètres',
                        libelleIgnorer: 'Réimporter en pieds (ft)'
                    }))
                    : !confirm('Coordonnées en mètres ? (OK = garder, Annuler = pieds)');
                if (enPieds) {
                    return televerserReseauAvecCrs(file, { crsMode: 'local', unite: 'ft' });
                }
            }
            return { resp, data };
        }

        // Après import .inp : la partition des bassins est asynchrone —
        // on attend que #bassin-select soit peuplé puis on ouvre
        // directement l'historique du bassin (un .inp contient en général
        // un seul bassin). C'est le point d'entrée du « 1er modèle
        // calibré » : la ligne « Simuler (paramètres par défaut) » y vit,
        // avec les Horton/DWF importés du fichier taggés « à valider ».
        function _ouvrirHistoriqueBassinApresChargement() {
            let essais = 0;
            const maxEssais = 120; // ~60 s à 500 ms
            const tick = () => {
                const sel = document.getElementById('bassin-select');
                const pret = sel && sel.options.length > 1;
                if (!pret) {
                    if (++essais < maxEssais) setTimeout(tick, 500);
                    return;
                }
                const cid = (typeof window._bassinExpressPlusGrand === 'function')
                    ? window._bassinExpressPlusGrand()
                    : String(sel.options[1].value);
                if (cid && typeof window.ouvrirModalSimulationsBassin === 'function') {
                    window.ouvrirModalSimulationsBassin(cid, false);
                }
            };
            setTimeout(tick, 800);
        }

        window.televerserFichierReseau = async function(event) {
            const file = event.target.files[0];
            if (!file) return;
            const ext = file.name.split('.').pop().toLowerCase();
            if (ext !== 'gpkg' && ext !== 'inp') {
                window.dialogueAlerte("Format non supporté. Veuillez sélectionner un fichier .inp (EPA SWMM) ou .gpkg (GeoPackage).", 'erreur');
                return;
            }
            montrerChargement(true, `Chargement et analyse du réseau : ${file.name}…`, 15 * 60 * 1000);
            try {
                const { resp, data } = await televerserReseauAvecCrs(file, null);
                if (!resp.ok) throw new Error(data.detail || 'Erreur lors du téléversement');
                sessionStorage.setItem('projet_charge', 'true');
                montrerModalProjet(false);
                window._modalProjetFermeeExplicite = true;
                chargerDonneesInitiales();
                if (ext === 'inp') _ouvrirHistoriqueBassinApresChargement();
                window.proposerAuditQualiteApresChargement();

                // Verdict d'import : ne notifier que les couches non
                // reconnues (actionnable) — le succès est visible sur la
                // carte et audité dans l'onglet Qualité.
                const inv = data.inventaire;
                const manquants = inv ? [
                    !inv.couche_regards && 'regards',
                    !inv.couche_canalisations && 'canalisations',
                    !inv.couche_rejets && 'rejets',
                ].filter(Boolean) : [];
                if (manquants.length && typeof window.dialogueNotifier === 'function') {
                    window.dialogueNotifier({
                        titre: 'Import du réseau',
                        type: 'warning',
                        message: `Objets détectés : <b>${inv.nb_regards ?? '—'}</b> regards · <b>${inv.nb_conduites ?? '—'}</b> canalisations · <b>${inv.nb_rejets ?? '—'}</b> rejets. ` +
                            `Couches non reconnues : ${manquants.join(', ')} — vérifiez le rapport Qualité.`
                    });
                }
            } catch (err) {
                window.dialogueAlerte('Erreur téléversement : ' + err.message, 'erreur');
                montrerChargement(false);
            } finally {
                if (event.target) event.target.value = '';
            }
        };
        window.televerserGpkg = window.televerserFichierReseau;

        // ==========================================
        // GESTION DU MENU RESSOURCES & AIDE
        // ==========================================
        window.basculerMenuRessources = function(e) {
            if (e) e.stopPropagation();
            const d = document.getElementById('resources-dropdown');
            if (!d) return;
            const estVisible = (d.style.display === 'block');
            if (typeof window.fermerTousLesMenusTopbar === 'function') {
                window.fermerTousLesMenusTopbar(estVisible ? null : 'ressources');
            }
            d.style.display = estVisible ? 'none' : 'block';
        };

        window.fermerMenuRessources = function() {
            const d = document.getElementById('resources-dropdown');
            if (d) d.style.display = 'none';
        };

        // ==========================================
        // GESTION DU MENU PROFIL & SÉCURITÉ UTILISATEUR
        // ==========================================
        window.basculerMenuProfil = function(e) {
            if (e) e.stopPropagation();
            const d = document.getElementById('user-profile-dropdown');
            if (!d) return;
            const estVisible = (d.style.display === 'block');
            if (typeof window.fermerTousLesMenusTopbar === 'function') {
                window.fermerTousLesMenusTopbar(estVisible ? null : 'profil');
            }
            d.style.display = estVisible ? 'none' : 'block';
        };

        window.fermerMenuProfil = function() {
            const d = document.getElementById('user-profile-dropdown');
            if (d) d.style.display = 'none';
        };

        // ==========================================
        // GESTION DU MENU ACTIONS & SIMULATION
        // ==========================================
        window.basculerMenuActions = function(e) {
            if (e) e.stopPropagation();
            const d = document.getElementById('actions-dropdown');
            if (!d) return;
            const estVisible = (d.style.display === 'block');
            if (typeof window.fermerTousLesMenusTopbar === 'function') {
                window.fermerTousLesMenusTopbar(estVisible ? null : 'actions');
            }
            d.style.display = estVisible ? 'none' : 'block';
        };

        window.fermerMenuActions = function() {
            const d = document.getElementById('actions-dropdown');
            if (d) d.style.display = 'none';
        };

        window.activerActionsSimulation = function(actif) {
            const itemResults = document.getElementById('action-item-results');
            const itemInterp = document.getElementById('action-item-interpretation');
            const itemRapportPdf = document.getElementById('action-item-rapport-pdf');
            const badgeResults = document.getElementById('badge-menu-results-state');

            [itemResults, itemInterp, itemRapportPdf].forEach(el => {
                if (!el) return;
                if (actif) {
                    el.classList.remove('disabled');
                    el.style.opacity = '1';
                    el.style.pointerEvents = 'auto';
                    el.style.cursor = 'pointer';
                } else {
                    el.classList.add('disabled');
                    el.style.opacity = '0.45';
                    el.style.pointerEvents = 'none';
                    el.style.cursor = 'not-allowed';
                }
            });

            if (badgeResults) {
                if (actif) {
                    badgeResults.textContent = 'DISPO';
                    badgeResults.style.background = 'rgba(16, 185, 129, 0.2)';
                    badgeResults.style.color = '#34d399';
                    badgeResults.style.border = '1px solid rgba(16, 185, 129, 0.4)';
                } else {
                    badgeResults.textContent = 'En attente';
                    badgeResults.style.background = 'rgba(148, 163, 184, 0.15)';
                    badgeResults.style.color = '#94a3b8';
                    badgeResults.style.border = '1px solid rgba(148, 163, 184, 0.3)';
                }
            }
        };

        window.telechargerModeleInpActif = async function() {
            let notif = null;
            if (typeof afficherNotification === 'function') {
                notif = afficherNotification("Préparation et export du modèle SWMM (.inp)...", "info", 5000);
            }
            try {
                // Détecter le bassin versant actif ou sélectionné
                let targetCluster = null;
                if (typeof _selectedClusterId !== 'undefined' && _selectedClusterId !== null && _selectedClusterId !== '') {
                    targetCluster = _selectedClusterId;
                } else if (window._dernierResultatSimulation && window._dernierResultatSimulation.meta) {
                    targetCluster = window._dernierResultatSimulation.meta.cluster_id || window._dernierResultatSimulation.meta.cluster_nom;
                } else {
                    const sel = document.getElementById('bassin-select');
                    if (sel && sel.value) targetCluster = sel.value;
                }

                const token = localStorage.getItem('swmm_access_token');
                const headers = token ? { 'Authorization': `Bearer ${token}` } : {};

                // Priorité : Télécharger le modèle INP du bassin sélectionné ou simulé
                let url = '/api/v1/simulations/download/inp';
                if (targetCluster) {
                    url += '?cluster_id=' + encodeURIComponent(targetCluster);
                }

                let response = await fetch(url, { headers, credentials: 'include' });
                // Fallback vers l'intégralité du réseau uniquement si aucun bassin n'est sélectionné et pas de simulation
                if (!response.ok && !targetCluster) {
                    const fallbackResp = await fetch('/api/v1/network/export/inp', { headers, credentials: 'include' });
                    if (fallbackResp.ok) {
                        response = fallbackResp;
                    }
                }

                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || `Erreur (${response.status}) : Impossible de récupérer le fichier de modèle.`);
                }

                const blob = await response.blob();
                let filename = 'modele_swmm.inp';
                const disposition = response.headers.get('content-disposition');
                if (disposition && disposition.includes('filename=')) {
                    const match = disposition.match(/filename="?([^";]+)"?/);
                    if (match && match[1]) filename = match[1];
                } else if (targetCluster) {
                    const nomBassin = (window._bassinNoms && window._bassinNoms[targetCluster]) || targetCluster;
                    filename = `${nomBassin}.inp`;
                } else if (window._rawNetworkData && window._rawNetworkData.project_name) {
                    filename = `${window._rawNetworkData.project_name.replace(/[^\w\-_.]+/g, '_')}.inp`;
                }

                const downloadUrl = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = downloadUrl;
                a.download = filename;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                window.URL.revokeObjectURL(downloadUrl);

                if (typeof afficherNotification === 'function') {
                    afficherNotification(`Modèle ${filename} téléchargé avec succès !`, "success", 4000);
                }
            } catch (e) {
                console.error("Erreur lors de l'export INP:", e);
                if (typeof afficherNotification === 'function') {
                    afficherNotification(`Échec du téléchargement du modèle : ${e.message}`, "error", 6000);
                } else {
                    window.dialogueAlerte(`Échec du téléchargement du modèle : ${e.message}`, 'erreur');
                }
            }
        };

        window.afficherDerniersResultats = function() {
            if (!window._dernierResultatSimulation) {
                window.dialogueAlerte("Aucun résultat de simulation disponible pour ce réseau. Veuillez d'abord lancer une simulation.", 'info');
                return;
            }
            if (typeof window.ouvrirModalResultatsSimulation === 'function') {
                window.ouvrirModalResultatsSimulation();
            } else {
                afficherResultatsSimulation(window._dernierResultatSimulation);
                ouvrirModalSimulation();
            }
        };

        window.ouvrirModalInterpretation = function() {
            if (!window._dernierResultatSimulation) {
                window.dialogueAlerte("Aucun résultat de simulation disponible pour l'interprétation. Veuillez d'abord exécuter une simulation.", 'info');
                return;
            }
            const m = document.getElementById('modal-interpretation');
            if (m) {
                if (typeof window.fermerModalResultatsSimulation === 'function') window.fermerModalResultatsSimulation();
                m.style.display = 'flex';
                genererRapportInterpretation(window._dernierResultatSimulation);
            }
        };

        window.fermerModalInterpretation = function() {
            const m = document.getElementById('modal-interpretation');
            if (m) m.style.display = 'none';
            if (window.carte && window._dernierResultatSimulation) {
                setTimeout(() => {
                    carte.invalidateSize(true);
                    zoomerSurZoneSimulee(window._dernierResultatSimulation);
                    mettreAJourIHMZoneSimulee(window._dernierResultatSimulation);
                }, 80);
            }
        };

/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-27
 * Date de modification : 2026-12-12
 * Objet : Etat bureau (sauvegarde/restauration par reseau) et desactivation boutons hydro (extrait de static/js/app/carte_reseau.js)
 * ================================================================================
 */

/**
 * Désactive les boutons d'animation et d'analyse hydrologique
 * si aucune simulation n'est disponible pour le réseau courant
 */
function _desactiverBoutonsHydro() {
    const btnTimeSlider = document.getElementById('btn-time-slider');
    const btnHyetoHydro = document.getElementById('btn-hyeto-hydro');

    // Vérifier si une simulation est disponible
    const hasSim = !!(window._dernierResultatSimulation &&
                      window._dernierResultatSimulation.conduit_results &&
                      Object.keys(window._dernierResultatSimulation.conduit_results).length > 0);

    // Désactiver visuellement et fonctionnellement
    if (btnTimeSlider) {
        btnTimeSlider.disabled = !hasSim;
        btnTimeSlider.style.opacity = hasSim ? '1' : '0.4';
        btnTimeSlider.style.cursor = hasSim ? 'pointer' : 'not-allowed';
        btnTimeSlider.title = hasSim ? 'Animation onde de crue (Time Slider)' : 'Aucune simulation disponible';
    }

    if (btnHyetoHydro) {
        btnHyetoHydro.disabled = !hasSim;
        btnHyetoHydro.style.opacity = hasSim ? '1' : '0.4';
        btnHyetoHydro.style.cursor = hasSim ? 'pointer' : 'not-allowed';
        btnHyetoHydro.title = hasSim ? 'Analyse pluie ↔ débit (hyétogramme et hydrogramme)' : 'Aucune simulation disponible';
    }
}

// Initialisation dès que le DOM est prêt
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initDraggableToolbar);
} else {
    initDraggableToolbar();
}

// ==========================================
// GESTION DE L'ÉTAT DU BUREAU PAR RÉSEAU
// Sauvegarde/restauration des positions de panneaux,
// état de la toolbar, légende et badges.
// ==========================================

window.etatBureau = window.etatBureau || {};

/**
 * Sauvegarde l'état complet du bureau (positions, visibilité, toolbar, légende)
 * pour un réseau donné, avant nettoyage/changement.
 */
window.sauvegarderEtatBureau = function(reseauId) {
    if (!reseauId) return;

    const etat = {
        timestamp: Date.now(),
        panels: {},
        floatingLegend: null,
        toolbar: null
    };

    // Panneau hyéto-hydro
    const hyetoPanel = document.getElementById('panel-hyeto-hydro');
    if (hyetoPanel) {
        const r = hyetoPanel.getBoundingClientRect();
        etat.panels.hyetoHydro = {
            visible: hyetoPanel.style.display !== 'none',
            x: r.left, y: r.top, w: r.width, h: r.height
        };
    }

    // Panneau time slider
    const tsPanel = document.getElementById('panel-time-slider');
    if (tsPanel) {
        const r = tsPanel.getBoundingClientRect();
        etat.panels.timeSlider = {
            visible: tsPanel.style.display !== 'none',
            x: r.left, y: r.top, w: r.width, h: r.height
        };
    }

    // Panneau profil en long
    const plPanel = document.querySelector('.profil-long-container');
    if (plPanel) {
        const r = plPanel.getBoundingClientRect();
        etat.panels.profilLong = {
            visible: plPanel.style.display !== 'none',
            x: r.left, y: r.top, w: r.width, h: r.height
        };
    }

    // Toolbar d'édition
    const toolbar = document.getElementById('main-edit-toolbar');
    if (toolbar) {
        etat.toolbar = {
            visible: toolbar.style.display !== 'none',
            collapsed: toolbar.classList.contains('collapsed')
        };
    }

    // Légende flottante
    const leg = document.getElementById('sim-floating-legend');
    if (leg) {
        etat.floatingLegend = {
            visible: leg.classList.contains('active-legend') && leg.style.display !== 'none'
        };
    }

    window.etatBureau[reseauId] = etat;
};

/**
 * Restaure l'état du bureau (positions, visibilité, toolbar, légende)
 * pour un réseau donné.
 */
window.restaurerEtatBureau = function(reseauId) {
    if (!reseauId || !window.etatBureau[reseauId]) return;

    const etat = window.etatBureau[reseauId];

    // Restaurer hyéto-hydro
    if (etat.panels && etat.panels.hyetoHydro) {
        const panel = document.getElementById('panel-hyeto-hydro');
        if (panel) {
            panel.style.display = etat.panels.hyetoHydro.visible ? 'flex' : 'none';
            if (etat.panels.hyetoHydro.x !== undefined) {
                panel.style.left = etat.panels.hyetoHydro.x + 'px';
                panel.style.top = etat.panels.hyetoHydro.y + 'px';
                panel.style.right = 'auto';
                panel.style.bottom = 'auto';
            }
        }
    }

    // Restaurer time slider
    if (etat.panels && etat.panels.timeSlider) {
        const panel = document.getElementById('panel-time-slider');
        if (panel) {
            panel.style.display = etat.panels.timeSlider.visible ? 'flex' : 'none';
            if (etat.panels.timeSlider.x !== undefined) {
                panel.style.left = etat.panels.timeSlider.x + 'px';
                panel.style.top = etat.panels.timeSlider.y + 'px';
                panel.style.right = 'auto';
                panel.style.bottom = 'auto';
            }
        }
    }

    // Restaurer profil en long
    if (etat.panels && etat.panels.profilLong) {
        const panel = document.querySelector('.profil-long-container');
        if (panel) {
            panel.style.display = etat.panels.profilLong.visible ? 'flex' : 'none';
            if (etat.panels.profilLong.x !== undefined) {
                panel.style.left = etat.panels.profilLong.x + 'px';
                panel.style.top = etat.panels.profilLong.y + 'px';
                panel.style.right = 'auto';
                panel.style.bottom = 'auto';
            }
        }
    }

    // Restaurer toolbar (ancrée dans Leaflet en haut à droite)
    if (etat.toolbar) {
        const toolbar = document.getElementById('main-edit-toolbar');
        if (toolbar) {
            toolbar.style.display = etat.toolbar.visible !== false ? 'flex' : 'none';
            if (etat.toolbar.collapsed) toolbar.classList.add('collapsed');
            else toolbar.classList.remove('collapsed');
            const icon = document.getElementById('icon-collapse-toolbar');
            if (icon) icon.className = etat.toolbar.collapsed ? 'fas fa-chevron-down' : 'fas fa-chevron-up';
            window._positionAutoToolbar(toolbar);
        }
    }

    // Restaurer légende flottante
    if (etat.floatingLegend !== null) {
        const leg = document.getElementById('sim-floating-legend');
        if (leg) {
            if (etat.floatingLegend.visible) {
                leg.style.display = 'block';
                leg.classList.add('active-legend');
            } else {
                leg.style.display = 'none';
                leg.classList.remove('active-legend');
            }
        }
    }
};

/**
 * Nettoie l'état du réseau avant chargement d'un nouveau réseau.
 * Sauvegarde l'état courant, détruit les graphiques, vide les caches,
 * masque toutes les couches de résultats.
 */
window.nettoyerEtatReseau = function(reseauId) {
    // Sauvegarder l'état courant avant nettoyage
    if (reseauId) window.sauvegarderEtatBureau(reseauId);

    // Masquer immédiatement les couches de résultats SWMM
    if (typeof reinitialiserAffichageSimulation === 'function') {
        reinitialiserAffichageSimulation();
    }

    // Vider les caches de simulation et de données
    window._dernierResultatSimulation = null;
    window._clustersData = null;
    window._bassinNoms = {};
    window._bassinBounds = {};
    window._bassinProperties = {};
    window._bassinsIsoleIds = new Set();
    window._bassinModalPour = null;
    window._historiqueBassin = { clusterId: null, sims: [] };
    // Forme initiale (simulation_ui.js) — null casserait
    // chargerInfosDwfSimulation qui écrit info.charge sans garde.
    window._dwfSimulationInfo = { charge: false, actifs: 0, compatibles: 0, incompatibles: 0, projetId: null };
    window._selectedClusterId = null;
    window._simulationsCache = {};

    // Génération de réseau : incrémentée à chaque nettoyage. Les fetchs
    // asynchrones (ex. /simulations/bassin/{cid}) capturent la génération
    // au départ et ignorent leur réponse si elle a changé — sinon une sim
    // de l'ANCIEN réseau (cluster_id recyclé) repeuple
    // _dernierResultatSimulation et fige la topbar sur l'ancien projet.
    window._reseauGeneration = (window._reseauGeneration || 0) + 1;
    window._simBassinEnChargement = null;
    window._fiabiliteParBassin = {};

    // Variables lexicales globales (let de common.js) : ce sont des
    // bindings DISTINCTS des propriétés window.* — sans ce reset, la
    // sélection de bassin survit au changement de projet et la topbar
    // affiche l'ancien nom (bug « projet précédent »).
    try { _selectedClusterId = null; } catch (_) {}
    try { _bassinBounds = {}; } catch (_) {}

    // Pastille topbar : revenir à « Tous les bassins » immédiatement.
    if (typeof window.mettreAJourIndicateurBassin === 'function') {
        try { window.mettreAJourIndicateurBassin(null, {}); } catch (_) {}
    }

    // Détruire les graphiques Chart.js pour libérer la mémoire et éviter les courbes fantômes
    if (window.hyetoHydroState && window.hyetoHydroState.chartInstance) {
        try { window.hyetoHydroState.chartInstance.destroy(); } catch(e) {}
        window.hyetoHydroState.chartInstance = null;
    }
    if (window.timeSliderState && window.timeSliderState.chartInstance) {
        try { window.timeSliderState.chartInstance.destroy(); } catch(e) {}
        window.timeSliderState.chartInstance = null;
    }

    // Nettoyer marqueurs de débordement radar
    if (typeof _nettoyerRadarDebordement === 'function') {
        _nettoyerRadarDebordement();
    }

    // Masquer les badges d'interface
    const badgeInstant = document.getElementById('badge-instant-state');
    if (badgeInstant) badgeInstant.classList.add('hidden');

    // Réinitialiser la toolbar (déplier et réancrer en haut à droite)
    const toolbar = document.getElementById('main-edit-toolbar');
    if (toolbar) {
        toolbar.classList.remove('collapsed');
        window._positionAutoToolbar(toolbar);
    }
    const icon = document.getElementById('icon-collapse-toolbar');
    if (icon) icon.className = 'fas fa-chevron-up';

    // Masquer la légende flottante
    const leg = document.getElementById('sim-floating-legend');
    if (leg) {
        leg.style.display = 'none';
        leg.classList.remove('active-legend');
    }

    // Vider toutes les couches Leaflet de résultats et physiques
    if (typeof clusterCouche !== 'undefined' && clusterCouche) clusterCouche.clearLayers();
    if (typeof _activeClusterLayer !== 'undefined' && _activeClusterLayer) _activeClusterLayer.clearLayers();
    if (typeof couches !== 'undefined') {
        Object.values(couches).forEach(l => l.clearLayers());
    }

    // Vider les raccordements orphelins
    if (window._coucheRaccordementsOrphelins) {
        try { window._coucheRaccordementsOrphelins.clearLayers(); } catch(e) {}
    }

    // Désactiver les boutons d'actions de simulation
    if (typeof activerActionsSimulation === 'function') {
        activerActionsSimulation(false);
    }
};

/**
 * Fin du chargement d'un réseau, après la sectorisation des bassins (P3-48).
 * Rouvre le dernier bassin consulté (ou, à défaut, la dernière simulation)
 * et ne retire le voile de chargement qu'une fois la simulation affichée,
 * pour que l'utilisateur ne manipule pas une carte encore incomplète.
 */
window.finaliserChargementReseau = function () {
    // Rouvrir sur le dernier bassin consulté (par projet) s'il existe
    let aRestaureBassin = false;
    window._promesseSimBassin = null; // jamais la promesse d'un réseau précédent
    if (typeof window.restaurerDernierBassin === 'function') {
        try {
            aRestaureBassin = !!window.restaurerDernierBassin();
        } catch (_) {}
    }

    // 3. Charger et restituer la dernière simulation SEULEMENT si aucun bassin spécifique n'a été restauré
    let attente = null;
    if (aRestaureBassin) {
        // P3-48 : le voile reste jusqu'à l'affichage de la simulation du bassin
        // restauré (sinon l'utilisateur manipule une carte encore incomplète).
        attente = window._promesseSimBassin || null;
        if (attente && window.majMessageChargement) {
            const _cid = window._selectedClusterId;
            const _nom = (window._bassinNoms && window._bassinNoms[_cid]) || _cid;
            window.majMessageChargement(`Restauration du bassin « ${_nom} » et de sa dernière simulation…`);
        }
    } else {
        // Met à jour le badge « N BV » avec le nombre réel de bassins
        // sectorisés, avant que la dernière simulation ne le remplace.
        if (typeof window.mettreAJourIndicateurBassin === 'function') {
            window.mettreAJourIndicateurBassin(null, {});
        }
        if (window.majMessageChargement) {
            window.majMessageChargement('Restauration de la dernière simulation…');
        }
        if (typeof chargerDerniereSimulation === 'function') {
            attente = chargerDerniereSimulation() || null;
        }
    }
    const terminerChargement = () => {
        montrerChargement(false);
        if (window._resolverChargementReseau) window._resolverChargementReseau();
        // Vérifier si une simulation est restaurée et réactiver les boutons si nécessaire
        if (typeof _desactiverBoutonsHydro === 'function') {
            setTimeout(() => _desactiverBoutonsHydro(), 500);
        }
    };
    if (attente && typeof attente.then === 'function') {
        // Plafond de 30 s : le voile ne bloque jamais l'application indéfiniment.
        const plafond = new Promise(resoudre => setTimeout(resoudre, 30000));
        Promise.race([attente.catch(() => null), plafond]).then(terminerChargement);
    } else {
        terminerChargement();
    }
};

/**
 * P3-49 — annonce dans le voile de chargement l'étape réelle et les volumes
 * reçus (`compteurs` de GET /layers) avant le dessin de la carte.
 */
window.annoncerReseauRecu = function (compteurs) {
    if (!compteurs || !window.majMessageChargement) return;
    const n = v => Number(v || 0).toLocaleString('fr-FR');
    window.majMessageChargement(`Réseau reçu : ${n(compteurs.conduites)} conduites, ${n(compteurs.regards)} regards, ${n(compteurs.ouvrages)} ouvrages — dessin de la carte…`);
};

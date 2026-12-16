/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : Simulation express (paramètres par défaut) et apports DWF (P3-53).
 *        1. Avant le lancement : signale les apports DWF du bassin à
 *           réconcilier (la simulation par défaut les injecte et serait
 *           refusée). Le contrôle réutilise chargerInfosDwfSimulation, donc
 *           l'API /apports/a-reconcilier : aucune règle dupliquée ici.
 *        2. Après un échec : la fenêtre de simulation est fermée en mode
 *           express, l'erreur s'affiche donc dans un dialogue visible.
 * ================================================================================
 */
(function () {
    'use strict';

    function _ouvrirReconciliation() {
        if (typeof window.ouvrirModalApportsDwf === 'function') {
            window.ouvrirModalApportsDwf();
        }
    }

    /**
     * Contrôle avant lancement. Résout true pour lancer, false pour
     * renoncer. Si l'évaluation est impossible (API indisponible), le
     * lancement a lieu : le serveur reste juge et un refus sera affiché.
     */
    window._verifierDwfAvantExpress = async function (clusterId) {
        if (typeof window.chargerInfosDwfSimulation !== 'function') return true;
        try {
            await window.chargerInfosDwfSimulation(clusterId);
        } catch (_) {
            return true;
        }
        const info = window._dwfSimulationInfo || {};
        const n = Number(info.incompatibles) || 0;
        if (!info.charge || n === 0) return true;
        if (typeof window.dialogueConfirmer !== 'function') return true;

        const ouvrir = await window.dialogueConfirmer({
            type: 'avertissement',
            titre: 'Apports DWF à réconcilier',
            message:
                `${n} apport(s) d'eaux usées (DWF) de ce bassin ne correspondent plus ` +
                'à la version actuelle du réseau. La simulation par défaut injecte ' +
                'les apports DWF actifs : elle serait refusée.\n\n' +
                'Réconciliez ces apports, ou lancez une « Nouvelle simulation » ' +
                'en décochant les apports DWF.',
            libelleValider: 'Ouvrir la réconciliation DWF',
            libelleIgnorer: 'Annuler',
        });
        if (ouvrir) _ouvrirReconciliation();
        return false;
    };

    /**
     * Affiche l'échec d'une simulation express, que la fenêtre de
     * simulation (fermée) ne peut pas montrer.
     */
    window._signalerEchecExpress = function (err) {
        if (!err || err.cancelled) return;
        const incompat = Array.isArray(err.dwfIncompatibles) ? err.dwfIncompatibles : [];
        if (incompat.length > 0 && typeof window.dialogueConfirmer === 'function') {
            const lignes = incompat.slice(0, 4).map(d =>
                `- nœud ${d.node_id || '?'} : ${d.motif || d.code || 'incompatible'}`);
            if (incompat.length > 4) lignes.push(`et ${incompat.length - 4} autre(s)`);
            window.dialogueConfirmer({
                type: 'avertissement',
                titre: 'Simulation refusée : apports DWF à réconcilier',
                message:
                    `${incompat.length} apport(s) DWF ne correspondent plus à la version ` +
                    'actuelle du réseau. La simulation n\'a pas été lancée.\n\n' +
                    lignes.join('\n'),
                libelleValider: 'Ouvrir la réconciliation DWF',
                libelleIgnorer: 'Fermer',
            }).then(ouvrir => { if (ouvrir) _ouvrirReconciliation(); });
            return;
        }
        if (typeof window.dialogueNotifier === 'function') {
            window.dialogueNotifier({
                type: 'erreur',
                titre: 'Échec de la simulation',
                message: String(err.message || 'La simulation a échoué.'),
            });
        }
    };
})();

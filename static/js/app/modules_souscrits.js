/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : P0-22 — masque dans le cockpit les entrées des modules non souscrits
 *         (plan exploitation : A mobile, B diagnostics, C SWMM & MNT). Le serveur
 *         reste l'autorité (404 strict) ; ce module évite les clics sans issue.
 * ================================================================================
 */
(function () {
    'use strict';

    const MESSAGES = {
        B: "Le diagnostic d'autocurage et le rapport de diagnostic relèvent du module B, " +
           "non souscrit par votre organisation.",
        C: "La modélisation SWMM & MNT (lancement de simulation, paramètres hydrologiques) " +
           "relève du module C, non souscrit par votre organisation.",
    };

    // Fonctions globales du cockpit à neutraliser selon le module manquant.
    const FONCTIONS = {
        B: ['telechargerRapportDiagnosticPDF'],
        C: ['declencherSimulationSWMM'],
    };

    // Éléments à masquer (sélecteurs CSS) selon le module manquant.
    const ELEMENTS = {
        B: ['#action-item-rapport-pdf', '[onclick*="telechargerRapportDiagnosticPDF"]'],
        C: ['#hydro-config-btn'],
    };

    function prevenir(module) {
        const msg = MESSAGES[module];
        if (typeof window.dialogueAlerte === 'function') window.dialogueAlerte(msg, 'info');
    }

    function neutraliserFonction(nom, module) {
        const origine = window[nom];
        if (typeof origine !== 'function' || origine.__p022) return;
        const garde = function () { prevenir(module); };
        garde.__p022 = true;
        window[nom] = garde;
    }

    function masquerElements(module) {
        ELEMENTS[module].forEach((sel) => {
            document.querySelectorAll(sel).forEach((el) => {
                el.style.display = 'none';
                el.setAttribute('data-module-non-souscrit', module);
            });
        });
        if (module === 'C') {
            const btn = document.getElementById('btn-run-sim-action');
            if (btn) {
                btn.disabled = true;
                btn.style.opacity = '0.5';
                btn.style.cursor = 'not-allowed';
                btn.title = MESSAGES.C;
            }
        }
    }

    function appliquerProfil(profil) {
        const features = profil && profil.features;
        const modules = features && Array.isArray(features.modules_souscrits)
            ? features.modules_souscrits : null;
        window.__modulesSouscrits = modules;
        if (!modules) return; // ancien serveur ou profil incomplet : rien à masquer
        ['B', 'C'].forEach((module) => {
            if (modules.includes(module)) return;
            FONCTIONS[module].forEach((nom) => neutraliserFonction(nom, module));
            masquerElements(module);
        });
    }

    document.addEventListener('drainpilot:profil', (e) => appliquerProfil(e.detail));
    document.addEventListener('DOMContentLoaded', () => {
        if (window.__profilCourant) appliquerProfil(window.__profilCourant);
    });
})();

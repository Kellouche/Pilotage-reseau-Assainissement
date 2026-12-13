/*
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-09 — sur téléphone, le panneau d'ingénierie démarre replié (la carte
        est visible d'emblée) sans écraser la préférence enregistrée sur PC.
================================================================================
*/
(function () {
    'use strict';
    function petitEcran() { return window.matchMedia('(max-width: 820px)').matches; }

    function replierAuDemarrage() {
        if (!petitEcran()) return;
        var ws = document.getElementById('app-workspace');
        if (!ws) return;
        ws.classList.add('sidebar-collapsed');
        setTimeout(function () {
            try { if (window.carte && window.carte.invalidateSize) window.carte.invalidateSize(true); } catch (e) { /* carte pas prête */ }
        }, 350);
    }

    // Un tap sur la carte referme le tiroir ouvert (il la recouvre en grande partie).
    function fermerSurTapCarte() {
        var carte = document.getElementById('carte-workspace');
        var ws = document.getElementById('app-workspace');
        if (!carte || !ws) return;
        carte.addEventListener('click', function () {
            if (petitEcran() && !ws.classList.contains('sidebar-collapsed') &&
                typeof window.basculeSidebarIngenierie === 'function') {
                window.basculeSidebarIngenierie();
            }
        });
    }
    document.addEventListener('DOMContentLoaded', fermerSurTapCarte);

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { setTimeout(replierAuDemarrage, 0); });
    } else {
        setTimeout(replierAuDemarrage, 0);
    }
})();

/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-13
 * Date de modification : 2026-12-13
 * Objet : P6-05 — navigation par volets de la modale « Nouvelle simulation » :
 *         affichage d'un seul volet, récapitulatif en direct (bassin, pluie,
 *         durée), repères d'état dans le menu (obligatoire manquant, point à
 *         vérifier, volet sans objet). Aucune logique de calcul : les ids et
 *         handlers existants sont inchangés.
 * ================================================================================
 */
(function () {
    'use strict';

    const VOLETS = ['bassin', 'pluie', 'duree', 'sol', 'etat', 'dwf', 'raccord', 'avance', 'resultat'];

    function visible(el) {
        return !!el && el.style.display !== 'none' && getComputedStyle(el).display !== 'none';
    }
    function texteSelect(id) {
        const el = document.getElementById(id);
        if (!el || !el.value) return '';
        const o = el.selectedOptions && el.selectedOptions[0];
        return o ? o.textContent.replace(/\s+/g, ' ').trim() : '';
    }
    function sansIcone(t) { return t.replace(/^[^\p{L}\p{N}]+/u, '').trim(); }

    window.basculerVoletSimulation = function (nom) {
        VOLETS.forEach(function (v) {
            const pane = document.getElementById('sim-volet-' + v);
            const nav = document.getElementById('sim-nav-' + v);
            const actif = v === nom;
            if (pane) pane.style.display = actif ? '' : 'none';
            if (nav) {
                nav.classList.toggle('actif', actif);
                nav.setAttribute('aria-selected', actif ? 'true' : 'false');
            }
        });
        const contenu = document.querySelector('.simmod-contenu');
        if (contenu) contenu.scrollTop = 0;
    };

    function majRecap() {
        const bassin = sansIcone(texteSelect('sim-select-bassin')).replace(/\s*\(emprise[^)]*\)/i, '');
        const scen = sansIcone(texteSelect('sim-select-scenario')).replace(/\s*\[.*?\]/, '');
        const imax = (document.getElementById('sim-input-intensite-max') || {}).value;
        const duree = sansIcone(texteSelect('sim-select-duree')).replace(/\s*\(.*?\)/, '');
        const bms = document.getElementById('section-pluie-bms');
        const modeBms = visible(bms);

        const set = function (id, txt, manquant) {
            const puce = document.getElementById(id);
            if (!puce) return;
            puce.querySelector('span').textContent = txt;
            puce.classList.toggle('manquant', !!manquant);
        };
        set('simmod-puce-bassin', bassin || 'Bassin à choisir', !bassin);
        const scenCourt = /^saisie manuelle/i.test(scen) ? 'Pluie personnalisée' : scen;
        const pluie = modeBms ? 'Alerte météo (BMS)'
            : (scenCourt ? scenCourt + (imax ? ' · ' + imax + ' mm/h' : '') : '—');
        set('simmod-puce-pluie', pluie, false);
        set('simmod-puce-duree', duree ? 'Durée ' + duree : '—', false);

        const ss = document.getElementById('simmod-sous-titre');
        if (ss) ss.textContent = bassin ? bassin : 'Choisissez un bassin pour commencer';
    }

    function etat(nom, classe, texte) {
        const e = document.getElementById('sim-nav-etat-' + nom);
        if (!e) return;
        e.className = 'simmod-nav-etat' + (classe ? ' ' + classe : '');
        e.textContent = texte || '';
    }

    function majEtats() {
        const sel = document.getElementById('sim-select-bassin');
        const ok = !!(sel && sel.value);
        etat('bassin', ok ? 'ok' : 'erreur', ok ? '✓' : '!');

        const rac = visible(document.getElementById('sim-ouvrages-orphelins-section'))
            || visible(document.getElementById('sim-deporte-box'));
        const navRac = document.getElementById('sim-nav-raccord');
        if (navRac) navRac.classList.toggle('inactif', !rac);
        etat('raccord', rac ? 'alerte' : '', rac ? 'À vérifier' : '');

        const dwf = document.getElementById('sim-chk-dwf-actif');
        etat('dwf', dwf && dwf.checked ? 'ok' : '', dwf && dwf.checked ? 'Actif' : '');
    }

    // « Dernier calcul » : entrée de menu visible seulement quand un résultat existe.
    function majResultat() {
        const carte = document.getElementById('sim-results-card');
        const present = visible(carte);
        ['sim-nav-groupe-resultat', 'sim-nav-resultat'].forEach(function (id) {
            const el = document.getElementById(id);
            if (el) el.style.display = present ? '' : 'none';
        });
        return present;
    }

    function majTout() { majRecap(); majEtats(); majResultat(); }

    document.addEventListener('DOMContentLoaded', function () {
        const modale = document.getElementById('modal-simulation');
        if (!modale) return;

        // À chaque ouverture : premier volet utile (bassin s'il manque, sinon pluie).
        let etaitVisible = visible(modale);
        new MutationObserver(function () {
            const maintenant = visible(modale);
            if (maintenant && !etaitVisible) {
                majTout();
                const sel = document.getElementById('sim-select-bassin');
                window.basculerVoletSimulation(sel && sel.value ? 'pluie' : 'bassin');
                setTimeout(majTout, 400);
                setTimeout(majTout, 1500);
            }
            etaitVisible = maintenant;
        }).observe(modale, { attributes: true, attributeFilter: ['style'] });

        // Récapitulatif : suit toute saisie dans la modale.
        ['input', 'change', 'click'].forEach(function (ev) {
            modale.addEventListener(ev, function () { setTimeout(majTout, 0); });
        });
        // Blocs affichés/masqués par d'autres scripts.
        const obs = new MutationObserver(majEtats);
        ['sim-ouvrages-orphelins-section', 'sim-deporte-box', 'sim-dwf-section'].forEach(function (id) {
            const el = document.getElementById(id);
            if (el) obs.observe(el, { attributes: true, attributeFilter: ['style'] });
        });
        const sel = document.getElementById('sim-select-bassin');
        if (sel) new MutationObserver(majTout).observe(sel, { childList: true });

        // Un calcul qui vient de se terminer : on montre son résumé.
        const carte = document.getElementById('sim-results-card');
        if (carte) {
            new MutationObserver(function () {
                if (majResultat()) window.basculerVoletSimulation('resultat');
            }).observe(carte, { attributes: true, attributeFilter: ['style'] });
        }

        window.basculerVoletSimulation('bassin');
        majTout();
    });
})();

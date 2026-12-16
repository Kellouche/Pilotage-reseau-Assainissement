/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : P3-50 : groupes pliables du panneau latéral d'ingénierie (réseau
 *        physique, hydrologie et surfaces, couches SIG satellite), en
 *        accordéon : un seul groupe ouvert à la fois, un clic (ou Entrée,
 *        Espace) sur le titre l'ouvre ou le referme. À l'ouverture d'un projet,
 *        le groupe 1 est ouvert et les autres repliés ; le groupe ouvert est
 *        conservé au rechargement de la page pendant la session de l'onglet.
 *        Expose window.deplierVoletSidebar(nom) et
 *        window.reinitialiserVoletsSidebar() (appelé à l'ouverture d'un projet).
 * ================================================================================
 */
(function () {
    'use strict';

    const CLE = 'drainpilot_volet_ouvert';
    const PAR_DEFAUT = 'reseau';

    function _volets() {
        return Array.from(document.querySelectorAll('#sidebar .volet[data-volet]'));
    }

    function _lire() {
        try {
            const v = sessionStorage.getItem(CLE);
            return v === null ? PAR_DEFAUT : v;  // '' = tous repliés
        } catch (e) {
            return PAR_DEFAUT;
        }
    }

    function _ouvrir(nom) {
        _volets().forEach(volet => {
            const ouvert = volet.dataset.volet === nom;
            volet.classList.toggle('repliee', !ouvert);
            const titre = volet.querySelector('.volet-titre');
            if (titre) titre.setAttribute('aria-expanded', ouvert ? 'true' : 'false');
        });
        try { sessionStorage.setItem(CLE, nom || ''); } catch (e) { /* stockage indisponible */ }
    }

    function _basculer(volet) {
        _ouvrir(volet.classList.contains('repliee') ? volet.dataset.volet : '');
    }

    function initialiser() {
        _ouvrir(_lire());
        _volets().forEach(volet => {
            const titre = volet.querySelector('.volet-titre');
            if (!titre || titre.dataset.voletPret) return;
            titre.dataset.voletPret = '1';
            titre.addEventListener('click', () => _basculer(volet));
            titre.addEventListener('keydown', e => {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    _basculer(volet);
                }
            });
        });
    }

    window.deplierVoletSidebar = function (nom) { _ouvrir(nom); };
    window.reinitialiserVoletsSidebar = function () { _ouvrir(PAR_DEFAUT); };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initialiser);
    } else {
        initialiser();
    }
})();

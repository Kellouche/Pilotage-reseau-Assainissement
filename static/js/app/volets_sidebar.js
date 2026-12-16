/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : P3-50 : groupes pliables du panneau latéral d'ingénierie (réseau
 *        physique, hydrologie et surfaces, couches SIG satellite). Repliés par
 *        défaut ; un clic (ou Entrée, Espace) sur le titre ouvre ou ferme le
 *        groupe ; le choix de l'utilisateur est mémorisé dans le navigateur.
 *        Expose window.deplierVoletSidebar(nom) pour les parcours qui doivent
 *        rendre visible un contrôle d'un groupe replié.
 * ================================================================================
 */
(function () {
    'use strict';

    const CLE = 'drainpilot_volets_sidebar';

    function _etats() {
        try {
            const v = JSON.parse(localStorage.getItem(CLE) || '{}');
            return (v && typeof v === 'object') ? v : {};
        } catch (e) {
            return {};
        }
    }

    function _memoriser(nom, ouvert) {
        const etats = _etats();
        etats[nom] = ouvert;
        try { localStorage.setItem(CLE, JSON.stringify(etats)); } catch (e) { /* stockage indisponible */ }
    }

    function _appliquer(volet, ouvert) {
        volet.classList.toggle('repliee', !ouvert);
        const titre = volet.querySelector('.volet-titre');
        if (titre) titre.setAttribute('aria-expanded', ouvert ? 'true' : 'false');
    }

    function _basculer(volet) {
        const ouvert = volet.classList.contains('repliee');
        _appliquer(volet, ouvert);
        _memoriser(volet.dataset.volet, ouvert);
    }

    function initialiser() {
        const etats = _etats();
        document.querySelectorAll('#sidebar .volet[data-volet]').forEach(volet => {
            _appliquer(volet, etats[volet.dataset.volet] === true);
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

    window.deplierVoletSidebar = function (nom) {
        const volet = document.querySelector(`#sidebar .volet[data-volet="${nom}"]`);
        if (volet && volet.classList.contains('repliee')) _basculer(volet);
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initialiser);
    } else {
        initialiser();
    }
})();

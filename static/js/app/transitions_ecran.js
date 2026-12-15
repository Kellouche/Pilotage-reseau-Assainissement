/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-15
 * Date de modification : 2026-12-15
 * Objet : P6-13 — transitions entre écrans sans écran parasite. Verrou de
 *         transition (l'overlay de chargement reste affiché d'un écran à
 *         l'autre), attente de la fin réelle du chargement du réseau avant
 *         tout message, et enchaînement audit qualité → vue Qualité.
 *         Règle : l'écran cible est montré d'abord, l'écran source et
 *         l'overlay ne sont retirés qu'ensuite, dans la même tâche.
 * ================================================================================
 */
(function () {
    'use strict';

    // Durée maximale d'un verrou : au-delà, il est relâché d'office pour
    // que l'overlay ne reste jamais figé (même logique que le minuteur de
    // sécurité de montrerChargement).
    const DUREE_MAX_VERROU_MS = 10 * 60 * 1000;
    let minuteurVerrou = null;

    function overlayVisible() {
        const o = document.getElementById('loading-overlay');
        return !!o && getComputedStyle(o).display !== 'none';
    }

    window.transitionEcran = {
        /** Affiche l'overlay et le maintient jusqu'à relacher() : les
         *  montrerChargement(false) intermédiaires sont ignorés. */
        prendre(message) {
            window._verrouTransition = (window._verrouTransition || 0) + 1;
            if (typeof window.montrerChargement === 'function') {
                window.montrerChargement(true, message, DUREE_MAX_VERROU_MS);
            }
            clearTimeout(minuteurVerrou);
            minuteurVerrou = setTimeout(() => {
                window._verrouTransition = 0;
                if (typeof window.montrerChargement === 'function') window.montrerChargement(false);
            }, DUREE_MAX_VERROU_MS);
        },

        /** Relâche le verrou ; l'overlay disparaît au dernier relâchement. */
        relacher() {
            window._verrouTransition = Math.max(0, (window._verrouTransition || 0) - 1);
            if (window._verrouTransition === 0) {
                clearTimeout(minuteurVerrou);
                if (typeof window.montrerChargement === 'function') window.montrerChargement(false);
            }
        },

        /**
         * Résout quand le chargement du réseau est réellement terminé :
         * promesse de chargerDonneesInitiales, ou overlay de chargement
         * retiré et resté retiré (branches qui ne résolvent pas la
         * promesse). Un message affiché ensuite apparaît sur la carte prête,
         * jamais sous l'overlay.
         */
        attendreFinChargement() {
            return new Promise(resoudre => {
                let fini = false;
                const terminer = () => {
                    if (fini) return;
                    fini = true;
                    // Pas de requestAnimationFrame : le message s'affiche dans la même
                    // tâche que le retrait de l'overlay (aucune image de carte nue).
                    resoudre();
                };
                if (window._promesseChargementReseau) window._promesseChargementReseau.then(terminer);
                let retireDepuis = 0;
                const surveiller = () => {
                    if (fini) return;
                    if (overlayVisible()) {
                        retireDepuis = 0;
                    } else if (!retireDepuis) {
                        retireDepuis = performance.now();
                    } else if (performance.now() - retireDepuis > 400) {
                        terminer();
                        return;
                    }
                    setTimeout(surveiller, 100);
                };
                setTimeout(surveiller, 100);
            });
        },
    };

    /**
     * Audit qualité puis vue Qualité : la vue Qualité s'affiche tout de suite
     * sous l'overlay, l'audit s'exécute, puis la page Qualité est (re)chargée
     * pour montrer ses résultats ; l'overlay ne tombe qu'au chargement de
     * l'iframe. Le cockpit n'est jamais montré entre le dialogue et Qualité.
     */
    window.auditerPuisOuvrirQualite = async function () {
        const t = window.transitionEcran;
        t.prendre('Audit qualité du réseau en cours (~30 s)…');
        try {
            if (typeof window.basculerVueCockpit === 'function') {
                window.basculerVueCockpit('qualite', { sansIframe: true });
            }
            if (typeof window.lancerAuditQualiteDepuisSimulation === 'function') {
                await window.lancerAuditQualiteDepuisSimulation();
            }
            const iframe = document.getElementById('iframe-qualite');
            if (iframe) {
                if (typeof window.majMessageChargement === 'function') {
                    window.majMessageChargement('Ouverture du rapport qualité…');
                }
                await new Promise(resoudre => {
                    iframe.onload = () => resoudre();
                    iframe.src = '/qualite';
                    setTimeout(resoudre, 5 * 60 * 1000);
                });
            }
        } finally {
            t.relacher();
        }
    };
})();

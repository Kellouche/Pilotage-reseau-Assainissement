/*
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-08 — le cockpit est conçu pour un ordinateur. Sur un petit écran,
        on affiche d'abord une page claire (compte créé, ouvrir sur PC, lien à
        copier ou à s'envoyer par e-mail) ; « Continuer quand même » donne
        accès au cockpit pour la durée de l'onglet.
================================================================================
*/
(function () {
    'use strict';
    var LARGEUR_MAX_PETIT_ECRAN = 820;
    var CLE_SESSION = 'dp_cockpit_mobile_ok';

    function petitEcran() {
        return window.matchMedia('(max-width: ' + LARGEUR_MAX_PETIT_ECRAN + 'px)').matches;
    }

    function dejaAccepte() {
        try { return sessionStorage.getItem(CLE_SESSION) === '1'; } catch (e) { return false; }
    }

    function copierLien(url, bouton) {
        var fait = function () { bouton.textContent = 'Lien copié ✓'; };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(url).then(fait, function () { window.prompt('Copiez ce lien :', url); });
        } else {
            window.prompt('Copiez ce lien :', url);
        }
    }

    function construire() {
        var url = window.location.origin + '/cockpit';
        var ecran = document.createElement('div');
        ecran.id = 'dp-ecran-mobile';
        ecran.setAttribute('role', 'dialog');
        ecran.setAttribute('aria-modal', 'true');
        ecran.innerHTML =
            '<div class="dp-em-carte">' +
            '<div class="dp-em-icone"><i class="fas fa-desktop"></i></div>' +
            '<h2>Votre compte est prêt</h2>' +
            '<p>Le cockpit DrainPilot (carte, calculs SWMM, résultats) est conçu pour un ' +
            '<strong>ordinateur</strong>. Ouvrez-le sur un PC pour travailler dans de bonnes conditions.</p>' +
            '<span class="dp-em-lien"></span>' +
            '<button type="button" class="dp-em-principal" data-action="copier">Copier le lien</button>' +
            '<a class="dp-em-bouton" data-action="mail">M\u2019envoyer le lien par e-mail</a>' +
            '<button type="button" class="dp-em-discret" data-action="continuer">Continuer quand même sur ce téléphone</button>' +
            '</div>';
        ecran.querySelector('.dp-em-lien').textContent = url;
        ecran.querySelector('[data-action="mail"]').href =
            'mailto:?subject=' + encodeURIComponent('Mon espace DrainPilot') +
            '&body=' + encodeURIComponent('Ouvrez DrainPilot sur votre ordinateur : ' + url);
        ecran.addEventListener('click', function (e) {
            var action = e.target && e.target.getAttribute && e.target.getAttribute('data-action');
            if (action === 'copier') copierLien(url, e.target);
            if (action === 'continuer') {
                try { sessionStorage.setItem(CLE_SESSION, '1'); } catch (err) { /* navigation privée */ }
                ecran.remove();
                document.documentElement.style.overflow = '';
            }
        });
        return ecran;
    }

    function afficher() {
        if (!petitEcran() || dejaAccepte() || document.getElementById('dp-ecran-mobile')) return;
        document.body.appendChild(construire());
        document.documentElement.style.overflow = 'hidden';
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', afficher);
    } else {
        afficher();
    }
})();

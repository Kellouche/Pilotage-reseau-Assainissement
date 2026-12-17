/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : P0-21 — à la connexion d'un compte créé par un administrateur (mot de
 *         passe provisoire), impose le choix d'un nouveau mot de passe avant
 *         d'ouvrir le cockpit. Le serveur refuse de toute façon (403) tout
 *         accès aux données tant que le changement n'est pas fait.
 * ================================================================================
 */

(function () {
    'use strict';

    function champ(id, libelle) {
        return `<div class="mb-3 text-start">
            <label for="${id}" class="form-label fw-semibold small">${libelle}</label>
            <input type="password" class="form-control form-control-lg fs-6" id="${id}" autocomplete="new-password" minlength="10" required>
        </div>`;
    }

    window.imposerChangementMotDePasse = function (motDePasseActuel, urlSuivante) {
        const formulaire = document.getElementById('loginForm');
        const alerte = document.getElementById('alertBox');
        const message = document.getElementById('alertMsg');
        if (!formulaire) return false;

        const afficher = (texte, type) => {
            if (!alerte || !message) return;
            alerte.className = `alert alert-${type}`;
            message.textContent = texte;
        };

        formulaire.innerHTML = `
            <p class="small text-start mb-3">Votre compte a été créé par un administrateur avec un
            <strong>mot de passe provisoire</strong>. Choisissez votre propre mot de passe
            (10 caractères minimum) pour accéder à DrainPilot.</p>
            ${champ('mdp-nouveau', 'Nouveau mot de passe')}
            ${champ('mdp-confirmation', 'Confirmation')}
            <button type="submit" id="mdp-valider" class="btn btn-primary btn-lg w-100 fw-semibold">
                Enregistrer et continuer
            </button>`;
        afficher('Mot de passe provisoire : changement obligatoire.', 'warning');
        document.getElementById('mdp-nouveau').focus();

        formulaire.addEventListener('submit', async (e) => {
            e.preventDefault();
            e.stopImmediatePropagation();
            const nouveau = document.getElementById('mdp-nouveau').value;
            const confirmation = document.getElementById('mdp-confirmation').value;
            if (nouveau.length < 10) return afficher('Le mot de passe doit comporter au moins 10 caractères.', 'danger');
            if (nouveau !== confirmation) return afficher('Les deux saisies ne correspondent pas.', 'danger');
            if (nouveau === motDePasseActuel) return afficher('Choisissez un mot de passe différent du mot de passe provisoire.', 'danger');

            const bouton = document.getElementById('mdp-valider');
            bouton.disabled = true;
            try {
                const jeton = localStorage.getItem('swmm_access_token');
                const rep = await fetch('/api/v1/auth/change-password', {
                    method: 'POST',
                    credentials: 'include',
                    headers: Object.assign({ 'Content-Type': 'application/json' },
                        jeton ? { Authorization: `Bearer ${jeton}` } : {}),
                    body: JSON.stringify({ current_password: motDePasseActuel, new_password: nouveau }),
                });
                const corps = await rep.json().catch(() => ({}));
                if (!rep.ok) throw new Error(corps.detail || 'Le changement de mot de passe a échoué.');
                afficher('Mot de passe enregistré. Ouverture de DrainPilot…', 'success');
                window.location.href = urlSuivante || '/cockpit';
            } catch (err) {
                afficher(err.message, 'danger');
                bouton.disabled = false;
            }
        }, true);
        return true;
    };
})();

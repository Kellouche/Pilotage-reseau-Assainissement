/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : P0-21 — accès au compte dans le cockpit :
 *         - mot de passe provisoire : fenêtre de changement ouverte et non
 *           fermable tant que le serveur signale le mot de passe provisoire ;
 *         - invitations en attente : bandeau Accepter / Refuser.
 * ================================================================================
 */

(function () {
    'use strict';

    const LIBELLES_ROLES = {
        viewer: 'Observateur', field_operator: 'Agent de terrain', engineer: 'Ingénieur',
        admin: 'Administrateur', owner: 'Propriétaire',
    };

    function entetes() {
        const jeton = localStorage.getItem('swmm_access_token');
        return jeton ? { Authorization: `Bearer ${jeton}` } : {};
    }

    async function profilServeur() {
        const rep = await fetch('/api/v1/auth/me', { headers: entetes(), credentials: 'include' });
        return rep.ok ? rep.json() : null;
    }

    // --- Mot de passe provisoire -------------------------------------------------
    function imposerChangement() {
        if (typeof window.ouvrirModalProfil !== 'function') return;
        window.ouvrirModalProfil('password');
        const onglet = document.getElementById('tab-profile-password');
        if (onglet && !document.getElementById('avis-mdp-provisoire')) {
            const avis = document.createElement('div');
            avis.id = 'avis-mdp-provisoire';
            avis.setAttribute('role', 'alert');
            avis.style.cssText = 'margin-bottom:12px;padding:10px 12px;border-radius:8px;'
                + 'background:rgba(245,158,11,.15);color:#fbbf24;font-size:.82rem;';
            avis.textContent = 'Votre mot de passe est provisoire (attribué par un administrateur). '
                + 'Choisissez votre propre mot de passe pour accéder aux données.';
            onglet.prepend(avis);
        }
        const fermer = window.fermerModalProfil;
        if (typeof fermer === 'function' && !fermer.__p021) {
            const garde = async function () {
                const profil = await profilServeur().catch(() => null);
                if (profil && profil.user && profil.user.mot_de_passe_provisoire) {
                    window.ouvrirModalProfil('password');
                    return;
                }
                fermer.apply(this, arguments);
                window.location.reload();
            };
            garde.__p021 = true;
            window.fermerModalProfil = garde;
        }
    }

    // --- Invitations en attente ----------------------------------------------------
    function afficherInvitations(invitations) {
        let bandeau = document.getElementById('bandeau-invitations');
        if (!invitations.length) {
            if (bandeau) bandeau.remove();
            return;
        }
        if (!bandeau) {
            bandeau = document.createElement('div');
            bandeau.id = 'bandeau-invitations';
            bandeau.setAttribute('role', 'region');
            bandeau.setAttribute('aria-label', 'Invitations en attente');
            bandeau.style.cssText = 'position:fixed;top:64px;right:16px;z-index:19000;max-width:420px;'
                + 'background:#0f172a;color:#e2e8f0;border:1px solid #38bdf8;border-radius:10px;'
                + 'padding:12px 14px;box-shadow:0 8px 24px rgba(0,0,0,.35);font-size:.82rem;';
            document.body.appendChild(bandeau);
        }
        bandeau.replaceChildren();
        invitations.forEach((inv) => {
            const ligne = document.createElement('div');
            ligne.style.cssText = 'display:flex;gap:8px;align-items:center;justify-content:space-between;margin:4px 0;';
            const texte = document.createElement('span');
            texte.textContent = `Invitation à rejoindre « ${inv.org_name} » `
                + `(${LIBELLES_ROLES[inv.role] || inv.role})`;
            const actions = document.createElement('span');
            actions.style.cssText = 'display:flex;gap:6px;flex-shrink:0;';
            [['Accepter', 'accepter', '#0284c7'], ['Refuser', 'refuser', '#475569']].forEach(([libelle, action, couleur]) => {
                const bouton = document.createElement('button');
                bouton.type = 'button';
                bouton.textContent = libelle;
                bouton.style.cssText = `background:${couleur};color:#fff;border:none;border-radius:6px;padding:4px 10px;cursor:pointer;`;
                bouton.addEventListener('click', () => repondre(inv, action, ligne));
                actions.appendChild(bouton);
            });
            ligne.append(texte, actions);
            bandeau.appendChild(ligne);
        });
    }

    async function repondre(invitation, action, ligne) {
        const rep = await fetch(`/api/v1/organization/invitations/${encodeURIComponent(invitation.org_id)}/${action}`, {
            method: 'POST', headers: entetes(), credentials: 'include',
        });
        ligne.replaceChildren();
        const retour = document.createElement('span');
        if (rep.ok) {
            retour.textContent = action === 'accepter'
                ? `Invitation acceptée : vous êtes membre de « ${invitation.org_name} ».`
                : `Invitation à « ${invitation.org_name} » refusée.`;
        } else {
            retour.textContent = 'Cette invitation n\'est plus disponible.';
        }
        ligne.appendChild(retour);
    }

    function appliquerProfil(profil) {
        if (!profil || !profil.user) return;
        if (profil.user.mot_de_passe_provisoire) imposerChangement();
        afficherInvitations(profil.invitations_en_attente || []);
    }

    document.addEventListener('drainpilot:profil', (e) => appliquerProfil(e.detail));
    document.addEventListener('DOMContentLoaded', () => {
        if (window.__profilCourant) appliquerProfil(window.__profilCourant);
    });
})();

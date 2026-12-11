/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : P0-20 — droits par rôle côté cockpit. Désactive (avec explication)
 *         les actions que le rôle courant ne peut pas exécuter et intercepte
 *         leurs fonctions globales. Le serveur reste juge (403) ; ce module
 *         évite seulement à l'utilisateur une action vouée à l'échec.
 * ================================================================================
 */

(function () {
    'use strict';

    const NIVEAUX = { viewer: 10, field_operator: 15, engineer: 20, admin: 30, owner: 40, superadmin: 50 };
    const LIBELLES = {
        viewer: 'Observateur', field_operator: 'Agent de terrain', engineer: 'Ingénieur',
        admin: 'Administrateur', owner: 'Propriétaire', superadmin: 'SuperAdmin',
    };

    // Éléments statiques et fonctions globales réservés, avec leur rôle minimal
    // (miroir de la matrice serveur testée par tests/test_p0_20_matrice_roles.py).
    const ELEMENTS_RESERVES = {
        'btn-run-sim-action': 'engineer',
        'input-upload-inp': 'engineer',
        'input-upload-gpkg': 'engineer',
    };
    const FONCTIONS_RESERVEES = {
        declencherSimulationSWMM: 'engineer',
        televerserFichierReseau: 'engineer',
        televerserGpkg: 'engineer',
        chargerJeuDeDonnees: 'engineer',
        chargerReseauDemo: 'engineer',
        chargerReseauMaster: 'engineer',
    };

    let roleCourant = null; // null = inconnu : on laisse faire, le serveur tranche

    function roleDepuisProfil(profil) {
        if (!profil || !profil.user) return null;
        if (profil.user.is_superadmin) return 'superadmin';
        return (profil.active_organization && profil.active_organization.role) || null;
    }

    function autorise(roleMin) {
        if (!roleCourant || !(roleCourant in NIVEAUX)) return true;
        return NIVEAUX[roleCourant] >= (NIVEAUX[roleMin] || 0);
    }

    function messageRefus(roleMin) {
        return `Action réservée au rôle ${LIBELLES[roleMin] || roleMin} ou supérieur `
            + `(votre rôle : ${LIBELLES[roleCourant] || roleCourant}). `
            + 'Demandez à un administrateur de votre organisation.';
    }

    function afficherRefus(roleMin) {
        let bandeau = document.getElementById('bandeau-droits-role');
        if (!bandeau) {
            bandeau = document.createElement('div');
            bandeau.id = 'bandeau-droits-role';
            bandeau.setAttribute('role', 'alert');
            bandeau.style.cssText = 'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);'
                + 'z-index:20000;max-width:560px;padding:12px 16px;border-radius:10px;'
                + 'background:#1e293b;color:#f8fafc;border:1px solid #f59e0b;'
                + 'box-shadow:0 8px 24px rgba(0,0,0,.35);font-size:.85rem;';
            document.body.appendChild(bandeau);
        }
        bandeau.textContent = messageRefus(roleMin);
        bandeau.style.display = 'block';
        clearTimeout(afficherRefus._minuteur);
        afficherRefus._minuteur = setTimeout(() => { bandeau.style.display = 'none'; }, 6000);
    }

    function appliquerAuxElements() {
        Object.entries(ELEMENTS_RESERVES).forEach(([id, roleMin]) => {
            const el = document.getElementById(id);
            if (!el) return;
            const interdit = !autorise(roleMin);
            el.disabled = interdit;
            el.setAttribute('aria-disabled', interdit ? 'true' : 'false');
            // Le bouton « Parcourir » est le <label> parent du champ fichier.
            const cible = el.type === 'file' && el.parentElement ? el.parentElement : el;
            if (interdit) {
                cible.title = messageRefus(roleMin);
                cible.style.opacity = '0.45';
                cible.style.cursor = 'not-allowed';
            } else if (cible.style.opacity === '0.45') {
                cible.removeAttribute('title');
                cible.style.opacity = '';
                cible.style.cursor = '';
            }
        });
    }

    function intercepterFonctions() {
        Object.entries(FONCTIONS_RESERVEES).forEach(([nom, roleMin]) => {
            const originale = window[nom];
            if (typeof originale !== 'function' || originale.__droitsRole) return;
            const gardee = function () {
                if (!autorise(roleMin)) {
                    afficherRefus(roleMin);
                    return undefined;
                }
                return originale.apply(this, arguments);
            };
            gardee.__droitsRole = true;
            window[nom] = gardee;
        });
    }

    function appliquerProfil(profil) {
        roleCourant = roleDepuisProfil(profil);
        intercepterFonctions();
        appliquerAuxElements();
    }

    window.DrainPilotDroits = {
        autorise,
        get role() { return roleCourant; },
        appliquerProfil,
    };

    document.addEventListener('drainpilot:profil', (e) => appliquerProfil(e.detail));
    document.addEventListener('DOMContentLoaded', () => {
        intercepterFonctions();
        if (window.__profilCourant) appliquerProfil(window.__profilCourant);
    });
    // Les fenêtres modales (simulation, projet) sont injectées après coup :
    // on réapplique à chaque ouverture détectée par un clic.
    document.addEventListener('click', () => setTimeout(() => {
        intercepterFonctions();
        appliquerAuxElements();
    }, 0), true);
})();

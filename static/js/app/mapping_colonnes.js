/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-07
 * Date de modification : 2026-12-16
 * Objet : Mapping sémantique des colonnes GPKG — modale de validation des
 *        champs détectés automatiquement (src/domain/colonnes_semantiques.py
 *        côté backend). S'ouvre une fois quand aucun mapping n'est enregistré ;
 *        réouvrable à tout moment via le bouton « Colonnes » du panneau
 *        d'ingénierie. Persiste le choix + projection + unité de mesure.
 *        P3-51 : fenêtre refaite sur le modèle de « Nouvelle simulation »
 *        (rendu dans mapping_colonnes_rendu.js).
 * ================================================================================
 */
(function () {
    'use strict';

    const API = '/api/v1/network/mapping-colonnes';
    let _donnees = null;
    let _modal = null;
    let _dejaPropose = false;

    function _token() {
        return localStorage.getItem('swmm_access_token');
    }

    async function _get() {
        const headers = _token() ? { 'Authorization': 'Bearer ' + _token() } : {};
        const r = await fetch(API, { headers: headers, credentials: 'include' });
        if (!r.ok) return null;
        return r.json();
    }

    async function _put(payload) {
        const headers = Object.assign(
            { 'Content-Type': 'application/json' },
            _token() ? { 'Authorization': 'Bearer ' + _token() } : {});
        const r = await fetch(API, {
            method: 'PUT', headers: headers, credentials: 'include',
            body: JSON.stringify(payload)
        });
        return r.json().catch(() => ({}));
    }

    // ------------------------------------------------------------------
    // Fenêtre (refonte P3-51, modèle « Nouvelle simulation »)
    // ------------------------------------------------------------------

    let _choix = {};      // {couche: {theme: colonne}} tel qu'affiché
    let _reglages = { projection: '', unite: 'm' };
    let _roles = [];      // rôles des couches (configuration des couches GPKG)
    let _volet = 'reglages';

    function _construireModal() {
        if (_modal) return _modal;
        _modal = document.createElement('div');
        _modal.id = 'modal-mapping-colonnes';
        _modal.innerHTML = `
            <div class="simmod-fenetre" role="dialog" aria-modal="true" aria-labelledby="mc-titre">
                <div class="simmod-entete">
                    <div class="simmod-entete-titre">
                        <div class="simmod-logo"><i class="fas fa-table-columns"></i></div>
                        <div style="min-width:0;">
                            <h5 id="mc-titre">Colonnes du réseau</h5>
                            <small id="mc-sous-titre">Signification des champs de chaque couche</small>
                        </div>
                    </div>
                    <div class="simmod-entete-actions">
                        <button type="button" id="mc-ignorer" class="cc-btn" title="Fermer sans enregistrer">Ignorer</button>
                        <button type="button" id="mc-enregistrer" class="cc-btn principal"><i class="fas fa-check"></i> Enregistrer</button>
                        <button type="button" id="mc-fermer" class="simmod-fermer" title="Fermer" aria-label="Fermer"><i class="fas fa-times"></i></button>
                    </div>
                </div>
                <div id="mc-recap" class="simmod-recap" aria-live="polite"></div>
                <div class="simmod-corps">
                    <nav id="mc-nav" class="simmod-nav" role="tablist" aria-label="Couches du réseau" aria-orientation="vertical"></nav>
                    <div id="mc-corps" class="simmod-contenu" role="tabpanel"></div>
                </div>
            </div>`;
        document.body.appendChild(_modal);
        _modal.addEventListener('click', (e) => { if (e.target === _modal) fermer(); });
        _modal.querySelector('#mc-fermer').addEventListener('click', fermer);
        _modal.querySelector('#mc-ignorer').addEventListener('click', fermer);
        _modal.querySelector('#mc-enregistrer').addEventListener('click', enregistrer);
        _modal.querySelector('#mc-nav').addEventListener('click', (e) => {
            const item = e.target.closest('.simmod-nav-item');
            if (!item) return;
            _volet = item.dataset.volet;
            _rendre();
        });
        const corps = _modal.querySelector('#mc-corps');
        corps.addEventListener('change', (e) => {
            const sel = e.target.closest('.mc-select');
            if (sel) { (_choix[sel.dataset.couche] = _choix[sel.dataset.couche] || {})[sel.dataset.theme] = sel.value; _rendre(); return; }
            if (e.target.id === 'mc-unite') { _reglages.unite = e.target.value; _rendreRecap(); }
        });
        corps.addEventListener('input', (e) => {
            if (e.target.id === 'mc-projection') { _reglages.projection = e.target.value.trim(); _rendreRecap(); }
        });
        corps.addEventListener('click', (e) => {
            const rep = e.target.closest('.mc-reprendre');
            if (rep) { (_choix[rep.dataset.couche] = _choix[rep.dataset.couche] || {})[rep.dataset.theme] = rep.dataset.colonne; _rendre(); return; }
            if (e.target.closest('.mc-vers-couches') && typeof window.ouvrirConfigurationCouches === 'function') {
                fermer();
                window.ouvrirConfigurationCouches();
            }
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && _modal.style.display === 'flex') fermer();
        });
        return _modal;
    }

    function _etatInitial(d) {
        _choix = {};
        (d.couches || []).forEach(c => {
            _choix[c.nom] = {};
            Object.entries(c.themes || {}).forEach(([cle, t]) => { _choix[c.nom][cle] = t.colonne || ''; });
        });
        _reglages = {
            projection: (d.meta && d.meta.projection) || d.projection_detectee || '',
            unite: (d.meta && d.meta.unite) || 'm',
        };
    }

    function _modifiee() {
        if (!_donnees) return false;
        const meta = _donnees.meta || {};
        if ((_reglages.projection || '') !== (meta.projection || _donnees.projection_detectee || '')) return true;
        if ((_reglages.unite || 'm') !== (meta.unite || 'm')) return true;
        return (_donnees.couches || []).some(c => Object.entries(c.themes || {})
            .some(([cle, t]) => ((_choix[c.nom] || {})[cle] || '') !== (t.colonne || '')));
    }

    function _rendreRecap() {
        _modal.querySelector('#mc-recap').innerHTML = window.MappingRendu.recap(_donnees, _choix, _reglages, _modifiee());
    }

    function _rendre() {
        if (!_modal || !_donnees) return;
        const R = window.MappingRendu;
        const couches = _donnees.couches || [];
        if (_volet !== 'reglages' && !couches.some(c => c.nom === _volet)) _volet = R.voletInitial(_donnees, _choix, _roles);
        _modal.querySelector('#mc-sous-titre').textContent = (_donnees.gpkg && !/^[0-9a-f]{64}\.gpkg$/i.test(_donnees.gpkg)
            ? _donnees.gpkg : 'GeoPackage du projet actif') + ' · une colonne par information, puis Enregistrer';
        _rendreRecap();
        _modal.querySelector('#mc-nav').innerHTML = R.menu(_donnees, _choix, _volet, _roles);
        const couche = couches.find(c => c.nom === _volet);
        _modal.querySelector('#mc-corps').innerHTML = couche
            ? R.panneauCouche(couche, _choix, _roles)
            : (couches.length ? '' : R.panneauVide()) + R.panneauReglages(_donnees, _reglages);
    }

    async function _chargerRoles() {
        // Rôles des couches (P2-44) : libellés et ordre du menu. Facultatif.
        try {
            const headers = _token() ? { 'Authorization': 'Bearer ' + _token() } : {};
            const r = await fetch('/api/v1/network/couches-config', { headers: headers, credentials: 'include' });
            const d = r.ok ? await r.json() : null;
            _roles = (d && d.statut === 'ok' && d.roles) || [];
        } catch (e) { _roles = []; }
    }

    async function ouvrir() {
        _construireModal();
        _modal.style.display = 'flex';
        _modal.querySelector('#mc-recap').innerHTML = '';
        _modal.querySelector('#mc-nav').innerHTML = '';
        _modal.querySelector('#mc-corps').innerHTML =
            '<div style="color:#94a3b8;padding:30px;text-align:center;"><i class="fas fa-spinner fa-spin"></i> Analyse des couches...</div>';
        const [d] = await Promise.all([_get(), _chargerRoles()]);
        if (!d || d.statut !== 'ok') {
            _modal.querySelector('#mc-corps').innerHTML = `<div style="color:#94a3b8;padding:30px;text-align:center;">${
                window.MappingRendu.echapper((d && d.raison) || 'Mapping des colonnes indisponible : aucun réseau GPKG actif.')}</div>`;
            return;
        }
        _donnees = d;
        _etatInitial(d);
        _volet = window.MappingRendu.voletInitial(d, _choix, _roles);
        _rendre();
    }

    function fermer() {
        if (_modal) _modal.style.display = 'none';
    }

    async function enregistrer() {
        if (!_donnees) return;
        const btn = _modal.querySelector('#mc-enregistrer');
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Enregistrement...';
        try {
            const couches = {};
            // P3-54 : « (non mappé) » est envoyé (null) pour être mémorisé,
            // sinon le serveur reprenait la colonne proposée.
            Object.entries(_choix).forEach(([nom, themes]) => Object.entries(themes).forEach(([theme, col]) => {
                (couches[nom] = couches[nom] || {})[theme] = col || null;
            }));
            const res = await _put({ couches: couches, meta: { projection: _reglages.projection, unite: _reglages.unite } });
            if (res && res.statut === 'ok') {
                _donnees.mapping_enregistre = true;
                _donnees = null;  // relu à la prochaine ouverture (états « votre choix »)
                _signalerBouton(0);
                fermer();
                if (typeof window.dialogueNotifier === 'function') {
                    window.dialogueNotifier({
                        titre: 'Mapping enregistré',
                        message: 'La signification des colonnes est mémorisée pour ce réseau. Vous pouvez la modifier à tout moment via le bouton « Colonnes ».',
                        type: 'succes'
                    });
                }
            } else {
                const detail = (res && res.erreurs || []).join('\n') || 'Enregistrement refusé.';
                if (typeof window.dialogueAlerte === 'function') window.dialogueAlerte(detail, 'erreur');
            }
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-check"></i> Enregistrer';
        }
    }

    // ------------------------------------------------------------------
    // Déclencheurs
    // ------------------------------------------------------------------

    /**
     * Champs proposés avec une confiance « basse » et non confirmés : ils ne
     * sont pas utilisés dans les calculs tant que l'utilisateur ne les a pas
     * validés (mapping_colonnes_service.resoudre_colonne_theme).
     */
    function _champsAVerifier(d) {
        let n = 0;
        (d.couches || []).forEach(c => Object.values(c.themes || {}).forEach(t => {
            if (!t.choix_utilisateur && t.colonne && t.confiance === 'basse') n += 1;
        }));
        return n;
    }

    /** Signale sur le bouton « Colonnes » les champs incertains (jamais de fenêtre imposée). */
    function _signalerBouton(n) {
        const btn = document.getElementById('btn-mapping-colonnes');
        if (!btn) return;
        let pastille = btn.querySelector('.mc-pastille');
        if (n > 0) {
            if (!pastille) {
                pastille = document.createElement('span');
                pastille.className = 'mc-pastille';
                pastille.style.cssText = 'background:#f59e0b;color:#0f172a;border-radius:8px;padding:0 5px;font-weight:800;font-size:0.65rem;';
                btn.appendChild(pastille);
            }
            pastille.textContent = String(n);
            btn.style.borderColor = 'rgba(245,158,11,0.7)';
            btn.title = `${n} correspondance(s) de colonnes incertaine(s), non utilisée(s) dans les calculs tant qu'elles ne sont pas validées — cliquer pour vérifier.`;
        } else if (pastille) {
            pastille.remove();
            btn.style.borderColor = '';
            btn.title = 'Mapping des colonnes du GPKG (champs détectés, projection, unité)';
        }
    }

    /**
     * Après chaque chargement réseau : la proposition automatique s'applique
     * sans interrompre l'utilisateur ; les champs incertains sont signalés
     * sur le bouton « Colonnes » du panneau d'ingénierie.
     */
    async function verifierEtProposer() {
        if (_dejaPropose) return;
        _dejaPropose = true;
        try {
            const d = await _get();
            if (d && d.statut === 'ok') {
                _donnees = d;
                _signalerBouton(d.mapping_enregistre ? 0 : _champsAVerifier(d));
            }
        } catch (e) { /* silencieux : le signal est un confort, pas un blocage */ }
    }

    window.ouvrirMappingColonnes = ouvrir;

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(verifierEtProposer, 2500));
    } else {
        setTimeout(verifierEtProposer, 2500);
    }
    // Re-vérifie après chaque chargement réseau (changement de projet) en
    // envelopmant chargerDonneesInitiales — la promesse
    // window._promesseChargementReseau est résolue en fin de chargement.
    if (typeof window.chargerDonneesInitiales === 'function' &&
            !window.chargerDonneesInitiales._mappingColonnesWrapped) {
        const _orig = window.chargerDonneesInitiales;
        const _wrap = function () {
            const r = _orig.apply(this, arguments);
            _dejaPropose = false;
            const p = window._promesseChargementReseau;
            if (p && typeof p.then === 'function') {
                p.then(() => setTimeout(verifierEtProposer, 1500));
            }
            return r;
        };
        _wrap._mappingColonnesWrapped = true;
        window.chargerDonneesInitiales = _wrap;
    }
})();

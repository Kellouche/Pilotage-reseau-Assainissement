/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : P2-44 (M6), refonte P3-51 : fenêtre « Couches du GeoPackage » (affectation
 *        rôle vers couche, redétection, enregistrement, validation) et
 *        signalement : pastille sur le bouton « Couches GPKG » du panneau
 *        d'ingénierie, bandeau discret tant que la configuration n'est pas
 *        validée ou quand une opération est refusée (HTTP 409
 *        couches_a_configurer). Ouverture automatique uniquement juste après
 *        un import (arbitrage du 2026-12-16). Rendu : configuration_couches_rendu.js.
 * ================================================================================
 */
(function () {
    'use strict';

    const API = '/api/v1/network/couches-config';
    const STATUTS_OK = ['valide', 'migre_auto'];
    let _donnees = null;
    let _choix = {};
    let _modal = null;
    let _occupe = false;
    let _volet = 'regards';  // rôle (ou « controle ») affiché à droite
    let _auditEnAttente = false;  // audit qualité proposé après la validation d'un import
    let _auditApresFermeture = false;  // proposition reportée : la fenêtre était ouverte

    function _token() {
        return localStorage.getItem('swmm_access_token');
    }

    async function _appel(methode, chemin, corps) {
        const headers = _token() ? { 'Authorization': 'Bearer ' + _token() } : {};
        if (corps !== undefined) headers['Content-Type'] = 'application/json';
        const r = await fetch(API + (chemin || ''), {
            method: methode, headers: headers, credentials: 'include',
            body: corps === undefined ? undefined : JSON.stringify(corps),
        });
        const data = await r.json().catch(() => ({}));
        return { ok: r.ok, status: r.status, data: data };
    }

    function _choixDepuis(data) {
        const c = {};
        (data.roles || []).forEach(r => { c[r.role] = r.couche || ''; });
        return c;
    }

    function _modifiee() {
        return (_donnees.roles || []).some(r => (r.couche || '') !== (_choix[r.role] || ''));
    }

    function _estValidee(d) {
        const conf = (d && d.configuration) || {};
        return STATUTS_OK.indexOf(conf.statut) !== -1 && !!conf.persistee;
    }

    // ------------------------------------------------------------------
    // Fenêtre
    // ------------------------------------------------------------------

    function _construireModal() {
        if (_modal) return _modal;
        _modal = document.createElement('div');
        _modal.id = 'modal-config-couches';
        _modal.innerHTML = `
            <div class="simmod-fenetre" role="dialog" aria-modal="true" aria-labelledby="cc-titre">
                <div class="simmod-entete">
                    <div class="simmod-entete-titre">
                        <div class="simmod-logo"><i class="fas fa-layer-group"></i></div>
                        <div style="min-width:0;">
                            <h5 id="cc-titre">Couches du GeoPackage</h5>
                            <small id="cc-sous-titre">Indiquez quelle couche joue chaque rôle, puis validez.</small>
                        </div>
                    </div>
                    <div class="simmod-entete-actions">
                        <button type="button" id="cc-redetecter" class="cc-btn" title="Recalculer la proposition automatique"><i class="fas fa-rotate"></i> Redétecter</button>
                        <button type="button" id="cc-enregistrer" class="cc-btn" title="Enregistrer sans appliquer"><i class="fas fa-floppy-disk"></i> Enregistrer</button>
                        <button type="button" id="cc-valider" class="cc-btn principal"><i class="fas fa-check"></i> Valider</button>
                        <button type="button" id="cc-fermer" class="simmod-fermer" title="Fermer" aria-label="Fermer"><i class="fas fa-times"></i></button>
                    </div>
                </div>
                <div id="cc-recap" class="simmod-recap" aria-live="polite"></div>
                <div id="cc-message" role="status"></div>
                <div class="simmod-corps">
                    <nav id="cc-nav" class="simmod-nav" role="tablist" aria-label="Rôles des couches" aria-orientation="vertical"></nav>
                    <div id="cc-contenu" class="simmod-contenu" role="tabpanel"></div>
                </div>
            </div>`;
        document.body.appendChild(_modal);
        _modal.addEventListener('click', (e) => { if (e.target === _modal) fermer(); });
        _modal.querySelector('#cc-fermer').addEventListener('click', fermer);
        _modal.querySelector('#cc-redetecter').addEventListener('click', redetecter);
        _modal.querySelector('#cc-enregistrer').addEventListener('click', () => enregistrer(false));
        _modal.querySelector('#cc-valider').addEventListener('click', () => enregistrer(true));
        _modal.querySelector('#cc-nav').addEventListener('click', (e) => {
            const item = e.target.closest('.simmod-nav-item');
            if (!item) return;
            _volet = item.dataset.volet;
            _rendre();
        });
        _modal.querySelector('#cc-contenu').addEventListener('click', (e) => {
            const carte = e.target.closest('.cc-carte');
            if (carte) {
                const groupe = carte.closest('.cc-cartes');
                _choix[groupe.dataset.role] = carte.dataset.couche || '';
                _rendre();
                const coche = _modal.querySelector('.cc-carte[aria-checked="true"]');
                if (coche) coche.focus();
                return;
            }
            if (!e.target.closest('.cc-mapping-colonnes')) return;
            fermer();
            if (typeof window.ouvrirMappingColonnes === 'function') window.ouvrirMappingColonnes();
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && _modal.style.display === 'flex') fermer();
        });
        return _modal;
    }

    function _message(texte, couleur) {
        const el = _modal && _modal.querySelector('#cc-message');
        if (!el) return;
        el.textContent = texte || '';
        el.style.color = couleur || '#cbd5e1';
        el.classList.toggle('visible', !!texte);
    }

    function _rendre() {
        if (!_modal || !_donnees) return;
        const R = window.CouchesRendu;
        const modifiee = _modifiee();
        const roles = _donnees.roles || [];
        if (_volet !== 'controle' && !roles.some(r => r.role === _volet)) _volet = R.voletInitial(_donnees, _choix);
        _modal.querySelector('#cc-sous-titre').textContent = R.nomFichier(_donnees) + ' · une couche par rôle, puis Valider';
        _modal.querySelector('#cc-recap').innerHTML = R.recap(_donnees, _choix, modifiee);
        _modal.querySelector('#cc-nav').innerHTML = R.menu(_donnees, _choix, _volet, modifiee);
        const role = roles.find(r => r.role === _volet);
        _modal.querySelector('#cc-contenu').innerHTML = role
            ? R.panneauRole(role, _donnees.inventaire, _choix[role.role] || '')
            : R.panneauControle(_donnees, _choix, modifiee);
    }

    function _occuper(oui) {
        _occupe = oui;
        if (!_modal) return;
        ['#cc-redetecter', '#cc-enregistrer', '#cc-valider'].forEach(s => { _modal.querySelector(s).disabled = oui; });
    }

    function _attente(html) {
        _modal.querySelector('#cc-recap').innerHTML = '';
        _modal.querySelector('#cc-nav').innerHTML = '';
        _modal.querySelector('#cc-contenu').innerHTML = `<div style="color:#94a3b8;padding:30px;text-align:center;">${html}</div>`;
    }

    function _absent(data) {
        _attente(window.CouchesRendu.echapper((data && data.raison) || 'Configuration des couches indisponible.'));
    }

    /** Charge les données et choisit le volet de départ. */
    function _charger(data) {
        _donnees = data;
        _choix = _choixDepuis(_donnees);
        _volet = window.CouchesRendu.voletInitial(_donnees, _choix);
        _rendre();
    }

    async function ouvrir() {
        _construireModal();
        _modal.style.display = 'flex';
        _message('');
        _attente('<i class="fas fa-spinner fa-spin"></i> Analyse des couches du GPKG...');
        const r = await _appel('GET');
        if (!r.ok || r.data.statut !== 'ok') { _absent(r.data); return; }
        _charger(r.data);
        _majSignal(_donnees);
    }

    function fermer() {
        if (_modal) _modal.style.display = 'none';
        if (_auditApresFermeture) {
            _auditApresFermeture = false;
            setTimeout(_proposerAudit, 300);
        }
    }

    // Jamais de proposition d'audit sous la fenêtre des couches (elle la
    // masquerait et la rendrait inaccessible) : report à sa fermeture.
    function _proposerAudit() {
        if (_modal && _modal.style.display === 'flex') { _auditApresFermeture = true; return; }
        if (typeof window.proposerAuditQualiteApresChargement === 'function') window.proposerAuditQualiteApresChargement();
    }

    function _erreur(r) {
        if (r.status === 403) return "Votre rôle permet la consultation seulement : seul un ingénieur peut modifier la configuration.";
        const d = r.data && r.data.detail;
        return (d && d.message) || (typeof d === 'string' ? d : '') || `Erreur HTTP ${r.status}.`;
    }

    async function redetecter() {
        if (_occupe) return;
        _occuper(true);
        try {
            const r = await _appel('POST', '/detecter');
            if (!r.ok || r.data.statut !== 'ok') { _message(_erreur(r), '#f87171'); return; }
            _charger(r.data);
            _message('Proposition recalculée. Rien n\'est enregistré tant que vous ne cliquez pas sur Enregistrer ou Valider.');
        } finally {
            _occuper(false);
        }
    }

    /** Corps du PUT : champs repris de l'état connu ou du candidat détecté (jamais inventés). */
    function _corpsPut() {
        const roles = {};
        (_donnees.roles || []).forEach(r => {
            const couche = _choix[r.role] || null;
            let champs = {};
            if (couche && couche === r.couche) {
                Object.entries(r.champs || {}).forEach(([t, e]) => { if (e && e.colonne) champs[t] = e.colonne; });
            } else if (couche) {
                const cand = ((r.detection && r.detection.candidats) || []).find(c => c.couche === couche);
                champs = (cand && cand.champs) || {};
            }
            roles[r.role] = { couche: couche, champs: champs };
        });
        return { roles: roles, exclusions: ((_donnees.configuration || {}).exclusions) || {} };
    }

    async function enregistrer(valider) {
        if (_occupe || !_donnees) return;
        _occuper(true);
        try {
            const put = await _appel('PUT', '', _corpsPut());
            if (!put.ok) { _message(_erreur(put), '#f87171'); return; }
            _donnees = put.data;
            _choix = _choixDepuis(_donnees);
            if (!valider) {
                _rendre();
                _majSignal(_donnees);
                _message('Configuration enregistrée. Elle ne sera appliquée qu\'après validation.', '#fbbf24');
                return;
            }
            const val = await _appel('POST', '/valider');
            if (!val.ok) {
                const d = val.data && val.data.detail;
                if (d && d.validation) _donnees.validation = d.validation;
                _volet = 'controle';  // montrer pourquoi la validation est refusée
                _rendre();
                _majSignal(_donnees);
                _message(_erreur(val), '#f87171');
                return;
            }
            _donnees = val.data;
            _choix = _choixDepuis(_donnees);
            _volet = 'controle';  // bilan : constats et opérations possibles
            _rendre();
            _majSignal(_donnees);
            // Correctif D1 : ne jamais annoncer une opération que la validation refuse.
            const ops = (_donnees.validation && _donnees.validation.operations) || {};
            if (ops.simulation === false) {
                _message('Configuration validée avec réserve : la carte, la qualité et le graphe utilisent ces couches, mais la simulation est impossible (voir l\'avertissement).', '#fbbf24');
            } else {
                _message('Configuration validée : la carte, la qualité, la simulation et l\'export utilisent ces couches.', '#34d399');
            }
            if (typeof window.chargerDonneesInitiales === 'function') window.chargerDonneesInitiales();
            if (_auditEnAttente) {
                _auditEnAttente = false;
                setTimeout(_proposerAudit, 1500);
            }
        } finally {
            _occuper(false);
        }
    }

    // ------------------------------------------------------------------
    // Signalement : pastille et bandeau
    // ------------------------------------------------------------------

    function _bandeau() {
        let b = document.getElementById('bandeau-config-couches');
        if (b) return b;
        b = document.createElement('div');
        b.id = 'bandeau-config-couches';
        b.setAttribute('role', 'status');
        b.style.cssText = 'display:none;position:fixed;top:62px;left:50%;transform:translateX(-50%);z-index:1500;background:rgba(30,41,59,0.95);border:1px solid rgba(251,191,36,0.6);color:#fde68a;border-radius:10px;padding:7px 12px;font-size:0.78rem;align-items:center;gap:10px;box-shadow:0 8px 24px rgba(0,0,0,0.4);';
        b.innerHTML = `<i class="fas fa-layer-group"></i><span class="bcc-texte"></span>
            <button type="button" class="bcc-ouvrir" style="background:#f59e0b;border:none;color:#0f172a;border-radius:6px;padding:3px 10px;font-weight:700;font-size:0.74rem;cursor:pointer;">Configurer</button>
            <button type="button" class="bcc-masquer" title="Masquer" aria-label="Masquer" style="background:transparent;border:none;color:#94a3b8;font-size:16px;cursor:pointer;line-height:1;">&times;</button>`;
        b.querySelector('.bcc-ouvrir').addEventListener('click', ouvrir);
        b.querySelector('.bcc-masquer').addEventListener('click', () => { b.style.display = 'none'; });
        document.body.appendChild(b);
        return b;
    }

    function _afficherBandeau(texte) {
        const b = _bandeau();
        b.querySelector('.bcc-texte').textContent = texte;
        b.style.display = 'flex';
    }

    function _masquerBandeau() {
        const b = document.getElementById('bandeau-config-couches');
        if (b) b.style.display = 'none';
    }

    function _pastille(visible) {
        const btn = document.getElementById('btn-config-couches');
        if (!btn) return;
        let p = btn.querySelector('.cc-pastille');
        if (visible && !p) {
            p = document.createElement('span');
            p.className = 'cc-pastille';
            p.textContent = '!';
            p.style.cssText = 'background:#f59e0b;color:#0f172a;border-radius:8px;padding:0 6px;font-weight:800;font-size:0.65rem;';
            btn.appendChild(p);
        } else if (!visible && p) {
            p.remove();
        }
        btn.style.borderColor = visible ? 'rgba(245,158,11,0.7)' : '';
    }

    function _majSignal(d) {
        if (!d || d.statut !== 'ok') { _pastille(false); _masquerBandeau(); return; }
        const ok = _estValidee(d);
        _pastille(!ok);
        if (ok) _masquerBandeau();
        else _afficherBandeau('Configuration des couches GPKG à valider.');
    }

    /** Vérifie la configuration du projet actif ; ouvre la fenêtre juste après
     *  un import non validé. Renvoie true si la fenêtre a été ouverte. */
    async function verifierConfigurationCouches(opts) {
        try {
            const r = await _appel('GET');
            if (!r.ok) return false;
            const ouverte = _modal && _modal.style.display === 'flex';
            if (!ouverte) {  // ne jamais écraser des choix en cours de saisie
                _donnees = r.data;
                _choix = _choixDepuis(_donnees);
            }
            _majSignal(r.data);
            if (opts && opts.apresImport && r.data.statut === 'ok' && !_estValidee(r.data)) {
                _auditEnAttente = true;
                ouvrir();
                return true;
            }
        } catch (e) { /* signal de confort : jamais bloquant */ }
        return false;
    }

    // ------------------------------------------------------------------
    // Opération refusée (409 couches_a_configurer) : bandeau, sans second dialogue
    // ------------------------------------------------------------------

    const _fetchPrecedent = window.fetch;
    window.fetch = function (input) {
        return _fetchPrecedent.apply(this, arguments).then(function (reponse) {
            try {
                const url = typeof input === 'string' ? input : ((input && input.url) || '');
                if (reponse.status === 409 && url.indexOf('/api/') !== -1) {
                    reponse.clone().json().then(d => {
                        if (d && d.detail && d.detail.code === 'couches_a_configurer') {
                            _pastille(true);
                            _afficherBandeau('Opération impossible : configurez et validez les couches du GPKG.');
                        }
                    }).catch(() => {});
                }
            } catch (e) { /* jamais d'effet sur la réponse */ }
            return reponse;
        });
    };

    window.ouvrirConfigurationCouches = ouvrir;
    window.verifierConfigurationCouches = verifierConfigurationCouches;

    // Vérification après chaque chargement du réseau (même procédé que mapping_colonnes.js).
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => setTimeout(verifierConfigurationCouches, 2500));
    } else {
        setTimeout(verifierConfigurationCouches, 2500);
    }
    if (typeof window.chargerDonneesInitiales === 'function' &&
            !window.chargerDonneesInitiales._configCouchesWrapped) {
        const _orig = window.chargerDonneesInitiales;
        const _wrap = function () {
            const r = _orig.apply(this, arguments);
            const p = window._promesseChargementReseau;
            if (p && typeof p.then === 'function') {
                p.then(() => setTimeout(verifierConfigurationCouches, 1200));
            }
            return r;
        };
        _wrap._configCouchesWrapped = true;
        Object.keys(_orig).forEach(k => { _wrap[k] = _orig[k]; });
        window.chargerDonneesInitiales = _wrap;
    }
})();

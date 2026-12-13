/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-07
 * Date de modification : 2026-12-12
 * Objet : Mapping sémantique des colonnes GPKG — modale de validation des
 *        champs détectés automatiquement (src/domain/colonnes_semantiques.py
 *        côté backend). S'ouvre une fois quand aucun mapping n'est enregistré ;
 *        réouvrable à tout moment via le bouton « Colonnes » du panneau
 *        d'ingénierie. Persiste le choix + projection + unité de mesure.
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
    // Construction de la modale
    // ------------------------------------------------------------------

    function _construireModal() {
        if (_modal) return _modal;
        _modal = document.createElement('div');
        _modal.id = 'modal-mapping-colonnes';
        _modal.style.cssText = 'display:none;position:fixed;inset:0;background:rgba(2,6,23,0.78);backdrop-filter:blur(5px);z-index:4100;align-items:center;justify-content:center;';
        _modal.innerHTML = `
            <div role="dialog" aria-modal="true" style="background:#1e293b;border:1px solid rgba(255,255,255,0.16);border-radius:14px;width:94%;max-width:860px;max-height:88vh;box-shadow:0 25px 60px rgba(0,0,0,0.65);display:flex;flex-direction:column;overflow:hidden;">
                <div style="display:flex;align-items:center;gap:12px;padding:14px 18px;border-bottom:1px solid rgba(255,255,255,0.1);">
                    <i class="fas fa-table-columns" style="color:#38bdf8;font-size:17px;"></i>
                    <div style="flex:1;">
                        <div style="font-weight:800;font-size:0.95rem;color:#f8fafc;">Mapping des colonnes du réseau</div>
                        <div style="font-size:0.75rem;color:#94a3b8;" id="mc-sous-titre">Vérifiez la signification proposée de chaque champ détecté.</div>
                    </div>
                    <button type="button" id="mc-fermer" title="Fermer" style="background:transparent;border:none;color:#94a3b8;font-size:20px;cursor:pointer;line-height:1;padding:2px 6px;">&times;</button>
                </div>
                <div id="mc-corps" style="padding:16px 18px;overflow-y:auto;flex:1;"></div>
                <div style="display:flex;align-items:center;gap:14px;padding:12px 18px;border-top:1px solid rgba(255,255,255,0.1);background:rgba(15,23,42,0.5);flex-wrap:wrap;">
                    <div style="display:flex;align-items:center;gap:8px;font-size:0.8rem;color:#cbd5e1;">
                        <label for="mc-projection">Projection :</label>
                        <input id="mc-projection" type="text" style="background:rgba(255,255,255,0.07);border:1px solid rgba(255,255,255,0.16);border-radius:6px;color:#f8fafc;padding:5px 9px;font-size:0.78rem;width:230px;" placeholder="EPSG:32631">
                    </div>
                    <div style="display:flex;align-items:center;gap:8px;font-size:0.8rem;color:#cbd5e1;">
                        <label for="mc-unite">Unité :</label>
                        <select id="mc-unite" style="background:#1e293b;border:1px solid rgba(255,255,255,0.16);border-radius:6px;color:#f8fafc;padding:5px 9px;font-size:0.78rem;">
                            <option value="m">mètres (m)</option>
                            <option value="mm">millimètres (mm)</option>
                            <option value="cm">centimètres (cm)</option>
                        </select>
                    </div>
                    <div style="flex:1;"></div>
                    <button type="button" id="mc-ignorer" style="background:transparent;border:1px solid rgba(255,255,255,0.16);color:#cbd5e1;border-radius:8px;padding:8px 16px;font-size:0.82rem;cursor:pointer;">Ignorer</button>
                    <button type="button" id="mc-enregistrer" style="background:#0284c7;border:none;color:#fff;border-radius:8px;padding:8px 18px;font-size:0.82rem;font-weight:700;cursor:pointer;"><i class="fas fa-check me-1"></i>Enregistrer le mapping</button>
                </div>
            </div>`;
        document.body.appendChild(_modal);
        _modal.addEventListener('click', (e) => { if (e.target === _modal) fermer(); });
        _modal.querySelector('#mc-fermer').addEventListener('click', fermer);
        _modal.querySelector('#mc-ignorer').addEventListener('click', fermer);
        _modal.querySelector('#mc-enregistrer').addEventListener('click', enregistrer);
        return _modal;
    }

    function _badgeConfiance(c) {
        const styles = {
            haute: 'background:rgba(52,211,153,0.16);color:#34d399;',
            moyenne: 'background:rgba(251,191,36,0.16);color:#fbbf24;',
            basse: 'background:rgba(148,163,184,0.18);color:#94a3b8;',
        };
        const labels = { haute: 'auto', moyenne: 'auto ?', basse: 'à vérifier' };
        if (!c) return '';
        return `<span style="font-size:0.62rem;padding:1px 6px;border-radius:8px;${styles[c] || styles.basse}">${labels[c] || c}</span>`;
    }

    function _rendreCorps(data) {
        const corps = _modal.querySelector('#mc-corps');
        const gpkg = data.gpkg ? ` — ${data.gpkg}` : '';
        _modal.querySelector('#mc-sous-titre').textContent =
            `Champs détectés automatiquement pour ${gpkg || 'le réseau actif'}. Modifiez si nécessaire puis enregistrez.`;

        let html = '';
        (data.couches || []).forEach((couche, iC) => {
            const geom = (couche.geom || '').replace('Multi', '');
            html += `<div style="margin-bottom:18px;">
                <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
                    <span style="font-weight:700;font-size:0.82rem;color:#e2e8f0;">${_echapper(couche.nom)}</span>
                    <span style="font-size:0.65rem;color:#94a3b8;background:rgba(255,255,255,0.07);padding:1px 7px;border-radius:8px;">${_echapper(geom)}</span>
                </div>
                <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px;">`;
            Object.entries(couche.themes || {}).forEach(([cle, t]) => {
                const options = ['<option value="">— non mappé —</option>']
                    .concat(couche.colonnes.map(col => {
                        const sel = (t.colonne === col) ? ' selected' : '';
                        return `<option value="${_echapper(col)}"${sel}>${_echapper(col)}</option>`;
                    }));
                html += `<div style="display:flex;flex-direction:column;gap:3px;">
                    <label style="font-size:0.72rem;color:#94a3b8;display:flex;align-items:center;gap:6px;">
                        ${_echapper(t.label)} ${_badgeConfiance(t.choix_utilisateur ? null : t.confiance)}
                    </label>
                    <select class="mc-select" data-couche="${_echapper(couche.nom)}" data-theme="${_echapper(cle)}"
                            style="background:#0f172a;border:1px solid rgba(255,255,255,0.16);border-radius:6px;color:#f8fafc;padding:6px 8px;font-size:0.78rem;width:100%;">
                        ${options.join('')}
                    </select>
                </div>`;
            });
            html += `</div></div>`;
        });
        if (!html) html = '<div style="color:#94a3b8;font-size:0.85rem;">Aucune couche thématique détectée dans ce GPKG.</div>';
        corps.innerHTML = html;

        _modal.querySelector('#mc-projection').value =
            (data.meta && data.meta.projection) || data.projection_detectee || '';
        _modal.querySelector('#mc-unite').value =
            (data.meta && data.meta.unite) || 'm';
    }

    function _echapper(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function ouvrir() {
        _construireModal();
        _modal.style.display = 'flex';
        if (!_donnees) {
            _modal.querySelector('#mc-corps').innerHTML =
                '<div style="color:#94a3b8;padding:20px;text-align:center;"><i class="fas fa-spinner fa-spin"></i> Analyse des couches…</div>';
            _get().then(d => {
                if (!d || d.statut !== 'ok') { fermer(); return; }
                _donnees = d;
                _rendreCorps(d);
            });
        } else {
            _rendreCorps(_donnees);
        }
    }

    function fermer() {
        if (_modal) _modal.style.display = 'none';
    }

    async function enregistrer() {
        if (!_donnees) return;
        const btn = _modal.querySelector('#mc-enregistrer');
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Enregistrement…';
        try {
            const couches = {};
            _modal.querySelectorAll('.mc-select').forEach(sel => {
                const nom = sel.dataset.couche, theme = sel.dataset.theme;
                if (!sel.value) return;
                (couches[nom] = couches[nom] || {})[theme] = sel.value;
            });
            const payload = {
                couches: couches,
                meta: {
                    projection: _modal.querySelector('#mc-projection').value.trim(),
                    unite: _modal.querySelector('#mc-unite').value,
                }
            };
            const res = await _put(payload);
            if (res && res.statut === 'ok') {
                _donnees.mapping_enregistre = true;
                _signalerBouton(0);
                if (typeof window.dialogueNotifier === 'function') {
                    window.dialogueNotifier({
                        titre: 'Mapping enregistré',
                        message: 'La signification des colonnes est mémorisée pour ce réseau. Vous pouvez la modifier à tout moment via le bouton « Colonnes ».',
                        type: 'succes'
                    });
                }
                fermer();
            } else {
                const detail = (res && res.erreurs || []).join('\n') || 'Enregistrement refusé.';
                if (typeof window.dialogueAlerte === 'function') {
                    window.dialogueAlerte(detail, 'erreur');
                }
            }
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-check me-1"></i>Enregistrer le mapping';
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

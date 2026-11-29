/*
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-11-29
Objet : Badge « Seuils qualité » + modale de paramétrage (seuils détecteurs,
        grille de poids sévérité, seuils du verdict) — GET/PUT
        /api/v1/qualite/config, projet actif.
================================================================================
*/

// Libellés FR des seuils (clés stables côté src/qualite_seuils.py)
const QCFG_SEUILS_LABELS = {
    verdict_conforme_min: "Verdict « conforme » à partir de (%)",
    verdict_surveillance_min: "Verdict « à surveiller » à partir de (%)",
    deconnexion_seuil_m: "Déconnexion spatiale — distance min (m)",
    deconnexion_facteur_longueur: "Déconnexion spatiale — facteur × longueur",
    ecart_pose_max_m: "Écart de pose max PROF_FE (m)",
    pente_faible_pct: "Pente NGF très faible seuil (%)",
    pente_autocurage_pct: "Repère autocurage collecteur (%) — info",
    sinuosite_max: "Sinuosité L/corde max",
    delta_z_contrepente_m: "Δz min contre-pente NGF (m)",
    dz_terrain_radier_m: "Δz min radier estimé terrain (m)",
    longueur_min_m: "Longueur géométrie min (m)",
};
const QCFG_POIDS_LABELS = {
    critique: "Poids « critique »",
    majeure: "Poids « majeure »",
    mineure: "Poids « mineure »",
    informatif: "Poids « informatif »",
};

let _qcfgData = null;   // dernière réponse GET /qualite/config

function _qcfgToken() {
    return localStorage.getItem('swmm_access_token');
}

// Met à jour le badge de l'en-tête depuis la synthèse courante.
function majBadgeConfigQualite() {
    const badge = document.getElementById('badge-config-qualite');
    if (!badge) return;
    const cfg = (typeof currentSynthese !== 'undefined' && currentSynthese)
        ? currentSynthese.config_qualite : null;
    if (!cfg) { badge.style.display = 'none'; return; }
    badge.style.display = '';
    const perso = cfg.source === 'personnalisee';
    badge.textContent = perso ? 'Seuils : personnalisés' : 'Seuils : défauts';
    badge.style.background = perso ? '#f59e0b' : '#475569';
    badge.title = 'Paramétrage de l\'audit qualité (seuils, poids, verdict) — clic pour modifier';
}

async function ouvrirModalConfigQualite() {
    const overlay = document.getElementById('modal-config-qualite');
    const corps = document.getElementById('qcfg-corps');
    if (!overlay || !corps) return;
    overlay.style.display = 'flex';
    corps.innerHTML = '<div style="padding:20px;color:#64748b;">Chargement…</div>';
    try {
        const token = _qcfgToken();
        const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
        const resp = await fetch('/api/v1/qualite/config', { headers, credentials: 'include' });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        _qcfgData = await resp.json();
        _rendreFormConfigQualite();
    } catch (e) {
        corps.innerHTML = `<div style="padding:20px;color:#ef4444;">Chargement impossible : ${e.message}</div>`;
    }
}

function fermerModalConfigQualite() {
    const overlay = document.getElementById('modal-config-qualite');
    if (overlay) overlay.style.display = 'none';
}

function _rendreFormConfigQualite() {
    const d = _qcfgData;
    const corps = document.getElementById('qcfg-corps');
    if (!d || !corps) return;
    const eff = d.config_effective || {};
    const seuils = eff.seuils || {};
    const poids = eff.poids_severite || {};
    const defauts = (d.catalogue && d.catalogue.seuils) || {};
    const brut = d.config_brute || {};
    const surcharges = new Set([
        ...Object.keys(brut.seuils || {}),
        ...Object.keys(brut.poids_severite || {}).map(k => `poids:${k}`),
    ]);

    let html = `<div style="font-size:12px;color:#475569;margin-bottom:12px;background:#f8fafc;padding:10px;border-radius:6px;border-left:3px solid #0ea5e9;">
        <i class="fa-solid fa-circle-info"></i>
        Seuils et poids de l'audit du projet <strong>${d.project_name || ''}</strong>.
        Laisser une valeur vide ou identique au défaut = comportement standard.
        Le prochain chargement de la qualité recalculera l'audit.
    </div>`;

    // --- Section seuils ---
    html += `<div style="font-weight:700;font-size:12px;color:#334155;margin:10px 0 6px;">SEUILS DÉTECTEURS & VERDICT</div>`;
    for (const [cle, valeur] of Object.entries(seuils)) {
        const label = QCFG_SEUILS_LABELS[cle] || cle;
        const estDefaut = !(brut.seuils && cle in brut.seuils);
        html += `<div class="modal-edit-form-group" style="display:flex;align-items:center;gap:8px;">
            <label style="flex:1;margin:0;">${label}</label>
            <input type="number" step="any" class="qcfg-input" data-groupe="seuils" data-cle="${cle}"
                   value="${valeur}" ${cle === 'pente_autocurage_pct' ? 'disabled title="Repère documentaire, non consommé par le moteur"' : ''}
                   style="width:110px;${estDefaut ? '' : 'border-color:#f59e0b;'}" />
            ${estDefaut ? '' : '<span title="Surchargé" style="color:#f59e0b;">●</span>'}
        </div>`;
    }

    // --- Section poids ---
    html += `<div style="font-weight:700;font-size:12px;color:#334155;margin:14px 0 6px;">GRILLE DE POIDS PAR SÉVÉRITÉ</div>
        <div style="font-size:11px;color:#64748b;margin-bottom:6px;">Normalisée par le poids max : seul le ratio compte (4/3/1/0 = standard).</div>`;
    for (const [sev, valeur] of Object.entries(poids)) {
        const estDefaut = !(brut.poids_severite && sev in brut.poids_severite);
        html += `<div class="modal-edit-form-group" style="display:flex;align-items:center;gap:8px;">
            <label style="flex:1;margin:0;">${QCFG_POIDS_LABELS[sev] || sev}</label>
            <input type="number" step="1" min="0" class="qcfg-input" data-groupe="poids" data-cle="${sev}"
                   value="${valeur}" style="width:80px;${estDefaut ? '' : 'border-color:#f59e0b;'}" />
            ${estDefaut ? '' : '<span title="Surchargé" style="color:#f59e0b;">●</span>'}
        </div>`;
    }

    const nbSurch = surcharges.size;
    html += `<div id="qcfg-statut" style="font-size:12px;margin-top:12px;min-height:16px;"></div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:8px;">
            <button class="btn-modal-cancel" id="qcfg-reset" title="Effacer toutes les surcharges du projet"><i class="fa-solid fa-rotate-left"></i> Réinitialiser aux défauts</button>
            <button class="btn-modal-save" id="qcfg-save"><i class="fa-solid fa-check"></i> Enregistrer${nbSurch ? ` (${nbSurch} surcharge${nbSurch > 1 ? 's' : ''})` : ''}</button>
        </div>`;
    corps.innerHTML = html;

    document.getElementById('qcfg-save').onclick = sauvegarderConfigQualite;
    document.getElementById('qcfg-reset').onclick = reinitialiserConfigQualite;
}

function _lireSaisieConfig() {
    const seuils = {}, poids = {};
    document.querySelectorAll('.qcfg-input:not([disabled])').forEach(inp => {
        const v = inp.value.trim();
        if (v === '') return;
        const n = Number(v);
        if (Number.isNaN(n)) return;
        if (inp.dataset.groupe === 'seuils') seuils[inp.dataset.cle] = n;
        else poids[inp.dataset.cle] = Math.round(n);
    });
    return { seuils, poids_severite: poids };
}

function _statuQcfg(msg, ok) {
    const el = document.getElementById('qcfg-statut');
    if (el) { el.textContent = msg; el.style.color = ok ? '#059669' : '#dc2626'; }
}

async function sauvegarderConfigQualite() {
    const saisie = _lireSaisieConfig();
    // Ne renvoyer que les valeurs différentes des défauts catalogue
    const defauts = (_qcfgData.catalogue || {});
    const seuilsDefaut = defauts.seuils || {};
    const poidsDefaut = defauts.poids_severite || {};
    const payload = { seuils: {}, poids_severite: {} };
    for (const [k, v] of Object.entries(saisie.seuils)) {
        if (!(k in seuilsDefaut) || Number(seuilsDefaut[k]) !== v) payload.seuils[k] = v;
    }
    for (const [k, v] of Object.entries(saisie.poids_severite || {})) {
        if (!(k in poidsDefaut) || Number(poidsDefaut[k]) !== v) payload.poids_severite[k] = v;
    }
    _statuQcfg('Enregistrement…', true);
    try {
        const token = _qcfgToken();
        const headers = { 'Content-Type': 'application/json', ...(token ? { 'Authorization': `Bearer ${token}` } : {}) };
        const resp = await fetch('/api/v1/qualite/config', {
            method: 'PUT', headers, credentials: 'include',
            body: JSON.stringify(payload),
        });
        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${resp.status}`);
        }
        _statuQcfg('Enregistré — recalcul de l\'audit en cours…', true);
        fermerModalConfigQualite();
        if (typeof chargerDonneesQualite === 'function') chargerDonneesQualite(false);
    } catch (e) {
        _statuQcfg(`Erreur : ${e.message}`, false);
    }
}

async function reinitialiserConfigQualite() {
    _statuQcfg('Réinitialisation…', true);
    try {
        const token = _qcfgToken();
        const headers = { 'Content-Type': 'application/json', ...(token ? { 'Authorization': `Bearer ${token}` } : {}) };
        const resp = await fetch('/api/v1/qualite/config', {
            method: 'PUT', headers, credentials: 'include',
            body: JSON.stringify({}),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        fermerModalConfigQualite();
        if (typeof chargerDonneesQualite === 'function') chargerDonneesQualite(false);
    } catch (e) {
        _statuQcfg(`Erreur : ${e.message}`, false);
    }
}

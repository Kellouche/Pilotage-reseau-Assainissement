/*
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-02
Date de modification : 2026-12-03
Objet : Panneau « Paramètres hydrologiques » (P2-14) dans la modale de
        simulation — GET/PUT /api/v1/simulations/hydro-config. Affiche les
        défauts moteur tagués « par défaut — à valider » et permet de
        personnaliser Horton (f0, fc, k), imperméabilisation, pente et
        largeur des sous-bassins, buffer. Persisté sur projects.hydro_config.
================================================================================
*/

// [clé API, libellé, unité, pas]
const HYDRO_CHAMPS = [
    ["horton_f0", "Horton f0 — infiltration initiale", "mm/h", 1],
    ["horton_fc", "Horton fc — infiltration finale", "mm/h", 1],
    ["horton_k", "Horton k — décroissance", "1/h", 0.5],
    ["imperv_pct", "Imperméabilisation par défaut", "%", 1],
    ["pente_sous_bassin_pct", "Pente sous-bassins (repli)", "%", 0.1],
    ["largeur_m", "Largeur sous-bassins SWMM (vide = √surface)", "m", 10],
    ["buffer_m", "Buffer délimitation sous-bassins", "m", 5],
];

let _hydroConfig = null;   // config effective renvoyée par GET
let _hydroOuvert = false;

function _hydroToken() {
    return localStorage.getItem('swmm_access_token');
}

async function chargerConfigHydro() {
    const zone = document.getElementById('hydro-config-champs');
    if (!zone) return;
    try {
        const res = await fetch('/api/v1/simulations/hydro-config', {
            headers: { 'Authorization': `Bearer ${_hydroToken()}` },
        });
        if (!res.ok) { zone.innerHTML = '<em style="color:#94a3b8">Configuration indisponible.</em>'; return; }
        const data = await res.json();
        _hydroConfig = data;
        rendreChampsHydro(data);
    } catch (e) {
        zone.innerHTML = '<em style="color:#94a3b8">Configuration indisponible.</em>';
    }
}

function rendreChampsHydro(data) {
    const zone = document.getElementById('hydro-config-champs');
    if (!zone || !data) return;
    const cfg = data.config_effective || {};
    const brut = data.config_brute || {};
    zone.innerHTML = HYDRO_CHAMPS.map(([cle, lib, unite, pas]) => {
        const val = cfg[cle];
        const estDefaut = !Object.prototype.hasOwnProperty.call(brut, cle);
        // Provenance « importé du .inp » : la clé figure dans source_inp.hydro
        // et la valeur projet est restée identique à l'importée.
        const srcInp = (brut.source_inp && brut.source_inp.hydro) || {};
        const importeInchange = !estDefaut
            && Object.prototype.hasOwnProperty.call(srcInp, cle)
            && srcInp[cle] !== null && srcInp[cle] !== undefined
            && Math.abs(parseFloat(brut[cle]) - parseFloat(srcInp[cle])) < 1e-9;
        const tag = importeInchange
            ? '<span style="font-size:0.62rem;color:#fb923c;background:rgba(251,146,60,0.12);border:1px solid rgba(251,146,60,0.4);border-radius:4px;padding:1px 6px;margin-left:6px;" title="Paramètre issu du fichier .inp importé — à valider">importé du .inp — à valider</span>'
            : estDefaut
            ? '<span style="font-size:0.62rem;color:#fbbf24;background:rgba(251,191,36,0.12);border:1px solid rgba(251,191,36,0.35);border-radius:4px;padding:1px 6px;margin-left:6px;">par défaut — à valider</span>'
            : '<span style="font-size:0.62rem;color:#34d399;background:rgba(52,211,153,0.12);border:1px solid rgba(52,211,153,0.35);border-radius:4px;padding:1px 6px;margin-left:6px;">projet</span>';
        const v = (val === null || val === undefined || val === '') ? '' : val;
        return `<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
            <label style="flex:1;font-size:0.74rem;color:#cbd5e1;">${lib}${tag}</label>
            <input type="number" data-hydro="${cle}" value="${v}" step="${pas}" min="0"
                style="width:90px;padding:5px 8px;background:#0f172a;border:1px solid rgba(56,189,248,0.35);border-radius:6px;color:#38bdf8;font-size:0.8rem;text-align:center;">
            <span style="font-size:0.7rem;color:#94a3b8;width:52px;">${unite}</span>
        </div>`;
    }).join('');
    const badge = document.getElementById('hydro-config-badge');
    if (badge) {
        const brut = data.config_brute || {};
        const n = Object.keys(brut).filter(k => HYDRO_CHAMPS.some(([c]) => c === k)).length;
        badge.textContent = n > 0 ? `${n} paramètre(s) personnalisé(s)` : 'Valeurs par défaut du moteur';
    }
}

async function enregistrerConfigHydro() {
    // Garde anti-race : jamais d'enregistrement avant la fin du GET initial
    // (sinon la liste d'entrées est vide → PUT {} → efface la config projet).
    if (!_hydroConfig) {
        await chargerConfigHydro();
        if (!_hydroConfig) return;
    }
    // Ne persiste que les vraies surcharges : une valeur identique au
    // défaut moteur et non déjà personnalisée reste « par défaut — à
    // valider ». Vider un champ déjà personnalisé le ramène au défaut.
    const defauts = {};
    (HYDRO_CHAMPS.forEach(([cle]) => {
        const cat = (_hydroConfig && _hydroConfig.catalogue || {})[cle];
        defauts[cle] = cat ? cat.defaut : null;
    }));
    const inputs = document.querySelectorAll('#hydro-config-champs input[data-hydro]');
    const hydro_config = {};
    inputs.forEach(inp => {
        const cle = inp.dataset.hydro;
        const v = inp.value.trim();
        if (v === '') return; // vide = défaut moteur
        const f = parseFloat(v.replace(',', '.'));
        if (isNaNumberSafe(f) === false) return;
        const estDefaut = defauts[cle] !== null && defauts[cle] !== undefined
            && Math.abs(f - defauts[cle]) < 1e-9;
        if (!estDefaut) hydro_config[cle] = f;
    });
    try {
        const res = await fetch('/api/v1/simulations/hydro-config', {
            method: 'PUT',
            headers: {
                'Authorization': `Bearer ${_hydroToken()}`,
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ hydro_config }),
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            alert(err.detail || 'Enregistrement impossible.');
            return;
        }
        const data = await res.json();
        _hydroConfig = data;
        rendreChampsHydro(data);
        const btn = document.getElementById('hydro-config-btn');
        if (btn) { btn.textContent = 'Enregistré ✓'; setTimeout(() => btn.textContent = 'Enregistrer', 1500); }
    } catch (e) {
        alert('Erreur réseau lors de l\'enregistrement.');
    }
}

function isNaNumberSafe(v) { return !isNaN(v) && isFinite(v); }

function togglePanneauHydro() {
    const corps = document.getElementById('hydro-config-corps');
    if (!corps) return;
    _hydroOuvert = !_hydroOuvert;
    corps.style.display = _hydroOuvert ? 'block' : 'none';
    if (_hydroOuvert && !_hydroConfig) chargerConfigHydro();
}

// Exposé pour la modale de simulation.
window.hydroConfig = {
    charger: chargerConfigHydro,
    enregistrer: enregistrerConfigHydro,
    toggle: togglePanneauHydro,
};

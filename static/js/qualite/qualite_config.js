/*
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-12-11
Objet : Panneau de paramétrage de l'audit qualité (seuils verdict, grille de
        poids, seuils détecteurs avancés) — GET/PUT /api/v1/qualite/config.
        Remplace la modale : panneau déroulant sous le badge d'en-tête,
        seuls les réglages courants sont visibles, le reste est replié.
================================================================================
*/

// Sections du panneau : seules les clés « courantes » sont dépliées.
// Chaque entrée : [clé, libellé clair, unité affichée].
const QCFG_SECTIONS = [
    {
        titre: "Verdict du réseau",
        aide: "Score minimum (sur 100) pour obtenir chaque verdict. Le verdict suit toujours la dimension la plus faible.",
        champs: [
            ["verdict_conforme_min", "Score pour « Conforme »", "%"],
            ["verdict_surveillance_min", "Score pour « À surveiller »", "%"],
            ["verdict_regards_isoles_max_pct", "Regards isolés tolérés (au-delà : action requise)", "%"],
        ],
    },
    {
        titre: "Poids des anomalies",
        aide: "Relative importance de chaque gravité dans les scores et le classement des actions. Seul le ratio compte — les valeurs par défaut (4/3/1/0) sont équilibrées.",
        champs: [
            ["poids:critique", "Anomalie critique (bloquante)", ""],
            ["poids:majeure", "Anomalie majeure", ""],
            ["poids:mineure", "Anomalie mineure", ""],
            ["poids:informatif", "Information (donnée manquante)", ""],
        ],
    },
];

const QCFG_AVANCES = {
    titre: "Seuils de détection (avancé)",
    champs: [
        ["deconnexion_seuil_m", "Distance min. pour suspecter une mauvaise correspondance d'ID", "m"],
        ["deconnexion_facteur_longueur", "Distance max. = × la longueur du tronçon", "×"],
        ["ecart_pose_max_m", "Écart de profondeur max. entre les 2 bouts d'un tronçon", "m"],
        ["pente_faible_pct", "Pente certifiée « très faible » (sous autocurage)", "%"],
        ["sinuosite_max", "Rapport longueur/corde max. avant géométrie suspecte", ""],
        ["delta_z_contrepente_m", "Écart min. pour qualifier une contre-pente avérée", "m"],
        ["dz_terrain_radier_m", "Écart min. radier estimé montant (terrain)", "m"],
        ["longueur_min_m", "Longueur géométrie minimale exploitable", "m"],
        ["pente_autocurage_pct", "Repère autocurage collecteur (documentation)", "%", true],
    ],
};

let _qcfgData = null;

function _qcfgToken() {
    return localStorage.getItem('swmm_access_token');
}

// Badge en-tête : source de la config (défauts / personnalisés).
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
}

// Ouvre/ferme le panneau déroulant sous le badge.
async function togglePanneauConfigQualite(event) {
    if (event) event.stopPropagation();
    const panneau = document.getElementById('qcfg-panneau');
    if (!panneau) return;
    if (panneau.style.display === 'block') {
        panneau.style.display = 'none';
        return;
    }
    panneau.style.display = 'block';
    panneau.innerHTML = '<div style="padding:16px;color:#64748b;font-size:12px;">Chargement…</div>';
    try {
        const token = _qcfgToken();
        const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
        const resp = await fetch('/api/v1/qualite/config', { headers, credentials: 'include' });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        _qcfgData = await resp.json();
        _rendrePanneauConfig();
    } catch (e) {
        panneau.innerHTML = `<div style="padding:16px;color:#ef4444;font-size:12px;">Chargement impossible : ${e.message}</div>`;
    }
}

function fermerPanneauConfigQualite() {
    const panneau = document.getElementById('qcfg-panneau');
    if (panneau) panneau.style.display = 'none';
}

// Clic en dehors du panneau ou badge → fermeture.
document.addEventListener('click', (e) => {
    const panneau = document.getElementById('qcfg-panneau');
    const badge = document.getElementById('badge-config-qualite');
    if (panneau && panneau.style.display === 'block'
        && !panneau.contains(e.target) && e.target !== badge) {
        panneau.style.display = 'none';
    }
});

function _valeurCellule(brut, groupe, cle, defauts) {
    // Retourne la valeur affichée : surcharge si présente, sinon défaut.
    const src = groupe === 'poids'
        ? ((brut.poids_severite || {})[cle])
        : ((brut.seuils || {})[cle]);
    if (src !== undefined && src !== null) return { valeur: src, surcharge: true };
    const d = groupe === 'poids'
        ? ((defauts || {}).poids_severite || {})[cle]
        : ((defauts || {}).seuils || {})[cle];
    return { valeur: d, surcharge: false };
}

function _ligneChamp(groupe, cle, label, unite, brut, catalogue, desactive = false) {
    const { valeur, surcharge } = _valeurCellule(brut, groupe, cle, catalogue);
    const dataCle = groupe === 'poids' ? `poids:${cle}` : cle;
    const inputGroupe = groupe === 'poids' ? 'poids' : 'seuils';
    return `<div style="display:flex;align-items:center;gap:8px;padding:5px 0;">
        <label style="flex:1;font-size:12px;color:#334155;" title="${label}">${label}${unite ? ` <span style="color:#94a3b8;">(${unite})</span>` : ''}</label>
        <input type="number" step="any" class="qcfg-input" data-groupe="${inputGroupe}" data-cle="${dataCle}"
               value="${valeur ?? ''}" ${desactive ? 'disabled title="Repère documentaire — non utilisé par le calcul"' : ''}
               ${surcharge ? 'style="width:76px;border-color:#f59e0b;"' : 'style="width:76px;"'} />
    </div>`;
}

function _rendrePanneauConfig() {
    const d = _qcfgData;
    const panneau = document.getElementById('qcfg-panneau');
    if (!d || !panneau) return;
    const brut = d.config_brute || {};
    const catalogue = d.catalogue || {};

    let html = `<div style="display:flex;justify-content:space-between;align-items:center;padding:10px 14px;border-bottom:1px solid #e2e8f0;">
        <strong style="font-size:13px;"><i class="fa-solid fa-sliders" style="color:#0284c7;margin-right:6px;"></i>Audit qualité — ${d.project_name || ''}</strong>
        <span style="cursor:pointer;color:#94a3b8;" onclick="fermerPanneauConfigQualite()"><i class="fa-solid fa-xmark"></i></span>
    </div>`;

    for (const sec of QCFG_SECTIONS) {
        html += `<div style="padding:10px 14px;border-bottom:1px solid #f1f5f9;">
            <div style="font-size:12px;font-weight:700;color:#0f172a;margin-bottom:2px;">${sec.titre}</div>
            <div style="font-size:11px;color:#64748b;margin-bottom:6px;">${sec.aide}</div>`;
        for (const [cle, label, unite, desactive] of sec.champs) {
            const [groupe, vraiCle] = cle.startsWith('poids:') ? ['poids', cle.slice(6)] : ['seuils', cle];
            html += _ligneChamp(groupe, vraiCle, label, unite, brut, catalogue, desactive);
        }
        html += `</div>`;
    }

    // Section avancée repliée
    html += `<details style="padding:10px 14px;">
        <summary style="font-size:12px;font-weight:700;color:#475569;cursor:pointer;">${QCFG_AVANCES.titre}</summary>
        <div style="font-size:11px;color:#94a3b8;margin:4px 0 6px;">Réservé aux audits spécifiques — modifier avec prudence.</div>`;
    for (const [cle, label, unite, desactive] of QCFG_AVANCES.champs) {
        html += _ligneChamp('seuils', cle, label, unite, brut, catalogue, desactive);
    }
    html += `</details>`;

    html += `<div style="display:flex;justify-content:space-between;align-items:center;padding:10px 14px;border-top:1px solid #e2e8f0;">
        <button class="btn-modal-cancel" id="qcfg-reset" style="font-size:11px;padding:5px 10px;" title="Effacer toutes les surcharges"><i class="fa-solid fa-rotate-left"></i> Défauts</button>
        <button class="btn-modal-save" id="qcfg-save" style="font-size:11px;padding:6px 14px;"><i class="fa-solid fa-check"></i> Enregistrer</button>
    </div>
    <div id="qcfg-statut" style="padding:0 14px 10px;font-size:11px;min-height:14px;"></div>`;

    panneau.innerHTML = html;
    document.getElementById('qcfg-save').onclick = sauvegarderConfigQualite;
    document.getElementById('qcfg-reset').onclick = reinitialiserConfigQualite;
}

function _lireSaisieConfig() {
    const seuils = {}, poids = {};
    document.querySelectorAll('#qcfg-panneau .qcfg-input').forEach(inp => {
        const v = inp.value.trim();
        if (v === '') return;
        const n = Number(v);
        if (Number.isNaN(n)) return;
        if (inp.dataset.groupe === 'seuils') seuils[inp.dataset.cle] = n;
        else poids[inp.dataset.cle.replace('poids:', '')] = Math.round(n);
    });
    return { seuils, poids_severite: poids };
}

function _statuQcfg(msg, ok) {
    const el = document.getElementById('qcfg-statut');
    if (el) { el.textContent = msg; el.style.color = ok ? '#059669' : '#dc2626'; }
}

async function _envoyerConfig(payload, statutMsg) {
    _statuQcfg(statutMsg, true);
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
    fermerPanneauConfigQualite();
    if (typeof chargerDonneesQualite === 'function') chargerDonneesQualite(false);
}

async function sauvegarderConfigQualite() {
    const saisie = _lireSaisieConfig();
    const catalogue = (_qcfgData && _qcfgData.catalogue) || {};
    const seuilsDefaut = catalogue.seuils || {};
    const poidsDefaut = catalogue.poids_severite || {};
    // Ne renvoyer que les valeurs différentes des défauts (surcharge minimale)
    const payload = { seuils: {}, poids_severite: {} };
    for (const [k, v] of Object.entries(saisie.seuils)) {
        if (!(k in seuilsDefaut) || Number(seuilsDefaut[k]) !== v) payload.seuils[k] = v;
    }
    for (const [k, v] of Object.entries(saisie.poids_severite)) {
        if (!(k in poidsDefaut) || Number(poidsDefaut[k]) !== v) payload.poids_severite[k] = v;
    }
    try {
        await _envoyerConfig(payload, 'Enregistrement — recalcul de l\'audit…');
    } catch (e) {
        _statuQcfg(`Erreur : ${e.message}`, false);
    }
}

async function reinitialiserConfigQualite() {
    try {
        await _envoyerConfig({}, 'Réinitialisation — recalcul de l\'audit…');
    } catch (e) {
        _statuQcfg(`Erreur : ${e.message}`, false);
    }
}

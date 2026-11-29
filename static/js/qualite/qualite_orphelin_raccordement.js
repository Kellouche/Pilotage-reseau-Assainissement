/**
 * =============================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-29
 * Date de modification : 2026-11-29
 * Objet : Rattachement manuel d'un nœud isolé — liste des tronçons candidats
 *         à pente compatible (contexte proximité) avec création d'un tronçon
 *         de liaison dans le GPKG via POST /network/orphelins/noeud/{id}/raccordement.
 * =============================================================================
 */

// État du dernier contexte orphelin chargé (conduites candidates + nœud)
let _orphelinCtx = null;

const _ROLE_RACCORD = {
    amont:      { lbl: 'Raccorder en amont',     titre: 'Liaison : isolé → amont du tronçon' },
    aval:       { lbl: 'Raccorder en aval',      titre: 'Liaison : aval du tronçon → isolé' },
    insertion:  { lbl: 'Insérer en série',       titre: 'Coupure du tronçon à la verticale de l\'isolé' },
};

/**
 * Appelé par qualite_file_fiche.js après chargement du contexte proximité.
 * Rend la liste des candidats de raccordement dans #orphelin-raccordement.
 */
function rendreCandidatsRaccordementOrphelin(data) {
    _orphelinCtx = data || null;
    const el = document.getElementById('orphelin-raccordement');
    if (!el) return;

    const conduites = (data && Array.isArray(data.features))
        ? data.features.filter(f => f.properties && f.properties.type_feature === 'conduite')
        : [];

    if (!conduites.length) {
        el.innerHTML = `
            <div class="action-help-text" style="margin-top:8px;">
                <i class="fa-solid fa-circle-info"></i> Aucun tronçon dans le rayon de ${data ? data.rayon_m : 10} m — élargissez le périmètre ou vérifiez le tracé.
            </div>`;
        return;
    }

    const rows = conduites.map(f => {
        const p = f.properties;
        const verifiable = p.pente_compatible !== null && p.pente_compatible !== undefined;
        const compatible = p.pente_compatible === true;
        const role = p.pente_role && _ROLE_RACCORD[p.pente_role] ? p.pente_role : null;
        const badge = verifiable
            ? (compatible
                ? '<span style="color:#b45309; font-weight:700;">pente compatible</span>'
                : '<span style="color:#64748b;">pente non vérifiable</span>')
            : '<span style="color:#64748b;">pente non vérifiable</span>';
        const btn = role
            ? `<button class="btn-secondary-action" style="padding:3px 8px; font-size:11px; margin-left:6px;"
                   title="${_ROLE_RACCORD[role].titre}"
                   onclick="raccorderOrphelin('${encodeURIComponent(p.id_conduite || '')}', '${role}')">
                   <i class="fa-solid fa-link"></i> ${_ROLE_RACCORD[role].lbl}
               </button>`
            : '';
        return `<div style="display:flex; align-items:center; justify-content:space-between; gap:8px;
                     padding:5px 8px; border:1px solid var(--border-color, #e2e8f0); border-radius:6px; margin-top:5px; font-size:12px;">
            <span><span class="monospace-tag">${p.id_conduite || '?'}</span>
                  ${p.id_amont ? ` · ${p.id_amont} → ${p.id_aval}` : ''}
                  ${p.distance_m != null ? ` · ${p.distance_m} m` : ''} · ${badge}</span>
            ${btn}
        </div>`;
    }).join('');

    el.innerHTML = `
        <div class="resolution-header" style="margin-top:12px;">
            <i class="fa-solid fa-link"></i> Rattachement manuel — tronçons de liaison
        </div>
        <div class="action-help-text" style="margin:4px 0 8px;">
            Crée un tronçon de liaison dans le GeoPackage entre le nœud isolé et le tronçon choisi
            (tronçons à pente incompatible déjà écartés).
        </div>
        ${rows}`;
}

/**
 * Exécute le raccordement puis recharge la qualité (le nœud ne doit plus
 * apparaître dans les orphelins après reconstruction du graphe).
 */
async function raccorderOrphelin(conduiteIdEnc, role) {
    const ctx = _orphelinCtx;
    const noeudId = ctx && ctx.noeud_id;
    if (!noeudId || !conduiteIdEnc) return;
    const conduiteId = decodeURIComponent(conduiteIdEnc);

    const roleLbl = (_ROLE_RACCORD[role] || {}).lbl || role;
    if (!confirm(`Raccorder le nœud isolé via le tronçon ${conduiteId} (${roleLbl}) ?\n\nUn tronçon de liaison sera créé dans le GeoPackage.`)) return;

    afficherLoading(true, 'Raccordement du nœud isolé...');
    try {
        const token = localStorage.getItem('swmm_access_token');
        const headers = {
            'Content-Type': 'application/json',
            ...(token ? { 'Authorization': `Bearer ${token}` } : {})
        };
        const resp = await fetch(
            `/api/v1/network/orphelins/noeud/${encodeURIComponent(noeudId)}/raccordement`,
            { method: 'POST', headers, credentials: 'include',
              body: JSON.stringify({ conduite_id: conduiteId, role }) }
        );
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);

        alert(`Raccordement effectué : ${data.message || ''}`);
        if (typeof chargerDonneesQualite === 'function') {
            chargerDonneesQualite();
        }
    } catch (err) {
        console.error('[QUALITE] Erreur raccordement orphelin:', err);
        alert(`Erreur lors du raccordement : ${err.message}`);
    } finally {
        afficherLoading(false);
    }
}

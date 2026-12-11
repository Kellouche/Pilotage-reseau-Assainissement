/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-27
 * Date de modification : 2026-12-11 (P3-38 : badge de fiabilité et détail repliable)
 * Objet : Fiabilité du modèle (garde-fou hydraulicien, agent 0) dans le bandeau
 *         du panneau « Expertise multi-agents » : badge d'état, anomalies et
 *         recommandations dans un détail repliable (ouvert si non conforme).
 * ================================================================================
 */

window._multiAgentsGardeFouBanner = function(agents) {
    const PE = window.PE;
    const gf = (agents && agents.controle_modele_hydraulique) || {};
    if (!gf.fiabilite_modele) return '';
    const etat = {
        DEGRADE: ['crit', 'Modèle dégradé — résultats non fiables'],
        A_VERIFIER: ['vigil', 'Modèle à vérifier'],
    }[gf.fiabilite_modele] || ['ok', 'Modèle conforme'];
    const anomalies = Array.isArray(gf.anomalies) ? gf.anomalies : [];
    const recos = Array.isArray(gf.recommandations) ? gf.recommandations : [];
    const niveau = s => ({ critique: 'crit', majeure: 'vigil' }[String(s || '').toLowerCase()] || '');
    const detail = (anomalies.length || recos.length) ? `
        <div class="pe-note-corps" style="padding: 8px 0 0; font-size: 0.76rem;">
            ${anomalies.map(a => `<div style="display:flex; gap:8px; margin-bottom:6px;">${PE.badge(niveau(a.severite), a.severite || 'info')}<span><b>${PE.esc(a.code || '')}</b> — ${PE.esc(a.message || '')}</span></div>`).join('')}
            ${recos.map(r => `<div style="color: var(--pe-discret);"><i class="fas fa-lightbulb pe-ico"></i>${PE.esc(r)}</div>`).join('')}
        </div>` : '';
    return `<details class="pe-fiabilite" data-fiabilite="${PE.esc(gf.fiabilite_modele)}"${etat[0] !== 'ok' ? ' open' : ''} style="max-width: 460px;">
        <summary style="cursor: pointer; list-style: none; display: flex; align-items: center; gap: 8px; justify-content: flex-end;">
            <span style="font-size: 0.7rem; color: var(--pe-discret); text-transform: uppercase; letter-spacing: .5px;">Garde-fou</span>
            ${PE.badge(etat[0], etat[1])}
            ${anomalies.length ? `<span style="font-size: 0.72rem; color: var(--pe-discret);">${anomalies.length} anomalie(s)</span>` : ''}
        </summary>
        ${detail}
    </details>`;
};

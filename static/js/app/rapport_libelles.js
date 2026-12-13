/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Outils de la note de décision imprimable (P3-42).
 *         P3-32 : ratios financiers sans valeur figée, économie/surcoût signés,
 *         effectifs du modèle SWMM simulé. P3-41 : espace de noms window.RI
 *         (échappement, formats français, tableaux, listes de définitions)
 *         — toute donnée issue de la simulation est échappée avant insertion.
 *         Chargé avant rapport_sections*.js.
 * ================================================================================
 */

(function () {
    const RI = window.RI = window.RI || {};
    RI.NC = 'n.c.';

    // Emojis et pictogrammes retirés : document sobre
    RI.sobre = s => String(s).replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B50}\u{FE0F}]/gu, '')
        .replace(/➔/g, '→').replace(/\s{2,}/g, ' ').trim();
    RI.esc = v => (v === null || v === undefined) ? '' : RI.sobre(v)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    RI.estNombre = v => v !== null && v !== undefined && v !== '' && !isNaN(Number(v)) && isFinite(Number(v));
    RI.premier = (...vals) => vals.find(v => v !== null && v !== undefined && v !== '');
    RI.nb = (v, d = 0) => RI.estNombre(v)
        ? Number(v).toLocaleString('fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d }) : RI.NC;
    RI.unite = (v, u, d = 0) => RI.estNombre(v) ? `${RI.nb(v, d)} ${u}` : RI.NC;
    RI.pct = (v, d = 1) => RI.unite(v, '%', d);
    // Montant en dinars, même format que le rapport PDF (« 1 234 567,00 DA »)
    RI.da = v => RI.estNombre(v)
        ? (typeof window.formaterCoutDZD === 'function' ? window.formaterCoutDZD(v) : `${RI.nb(v, 2)} DA`) : RI.NC;

    /** Tableau : colonnes [{libelle, droite, largeur}], lignes = tableaux de cellules HTML déjà échappées. */
    RI.tableau = function (colonnes, lignes, vide, pied) {
        const tete = colonnes.map(c => `<th${c.droite ? ' class="d"' : ''}${c.largeur ? ` style="width:${c.largeur}"` : ''}>${RI.esc(c.libelle)}</th>`).join(' ');
        const corps = lignes.length
            ? lignes.map(l => `<tr>${l.map((cel, i) => `<td${colonnes[i] && colonnes[i].droite ? ' class="d"' : ''}>${cel}</td>`).join(' ')}</tr>`).join('\n')
            : `<tr><td colspan="${colonnes.length}" class="vide">${RI.esc(vide || 'Aucun élément.')}</td></tr>`;
        return `<table><thead><tr>${tete}</tr></thead><tbody>${corps}</tbody>${pied ? `<tfoot>${pied}</tfoot>` : ''}</table>`;
    };

    /** Liste de définitions en grille : paires [libellé, valeur HTML, note optionnelle]. */
    RI.definitions = paires => `<dl class="defs">${paires.map(([l, v, n]) =>
        `<div><dt>${RI.esc(l)}</dt> <dd>${v}${n ? ` <span class="prov">${RI.esc(n)}</span>` : ''}</dd></div>`).join(' ')}</dl>`;

    /** Indicateurs clés : [libellé, valeur HTML, précision, état crit|vigil|ok]. */
    RI.indicateurs = items => `<div class="kpis">${items.map(([l, v, p, etat]) =>
        `<div class="kpi${etat ? ' ' + etat : ''}"><span>${RI.esc(l)}</span> <b>${v}</b> ${p ? `<small>${RI.esc(p)}</small>` : ''}</div>`).join(' ')}</div>`;

    RI.section = (num, titre, droite, corps) => `
        <section><h2><span>${num ? num + '. ' : ''}${RI.esc(titre)}</span>${droite ? `<small>${droite}</small>` : ''}</h2>${corps}</section>`;
    RI.note = (titre, texte) => texte ? `<div class="note"><div class="note-t">${RI.esc(titre)}</div>${RI.paragraphes(texte)}</div>` : '';
    RI.paragraphes = t => String(t).split(/\n{2,}/).map(p => `<p>${RI.esc(p).replace(/\n/g, '<br>')}</p>`).join('');
})();

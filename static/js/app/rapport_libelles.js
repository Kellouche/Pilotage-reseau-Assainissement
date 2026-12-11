/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Libellés du rapport d'expertise HTML imprimable (P3-32) : ratios
 *         financiers sans valeur figée, économie/surcoût signés, effectifs du
 *         modèle SWMM simulé. Chargé avant rapport_sections.js.
 * ================================================================================
 */

// P3-32 — libellés financiers : jamais de valeur figée en repli (les
// anciens replis imprimaient les chiffres d'une autre étude : 90 580 100 DA,
// 27,4 %, 15 000 hab, TRI 14,8 %…). Valeur absente → « n.c. ».
function _ratio(valeur, formatCout) {
    return (valeur === null || valeur === undefined) ? 'n.c.' : formatCout(valeur);
}

function _libelleEconomie(finance, formatCout) {
    const eco = finance.economie_realisee_dzd;
    if (eco === null || eco === undefined) return 'Comparaison des variantes indisponible';
    const pct = finance.economie_pourcentage;
    const txtPct = (pct === null || pct === undefined) ? '' : ` (${eco >= 0 ? '-' : '+'}${Math.abs(pct)}%)`;
    return eco >= 0
        ? `Économie scénario mixte vs tout-réseau : <b>${formatCout(eco)}${txtPct}</b>`
        : `Surcoût scénario mixte vs tout-réseau : <b>${formatCout(-eco)}${txtPct}</b>`;
}

// Effectifs du modèle SWMM réellement simulé (même règle que le PDF :
// src/domain/rapport_carte_geometrie.compter_elements_modele) ; repli meta.
function _elementsModele(simData, meta) {
    const inp = (simData && simData.inp_content) || '';
    const compte = { JUNCTIONS: 0, STORAGE: 0, DIVIDERS: 0, OUTFALLS: 0, CONDUITS: 0, PUMPS: 0, ORIFICES: 0, WEIRS: 0, OUTLETS: 0 };
    let section = null;
    for (const brute of inp.split(/\r?\n/)) {
        const ligne = brute.split(';')[0].trim();
        if (!ligne) continue;
        const m = ligne.match(/^\[([^\]]+)\]$/);
        if (m) { section = m[1].trim().toUpperCase(); continue; }
        if (section in compte) compte[section] += 1;
    }
    const regards = compte.JUNCTIONS + compte.STORAGE + compte.DIVIDERS;
    const liens = compte.CONDUITS + compte.PUMPS + compte.ORIFICES + compte.WEIRS + compte.OUTLETS;
    if (!regards && !liens) {
        return `${meta.conduits_count || 0} conduites &bull; ${meta.junctions_count || 0} regards`;
    }
    return `${liens} conduites &bull; ${regards} regards &bull; ${compte.OUTFALLS} exutoire${compte.OUTFALLS > 1 ? 's' : ''}`;
}

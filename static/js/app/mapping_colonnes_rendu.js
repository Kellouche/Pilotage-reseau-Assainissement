/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : P3-51 : rendu HTML de la fenêtre « Colonnes du réseau » sur le modèle
 *        de la fenêtre « Nouvelle simulation » (fonctions pures, sans appel
 *        réseau) : pastilles du récapitulatif, menu des couches (avec le rôle
 *        de chacune et le nombre de champs à vérifier), panneau d'une couche
 *        (un champ par ligne : colonne, état, proposition), panneau
 *        « Projection et unité ». La logique est dans mapping_colonnes.js.
 * ================================================================================
 */
(function () {
    'use strict';

    const VERT = '#34d399', AMBRE = '#fbbf24', GRIS = '#94a3b8', BLEU = '#38bdf8';

    function echapper(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function etiquette(texte, couleur) {
        return `<span class="cc-etiquette" style="color:${couleur};">${echapper(texte)}</span>`;
    }

    function _geom(c) {
        return String(c.geom || '').replace('Multi', '');
    }

    function _icone(c) {
        const g = _geom(c).toLowerCase();
        return g.indexOf('point') !== -1 ? 'fa-circle-dot' : (g.indexOf('line') !== -1 ? 'fa-grip-lines' : 'fa-table');
    }

    /** État d'un champ : { texte, couleur, aVerifier }. `choix` = colonne choisie dans la fenêtre. */
    function etatChamp(t, choix) {
        const modifie = choix !== (t.colonne || '');
        if (modifie) return { texte: choix ? 'modifié' : 'retiré', couleur: BLEU, aVerifier: false };
        if (!t.colonne) return { texte: t.choix_utilisateur ? 'non mappé (votre choix)' : 'non mappé', couleur: GRIS, aVerifier: false };
        if (t.choix_utilisateur) return { texte: 'votre choix', couleur: BLEU, aVerifier: false };
        if (t.confiance === 'haute') return { texte: 'détecté', couleur: VERT, aVerifier: false };
        if (t.confiance === 'moyenne') return { texte: 'détecté, à confirmer', couleur: AMBRE, aVerifier: false };
        return { texte: 'à vérifier : non utilisé', couleur: AMBRE, aVerifier: true };
    }

    function _compter(data, choix) {
        let reconnus = 0, total = 0, aVerifier = 0;
        (data.couches || []).forEach(c => Object.entries(c.themes || {}).forEach(([cle, t]) => {
            const ch = ((choix[c.nom] || {})[cle]);
            total += 1;
            if (ch) reconnus += 1;
            if (etatChamp(t, ch).aVerifier) aVerifier += 1;
        }));
        return { reconnus, total, aVerifier };
    }

    function aVerifierCouche(c, choix) {
        return Object.entries(c.themes || {}).filter(([cle, t]) => etatChamp(t, (choix[c.nom] || {})[cle]).aVerifier).length;
    }

    function _puce(icone, texte, classe) {
        return `<span class="simmod-puce ${classe || ''}"><i class="fas ${icone}"></i><span>${echapper(texte)}</span></span>`;
    }

    function recap(data, choix, reglages, modifiee) {
        const n = _compter(data, choix);
        let html = '';
        if (modifiee) html += _puce('fa-pen', 'Modifications non enregistrées', 'cc-puce-alerte');
        html += _puce('fa-layer-group', `Couches : ${(data.couches || []).length}`, '');
        html += _puce('fa-table-columns', `Champs mappés : ${n.reconnus} sur ${n.total}`, '');
        html += _puce('fa-triangle-exclamation', `À vérifier : ${n.aVerifier}`, n.aVerifier ? 'cc-puce-alerte' : 'cc-puce-ok');
        html += _puce('fa-globe', `Projection : ${reglages.projection || 'non définie'}`, reglages.projection ? '' : 'manquant');
        html += _puce('fa-ruler', `Unité : ${reglages.unite || 'm'}`, '');
        return html;
    }

    function _itemNav(volet, icone, libelle, sous, etat, actif) {
        return `<button type="button" class="simmod-nav-item${volet === actif ? ' actif' : ''}" role="tab"
            data-volet="${echapper(volet)}" aria-selected="${volet === actif}" aria-controls="mc-corps">
            <i class="fas ${icone}"></i><span class="simmod-nav-lib">${echapper(libelle)}${sous
                ? `<span style="display:block;font-size:0.7rem;font-weight:500;color:#64748b;">${echapper(sous)}</span>` : ''}</span>
            <span class="simmod-nav-etat ${etat.classe}">${echapper(etat.texte)}</span></button>`;
    }

    /** Couches triées : d'abord celles qui jouent un rôle (ordre des rôles), puis les autres. */
    function couchesOrdonnees(data, roles) {
        const rang = {};
        (roles || []).forEach((r, i) => { if (r.couche) rang[r.couche] = i; });
        return (data.couches || []).slice().sort((a, b) =>
            (a.nom in rang ? rang[a.nom] : 99) - (b.nom in rang ? rang[b.nom] : 99));
    }

    function roleDe(nom, roles) {
        const r = (roles || []).find(x => x.couche === nom);
        return r ? String(r.libelle || r.role).split(' (')[0] : '';
    }

    function menu(data, choix, actif, roles) {
        const couches = couchesOrdonnees(data, roles);
        let html = couches.length ? '<div class="simmod-nav-groupe">Couches</div>' : '';
        html += couches.map(c => {
            const n = aVerifierCouche(c, choix);
            const role = roleDe(c.nom, roles);
            return _itemNav(c.nom, _icone(c), role || c.nom, role ? c.nom : _geom(c),
                n ? { classe: 'alerte', texte: String(n) } : { classe: 'ok', texte: '✓' }, actif);
        }).join('');
        return html + '<div class="simmod-nav-groupe">Réglages</div>'
            + _itemNav('reglages', 'fa-globe', 'Projection et unité', '', { classe: '', texte: '' }, actif);
    }

    function panneauCouche(c, choix, roles) {
        const role = roleDe(c.nom, roles);
        const lignes = Object.entries(c.themes || {}).map(([cle, t]) => {
            const ch = (choix[c.nom] || {})[cle] || '';
            const etat = etatChamp(t, ch);
            const options = ['<option value="">(non mappé)</option>'].concat((c.colonnes || []).map(col =>
                `<option value="${echapper(col)}"${col === ch ? ' selected' : ''}>${echapper(col)}</option>`)).join('');
            const proposition = t.propose && t.propose !== ch
                ? `<button type="button" class="cc-lien mc-reprendre" data-couche="${echapper(c.nom)}" data-theme="${echapper(cle)}"
                    data-colonne="${echapper(t.propose)}" title="Reprendre la proposition automatique">proposé : ${echapper(t.propose)}</button>` : '';
            return `<tr${etat.aVerifier ? ' class="mc-a-verifier"' : ''}><td>${echapper(t.label)}${t.numerique
                    ? '<span style="display:block;font-size:0.68rem;color:#64748b;">numérique</span>' : ''}</td>
                <td><select class="mc-select" data-couche="${echapper(c.nom)}" data-theme="${echapper(cle)}"
                    aria-label="Colonne pour ${echapper(t.label)}">${options}</select></td>
                <td>${etiquette(etat.texte, etat.couleur)}</td><td>${proposition}</td></tr>`;
        }).join('');
        return `<h3 class="simmod-titre">${echapper(role ? `${role} : ${c.nom}` : c.nom)}</h3>
            <p class="simmod-sous">${echapper(_geom(c) || 'sans géométrie')} · ${(c.colonnes || []).length} colonnes.
                Indiquez quelle colonne porte chaque information. Un champ « à vérifier » n'est pas utilisé dans les calculs :
                « Enregistrer » confirme toutes les colonnes affichées.</p>
            <table class="cc-champs mc-table"><tr><th>Information</th><th>Colonne du fichier</th><th>État</th><th></th></tr>${lignes}</table>`;
    }

    function panneauReglages(data, reglages) {
        const unites = data.unites_disponibles || ['m', 'mm', 'cm'];
        const noms = { m: 'mètres (m)', mm: 'millimètres (mm)', cm: 'centimètres (cm)' };
        return `<h3 class="simmod-titre">Projection et unité</h3>
            <p class="simmod-sous">Système de coordonnées et unité des cotes et dimensions du fichier.</p>
            <div class="mc-reglage"><label for="mc-projection">Projection</label>
                <input id="mc-projection" type="text" placeholder="EPSG:32631" value="${echapper(reglages.projection)}">
                <span class="cc-note">Détectée dans le fichier : ${echapper(data.projection_detectee || 'aucune')}</span></div>
            <div class="mc-reglage"><label for="mc-unite">Unité de mesure</label>
                <select id="mc-unite">${unites.map(u => `<option value="${echapper(u)}"${u === reglages.unite ? ' selected' : ''}>${
                    echapper(noms[u] || u)}</option>`).join('')}</select></div>`;
    }

    function panneauVide() {
        return `<h3 class="simmod-titre">Aucune couche à mapper</h3>
            <p class="simmod-sous">Le fichier ne contient aucune couche de points ou de lignes avec des colonnes attributaires.
                Vérifiez d'abord quelles couches jouent les rôles de regards et de canalisations.</p>
            <button type="button" class="cc-btn mc-vers-couches"><i class="fas fa-layer-group"></i> Couches du GeoPackage</button>`;
    }

    function voletInitial(data, choix, roles) {
        const couches = couchesOrdonnees(data, roles);
        const douteuse = couches.find(c => aVerifierCouche(c, choix) > 0);
        if (douteuse) return douteuse.nom;
        return couches.length ? couches[0].nom : 'reglages';
    }

    window.MappingRendu = {
        echapper, recap, menu, panneauCouche, panneauReglages, panneauVide, voletInitial, couchesOrdonnees,
    };
})();

/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : P2-44 (M6), refonte P3-51 : rendu HTML de la fenêtre « Couches du
 *        GeoPackage » sur le modèle de la fenêtre « Nouvelle simulation »
 *        (fonctions pures, sans appel réseau) : pastilles du récapitulatif,
 *        menu des rôles avec leur état, panneau d'un rôle (cartes de choix de
 *        la couche, champs lus), panneau de contrôle (anomalies, opérations,
 *        couches du fichier). La logique est dans configuration_couches.js.
 * ================================================================================
 */
(function () {
    'use strict';

    const VERT = '#34d399', AMBRE = '#fbbf24', ROUGE = '#f87171', GRIS = '#94a3b8', BLEU = '#38bdf8';

    const STATUTS = {
        valide: ['Validée', 'ok'],
        migre_auto: ['Migrée automatiquement', 'ok'],
        a_valider: ['À valider', 'alerte'],
        incomplet: ['Incomplète', 'manquant'],
    };
    const MOTIFS = {
        migration_automatique: 'Correspondance historique certaine, reprise automatiquement.',
        signature_modifiee: "Le schéma du GPKG a changé : l'ancienne configuration n'est plus appliquée.",
        report_version: 'Configuration reportée depuis la version précédente du GPKG (schéma identique).',
        producteur_noms_fixes: 'GPKG produit par DrainPilot (noms de couches fixes).',
    };
    const CONFIANCES = {
        certaine: ['Détection certaine', VERT],
        probable: ['Détection probable, à confirmer', AMBRE],
        incertaine: ['Détection incertaine, à confirmer', AMBRE],
        manquante: ['Aucun candidat détecté', GRIS],
        utilisateur: ['Votre choix', BLEU],
        producteur: ['Producteur DrainPilot', VERT],
    };
    const OPERATIONS = { carte: 'Carte', qualite: 'Qualité', graphe: 'Graphe', simulation: 'Simulation', export: 'Export' };
    const IGNOREES = { produite: 'produite par DrainPilot', technique: 'technique', sans_geometrie: 'sans géométrie' };
    const GEOMETRIES = { point: 'points', ligne: 'lignes', polygone: 'polygones' };
    const ICONES = {
        regards: 'fa-circle-dot', canalisations: 'fa-grip-lines', rejets: 'fa-right-from-bracket',
        stations_relevage: 'fa-arrow-up-from-water-pump', ouvrages_speciaux: 'fa-gears', step: 'fa-industry',
        sous_bassins: 'fa-draw-polygon', pochoir: 'fa-vector-square',
    };

    function echapper(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function etiquette(texte, couleur) {
        return `<span class="cc-etiquette" style="color:${couleur};">${echapper(texte)}</span>`;
    }

    function _court(role) {
        return String(role.libelle || role.role).split(' (')[0];
    }

    function _parNom(inventaire) {
        const m = {};
        (inventaire || []).forEach(c => { m[c.nom] = c; });
        return m;
    }

    /** Statut affiché : une proposition non enregistrée reste « à valider ». */
    function statutAffiche(conf) {
        const s = (conf && conf.statut) || 'a_valider';
        if (conf && !conf.persistee && s === 'migre_auto') return 'a_valider';
        return s;
    }

    function nomFichier(data) {
        // Fichier stocké sous son empreinte SHA-256 : nom sans intérêt pour l'utilisateur.
        return /^[0-9a-f]{64}\.gpkg$/i.test(data.gpkg || '') ? 'GeoPackage du projet actif' : (data.gpkg || '');
    }

    /** Confiance du choix courant d'un rôle (null si aucune couche). */
    function confiance(role, choix) {
        if (!choix) return null;
        return choix === role.couche ? (role.confiance || 'utilisateur') : 'utilisateur';
    }

    /** État du rôle dans le menu : { classe, texte } au sens de simmod-nav-etat. */
    function etatRole(role, choix) {
        if (!choix) return role.obligatoire ? { classe: 'erreur', texte: 'requis' } : { classe: '', texte: '' };
        const cf = confiance(role, choix);
        if (cf === 'probable' || cf === 'incertaine') return { classe: 'alerte', texte: '!' };
        return { classe: 'ok', texte: '✓' };
    }

    /** Couches proposées pour un rôle : candidats classés, puis couches de géométrie compatible. */
    function optionsRole(role, inventaire) {
        const vus = new Set();
        const opts = [];
        const cands = ((role.detection && role.detection.candidats) || []).slice()
            .sort((a, b) => (b.score || 0) - (a.score || 0));
        cands.forEach(c => {
            if (vus.has(c.couche)) return;
            vus.add(c.couche);
            opts.push({ nom: c.couche, score: c.score || 0 });
        });
        (inventaire || []).forEach(c => {
            if (vus.has(c.nom) || c.categorie !== 'exploitable') return;
            if ((role.geometries || []).indexOf(c.genre) === -1) return;
            vus.add(c.nom);
            opts.push({ nom: c.nom, score: null });
        });
        return opts;
    }

    // ------------------------------------------------------------------
    // Récapitulatif et menu
    // ------------------------------------------------------------------

    function _puce(icone, texte, classe, id) {
        return `<span class="simmod-puce ${classe || ''}"${id ? ` id="${id}"` : ''}><i class="fas ${icone}"></i><span>${echapper(texte)}</span></span>`;
    }

    function recap(data, choix, modifiee) {
        const conf = data.configuration || {};
        const st = STATUTS[statutAffiche(conf)] || [conf.statut || 'inconnu', ''];
        const classeSt = modifiee ? 'cc-puce-alerte'
            : ({ ok: 'cc-puce-ok', alerte: 'cc-puce-alerte', manquant: 'manquant' }[st[1]] || '');
        let html = _puce('fa-circle-check', modifiee ? 'Choix non enregistrés' : st[0], classeSt, 'cc-puce-statut');
        (data.roles || []).filter(r => r.obligatoire).forEach(r => {
            const c = choix[r.role] || '';
            html += _puce(ICONES[r.role] || 'fa-layer-group', `${_court(r)} : ${c || 'à choisir'}`, c ? '' : 'manquant');
        });
        const optionnels = (data.roles || []).filter(r => !r.obligatoire);
        const nbOpt = optionnels.filter(r => choix[r.role]).length;
        html += _puce('fa-layer-group', `Optionnels : ${nbOpt} sur ${optionnels.length}`, '');
        const ops = Object.entries((data.validation || {}).operations || {});
        if (ops.length && !modifiee) {
            const ok = ops.filter(([, v]) => v).length;
            html += _puce('fa-gauge-high', `Opérations possibles : ${ok} sur ${ops.length}`,
                ok === ops.length ? 'cc-puce-ok' : 'cc-puce-alerte');
        }
        return html;
    }

    function _itemNav(volet, icone, libelle, etat, actif, discret) {
        return `<button type="button" class="simmod-nav-item${volet === actif ? ' actif' : ''}${discret ? ' inactif' : ''}"
            role="tab" data-volet="${echapper(volet)}" aria-selected="${volet === actif}" aria-controls="cc-contenu">
            <i class="fas ${icone}"></i><span class="simmod-nav-lib">${echapper(libelle)}</span>
            <span class="simmod-nav-etat ${etat.classe}">${echapper(etat.texte)}</span></button>`;
    }

    function etatControle(data, modifiee) {
        const v = data.validation || {};
        if (modifiee) return { classe: 'alerte', texte: '!' };
        if ((v.anomalies || []).length) return { classe: 'erreur', texte: String(v.anomalies.length) };
        if ((v.avertissements || []).length) return { classe: 'alerte', texte: String(v.avertissements.length) };
        return { classe: 'ok', texte: '✓' };
    }

    function menu(data, choix, actif, modifiee) {
        const roles = data.roles || [];
        const groupe = (titre, liste) => (liste.length ? `<div class="simmod-nav-groupe">${titre}</div>` : '')
            + liste.map(r => _itemNav(r.role, ICONES[r.role] || 'fa-layer-group', _court(r),
                etatRole(r, choix[r.role] || ''), actif, !r.obligatoire && !choix[r.role])).join('');
        return groupe('Obligatoire', roles.filter(r => r.obligatoire))
            + groupe('Optionnel', roles.filter(r => !r.obligatoire))
            + '<div class="simmod-nav-groupe">Contrôle</div>'
            + _itemNav('controle', 'fa-clipboard-check', 'Vérification', etatControle(data, modifiee), actif, false);
    }

    // ------------------------------------------------------------------
    // Panneau d'un rôle
    // ------------------------------------------------------------------

    function _meta(inv) {
        if (!inv) return '';
        return [inv.geometrie, `${inv.nb_entites == null ? '?' : inv.nb_entites} entités`, inv.crs || 'CRS absent']
            .filter(Boolean).map(echapper).join(' · ');
    }

    function _carte(nom, libelle, meta, score, propose, coche) {
        let droite = '';
        if (score != null) {
            const pc = Math.round(score * 100);
            const coul = score >= 0.8 ? VERT : (score >= 0.5 ? AMBRE : GRIS);
            droite = `<span class="cc-score">${propose ? '<span class="cc-propose">Proposée</span> · ' : ''}score ${pc} %
                <span class="cc-score-barre" style="display:block;"><span style="width:${pc}%;background:${coul};"></span></span></span>`;
        } else if (nom) {
            droite = '<span class="cc-score">géométrie compatible</span>';
        }
        return `<button type="button" class="cc-carte" role="radio" aria-checked="${coche}" data-couche="${echapper(nom)}">
            <span class="cc-radio"></span>
            <span class="cc-carte-texte"><span class="cc-carte-nom" style="display:block;">${echapper(libelle)}</span>
                ${meta ? `<span class="cc-carte-meta" style="display:block;">${meta}</span>` : ''}</span>${droite}</button>`;
    }

    function _champs(role, choix) {
        if (!choix) return '';
        const html = '<div class="cc-section">Champs lus dans cette couche</div>';
        if (choix !== role.couche) {
            return html + '<p class="cc-note">Les champs seront analysés quand vous aurez enregistré ce choix.</p>';
        }
        const themes = Object.entries(role.champs || {});
        if (!themes.length) return html + '<p class="cc-note">Aucun champ attendu pour ce rôle.</p>';
        return html + '<table class="cc-champs">' + themes.map(([theme, e]) => {
            const etat = !e.reconnu ? etiquette('non reconnu', ROUGE)
                : (e.pris_en_charge_moteur ? etiquette('pris en charge par le moteur', VERT)
                    : etiquette('reconnu, pas encore pris en charge', AMBRE));
            return `<tr><td>${echapper(theme)}</td><td>${echapper(e.colonne || '(aucune)')}</td><td>${etat}</td></tr>`;
        }).join('') + `</table><button type="button" class="cc-lien cc-mapping-colonnes">
            <i class="fas fa-table-columns"></i> Corriger dans le mapping des colonnes</button>`;
    }

    function panneauRole(role, inventaire, choix) {
        const parNom = _parNom(inventaire);
        const geos = (role.geometries || []).map(g => GEOMETRIES[g] || g).join(' ou ');
        const cf = CONFIANCES[confiance(role, choix)] || (choix ? null : CONFIANCES[(role.detection || {}).niveau]);
        const propose = (role.detection || {}).couche;
        const cartes = optionsRole(role, inventaire).map(o => _carte(o.nom, o.nom, _meta(parNom[o.nom]),
            o.score, o.nom === propose, o.nom === choix)).join('')
            + _carte('', role.obligatoire ? 'Aucune couche (rôle obligatoire)' : 'Aucune couche',
                role.obligatoire ? 'Le contrôle refusera la validation.' : 'Ce rôle restera vide.', null, false, !choix);
        return `<div class="cc-entete-volet"><div>
                <h3 class="simmod-titre">${echapper(role.libelle)}</h3>
                <p class="simmod-sous">Choisissez la couche du GeoPackage qui joue ce rôle. Géométrie attendue : ${echapper(geos)}.</p>
            </div><div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;">
                ${role.obligatoire ? etiquette('obligatoire', ROUGE) : etiquette('optionnel', GRIS)}
                ${cf ? etiquette(cf[0], cf[1]) : ''}</div></div>
            <div class="cc-section">Couches candidates</div>
            <div class="cc-cartes" role="radiogroup" aria-label="Couche pour ${echapper(role.libelle)}"
                data-role="${echapper(role.role)}">${cartes}</div>
            ${_champs(role, choix)}`;
    }

    // ------------------------------------------------------------------
    // Panneau de contrôle
    // ------------------------------------------------------------------

    function _constats(liste, icone, couleur) {
        return liste.map(a => `<li style="border-left:3px solid ${couleur};">
            <i class="fas ${icone}" style="color:${couleur};margin-top:3px;"></i><span>${echapper(a.message)}</span></li>`).join('');
    }

    function _tableCouches(data, choix) {
        const roleDe = {};
        (data.roles || []).forEach(r => { if (choix[r.role]) roleDe[choix[r.role]] = _court(r); });
        const lignes = (data.inventaire || []).map(c => {
            const usage = c.categorie !== 'exploitable'
                ? `<span style="color:${GRIS};">ignorée (${echapper(IGNOREES[c.categorie] || c.categorie)})</span>`
                : (roleDe[c.nom] ? `<span style="color:${BLEU};">${echapper(roleDe[c.nom])}</span>`
                    : `<span style="color:${GRIS};">non affectée</span>`);
            return `<tr><td>${echapper(c.nom)}</td><td>${echapper(c.geometrie || '?')}</td>
                <td>${c.nb_entites == null ? '?' : echapper(c.nb_entites)}</td><td>${usage}</td></tr>`;
        }).join('');
        if (!lignes) return '';
        return `<div class="cc-section">Couches du fichier</div><table class="cc-liste-couches">
            <tr><th>Couche</th><th>Géométrie</th><th>Entités</th><th>Usage</th></tr>${lignes}</table>`;
    }

    function panneauControle(data, choix, modifiee) {
        const conf = data.configuration || {};
        const v = data.validation || {};
        let html = `<h3 class="simmod-titre">Vérification</h3>
            <p class="simmod-sous">${echapper(nomFichier(data))}${conf.motif && MOTIFS[conf.motif] ? ' · ' + echapper(MOTIFS[conf.motif]) : ''}</p>`;
        if (modifiee) {
            html += `<ul class="cc-constats">${_constats([{ message: 'Choix modifiés : enregistrez ou validez pour recalculer le contrôle.' }], 'fa-pen', AMBRE)}</ul>`;
        } else {
            const anomalies = v.anomalies || [], avert = v.avertissements || [];
            html += '<div class="cc-section">Constats</div><ul class="cc-constats">'
                + (anomalies.length || avert.length
                    ? _constats(anomalies, 'fa-circle-xmark', ROUGE) + _constats(avert, 'fa-triangle-exclamation', AMBRE)
                    : _constats([{ message: 'Aucune anomalie détectée.' }], 'fa-circle-check', VERT)) + '</ul>';
            const ops = Object.entries(v.operations || {});
            if (ops.length) {
                html += '<div class="cc-section">Opérations possibles</div><div class="cc-operations">'
                    + ops.map(([op, ok]) => etiquette((ok ? '✓ ' : '✕ ') + (OPERATIONS[op] || op), ok ? VERT : ROUGE)).join('')
                    + '</div>';
            }
        }
        const excl = (data.exclusions_proposees || {}).canalisations;
        if (excl) {
            html += `<p class="cc-note">Conduites désaffectées repérées : colonne « ${echapper(excl.colonne)} »
                (${echapper(excl.nb_entites)} sur ${echapper(excl.nb_total)}). Information seulement : les calculs ne les excluent pas encore.</p>`;
        }
        if (conf.valide_le) html += `<p class="cc-note">Validée le ${echapper(String(conf.valide_le).replace('T', ' '))}.</p>`;
        return html + _tableCouches(data, choix);
    }

    /** Premier volet à montrer : rôle obligatoire vide, puis rôle à confirmer, sinon le premier. */
    function voletInitial(data, choix) {
        const roles = data.roles || [];
        const vide = roles.find(r => r.obligatoire && !choix[r.role]);
        if (vide) return vide.role;
        const douteux = roles.find(r => etatRole(r, choix[r.role] || '').classe === 'alerte');
        if (douteux) return douteux.role;
        return roles.length ? roles[0].role : 'controle';
    }

    window.CouchesRendu = {
        echapper, statutAffiche, optionsRole, nomFichier, etatRole,
        recap, menu, panneauRole, panneauControle, voletInitial, STATUTS,
    };
})();

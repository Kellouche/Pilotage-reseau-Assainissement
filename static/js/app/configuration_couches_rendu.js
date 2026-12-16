/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : P2-44 (M6) : rendu HTML de la fenêtre « Configuration des couches
 *        GPKG » (fonctions pures, sans appel réseau). En-tête (statut,
 *        provenance), une ligne par rôle (couche choisie, confiance,
 *        géométrie, entités, CRS, champs en lecture seule), blocs des couches
 *        non affectées et ignorées, pied de validation. La logique (API,
 *        actions, signalement) est dans configuration_couches.js.
 * ================================================================================
 */
(function () {
    'use strict';

    const VERT = '#34d399', AMBRE = '#fbbf24', ROUGE = '#f87171', GRIS = '#94a3b8', BLEU = '#38bdf8';

    const STATUTS = {
        valide: ['Validée', VERT],
        migre_auto: ['Migrée automatiquement', VERT],
        a_valider: ['À valider', AMBRE],
        incomplet: ['Incomplète', ROUGE],
    };
    const MOTIFS = {
        migration_automatique: 'Correspondance historique certaine, reprise automatiquement.',
        signature_modifiee: "Le schéma du GPKG a changé : l'ancienne configuration n'est plus appliquée.",
        report_version: 'Configuration reportée depuis la version précédente du GPKG (schéma identique).',
        producteur_noms_fixes: 'GPKG produit par DrainPilot (noms de couches fixes).',
    };
    const CONFIANCES = {
        certaine: ['détection certaine', VERT],
        probable: ['détection probable, à confirmer', AMBRE],
        incertaine: ['détection incertaine, à confirmer', AMBRE],
        manquante: ['aucun candidat', ROUGE],
        utilisateur: ['choix utilisateur', BLEU],
        producteur: ['producteur DrainPilot', VERT],
    };
    const OPERATIONS = { simulation: 'Simulation', qualite: 'Qualité', graphe: 'Graphe', export: 'Export', carte: 'Carte' };
    const IGNOREES = { produite: 'produite par DrainPilot', technique: 'technique', sans_geometrie: 'sans géométrie' };

    function echapper(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function badge(texte, couleur) {
        return `<span style="font-size:0.66rem;padding:1px 7px;border-radius:8px;border:1px solid ${couleur}55;color:${couleur};white-space:nowrap;">${echapper(texte)}</span>`;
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

    function entete(data) {
        const conf = data.configuration || {};
        const st = STATUTS[statutAffiche(conf)] || [conf.statut || 'inconnu', GRIS];
        // Fichier stocké sous son empreinte SHA-256 : nom sans intérêt pour l'utilisateur.
        const nom = /^[0-9a-f]{64}\.gpkg$/i.test(data.gpkg || '') ? 'GeoPackage du projet actif' : (data.gpkg || '');
        let html = `<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:10px;">
            <span style="font-size:0.8rem;color:#e2e8f0;font-weight:700;">${echapper(nom)}</span>
            ${badge(st[0], st[1])}
            ${conf.persistee ? '' : badge('proposition non enregistrée', GRIS)}
        </div>`;
        const lignes = [];
        if (conf.motif && MOTIFS[conf.motif]) lignes.push(MOTIFS[conf.motif]);
        if (conf.valide_le) lignes.push(`Validée le ${echapper(String(conf.valide_le).replace('T', ' '))}.`);
        if (conf.migre_le) lignes.push(`Migrée le ${echapper(String(conf.migre_le).replace('T', ' '))}.`);
        if (lignes.length) {
            html += `<div style="font-size:0.74rem;color:${GRIS};margin-bottom:10px;">${lignes.map(echapper).join('<br>')}</div>`;
        }
        return html;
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
            opts.push({ nom: c.couche, libelle: `${c.couche} (candidat, score ${Math.round((c.score || 0) * 100)} %)` });
        });
        (inventaire || []).forEach(c => {
            if (vus.has(c.nom) || c.categorie !== 'exploitable') return;
            if ((role.geometries || []).indexOf(c.genre) === -1) return;
            vus.add(c.nom);
            opts.push({ nom: c.nom, libelle: c.nom });
        });
        return opts;
    }

    function _champs(role, choix) {
        if (!choix) return '';
        if (choix !== role.couche) {
            return `<div style="font-size:0.72rem;color:${GRIS};padding:6px 0;">Champs analysés après l'enregistrement de ce choix.</div>`;
        }
        const themes = Object.entries(role.champs || {});
        if (!themes.length) return '';
        const lignes = themes.map(([theme, e]) => {
            const etat = !e.reconnu ? badge('non reconnu', ROUGE)
                : (e.pris_en_charge_moteur ? badge('pris en charge par le moteur', VERT)
                    : badge('reconnu, pas encore pris en charge par le moteur', AMBRE));
            return `<tr><td style="padding:2px 8px 2px 0;color:#cbd5e1;">${echapper(theme)}</td>
                <td style="padding:2px 8px;color:#f8fafc;">${echapper(e.colonne || '(aucune)')}</td><td>${etat}</td></tr>`;
        }).join('');
        return `<details style="margin-top:6px;"><summary style="cursor:pointer;font-size:0.74rem;color:${BLEU};">Champs (lecture seule)</summary>
            <table style="font-size:0.72rem;margin:6px 0;border-collapse:collapse;">${lignes}</table>
            <button type="button" class="cc-mapping-colonnes" style="background:transparent;border:1px solid rgba(56,189,248,0.4);color:#7dd3fc;border-radius:6px;padding:3px 9px;font-size:0.72rem;cursor:pointer;">
                <i class="fas fa-table-columns"></i> Corriger dans le mapping des colonnes</button>
        </details>`;
    }

    function ligneRole(role, inventaire, choix) {
        const parNom = _parNom(inventaire);
        const options = ['<option value="">(aucune)</option>'].concat(optionsRole(role, inventaire).map(o =>
            `<option value="${echapper(o.nom)}"${o.nom === choix ? ' selected' : ''}>${echapper(o.libelle)}</option>`));
        const inv = choix ? parNom[choix] : null;
        const conf = choix && choix === role.couche ? role.confiance : (choix ? 'utilisateur' : null);
        const niveau = role.detection && role.detection.niveau;
        let cf = CONFIANCES[conf] || (choix ? null : (CONFIANCES[niveau] || null));
        if (!choix && niveau === 'manquante' && !role.obligatoire) cf = ['aucune couche détectée', GRIS];
        const infos = inv ? [inv.geometrie, `${inv.nb_entites == null ? '?' : inv.nb_entites} entités`, inv.crs || 'CRS absent']
            .filter(Boolean).map(echapper).join(' · ') : '';
        const bordure = role.obligatoire && !choix ? 'rgba(248,113,113,0.5)' : 'rgba(255,255,255,0.1)';
        return `<div class="cc-role" data-role="${echapper(role.role)}" style="border:1px solid ${bordure};border-radius:8px;padding:9px 11px;margin-bottom:8px;">
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">
                <span style="flex:1;min-width:190px;font-size:0.8rem;color:#e2e8f0;font-weight:700;">${echapper(role.libelle)}
                    ${role.obligatoire ? badge('obligatoire', ROUGE) : ''}</span>
                <select class="cc-select" data-role="${echapper(role.role)}" aria-label="Couche pour ${echapper(role.libelle)}"
                    style="background:#0f172a;border:1px solid rgba(255,255,255,0.16);border-radius:6px;color:#f8fafc;padding:5px 8px;font-size:0.76rem;min-width:240px;max-width:100%;">
                    ${options.join('')}</select>
                ${cf ? badge(cf[0], cf[1]) : ''}
            </div>
            ${infos ? `<div style="font-size:0.7rem;color:${GRIS};margin-top:4px;">${infos}</div>` : ''}
            ${_champs(role, choix)}
        </div>`;
    }

    function _bloc(titre, couches, note) {
        if (!couches.length) return '';
        const lignes = couches.map(c => `<li>${echapper(c.nom)} <span style="color:${GRIS};">(${echapper(note(c))})</span></li>`).join('');
        return `<details style="margin-top:8px;"><summary style="cursor:pointer;font-size:0.76rem;color:#cbd5e1;">${echapper(titre)} (${couches.length})</summary>
            <ul style="font-size:0.72rem;color:#e2e8f0;margin:6px 0 0 18px;padding:0;">${lignes}</ul></details>`;
    }

    function blocsCouches(inventaire, choisies) {
        const prises = new Set(Object.values(choisies || {}).filter(Boolean));
        const libres = (inventaire || []).filter(c => c.categorie === 'exploitable' && !prises.has(c.nom));
        const ignorees = (inventaire || []).filter(c => c.categorie !== 'exploitable');
        return _bloc('Couches non affectées', libres, c => `${c.geometrie || '?'}, ${c.nb_entites == null ? '?' : c.nb_entites} entités`)
            + _bloc('Couches ignorées', ignorees, c => IGNOREES[c.categorie] || c.categorie);
    }

    function _liste(constats, couleur) {
        return constats.map(a => `<li style="color:${couleur};">${echapper(a.message)}</li>`).join('');
    }

    function piedValidation(data, modifiee) {
        const v = data.validation || {};
        let html = '<div style="margin-top:12px;border-top:1px solid rgba(255,255,255,0.1);padding-top:10px;">';
        if (modifiee) {
            html += `<div style="font-size:0.74rem;color:${AMBRE};margin-bottom:6px;">Choix modifiés : enregistrez pour recalculer le contrôle.</div>`;
        }
        const anomalies = v.anomalies || [], avert = v.avertissements || [];
        if (anomalies.length || avert.length) {
            html += `<ul style="font-size:0.74rem;margin:0 0 8px 18px;padding:0;">${_liste(anomalies, ROUGE)}${_liste(avert, AMBRE)}</ul>`;
        } else if (!modifiee) {
            html += `<div style="font-size:0.74rem;color:${VERT};margin-bottom:6px;">Aucune anomalie détectée.</div>`;
        }
        const ops = Object.entries(v.operations || {});
        if (ops.length && !modifiee) {
            html += '<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:0.72rem;color:#cbd5e1;">Opérations possibles : '
                + ops.map(([op, ok]) => badge(OPERATIONS[op] || op, ok ? VERT : ROUGE)).join(' ') + '</div>';
        }
        const excl = (data.exclusions_proposees || {}).canalisations;
        if (excl) {
            html += `<div style="font-size:0.72rem;color:${GRIS};margin-top:8px;">Conduites désaffectées repérées : colonne
                « ${echapper(excl.colonne)} » (${echapper(excl.nb_entites)} sur ${echapper(excl.nb_total)}). Information seulement :
                les calculs ne les excluent pas encore.</div>`;
        }
        return html + '</div>';
    }

    /** Corps complet de la fenêtre. */
    function corps(data, choix, modifiee) {
        const roles = (data.roles || []).slice().sort((a, b) => (b.obligatoire ? 1 : 0) - (a.obligatoire ? 1 : 0));
        return entete(data)
            + roles.map(r => ligneRole(r, data.inventaire, choix[r.role] || '')).join('')
            + blocsCouches(data.inventaire, choix)
            + piedValidation(data, modifiee);
    }

    window.CouchesRendu = { corps, echapper, statutAffiche, optionsRole };
})();

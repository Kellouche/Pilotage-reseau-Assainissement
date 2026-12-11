/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Boîte à outils du panneau « Expertise multi-agents » (P3-38) :
 *         formats français, échappement HTML, indicateurs, badges d'état,
 *         notes repliables, et tableaux exploitables — tri par colonne,
 *         recherche, totaux, export CSV (séparateur « ; »), localisation
 *         d'un regard ou d'un tronçon sur la carte avec retour au panneau.
 * ================================================================================
 */

(function () {
    const PE = window.PE = window.PE || {};
    PE._tables = {};
    PE.NC = 'n.c.';

    PE.esc = function (v) {
        return String(v === null || v === undefined ? '' : v)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    };
    PE.estNombre = v => v !== null && v !== undefined && v !== '' && !isNaN(Number(v)) && isFinite(Number(v));
    PE.nb = function (v, d = 0) {
        if (!PE.estNombre(v)) return PE.NC;
        return Number(v).toLocaleString('fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d });
    };
    PE.da = v => PE.estNombre(v) ? `${PE.nb(Math.round(Number(v)))} DA` : PE.NC;
    PE.pct = (v, d = 1) => PE.estNombre(v) ? `${PE.nb(v, d)} %` : PE.NC;
    PE.premier = (...vals) => vals.find(v => v !== undefined && v !== null && v !== '');
    PE.idPropre = v => { const s = String(v === null || v === undefined ? '' : v).trim(); return s.endsWith('.0') ? s.slice(0, -2) : s; };

    PE.badge = (niveau, texte) => `<span class="pe-badge${niveau ? ' pe-badge--' + niveau : ''}">${PE.esc(texte)}</span>`;
    PE.point = niveau => `<span class="pe-point${niveau ? ' pe-point--' + niveau : ''}"></span>`;

    PE.kpi = function (libelle, valeur, unite, detail, niveau) {
        return `<div class="pe-kpi${niveau ? ' pe-kpi--' + niveau : ''}">
            <div class="pe-kpi-libelle">${PE.esc(libelle)}</div>
            <div class="pe-kpi-valeur" title="${PE.esc(valeur)}${unite ? ' ' + PE.esc(unite) : ''}">${PE.esc(valeur)}${unite && valeur !== PE.NC ? `<small>${PE.esc(unite)}</small>` : ''}</div>
            ${detail ? `<div class="pe-kpi-detail">${PE.esc(detail)}</div>` : ''}
        </div>`;
    };
    PE.kpis = items => `<div class="pe-kpis">${items.join('')}</div>`;

    // Texte d'agent : paragraphes conservés, aucun HTML interprété.
    PE.paragraphes = function (texte) {
        if (!texte) return '';
        return String(texte).split(/\n+/).map(p => p.trim()).filter(Boolean)
            .map(p => `<p>${PE.esc(p)}</p>`).join('');
    };
    PE.note = function (titre, texte, ouverte) {
        if (!texte) return '';
        return `<details class="pe-note"${ouverte ? ' open' : ''}>
            <summary><span><i class="fas fa-file-lines me-2" style="color: var(--pe-discret);"></i>${PE.esc(titre)}</span></summary>
            <div class="pe-note-corps">${PE.paragraphes(texte)}</div>
        </details>`;
    };
    PE.bloc = (titre, contenu, outils) => `<section class="pe-bloc">
        <div class="pe-bloc-tete"><h4>${titre}</h4>${outils ? `<div class="pe-outils">${outils}</div>` : ''}</div>
        ${contenu}
    </section>`;
    PE.section = (id, titre, sousTitre, contenu) => `
        <div id="pane-agent-${id}" class="agent-tab-pane pe-section" style="display: none;">
            <header class="pe-section-tete"><h3>${PE.esc(titre)}</h3>${sousTitre ? `<p>${PE.esc(sousTitre)}</p>` : ''}</header>
            ${contenu}
        </div>`;
    PE.definitions = paires => `<dl class="pe-definitions">${paires.map(([k, v, prov]) =>
        `<div><dt>${PE.esc(k)}</dt><dd>${PE.esc(v)}${prov ? `<span class="pe-provenance">(${PE.esc(prov)})</span>` : ''}</dd></div>`).join('')}</dl>`;

    // ── Tableaux exploitables ────────────────────────────────────────────
    // colonnes : { cle, libelle, type: texte|nombre|montant|pct|regard|troncon|html,
    //              decimales, somme, long, valeur: fn(ligne), rendu: fn(ligne) }
    function brute(col, ligne) {
        return col.valeur ? col.valeur(ligne) : ligne[col.cle];
    }
    function cellule(col, ligne) {
        if (col.rendu) return col.rendu(ligne);   // affichage enrichi, valeur brute conservée pour tri/export
        const v = brute(col, ligne);
        switch (col.type) {
            case 'nombre': return PE.nb(v, col.decimales || 0);
            case 'montant': return PE.da(v);
            case 'pct': return PE.pct(v, col.decimales === undefined ? 1 : col.decimales);
            case 'regard': case 'troncon': {
                const id = PE.idPropre(v);
                if (!id) return PE.NC;
                return `<button type="button" class="pe-lien" title="Localiser sur la carte" onclick="PE.localiser('${col.type === 'regard' ? 'regard' : 'conduite'}', '${id.replace(/[^\w.:-]/g, '')}')">${PE.esc(id)}<i class="fas fa-location-crosshairs"></i></button>`;
            }
            case 'html': return v === null || v === undefined ? '' : v;
            default: return (v === null || v === undefined || v === '') ? '—' : PE.esc(v);
        }
    }
    const numerique = col => ['nombre', 'montant', 'pct'].includes(col.type);
    function texteRecherche(colonnes, ligne) {
        return colonnes.map(c => { const v = brute(c, ligne); return v === null || v === undefined ? '' : String(v).replace(/<[^>]+>/g, ' '); })
            .join(' ').toLowerCase();
    }

    PE.tableau = function (o) {
        const lignes = Array.isArray(o.lignes) ? o.lignes : [];
        if (!lignes.length) {
            return PE.bloc(PE.esc(o.titre), `<div class="pe-vide">${PE.esc(o.vide || 'Aucun élément.')}</div>`);
        }
        PE._tables[o.id] = { colonnes: o.colonnes, lignes, tri: null, filtre: '', titre: o.titre, classe: o.classe || '' };
        const compte = o.total && o.total > lignes.length ? `${lignes.length} affichés sur ${PE.nb(o.total)}` : `${lignes.length}`;
        const outils = [
            o.filtres ? `<span class="pe-filtres">${o.filtres.map(f => `<button type="button" class="pe-btn pe-btn--mini" data-filtre="${PE.esc(f)}" onclick="PE.filtrerRapide('${o.id}', this)">${PE.esc(f)}</button>`).join('')}</span>` : '',
            o.recherche === false ? '' : `<input type="search" class="pe-recherche" placeholder="Rechercher…" aria-label="Rechercher dans ${PE.esc(o.titre)}" oninput="PE.filtrer('${o.id}', this.value)">`,
            `<button type="button" class="pe-btn pe-btn--mini" title="Exporter au format CSV (Excel)" onclick="PE.exporterCsv('${o.id}')"><i class="fas fa-file-csv"></i> CSV</button>`,
        ].join('');
        const tri = o.tri !== false;
        const tete = o.colonnes.map((c, i) => `<th${numerique(c) ? ' class="pe-num"' : ''}${tri ? ` data-tri="${i}" onclick="PE.trier('${o.id}', ${i})"` : ''}${c.attrs ? ' ' + c.attrs : ''}>${PE.esc(c.libelle)}<span class="pe-fleche"></span></th>`).join('');
        const sommes = o.colonnes.some(c => c.somme);
        const pied = sommes ? `<tfoot><tr>${o.colonnes.map((c, i) => {
            if (!c.somme) return `<td>${i === 0 ? 'Total' : ''}</td>`;
            const s = lignes.reduce((acc, l) => acc + (PE.estNombre(brute(c, l)) ? Number(brute(c, l)) : 0), 0);
            return `<td class="pe-num">${c.type === 'montant' ? PE.da(s) : PE.nb(s, c.decimales || 0)}</td>`;
        }).join('')}</tr></tfoot>` : '';
        return PE.bloc(`${PE.esc(o.titre)}<span class="pe-compte" id="pe-compte-${o.id}">${compte}</span>`,
            `${o.avant || ''}<div class="pe-table-cadre"><table class="pe-table ${o.classe || ''}" data-pe-table="${o.id}">
                <thead><tr>${tete}</tr></thead><tbody>${corps(o.id)}</tbody>${pied}</table></div>`,
            outils);
    };

    function corps(id) {
        const t = PE._tables[id];
        let lignes = t.lignes.slice();
        if (t.filtre) {
            const f = t.filtre.toLowerCase();
            lignes = lignes.filter(l => texteRecherche(t.colonnes, l).includes(f));
        }
        if (t.tri) {
            const c = t.colonnes[t.tri.col];
            lignes.sort((a, b) => {
                const va = brute(c, a), vb = brute(c, b);
                const na = PE.estNombre(va), nbb = PE.estNombre(vb);
                const r = (na && nbb) ? Number(va) - Number(vb)
                    : String(va === undefined || va === null ? '' : va).localeCompare(String(vb === undefined || vb === null ? '' : vb), 'fr', { numeric: true });
                return t.tri.asc ? r : -r;
            });
        }
        t.visibles = lignes;
        if (!lignes.length) return `<tr><td colspan="${t.colonnes.length}" class="pe-vide">Aucun résultat pour ce filtre.</td></tr>`;
        return lignes.map(l => `<tr>${t.colonnes.map(c => `<td class="${numerique(c) ? 'pe-num' : ''}${c.long ? ' pe-texte-long' : ''}${c.classeCellule ? ' ' + c.classeCellule(l) : ''}">${cellule(c, l)}</td>`).join('')}</tr>`).join('');
    }
    function rafraichir(id) {
        const table = document.querySelector(`[data-pe-table="${id}"]`);
        if (!table) return;
        table.querySelector('tbody').innerHTML = corps(id);
        const t = PE._tables[id];
        table.querySelectorAll('thead th').forEach((th, i) => {
            const f = th.querySelector('.pe-fleche');
            if (f) f.textContent = (t.tri && t.tri.col === i) ? (t.tri.asc ? '▲' : '▼') : '';
        });
        const cpt = document.getElementById(`pe-compte-${id}`);
        if (cpt) cpt.textContent = t.filtre ? `${t.visibles.length} / ${t.lignes.length}` : `${t.lignes.length}`;
    }
    PE.trier = function (id, col) {
        const t = PE._tables[id];
        if (!t) return;
        t.tri = (t.tri && t.tri.col === col) ? { col, asc: !t.tri.asc } : { col, asc: !numerique(t.colonnes[col]) };
        rafraichir(id);
    };
    PE.filtrer = function (id, texte) {
        const t = PE._tables[id];
        if (!t) return;
        t.filtre = String(texte || '').trim();
        rafraichir(id);
    };
    PE.filtrerRapide = function (id, bouton) {
        const bloc = bouton.closest('.pe-bloc');
        const actif = bouton.classList.contains('actif');
        bloc.querySelectorAll('.pe-filtres .pe-btn').forEach(b => b.classList.remove('actif'));
        const saisie = bloc.querySelector('.pe-recherche');
        const valeur = actif ? '' : bouton.getAttribute('data-filtre');
        if (!actif) bouton.classList.add('actif');
        if (saisie) saisie.value = valeur;
        PE.filtrer(id, valeur);
    };

    PE.exporterCsv = function (id) {
        const t = PE._tables[id];
        if (!t) return;
        const champ = v => {
            const s = String(v === null || v === undefined ? '' : v).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
            return /[;"\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
        };
        const valeurCsv = (c, l) => {
            const v = brute(c, l);
            if (numerique(c) && PE.estNombre(v)) return String(Number(v)).replace('.', ',');
            return v;
        };
        const lignes = (t.visibles || t.lignes);
        const csv = [t.colonnes.map(c => champ(c.libelle)).join(';')]
            .concat(lignes.map(l => t.colonnes.map(c => champ(valeurCsv(c, l))).join(';'))).join('\r\n');
        const bassin = (PE.contexte && PE.contexte.bassin) ? String(PE.contexte.bassin).replace(/[^\w-]+/g, '_') : 'bassin';
        const lien = document.createElement('a');
        lien.href = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' }));
        lien.download = `drainpilot_${id}_${bassin}.csv`;
        document.body.appendChild(lien);
        lien.click();
        setTimeout(() => { URL.revokeObjectURL(lien.href); lien.remove(); }, 500);
    };

    // ── Localisation sur la carte, avec retour au panneau ───────────────
    PE.rouvrir = function () {
        const m = document.getElementById('modal-interpretation');
        if (m) m.style.display = 'flex';
        const toast = document.getElementById('toast-retour-modal-resultats');
        if (toast) toast.style.display = 'none';
    };
    // Les agents nomment les tronçons comme SWMM (« C_24 ») ; la carte porte
    // l'identifiant SIG. Appariement par nom puis par regards d'extrémité.
    PE._identifiantCarteConduite = function (id) {
        const sim = window._dernierResultatSimulation || {};
        const r = (sim.conduit_results || (sim.kpis || {}).conduit_results || {})[id] || {};
        const ep = ((sim.meta || {}).conduit_endpoints || {})[id] || {};
        const u = PE.idPropre(r.u_node || ep.u), d = PE.idPropre(r.d_node || ep.d);
        const noms = new Set([String(id), String(id).replace(/^C_/i, '')]);
        const groupes = window.couches || (typeof couches !== 'undefined' ? couches : {});   // eslint-disable-line no-undef
        const essais = [
            [groupes.res_conduites, p => p.link_id || p.ID || p.id || p.Name],
            [groupes.conduites, p => p.ID || p.id || p.Name || p.link_id],
        ];
        for (const [groupe, cle] of essais) {
            if (!groupe || !groupe.eachLayer) continue;
            let trouve = null;
            groupe.eachLayer(l => {
                if (trouve) return;
                const p = (l.feature && l.feature.properties) || {};
                const pid = String(cle(p) || '').trim();
                const pu = PE.idPropre(p.ID_AMONT || p.id_amont || p.AMONT || p.amont || p.NODE1 || p.node1);
                const pd = PE.idPropre(p.ID_AVAL || p.id_aval || p.AVAL || p.aval || p.NODE2 || p.node2);
                if (pid && (noms.has(pid) || (u && d && ((pu === u && pd === d) || (pu === d && pd === u))))) trouve = pid;
            });
            if (trouve) return trouve;
        }
        return null;
    };
    PE.localiser = function (type, id) {
        if (typeof window.localiserElementSurCarte !== 'function') return;
        let cible = id;
        if (type === 'conduite') {
            cible = PE._identifiantCarteConduite(id);
            if (!cible) {
                if (typeof window.dialogueAlerte === 'function') window.dialogueAlerte(`Le tronçon ${id} n'est pas représenté sur la carte.`, 'info');
                return;
            }
        }
        const m = document.getElementById('modal-interpretation');
        if (m) m.style.display = 'none';   // masquage simple : l'état du panneau est conservé
        window.localiserElementSurCarte(type, cible);
        const toast = document.getElementById('toast-retour-modal-resultats');
        const bouton = toast && toast.querySelector('button');
        if (bouton) {
            bouton.removeAttribute('onclick');
            bouton.onclick = PE.rouvrir;
            const libelle = bouton.querySelector('span');
            if (libelle) libelle.textContent = 'Revenir à l\'expertise';
        }
    };

    PE.copier = function (texte, bouton) {
        const fin = () => {
            if (!bouton) return;
            const avant = bouton.innerHTML;
            bouton.innerHTML = '<i class="fas fa-check"></i> Copié';
            setTimeout(() => { bouton.innerHTML = avant; }, 1500);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(texte).then(fin).catch(() => {});
        }
    };
})();

// Fermeture au clavier (Échap) quand le panneau est affiché
document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    const m = document.getElementById('modal-interpretation');
    if (m && m.style.display === 'flex' && typeof window.fermerModalInterpretation === 'function') {
        window.fermerModalInterpretation();
    }
});

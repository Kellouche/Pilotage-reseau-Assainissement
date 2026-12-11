/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Sections décisionnelles du panneau « Expertise multi-agents »
 *         (P3-38) : 5. variantes et ingénierie financière (tableau
 *         comparatif, écart signé vs V1, ratios directeurs), 6. note
 *         exécutive (copiable), 7. sensibilité du rayon tampon Voronoï.
 * ================================================================================
 */

(function () {
    const PE = window.PE;
    const liste = v => Array.isArray(v) ? v : [];

    // ── 5. Variantes et ingénierie financière ───────────────────────────
    PE.sectionFinance = function (f, variantes, ratios) {
        const vs = liste(variantes);
        const r = ratios || {};
        const idReco = f.variante_recommandee || '';
        let ecart = PE.badge('', 'Écart vs V1 : n.c.');
        if (PE.estNombre(f.economie_realisee_dzd)) {
            const eco = Number(f.economie_realisee_dzd);
            const pct = PE.estNombre(f.economie_pourcentage) ? ` (${eco >= 0 ? '−' : '+'}${PE.nb(Math.abs(f.economie_pourcentage), 1)} %)` : '';
            ecart = PE.badge(eco >= 0 ? 'ok' : 'vigil', `${eco >= 0 ? 'Économie' : 'Surcoût'} de ${idReco || 'la variante recommandée'} vs V1 : ${PE.da(Math.abs(eco))}${pct}`);
        }
        const statut = v => v.id === idReco ? PE.badge('accent', 'Recommandée')
            : PE.badge(/NON RETENU/i.test(v.statut || '') ? 'crit' : (/INSUFFISANT/i.test(v.statut || '') ? 'vigil' : ''), (v.statut || '—').toLowerCase().replace(/^./, c => c.toUpperCase()));
        const criteres = [
            ['Statut', v => (v.id === idReco ? 'Recommandée' : v.statut), statut],
            ['Coût total', v => v.cout_total_dzd, v => `<b>${PE.da(v.cout_total_dzd)}</b>`, true],
            ['dont réseau', v => v.cout_reseau_dzd, v => PE.da(v.cout_reseau_dzd), true],
            ['dont rétention', v => v.cout_retention_dzd, v => PE.da(v.cout_retention_dzd), true],
            ['Linéaire recalibré', v => v.recalibrage_ml, v => `${PE.nb(v.recalibrage_ml, 1)} ml`, true],
            ['Tronçons traités', v => v.nb_troncons, v => PE.nb(v.nb_troncons), true],
            ['Volume de rétention', v => v.volume_retention_m3, v => `${PE.nb(v.volume_retention_m3)} m³`, true],
            ['Efficacité hydraulique', v => v.gain_hydraulique],
            ['Emprise foncière', v => v.emprise_fonciere],
            ['Impact sur la voirie', v => v.impact_voirie],
            ['Risque aval', v => v.risque_aval],
            ['Délai', v => v.delai_mois],
            ['Score de couverture', v => v.score_resilience, v => PE.estNombre(v.score_resilience)
                ? `<b>${PE.nb(v.score_resilience, 1)} / 10</b>${v.criteres_score ? `<div class="pe-kpi-detail">capacité ${PE.pct(v.criteres_score.capacite_pct, 0)} · écrêtement ${PE.pct(v.criteres_score.ecretement_pct, 0)}</div>` : ''}`
                : '<span class="pe-kpi-detail">À évaluer par simulation de la variante</span>', true],
            ['Avis de l\'expert', v => v.avis_expert],
        ];
        const lignes = criteres.map(([libelle, val, rendu, num]) => {
            const l = { critere: libelle };
            vs.forEach(v => { l[v.id] = val(v); l['_r_' + v.id] = rendu ? rendu(v) : PE.esc(val(v) === undefined || val(v) === null ? '—' : val(v)); l._num = !!num; });
            return l;
        });
        const colonnes = [{ cle: 'critere', libelle: 'Critère' }].concat(vs.map(v => ({
            cle: v.id, libelle: v.nom || v.id,
            attrs: `data-variante="${PE.esc(v.id)}"${v.id === idReco ? ' class="pe-col-reco"' : ''}`,
            classeCellule: () => (v.id === idReco ? 'pe-col-reco' : ''),
            rendu: l => l['_r_' + v.id],
        })));
        const tuiles = PE.kpis([
            PE.kpi('Coût par ml rénové', PE.estNombre(r.cout_par_ml_renove_dzd) && Number(r.cout_par_ml_renove_dzd) > 0 ? PE.da(r.cout_par_ml_renove_dzd) : PE.NC, '/ ml'),
            PE.kpi('Coût par habitant protégé', PE.estNombre(r.cout_par_habitant_protege_dzd) && Number(r.cout_par_habitant_protege_dzd) > 0 ? PE.da(r.cout_par_habitant_protege_dzd) : PE.NC, '/ hab', `${PE.nb(r.population_protegee_hab)} habitants estimés`),
            PE.kpi('Coût par débordement résorbé', PE.da(r.cout_par_debordement_resorbe_dzd)),
            PE.kpi('Dommages annuels évités', PE.estNombre(r.dommages_annuels_evites_dzd) && Number(r.dommages_annuels_evites_dzd) > 0 ? PE.da(r.dommages_annuels_evites_dzd) : PE.NC, '/ an', 'Estimation forfaitaire par habitant'),
            PE.kpi('Temps de retour', PE.estNombre(r.payback_annees) ? PE.nb(r.payback_annees, 1) : PE.NC, 'ans', '', PE.estNombre(r.payback_annees) && Number(r.payback_annees) <= 20 ? 'ok' : 'vigil'),
            PE.kpi('TRI', PE.estNombre(r.tri_pourcentage) ? PE.nb(r.tri_pourcentage, 1) : PE.NC, '%', PE.estNombre(r.tri_pourcentage) ? '' : 'Non atteint sur 20 ans'),
            PE.kpi(`VAN 20 ans @ ${PE.estNombre(r.taux_actualisation_pct) ? PE.nb(r.taux_actualisation_pct, 0) : PE.NC} %`, PE.estNombre(r.van_actualisee_20ans_dzd) ? `${Number(r.van_actualisee_20ans_dzd) >= 0 ? '+' : ''}${PE.da(r.van_actualisee_20ans_dzd)}` : PE.NC, '', '', PE.estNombre(r.van_actualisee_20ans_dzd) ? (Number(r.van_actualisee_20ans_dzd) >= 0 ? 'ok' : 'crit') : ''),
        ]);
        const contenu = vs.length === 0
            ? PE.bloc('Variantes', '<div class="pe-vide">Aucune variante chiffrée pour cette simulation.</div>')
            : [
                `<div id="ma-ecart-v1" style="margin-bottom: 12px;">${ecart}</div>`,
                PE.tableau({ id: 'variantes', titre: `Comparatif multicritère des ${vs.length} variantes`, lignes, colonnes, tri: false, recherche: false, compte: false, classe: 'pe-comparatif' }),
                `<div id="ma-ratios-directeurs">${PE.bloc(`Ratios directeurs — variante ${PE.esc(idReco || 'recommandée')}`, tuiles)}</div>`,
                f.methode_score ? `<div class="pe-kpi-detail" style="margin-bottom: 8px;">${PE.esc(f.methode_score)}</div>` : '',
                PE.note('Note de l\'agent 5 — ingénierie financière', f.note_technique),
                '<div class="pe-kpi-detail">Prix unitaires : étude de calage DrainPilot, à actualiser selon le bordereau des prix du maître d\'ouvrage.</div>',
            ].join('');
        return PE.section('finance', 'Variantes et ingénierie financière', 'Agent 5 — comparaison tout-réseau / gestion durable / mixte, rentabilité socio-économique', contenu);
    };

    // ── 6. Note exécutive ────────────────────────────────────────────────
    const LIBELLES_INDICATEURS = {
        debit_pointe_m3s: 'Débit de pointe à l\'exutoire', volume_total_m3: 'Volume total écoulé',
        debit_total_genere_m3s: 'Débit total généré', debit_maintenu_reseau_principal_m3s: 'Débit maintenu dans le réseau principal',
        taux_exutoire_pct: 'Part vers l\'exutoire principal', debit_devie_ouvrages_speciaux_m3s: 'Débit dévié par les ouvrages spéciaux',
        taux_soulagement_reseau_pct: 'Soulagement du réseau', taux_reduction_charge_pct: 'Réduction de la charge',
        nb_ouvrages_speciaux_actifs: 'Ouvrages spéciaux actifs', points_critiques_p1: 'Actions critiques (P1)',
        troncons_en_charge_p2: 'Actions majeures (P2)', score_resilience_reseau: 'Résilience du réseau (sur 100)', cout_travaux_gc_estime_dzd: 'Enveloppe travaux génie civil',
        volume_tampon_lid_requis_m3: 'Volume tampon requis', cout_par_habitant_dzd: 'Coût par habitant',
        q_genere_m3s: 'Débit total généré', q_exutoire_m3s: 'Débit résiduel vers l\'exutoire', q_derive_m3s: 'Débit capté par les ouvrages',
        taux_derive_pct: 'Part captée par les ouvrages', nb_ouvrages_actifs: 'Ouvrages mobilisés',
        soulagement_reseau_pct: 'Soulagement du collecteur principal', reduction_charge_pct: 'Réduction de la charge',
    };
    // P3-40 — composantes mesurées du score de résilience (publiées avec leur pondération)
    function detailResilience(d) {
        if (!d || !PE.estNombre(d.regards_sans_debordement_pct)) return '';
        return `<div class="pe-kpi-detail" style="margin-bottom: 8px;">Regards sans débordement ${PE.pct(d.regards_sans_debordement_pct, 0)}
            (${PE.nb(d.nb_regards - d.nb_regards_debordants)} / ${PE.nb(d.nb_regards)}) · tronçons hors charge ${PE.pct(d.troncons_hors_charge_pct, 0)}
            (${PE.nb(d.nb_troncons - d.nb_troncons_en_charge)} / ${PE.nb(d.nb_troncons)}) · volume contenu ${PE.pct(d.volume_contenu_pct, 0)} — ${PE.esc(d.ponderation || '')}</div>`;
    }
    function valeurIndicateur(cle, v) {
        if (/_m3s$/.test(cle)) return `${PE.nb(v, 3)} m³/s`;
        if (/_m3$/.test(cle)) return `${PE.nb(v, 0)} m³`;
        if (/_pct$/.test(cle)) return PE.pct(v);
        if (/_dzd$/.test(cle)) return PE.da(v);
        return PE.estNombre(v) ? PE.nb(v) : (v === null || v === undefined ? PE.NC : String(v));
    }
    const lignesIndicateurs = obj => Object.entries(obj || {})
        .filter(([k, v]) => LIBELLES_INDICATEURS[k] && (typeof v !== 'object' || v === null))
        .map(([k, v]) => ({ indicateur: LIBELLES_INDICATEURS[k], valeur: valeurIndicateur(k, v), brut: v }));

    PE.sectionSynthese = function (synth, ctx) {
        const indicateurs = lignesIndicateurs(synth.indicateurs_marquants);
        const bilan = lignesIndicateurs(synth.bilan_hydraulique);
        const texte = [
            `${synth.titre || 'Note d\'aide à la décision'} — ${ctx.bassin || ''}`,
            synth.verdict ? `Verdict : ${synth.verdict}` : '',
            synth.recommandation_cle || '',
            synth.avis_direction_generale ? `Avis à la direction : ${synth.avis_direction_generale}` : '',
            ...indicateurs.map(l => `- ${l.indicateur} : ${l.valeur}`),
        ].filter(Boolean).join('\n');
        PE._texteNote = texte;
        const contenu = [
            PE.bloc('Orientation stratégique', `
                <div class="pe-verdict" style="margin-bottom: 8px;">${PE.point(ctx.niveau)} ${PE.esc(synth.verdict || ctx.verdict || '')}
                    ${PE.estNombre(synth.score_resilience_reseau) ? PE.badge('', `Résilience ${PE.nb(synth.score_resilience_reseau)} / 100`) : ''}</div>
                ${detailResilience(synth.detail_resilience)}
                <div class="pe-note-corps" style="padding: 0;">${PE.paragraphes(synth.recommandation_cle)}
                ${synth.avis_direction_generale ? `<p><b>Avis à la direction : </b>${PE.esc(synth.avis_direction_generale)}</p>` : ''}</div>`,
                `<button type="button" class="pe-btn pe-btn--mini" onclick="PE.copier(PE._texteNote, this)"><i class="fas fa-copy"></i> Copier la note</button>`),
            PE.tableau({ id: 'indicateurs', titre: 'Indicateurs marquants', lignes: indicateurs, recherche: false,
                compte: false, colonnes: [{ cle: 'indicateur', libelle: 'Indicateur' }, { cle: 'valeur', libelle: 'Valeur', classeCellule: () => 'pe-num' }] }),
            PE.tableau({ id: 'bilan', titre: 'Bilan hydraulique décisionnel', lignes: bilan, recherche: false,
                compte: false, colonnes: [{ cle: 'indicateur', libelle: 'Grandeur' }, { cle: 'valeur', libelle: 'Valeur', classeCellule: () => 'pe-num' }] }),
            PE.note('Note de l\'agent 6 — synthèse exécutive', synth.note_technique),
        ].join('');
        return PE.section('synth', 'Note exécutive', `Agent 6 — ${synth.perimetre || ctx.bassin || ''}${synth.scenario ? ' · ' + synth.scenario : ''}`, contenu);
    };

    // ── 7. Sensibilité du rayon tampon ──────────────────────────────────
    PE.sectionTampon = function (bufferSens, meta) {
        const courbe = liste(bufferSens.curve);
        const actif = Math.round(PE.premier(window._activeBufferM, meta.buffer_m, bufferSens.active_buffer_m, 35));
        const reco = PE.premier(bufferSens.recommended_buffer_m, (courbe.find(c => c.is_recommended) || {}).buffer_m);
        const lignes = courbe.map(c => Object.assign({}, c, {
            etat: Math.round(c.buffer_m) === actif ? 'Actif' : (PE.estNombre(reco) && Math.round(c.buffer_m) === Math.round(reco) ? 'Recommandé' : ''),
        }));
        const contenu = [
            bufferSens.conclusion_technique ? PE.bloc('Conclusion', `<div class="pe-note-corps" style="padding:0;">${PE.paragraphes(bufferSens.conclusion_technique)}</div>`) : '',
            PE.tableau({
                id: 'tampon', titre: 'Surface drainée et débit de pointe selon le rayon Voronoï', lignes, recherche: false,
                vide: 'Analyse de sensibilité non disponible pour cette simulation.',
                colonnes: [
                    { cle: 'buffer_m', libelle: 'Rayon (m)', type: 'nombre' },
                    { cle: 'surface_ha', libelle: 'Surface drainée (ha)', type: 'nombre', decimales: 2 },
                    { cle: 'gain_pct', libelle: 'Gain de surface', type: 'pct' },
                    { cle: 'peak_flow_m3s', libelle: 'Débit de pointe (m³/s)', type: 'nombre', decimales: 3 },
                    { cle: 'volume_m3', libelle: 'Volume (m³)', type: 'nombre' },
                    { cle: 'etat', libelle: 'État', rendu: l => l.etat === 'Actif' ? PE.badge('ok', 'Actif') : (l.etat ? PE.badge('accent', l.etat) : '') },
                    { libelle: 'Action', valeur: () => '', rendu: l => Math.round(l.buffer_m) === actif ? '' :
                        `<button type="button" class="pe-btn pe-btn--mini" onclick="validerChoixBuffer(${Number(l.buffer_m)})">Retenir ${PE.nb(l.buffer_m)} m</button>` },
                ],
            }),
        ].join('');
        return PE.section('buffer', 'Sensibilité du rayon tampon', 'Représentativité de la surface drainée (découpage Voronoï des sous-bassins)', contenu);
    };
})();

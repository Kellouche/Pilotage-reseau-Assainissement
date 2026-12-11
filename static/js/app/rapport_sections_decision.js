/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Rapport d'expertise imprimable (P3-41), partie 2 : génie civil,
 *         variantes et décision d'investissement, gestion durable, rayon
 *         tampon, conclusion, méthodes et limites ; feuille de style A4.
 *         Aucune valeur figée : tampon actif et recommandé lus dans la
 *         courbe de sensibilité, scores des variantes avec leurs critères.
 * ================================================================================
 */

(function () {
    const RI = window.RI;
    const LIBELLES_STRUCTURE = {
        regles_fascicule: 'Référentiel', charges_roulantes: 'Charges roulantes', pehd_sn8: 'PEHD SN8',
        beton_135a: 'Béton armé 135A', couverture_minimale: 'Couverture minimale', blindage_tranchee: 'Blindage de tranchée',
    };
    const libelleCle = k => LIBELLES_STRUCTURE[k] || String(k).replace(/_/g, ' ').replace(/^./, m => m.toUpperCase());
    // « Variante 3 : Mixte optimisée — recalibrage… (scénario recommandé) » → « Variante 3 : Mixte optimisée »
    RI.nomCourt = v => RI.sobre(v.nom || v.id || '').split(/\s—\s|\s\(/)[0];
    const nomCourt = RI.nomCourt;

    RI.sectionGenieCivil = function (c) {
        const { gc } = c;
        const struct = gc.prescriptions_structurelles;
        const blocStruct = struct && typeof struct === 'object' && !Array.isArray(struct) && Object.keys(struct).length
            ? `<h3>Prescriptions structurelles de pose et justification des matériaux</h3>${RI.definitions(
                Object.entries(struct).map(([k, v]) => [libelleCle(k), RI.esc(v)]))}` : '';
        const recap = gc.recapitulatif_par_dn || [];
        const total = `Total du programme : ${RI.nb(gc.nb_troncons_a_recalibrer || 0)} conduites (${RI.nb(gc.metres_lineaires_totaux || 0, 1)} ml)`;
        const tRecap = RI.tableau(
            [{ libelle: 'DN retenu' }, { libelle: 'Matériau' }, { libelle: 'Classe' }, { libelle: 'Tronçons', droite: 1 },
             { libelle: 'Linéaire (ml)', droite: 1 }, { libelle: 'Part', droite: 1 }, { libelle: 'Prix (DA/ml)', droite: 1 },
             { libelle: 'Montant (DA)', droite: 1 }, { libelle: 'Part', droite: 1 }],
            recap.map(r => [`<b>${RI.esc(r.label || ('DN ' + r.dn))}</b>`, RI.esc(r.materiau), RI.esc(r.classe || '—'), RI.nb(r.nb_troncons),
                RI.nb(r.lineaire_ml, 1), RI.pct(r.pct_lineaire), RI.nb(r.cout_unitaire_ml_dzd), RI.nb(r.cout_total_dzd, 2), RI.pct(r.pct_budget)]),
            'Aucun recalibrage structurel requis.',
            recap.length ? `<tr><td colspan="3"><b>Total</b></td><td class="d"><b>${RI.nb(gc.nb_troncons_a_recalibrer)}</b></td><td class="d"><b>${RI.nb(gc.metres_lineaires_totaux, 1)}</b></td><td class="d">100 %</td><td></td><td class="d"><b>${RI.nb(gc.cout_global_estime_dzd, 2)}</b></td><td class="d">100 %</td></tr>` : '');
        const bpu = gc.decomposition_bpu || {};
        const postes = [['Terrassement et blindage', 'terrassement_blindage_pct', 'montant_terrassement_dzd'],
            ['Fourniture des tuyaux', 'fourniture_tuyaux_pct', 'montant_fourniture_dzd'],
            ['Pose et remblai à 95 % OPM', 'pose_remblai_compacte_pct', 'montant_pose_remblai_dzd'],
            ['Réfection de chaussée en béton bitumineux', 'refection_chaussee_enrobe_pct', 'montant_chaussee_dzd']];
        const blocBpu = RI.estNombre(bpu.montant_terrassement_dzd) ? `<h3>Décomposition du coût des travaux</h3>${RI.indicateurs(
            postes.map(([l, p, m]) => [`${l}${RI.estNombre(bpu[p]) ? ` (${RI.nb(bpu[p])} %)` : ''}`, RI.da(bpu[m])]))}` : '';
        const remous = Number(gc.nb_troncons_suffisants_remous) > 0
            ? `<p class="methode">${RI.nb(gc.nb_troncons_suffisants_remous)} tronçon(s) en charge écarté(s) du renouvellement : gabarit suffisant, mise en charge due au refoulement aval.</p>` : '';
        const tDetail = RI.tableau(
            [{ libelle: 'Tronçon' }, { libelle: 'Ø actuel (mm)', droite: 1 }, { libelle: 'Ø requis (mm)', droite: 1 }, { libelle: 'DN retenu', droite: 1 },
             { libelle: 'Matériau' }, { libelle: 'Longueur (m)', droite: 1 }, { libelle: 'Gain de capacité', droite: 1 }, { libelle: 'Coût (DA)', droite: 1 }],
            (gc.prescriptions || []).map(p => [`<b>${RI.esc(p.cid || p.conduit)}</b>`, RI.nb(RI.premier(p.diametre_actuel_mm, p.diam_actuel_mm)),
                RI.nb(RI.premier(p.diametre_requis_mm, p.diam_theorique_mm)), RI.nb(RI.premier(p.dn_normalise_mm, p.diam_prescrit_mm)),
                RI.esc(RI.premier(p.materiau_recommande, p.materiau, '—')), RI.nb(RI.premier(p.longueur_m, p.longueur), 1),
                RI.pct(p.gain_capacite_pct, 0), RI.nb(p.cout_estime_dzd, 2)]),
            'Aucun tronçon à recalibrer : capacité gravitaire suffisante.');
        return RI.section(5, 'Prescriptions de génie civil et dimensionnement', `Métré : ${RI.unite(gc.metres_lineaires_totaux, 'ml', 1)} · ${RI.esc(RI.da(gc.cout_global_estime_dzd))}`, `
            ${RI.note('Justification de l\'agent génie civil', gc.note_technique)}${blocStruct}
            <h3 class="ligne"><span>Bordereau récapitulatif des métrés par diamètre et matériau</span><small>${total}</small></h3>
            ${tRecap}${blocBpu}${remous}<h3>Tronçons à recalibrer</h3>${tDetail}`);
    };

    RI.sectionVariantes = function (c) {
        const { finance, ratios, variantes } = c;
        const reco = finance.variante_recommandee;
        const ratiosHtml = RI.indicateurs([
            ['Coût au mètre linéaire rénové', `${_ratio(ratios.cout_par_ml_renove_dzd, RI.da)} / ml`],
            ['Coût par habitant protégé', `${_ratio(ratios.cout_par_habitant_protege_dzd, RI.da)} / hab`, RI.estNombre(ratios.population_protegee_hab) ? `${RI.nb(ratios.population_protegee_hab)} habitants (estimation)` : ''],
            ['Dommages annuels évités', `${_ratio(ratios.dommages_annuels_evites_dzd, RI.da)} / an`],
            ['Rentabilité', `Retour ${RI.unite(ratios.payback_annees, 'ans', 1)} · TRI ${RI.pct(ratios.tri_pourcentage)}`,
                RI.estNombre(ratios.van_actualisee_20ans_dzd) ? `VAN 20 ans à ${RI.nb(ratios.taux_actualisation_pct)} % : ${RI.sobre(RI.da(ratios.van_actualisee_20ans_dzd))}` : ''],
        ]);
        const score = v => RI.estNombre(v.score_resilience)
            ? `<b>${RI.nb(v.score_resilience, 1)} / 10</b>${v.criteres_score ? `<br><small>capacité ${RI.pct(v.criteres_score.capacite_pct, 0)} · écrêtement ${RI.pct(v.criteres_score.ecretement_pct, 0)}</small>` : ''}`
            : '<small>à évaluer par simulation de la variante</small>';
        const criteres = [
            ['Description', v => RI.esc(v.description)],
            ['Collecteurs recalibrés', v => `${RI.unite(v.recalibrage_ml, 'ml', 1)} · ${RI.nb(v.nb_troncons)} tronçon(s)`],
            ['Volume de rétention', v => RI.unite(v.volume_retention_m3, 'm³')],
            ['Coût réseau', v => RI.da(v.cout_reseau_dzd)],
            ['Coût rétention', v => RI.da(v.cout_retention_dzd)],
            ['Investissement total', v => `<b>${RI.da(v.cout_total_dzd)}</b>`],
            ['Efficacité hydraulique', v => RI.esc(v.gain_hydraulique)],
            ['Emprise foncière', v => RI.esc(v.emprise_fonciere)],
            ['Impact sur la voirie', v => RI.esc(v.impact_voirie)],
            ['Risque aval', v => RI.esc(v.risque_aval)],
            ['Délai', v => RI.esc(v.delai_mois)],
            ['Score de couverture', score],
            ['Décision', v => `<b>${RI.esc(v.statut)}</b>`],
            ['Avis de l\'expert', v => RI.esc(v.avis_expert)],
        ];
        const tete = `<th style="width:16%">Critère</th>${variantes.map(v => `<th class="${v.id === reco ? 'reco' : ''}">${RI.esc(v.nom)}</th>`).join(' ')}`;
        const corps = criteres.map(([l, f]) => `<tr><td class="crit">${RI.esc(l)}</td> ${variantes.map(v =>
            `<td class="${v.id === reco ? 'reco' : ''}">${f(v)}</td>`).join(' ')}</tr>`).join('\n');
        const comparatif = variantes.length
            ? `<table class="comparatif"><thead><tr>${tete}</tr></thead><tbody>${corps}</tbody></table>`
            : '<p class="methode">Analyse des variantes indisponible pour cette simulation.</p>';
        return RI.section(6, 'Analyse multicritère des variantes d\'aménagement et décision d\'investissement', _libelleEconomie(finance, RI.da), `
            ${RI.note('Note de l\'agent financier', finance.note_technique)}${ratiosHtml}
            <h3>Matrice comparative des variantes</h3>${comparatif}
            ${finance.methode_score ? `<p class="methode">${RI.esc(finance.methode_score)}</p>` : ''}`);
    };

    RI.sectionGdo = function (c) {
        const { lid } = c;
        const t = RI.tableau(
            [{ libelle: 'Solution' }, { libelle: 'Type' }, { libelle: 'Dimensionnement' }, { libelle: 'Abattement de pointe (ordre de grandeur)' }, { libelle: 'Intérêt' }],
            (lid.solutions || []).map(s => [`<b>${RI.esc(s.designation || s.solution)}</b>`, RI.esc(s.type || '—'), RI.esc(s.dimensionnement || '—'),
                RI.esc(s.reduction_debit_pointe_estimee || s.impact_attendu || '—'), RI.esc(s.avantage || '—')]),
            'Aucune solution de gestion durable proposée.');
        return RI.section(7, 'Gestion durable des ouvrages (GDO) et écrêtement', `Volume tampon : ${RI.unite(lid.volume_tampon_requis_m3, 'm³')}`,
            `${RI.note('Stratégie de l\'agent GDO', lid.note_technique)}${t}`);
    };

    RI.sectionTampon = function (c) {
        const { bufferSens, meta } = c;
        const courbe = bufferSens.curve || [];
        if (!courbe.length) return RI.section(8, 'Sensibilité au rayon tampon', '', '<p class="methode">Analyse de sensibilité non disponible pour cette simulation.</p>');
        const actif = Number(RI.premier(bufferSens.active_buffer_m, meta.buffer_m));
        const recommande = Number(RI.premier(bufferSens.recommended_buffer_m, (courbe.find(p => p.is_recommended) || {}).buffer_m));
        const t = RI.tableau(
            [{ libelle: 'Rayon tampon' }, { libelle: 'Surface (ha)', droite: 1 }, { libelle: 'Écart de surface', droite: 1 },
             { libelle: 'Débit de pointe (m³/s)', droite: 1 }, { libelle: 'Volume (m³)', droite: 1 }, { libelle: 'Statut' }],
            courbe.map(p => {
                const r = Number(p.buffer_m);
                const statut = [r === actif ? 'Simulé' : '', (p.is_recommended || r === recommande) ? 'Recommandé' : ''].filter(Boolean).join(' · ');
                return [`<b>${RI.nb(r)} m</b>`, RI.nb(p.surface_ha, 2), Number(p.gain_pct) ? `+${RI.pct(p.gain_pct)}` : 'référence',
                    RI.nb(p.peak_flow_m3s, 3), RI.nb(p.volume_m3), RI.esc(statut || '—')];
            }));
        return RI.section(8, 'Sensibilité au rayon tampon', RI.estNombre(recommande) ? `Rayon recommandé : ${RI.nb(recommande)} m` : '',
            `${t}${RI.note('Lecture de la courbe', bufferSens.conclusion_technique)}`);
    };

    RI.sectionConclusion = function (c) {
        const { k, synth, finance } = c;
        const rec = RI.varianteRecommandee(c);
        const pointe = RI.unite(k.peak_outflow_m3s, 'm³/s', 3);
        const c1 = c.nbDeb > 0
            ? `Pour l'événement simulé, le réseau présente ${RI.nb(c.nbDeb)} regard(s) débordant(s) (${RI.unite(c.volDeb, 'm³')}) et ${RI.nb(c.nbCharge)} tronçon(s) en charge ; le débit de pointe à l'exutoire atteint ${pointe}.`
            : (c.nbCharge > 0
                ? `Aucun débordement n'est simulé, mais ${RI.nb(c.nbCharge)} tronçon(s) travaillent en charge : le réseau est à saturation pour cet événement (débit de pointe ${pointe}).`
                : `Le réseau absorbe l'événement simulé à surface libre, sans mise en charge ni débordement (débit de pointe ${pointe}).`);
        const c2 = rec
            ? `La variante recommandée (${nomCourt(rec)}) représente un investissement de ${RI.da(rec.cout_total_dzd)} : ${RI.unite(rec.recalibrage_ml, 'ml', 1)} de collecteurs recalibrés et ${RI.unite(rec.volume_retention_m3, 'm³')} de rétention.`
            : 'Aucun programme d\'investissement n\'est requis : entretien courant et surveillance des tronçons les plus sollicités.';
        const c3 = 'Soumettre ce dossier à validation technique, engager les études d\'avant-projet des interventions P1, puis vérifier l\'effet de la variante retenue par une nouvelle simulation.';
        const det = synth.detail_resilience || {};
        const limites = [
            'Prix unitaires : hypothèses de calage, à actualiser selon le bordereau des prix du maître d\'ouvrage.',
            finance.methode_score || '',
            det.ponderation ? `Résilience du réseau sur 100 : ${det.ponderation}.` : '',
            'Abattements des solutions de gestion durable : ordres de grandeur issus de la littérature, non simulés.',
            'Les variantes d\'aménagement ne sont pas simulées : leur efficacité est à confirmer par une simulation dédiée.',
        ].filter(Boolean);
        return RI.section(9, 'Conclusion et recommandations', '', `
            <ol class="conclusion"><li>${RI.esc(c1)}</li><li>${RI.esc(c2)}</li><li>${RI.esc(c3)}</li></ol>
            <h3>Méthodes et limites</h3><ul class="limites">${limites.map(l => `<li>${RI.esc(l)}</li>`).join('')}</ul>`);
    };

    RI.STYLE = `
@page { size: A4; margin: 15mm 14mm 16mm; }
* { box-sizing: border-box; }
body { font-family: 'Segoe UI', Arial, sans-serif; color: #1f2937; font-size: 8.6pt; line-height: 1.45; margin: 0; padding: 0 2px; }
.barre { display: flex; justify-content: space-between; align-items: center; background: #1f3a5f; color: #fff; padding: 8px 12px; margin-bottom: 12px; border-radius: 4px; font-weight: 600; }
.barre button { margin-left: 8px; padding: 5px 12px; border: 1px solid #fff; background: transparent; color: #fff; border-radius: 3px; cursor: pointer; }
.barre button:first-child { background: #fff; color: #1f3a5f; }
.entete { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1f3a5f; padding-bottom: 8px; margin-bottom: 10px; }
.marque { font-size: 9pt; font-weight: 700; letter-spacing: 2px; text-transform: uppercase; color: #1f3a5f; }
h1 { font-size: 16pt; margin: 2px 0; color: #111827; font-weight: 700; }
.sous-titre, .date { color: #6b7280; font-size: 8pt; }
section { margin-top: 14px; }
h2 { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; font-size: 11pt; color: #1f3a5f; border-bottom: 1px solid #1f3a5f; padding-bottom: 3px; margin: 0 0 8px; page-break-after: avoid; }
h2 small, h3 small { font-size: 7.8pt; color: #4b5563; font-weight: 400; }
h3 { font-size: 9pt; color: #111827; margin: 10px 0 4px; page-break-after: avoid; }
h3.ligne { display: flex; justify-content: space-between; gap: 10px; }
p { margin: 0 0 5px; }
.defs { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px 12px; margin: 0 0 8px; padding: 7px 9px; background: #f6f8fb; border: 1px solid #e5e7eb; border-radius: 3px; }
.defs div { min-width: 0; } dt { color: #6b7280; font-size: 7pt; text-transform: uppercase; letter-spacing: .3px; } dd { margin: 0; font-weight: 600; overflow-wrap: anywhere; }
.prov { display: block; font-weight: 400; color: #6b7280; font-size: 7pt; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin: 6px 0 8px; }
.kpi { border: 1px solid #e5e7eb; border-top: 2px solid #1f3a5f; padding: 5px 7px; page-break-inside: avoid; }
.kpi span { display: block; color: #6b7280; font-size: 7pt; text-transform: uppercase; letter-spacing: .3px; }
.kpi b { display: block; font-size: 10.5pt; color: #111827; } .kpi small { display: block; color: #6b7280; font-size: 7pt; }
.kpi.crit { border-top-color: #b91c1c; } .kpi.vigil { border-top-color: #b45309; } .kpi.ok { border-top-color: #15803d; }
.verdict { border: 1px solid #e5e7eb; border-left: 4px solid #1f3a5f; padding: 7px 10px; margin-bottom: 6px; page-break-inside: avoid; }
.verdict.crit { border-left-color: #b91c1c; } .verdict.vigil { border-left-color: #b45309; } .verdict.ok { border-left-color: #15803d; }
.verdict-t { font-weight: 700; font-size: 9.5pt; margin-bottom: 3px; } .orientation { color: #4b5563; font-style: italic; }
.note { border-left: 2px solid #9ca3af; padding: 3px 0 3px 9px; margin: 6px 0 8px; color: #374151; }
.note-t { font-size: 7pt; text-transform: uppercase; letter-spacing: .3px; color: #6b7280; font-weight: 700; margin-bottom: 2px; }
.alerte { border: 1px solid #fca5a5; background: #fef2f2; padding: 5px 9px; margin: 6px 0; } .alerte ul { margin: 3px 0 0 16px; padding: 0; }
.methode { color: #6b7280; font-size: 7.6pt; }
table { width: 100%; border-collapse: collapse; margin: 0 0 8px; font-size: 7.6pt; }
thead { display: table-header-group; } tr { page-break-inside: avoid; }
th { text-align: left; color: #1f3a5f; font-weight: 700; border-bottom: 1.2px solid #1f3a5f; padding: 3px 5px; font-size: 7pt; text-transform: uppercase; letter-spacing: .2px; vertical-align: bottom; }
td { padding: 3px 5px; border-bottom: .5px solid #e5e7eb; vertical-align: top; }
tbody tr:nth-child(even) td { background: #f9fafb; } tfoot td { border-top: 1px solid #9ca3af; background: #f3f4f6; }
.d { text-align: right; white-space: nowrap; } .vide { text-align: center; color: #6b7280; font-style: italic; }
.comparatif { table-layout: fixed; } .comparatif td, .comparatif th { overflow-wrap: anywhere; }
.comparatif td.crit { font-weight: 600; color: #4b5563; } .comparatif .reco { background: #eef4fb !important; } .comparatif th.reco { border-bottom-color: #15803d; }
.badge { display: inline-block; padding: 0 5px; border: 1px solid #9ca3af; border-radius: 2px; font-weight: 700; font-size: 7pt; }
.badge.p1 { border-color: #b91c1c; color: #b91c1c; } .badge.p2 { border-color: #b45309; color: #b45309; } .badge.p3 { border-color: #15803d; color: #15803d; }
.conclusion li, .limites li { margin-bottom: 4px; } .limites { color: #4b5563; font-size: 7.8pt; }
footer { margin-top: 16px; border-top: 1px solid #d1d5db; padding-top: 5px; color: #6b7280; font-size: 7pt; }
@media print { .no-print { display: none !important; } body { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }`;
})();

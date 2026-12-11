/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Note de décision imprimable, partie 2 (P3-42) : options et
 *         recommandation argumentée, programme et budget phasé, décisions
 *         attendues, fiabilité et limites ; feuille de style A4 paginée et
 *         assemblage du document. La recommandation et son arbitrage sont
 *         ceux calculés par l'agent 5 (meilleur score, puis moindre coût).
 * ================================================================================
 */

(function () {
    const RI = window.RI;
    const nombre = v => (RI.estNombre(v) ? Number(v) : 0);
    const PARAMS = { horton_f0: 'infiltration f₀', horton_fc: 'infiltration f∞', horton_k: 'décroissance k', imperv_pct: 'imperméabilisation',
        pente_sous_bassin_pct: 'pente des sous-bassins', largeur_m: 'largeur caractéristique', buffer_m: 'tampon de délimitation' };

    RI.sectionOptions = function (c) {
        const { variantes, rec, ratios } = c;
        if (!variantes.length) return '';
        const couverture = v => RI.estNombre(v.score_resilience)
            ? `<b>${RI.nb(v.score_resilience, 1)} / 10</b><br><small>capacité ${RI.pct((v.criteres_score || {}).capacite_pct, 0)} · stockage ${RI.pct((v.criteres_score || {}).ecretement_pct, 0)}</small>` : RI.NC;
        const lignes = [
            ['Collecteurs recalibrés', v => nombre(v.recalibrage_ml) ? `${RI.unite(v.recalibrage_ml, 'm')} (${RI.nb(v.nb_troncons)} tronçons)` : 'aucun'],
            ['Stockage créé', v => nombre(v.volume_retention_m3) ? RI.unite(v.volume_retention_m3, 'm³') : 'aucun'],
            ['Investissement', v => `<b>${RI.mda(v.cout_total_dzd)}</b>`],
            ['Couverture hydraulique', couverture],
            ['Emprise foncière', v => RI.esc(v.emprise_fonciere)],
            ['Risque aval', v => RI.esc(String(v.risque_aval || '').split(' (')[0])],
            ['Délai', v => RI.esc(v.delai_mois)],
            ['Décision', v => `<b class="${v.id === (rec || {}).id ? 'ok' : 'non'}">${RI.esc(v.statut)}</b>`],
        ];
        const reco = v => (rec && v.id === rec.id ? ' class="reco"' : '');
        const table = `<table class="comparatif"><thead><tr><th style="width:19%"></th>${variantes.map(v => `<th${reco(v)}>${RI.esc(RI.nomCourt(v))}</th>`).join('')}</tr></thead>
            <tbody>${lignes.map(([l, f]) => `<tr><td class="crit">${RI.esc(l)}</td>${variantes.map(v => `<td${reco(v)}>${f(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
        let arbitrage = '';
        if (rec) {
            const moinsChere = variantes.reduce((m, v) => (nombre(v.cout_total_dzd) < nombre(m.cout_total_dzd) ? v : m), variantes[0]);
            arbitrage = `La ${RI.nomCourt(rec)} obtient la meilleure couverture hydraulique (${RI.nb(rec.score_resilience, 1)}/10)`;
            if (moinsChere.id !== rec.id) {
                const ecart = nombre(rec.cout_total_dzd) - nombre(moinsChere.cout_total_dzd);
                arbitrage += `. Elle coûte ${RI.mda(ecart)} de plus que la ${RI.nomCourt(moinsChere)} (${RI.nb(moinsChere.score_resilience, 1)}/10) : cet écart paie ${nombre(rec.volume_retention_m3) > nombre(moinsChere.volume_retention_m3) ? `${RI.unite(nombre(rec.volume_retention_m3) - nombre(moinsChere.volume_retention_m3), 'm³')} de stockage, destinés à écrêter la pointe transmise à l'aval (effet non simulé)` : 'sa meilleure couverture hydraulique'}.`;
            } else {
                arbitrage += ' et elle est aussi la moins coûteuse.';
            }
        }
        const rentable = RI.estNombre(ratios.van_actualisee_20ans_dzd) ? (nombre(ratios.van_actualisee_20ans_dzd) >= 0
            ? `Les dommages évités (${RI.mda(ratios.dommages_annuels_evites_dzd)} par an, estimation forfaitaire pour ${RI.nb(ratios.population_protegee_hab)} habitants) amortissent l'investissement en ${RI.unite(ratios.payback_annees, 'ans', 1)} ; VAN sur 20 ans à ${RI.nb(ratios.taux_actualisation_pct)} % : ${RI.mda(ratios.van_actualisee_20ans_dzd)}.`
            : `Les dommages évités (${RI.mda(ratios.dommages_annuels_evites_dzd)} par an, estimation forfaitaire pour ${RI.nb(ratios.population_protegee_hab)} habitants) n'amortissent pas l'investissement sur 20 ans (temps de retour ${RI.unite(ratios.payback_annees, 'ans', 1)}, VAN à ${RI.nb(ratios.taux_actualisation_pct)} % : ${RI.mda(ratios.van_actualisee_20ans_dzd)}). La décision relève donc de la sécurité des biens et des personnes, non d'un critère financier.`) : '';
        return RI.section(3, 'Options et recommandation', '', `${table}
            ${arbitrage ? `<div class="decision"><div class="note-t">Arbitrage</div><p>${RI.esc(arbitrage)}</p>${rentable ? `<p>${RI.esc(rentable)}</p>` : ''}</div>` : ''}
            <p class="methode">${RI.esc(c.finance.methode_score || '')} ${RI.esc(c.finance.regle_decision || '')}</p>`);
    };

    RI.sectionProgramme = function (c) {
        const { plan, gc, rec } = c;
        if (!nombre(plan.cout_total_dzd) && !rec) return '';
        const gcCout = nombre(gc.cout_global_estime_dzd);
        const ligne = (prio, lib, nb, cout, delai) => [`<span class="badge ${prio.toLowerCase()}">${prio}</span> ${RI.esc(lib)}`, RI.nb(nb), RI.esc(delai), RI.da(cout)];
        const lignes = [
            ligne('P1', 'Débordements et surcharges critiques', plan.nb_p1_critique, plan.cout_p1_dzd, '3 mois'),
            ligne('P2', 'Mises en charge sans débordement', plan.nb_p2_majeur, plan.cout_p2_dzd, '12 mois'),
            ligne('P3', 'Entretien (curage, inspection)', plan.nb_p3_maintenance, plan.cout_p3_dzd, 'courant'),
        ];
        const retention = rec && nombre(rec.cout_retention_dzd) ? nombre(rec.cout_retention_dzd) : 0;
        const pied = `<tr><td><b>Plan de travaux sur le réseau</b></td><td class="d"><b>${RI.nb(nombre(plan.nb_p1_critique) + nombre(plan.nb_p2_majeur) + nombre(plan.nb_p3_maintenance))}</b></td><td></td><td class="d"><b>${RI.da(plan.cout_total_dzd)}</b></td></tr>`
            + (retention ? `<tr><td>Stockage des eaux pluviales (${RI.unite(rec.volume_retention_m3, 'm³')}, ${RI.esc(RI.nomCourt(rec))} ; chiffré en combinaison bassin + noues)</td><td></td><td></td><td class="d">${RI.da(retention)}</td></tr>
               <tr><td><b>Enveloppe globale</b></td><td></td><td></td><td class="d"><b>${RI.da(nombre(plan.cout_total_dzd) + retention)}</b></td></tr>` : '');
        const t = RI.tableau([{ libelle: 'Priorité' }, { libelle: 'Actions', droite: 1 }, { libelle: 'Délai' }, { libelle: 'Montant', droite: 1 }], lignes, '', pied);
        const autres = nombre(plan.cout_total_dzd) - gcCout;
        const mat = Object.entries(gc.recapitulatif_par_materiau || {}).map(([m, r]) => `${RI.esc(m)} ${RI.pct(r.pct_lineaire, 0)}`).join(', ');
        const lecture = [
            gcCout ? `Le plan comprend ${RI.da(gcCout)} de recalibrage sur ${RI.unite(gc.metres_lineaires_totaux, 'm', 1)} (${RI.nb(gc.nb_troncons_a_recalibrer)} tronçons${mat ? ` ; ${mat} du linéaire` : ''})${autres > 0.5 ? ` et ${RI.da(autres)} d'avaloirs et d'entretien` : ''}.` : '',
            retention && autres > 0.5 ? `L'investissement de la variante recommandée (${RI.mda(rec.cout_total_dzd)}) couvre le recalibrage et la rétention ; l'enveloppe globale y ajoute les avaloirs et l'entretien du plan.` : '',
        ].filter(Boolean).join(' ');
        return RI.section(4, 'Programme et budget', RI.esc(`Enveloppe : ${RI.mda(nombre(plan.cout_total_dzd) + retention)}`), `${t}<p class="methode">${RI.esc(lecture)} Prix unitaires de calage, à actualiser selon le bordereau du maître d'ouvrage.</p>`);
    };

    RI.sectionDecisions = function (c) {
        const { meta, plan, rec, risk } = c;
        const defauts = Object.entries(meta.hydro_provenance || {}).filter(([, s]) => s === 'defaut').map(([p]) => PARAMS[p] || p);
        const synthetique = /pente moyenne|synth/i.test(meta.source_altimetrique || '') || (c.gf.anomalies || []).some(a => a.code === 'ALTIMETRIE_SYNTHETIQUE');
        const surveillance = risk.regards_sous_surveillance || [];
        const items = [
            synthetique ? `<b>Faire lever les cotes radier et tampon des regards</b> : le modèle repose sur une altimétrie synthétique — ${RI.esc((meta.source_altimetrique || 'pente uniforme').replace(/(\d)\.(\d)/g, '$1,$2'))} ; préalable à toute phase projet.` : '',
            defauts.length ? `<b>Valider les paramètres hydrologiques</b> laissés à leur valeur par défaut : ${RI.esc(defauts.join(', '))}.` : '',
            nombre(plan.nb_p1_critique) ? `<b>Engager l'avant-projet (APS/APD) des ${RI.nb(plan.nb_p1_critique)} action(s) P1</b> et inscrire ${RI.mda(plan.cout_p1_dzd)} au budget ; inspection télévisée préalable des tronçons concernés.` : '',
            rec && nombre(rec.volume_retention_m3) ? `<b>Rechercher le foncier du stockage</b> (${RI.unite(rec.volume_retention_m3, 'm³')}${RI.estNombre(c.lid.surface_bassin_m2) ? ` ; emprise ≈ ${RI.unite(c.lid.surface_bassin_m2, 'm²')} si tout le volume est stocké en bassin` : ''}).` : '',
            rec ? "<b>Faire simuler l'état projeté</b> de la variante retenue : les variantes ne sont pas simulées, leur effet sur les débordements reste à vérifier." : '',
            surveillance.length ? `<b>Surveiller en épisode pluvieux</b> les ${RI.nb(surveillance.length)} regard(s) mis en pression sans déversement mesurable.` : '',
        ].filter(Boolean);
        return items.length ? RI.section(5, 'Décisions attendues et préalables', '', `<ol class="actions">${items.map(t => `<li>${t}</li>`).join('')}</ol>`) : '';
    };

    RI.sectionLimites = function (c) {
        const { k, meta, gf, bufferSens } = c;
        const err = Math.max(Math.abs(nombre(k.runoff_continuity_error_pct)), Math.abs(nombre(k.routing_continuity_error_pct)));
        const courbe = bufferSens.curve || [];
        const actif = courbe.find(p => Number(p.buffer_m) === Number(RI.premier(bufferSens.active_buffer_m, meta.buffer_m)));
        const recom = courbe.find(p => p.is_recommended) || courbe.find(p => Number(p.buffer_m) === Number(bufferSens.recommended_buffer_m));
        const p24 = RI.premier(k.pluvio_p24_mm, meta.pluvio_p24_mm);
        const items = [
            `Calcul numériquement ${err < 2 ? 'fiable' : 'à reprendre'} : erreur de continuité maximale ${RI.pct(err, 2)} (seuil d'alerte 2 %)${gf.fiabilite_modele ? ` ; contrôle du modèle : ${RI.esc(gf.fiabilite_modele)}` : ''}.`,
            /manuel|personnalis/i.test(`${k.pluvio_periode_retour || ''} ${meta.pluvio_scenario_nom || ''}`) ? "Pluie saisie manuellement : pour une décision d'investissement, retenir une pluie de période de retour réglementaire." : '',
            RI.estNombre(p24) && nombre(k.pluvio_hauteur_totale_mm) > nombre(p24) ? `Le cumul simulé (${RI.unite(k.pluvio_hauteur_totale_mm, 'mm', 1)}) dépasse la pluie journalière de référence de la station (P24 = ${RI.unite(p24, 'mm', 1)}) : événement très au-delà de la pluie de projet courante.` : '',
            actif && recom && actif !== recom ? `Avec un tampon de délimitation de ${RI.nb(recom.buffer_m)} m au lieu de ${RI.nb(actif.buffer_m)} m, la surface drainée augmente de ${RI.pct(100 * (recom.surface_ha / actif.surface_ha - 1), 0)} et le débit de pointe de ${RI.pct(100 * (recom.peak_flow_m3s / actif.peak_flow_m3s - 1), 0)}.` : '',
            "Modèle non calé sur des mesures : les volumes hiérarchisent les désordres, ils ne dimensionnent pas définitivement les ouvrages.",
            "Abattements des techniques de gestion à la source : ordres de grandeur de la littérature, non simulés.",
        ].filter(Boolean);
        return RI.section(6, 'Fiabilité et limites', '', `<ul class="limites">${items.map(t => `<li>${t}</li>`).join('')}</ul>`);
    };

    RI.STYLE = `
@page { size: A4; margin: 16mm 15mm 18mm; @bottom-left { content: "DrainPilot 5.2 · Note de décision — à valider par un ingénieur hydraulicien"; font: 7pt 'Segoe UI', Arial, sans-serif; color: #6b7280; } @bottom-right { content: counter(page) " / " counter(pages); font: 7pt 'Segoe UI', Arial, sans-serif; color: #6b7280; } }
* { box-sizing: border-box; }
body { font-family: 'Segoe UI', Arial, sans-serif; color: #1f2937; font-size: 9.2pt; line-height: 1.5; margin: 0; padding: 0 2px; }
.barre { display: flex; justify-content: space-between; align-items: center; background: #1f3a5f; color: #fff; padding: 8px 12px; margin-bottom: 12px; border-radius: 4px; font-weight: 600; }
.barre button { margin-left: 8px; padding: 5px 12px; border: 1px solid #fff; background: transparent; color: #fff; border-radius: 3px; cursor: pointer; }
.barre button:first-child { background: #fff; color: #1f3a5f; }
.entete { display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; border-bottom: 2px solid #1f3a5f; padding-bottom: 8px; margin-bottom: 12px; }
.marque { font-size: 8pt; font-weight: 700; letter-spacing: 1.5px; text-transform: uppercase; color: #1f3a5f; }
h1 { font-size: 17pt; margin: 3px 0 2px; color: #111827; font-weight: 700; line-height: 1.2; }
.sous-titre { color: #4b5563; font-size: 8.4pt; } .date { color: #6b7280; font-size: 8pt; text-align: right; white-space: nowrap; }
section { margin-top: 16px; }
h2 { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; font-size: 11.5pt; color: #1f3a5f; border-bottom: 1px solid #1f3a5f; padding-bottom: 3px; margin: 0 0 8px; break-after: avoid; }
h2 small { font-size: 8pt; color: #4b5563; font-weight: 600; }
h3 { font-size: 9.2pt; color: #111827; margin: 10px 0 4px; break-after: avoid; }
p { margin: 0 0 5px; }
.verdict { border: 1px solid #e5e7eb; border-left: 5px solid #1f3a5f; padding: 8px 12px; margin-bottom: 8px; break-inside: avoid; }
.verdict.crit { border-left-color: #b91c1c; } .verdict.vigil { border-left-color: #b45309; } .verdict.ok { border-left-color: #15803d; }
.verdict-t { font-weight: 700; font-size: 10.5pt; margin-bottom: 3px; }
.kpis { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin: 6px 0 8px; }
.kpi { border: 1px solid #e5e7eb; border-top: 3px solid #1f3a5f; padding: 6px 8px; break-inside: avoid; }
.kpi span { display: block; color: #6b7280; font-size: 7.2pt; text-transform: uppercase; letter-spacing: .3px; }
.kpi b { display: block; font-size: 13pt; color: #111827; line-height: 1.25; } .kpi small { display: block; color: #6b7280; font-size: 7.4pt; }
.kpi.crit { border-top-color: #b91c1c; } .kpi.vigil { border-top-color: #b45309; } .kpi.ok { border-top-color: #15803d; }
.decision { background: #f3f6fa; border-left: 3px solid #1f3a5f; padding: 7px 11px; margin: 8px 0; break-inside: avoid; }
.note-t { font-size: 7.2pt; text-transform: uppercase; letter-spacing: .4px; color: #1f3a5f; font-weight: 700; margin-bottom: 2px; }
ul.causes, ol.actions, ul.limites { margin: 4px 0 6px; padding-left: 18px; } ul.causes li, ol.actions li { margin-bottom: 4px; }
ul.limites { color: #374151; font-size: 8.4pt; } ul.limites li { margin-bottom: 3px; }
.methode { color: #6b7280; font-size: 7.8pt; }
table { width: 100%; border-collapse: collapse; margin: 0 0 6px; font-size: 8.2pt; }
thead { display: table-header-group; } tr { break-inside: avoid; }
th { text-align: left; color: #1f3a5f; font-weight: 700; border-bottom: 1.2px solid #1f3a5f; padding: 3px 6px; font-size: 7.4pt; text-transform: uppercase; letter-spacing: .2px; vertical-align: bottom; }
td { padding: 4px 6px; border-bottom: .5px solid #e5e7eb; vertical-align: top; }
tfoot td { border-top: 1px solid #9ca3af; background: #f3f4f6; }
.d { text-align: right; white-space: nowrap; } .vide { text-align: center; color: #6b7280; font-style: italic; }
.comparatif { table-layout: fixed; } .comparatif td, .comparatif th { overflow-wrap: anywhere; }
.comparatif td.crit { font-weight: 600; color: #4b5563; } .comparatif .reco { background: #eef4fb; } .comparatif th.reco { border-bottom: 2.5px solid #15803d; }
b.ok { color: #15803d; } b.non { color: #6b7280; }
.badge { display: inline-block; padding: 0 4px; border: 1px solid #9ca3af; border-radius: 2px; font-weight: 700; font-size: 7pt; line-height: 1.4; }
.badge.p1 { border-color: #b91c1c; color: #b91c1c; } .badge.p2 { border-color: #b45309; color: #b45309; } .badge.p3 { border-color: #15803d; color: #15803d; }

.bloc { break-inside: avoid; }
footer { margin-top: 16px; border-top: 1px solid #d1d5db; padding-top: 5px; color: #6b7280; font-size: 7.6pt; }
@media print { .no-print { display: none !important; } body { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }`;

    window._construireHtmlRapportDiagnostic = function (simData) {
        const c = RI.contexte(simData || window._dernierResultatSimulation || {});
        const corps = [RI.sectionEssentiel(c), RI.sectionCauses(c), RI.sectionOptions(c), RI.sectionProgramme(c),
            RI.sectionDecisions(c), RI.sectionLimites(c)].join('');
        return `<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Note de décision — ${RI.esc(c.bassin)}</title><style>${RI.STYLE}</style></head><body>
<div class="barre no-print"><span>Aperçu avant impression</span><span><button onclick="window.print()">Imprimer / enregistrer en PDF</button><button onclick="window.close()">Fermer</button></span></div>
${RI.entete(c)}${corps}
<footer>Chiffres issus de la simulation EPA SWMM 5.2 (onde dynamique) et des règles d'expertise déterministes de DrainPilot.${c.reference ? ` Listes complètes, carte et contrôles de calcul : rapport de diagnostic ${RI.esc(c.reference)}.` : ''} Document d'aide à la décision, à valider par un ingénieur hydraulicien.</footer>
</body></html>`;
    };
})();

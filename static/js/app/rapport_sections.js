/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-11
 * Objet : Rapport d'expertise imprimable (« Imprimer la synthèse »), partie 1 :
 *         synthèse et décision, hypothèses de modélisation, diagnostic causal,
 *         plan d'action, génie civil ; assemblage du document.
 *         P3-41 — refonte : toutes les valeurs proviennent de la simulation
 *         (indicateurs au niveau racine du résultat, sorties des agents,
 *         meta.hydro_params et leur provenance). L'ancien modèle imprimait des
 *         valeurs figées (station « Chlef », Horton f₀ = 76,2 mm/h, tc = 15 min,
 *         C_imp = 65 %, tampon optimal 45 m, notation LaTeX brute) et lisait
 *         un dictionnaire « kpis » absent (débit de pointe 0, 0 débordement).
 * ================================================================================
 */

(function () {
    const RI = window.RI;
    const PROVENANCE = { defaut: 'valeur par défaut', saisie: 'saisie utilisateur', calage: 'calage', gpkg: 'SIG' };

    RI.contexte = function (simData) {
        const k = simData.kpis || simData;
        const meta = simData.meta || {};
        const agents = simData.agents_expertise || k.agents_expertise || {};
        const finance = agents.analyse_variantes_financiere || {};
        const diag = agents.diagnostic_causal || {};
        const synth = agents.synthese_executive || {};
        const detail = synth.detail_resilience || {};
        const volDeb = (diag.flooded_nodes || []).reduce((s, f) => s + (Number(f.flood_volume_m3) || 0), 0);
        return {
            simData, k, meta, agents, diag, synth, finance,
            gc: agents.prescriptions_genie_civil || {},
            lid: agents.solutions_hydrologie_durable || {},
            risk: agents.matrice_risques || {},
            gf: agents.controle_modele_hydraulique || {},
            bufferSens: simData.buffer_sensitivity || k.buffer_sensitivity || {},
            variantes: finance.variantes || [],
            ratios: finance.ratios_directeurs || {},
            nbRegards: RI.premier(detail.nb_regards, Object.keys(simData.node_results || {}).length || undefined, meta.junctions_count),
            nbTroncons: RI.premier(detail.nb_troncons, Object.keys(simData.conduit_results || {}).length || undefined, meta.conduits_count),
            nbDeb: Number(RI.premier(diag.nb_debordements, k.flooded_nodes_count, 0)),
            nbCharge: Number(RI.premier(diag.nb_surcharges, 0)),
            volDeb,
            bassin: RI.premier(meta.bassin_nom, meta.cluster_nom, meta.cluster_id !== undefined ? `Bassin ${meta.cluster_id}` : undefined, 'Réseau'),
            projet: RI.premier(simData.project_name, window._rawNetworkData && window._rawNetworkData.project_name, "Réseau d'assainissement"),
            date: new Date().toLocaleString('fr-FR', { dateStyle: 'long', timeStyle: 'short' }),
        };
    };

    RI.etatVerdict = v => /DÉGRADÉ|VULNÉRABILITÉ|DÉBORDEMENT/i.test(v || '') ? 'crit' : (/LIMITE|CHARGE/i.test(v || '') ? 'vigil' : 'ok');
    RI.varianteRecommandee = c => c.variantes.find(v => v.id === c.finance.variante_recommandee);

    RI.cartouche = function (c) {
        const { k, meta } = c;
        const surface = RI.premier(meta.total_area_ha, meta.surface_totale_ha);
        const tampon = RI.premier((meta.hydro_params || {}).buffer_m, meta.buffer_m);
        return RI.definitions([
            ['Projet', RI.esc(c.projet)],
            ['Bassin versant', RI.esc(c.bassin)],
            ["Date d'édition", RI.esc(c.date)],
            ['Fiabilité du modèle', RI.esc(RI.premier(c.gf.fiabilite_modele, RI.NC))],
            ['Pluie de projet', RI.esc(RI.premier(meta.pluvio_scenario_nom, k.pluvio_scenario_nom, meta.scenario, RI.NC))],
            ['Station pluviométrique', RI.esc(RI.premier(meta.pluvio_station, k.pluvio_station, RI.NC))],
            ['Surface drainée', `${RI.unite(surface, 'ha', 2)}${RI.estNombre(tampon) ? ` (tampon ${RI.nb(tampon)} m)` : ''}`],
            // Effectifs du .inp si présent, sinon ceux des résultats simulés (cohérents avec les indicateurs)
            ['Éléments modélisés', c.simData.inp_content || !RI.estNombre(c.nbTroncons) ? _elementsModele(c.simData, meta)
                : `${RI.nb(c.nbTroncons)} tronçons &bull; ${RI.nb(c.nbRegards)} nœuds`],
        ]);
    };

    RI.sectionSynthese = function (c) {
        const { k, synth, lid } = c;
        const det = synth.detail_resilience || {};
        const rec = RI.varianteRecommandee(c);
        const etat = RI.etatVerdict(synth.verdict);
        const kpis = RI.indicateurs([
            ["Débit de pointe à l'exutoire", RI.unite(k.peak_outflow_m3s, 'm³/s', 3), k.peak_time_str ? `atteint à ${k.peak_time_str}` : ''],
            ['Volume écoulé', RI.unite(k.total_outflow_m3, 'm³'), RI.estNombre(k.total_runoff_volume_m3) ? `ruisselé : ${RI.unite(k.total_runoff_volume_m3, 'm³')}` : ''],
            ['Regards débordants', `${RI.nb(c.nbDeb)}${RI.estNombre(c.nbRegards) ? ` / ${RI.nb(c.nbRegards)}` : ''}`, `volume débordé : ${RI.unite(c.volDeb, 'm³')}`, c.nbDeb > 0 ? 'crit' : 'ok'],
            ['Tronçons en charge', `${RI.nb(c.nbCharge)}${RI.estNombre(c.nbTroncons) ? ` / ${RI.nb(c.nbTroncons)}` : ''}`, 'Q/Qcap ≥ 1 ou h/D ≥ 1', c.nbCharge > 0 ? 'vigil' : 'ok'],
            ['Résilience du réseau', RI.estNombre(synth.score_resilience_reseau) ? `${RI.nb(synth.score_resilience_reseau)} / 100` : RI.NC,
                RI.estNombre(det.regards_sans_debordement_pct) ? `regards ${RI.pct(det.regards_sans_debordement_pct, 0)} · tronçons ${RI.pct(det.troncons_hors_charge_pct, 0)} · volume ${RI.pct(det.volume_contenu_pct, 0)}` : ''],
            ['Programme recommandé', rec ? RI.da(rec.cout_total_dzd) : RI.NC, rec ? RI.nomCourt(rec) : ''],
            ['Volume tampon requis', RI.unite(lid.volume_tampon_requis_m3, 'm³'), RI.estNombre(lid.surface_bassin_m2) ? `emprise ≈ ${RI.unite(lid.surface_bassin_m2, 'm²')}` : ''],
            ['Interventions P1', RI.nb((c.risk.synthese || {}).nb_p1_critique), RI.estNombre((c.risk.synthese || {}).cout_p1_dzd) ? RI.sobre(RI.da(c.risk.synthese.cout_p1_dzd)) : ''],
        ]);
        const bilan = Number(k.q_derive_m3s) > 0 ? RI.definitions([
            ['Débit total généré', RI.unite(k.q_genere_m3s, 'm³/s', 3)],
            ['Débit capté par les ouvrages spéciaux', `${RI.unite(k.q_derive_m3s, 'm³/s', 3)} (${RI.pct(k.taux_derive_pct)})`, `${RI.nb(k.nb_ouvrages_raccordes)} ouvrage(s)`],
            ["Débit résiduel à l'exutoire principal", `${RI.unite(k.q_exutoire_m3s, 'm³/s', 3)} (${RI.pct(k.taux_exutoire_pct)})`],
        ]) : '';
        return RI.section(1, 'Synthèse et décision', '', `
            <div class="verdict ${etat}"><div class="verdict-t">${RI.esc(synth.verdict || 'Verdict indisponible')}</div>
                ${synth.recommandation_cle ? `<p>${RI.esc(synth.recommandation_cle)}</p>` : ''}
                ${synth.avis_direction_generale ? `<p class="orientation">Orientation : ${RI.esc(synth.avis_direction_generale)}</p>` : ''}</div>
            ${kpis}${bilan}
            ${RI.note('Note exécutive', synth.note_technique)}`);
    };

    RI.sectionHypotheses = function (c) {
        const { k, meta, gf } = c;
        const hp = meta.hydro_params || {};
        const prov = cle => PROVENANCE[(meta.hydro_provenance || {})[cle]] || '';
        const val = cle => RI.premier(meta[cle], k[cle]);
        const pluie = RI.definitions([
            ['Station', RI.esc(RI.premier(val('pluvio_station'), RI.NC)), val('pluvio_code_anrh') ? `code ANRH ${val('pluvio_code_anrh')}` : ''],
            ['Région', RI.esc(RI.premier(val('pluvio_wilaya'), RI.NC))],
            ['Période de retour', RI.esc(RI.premier(val('pluvio_periode_retour'), RI.NC))],
            ['Intensité de pointe', RI.unite(val('pluvio_intensite_max_mmh'), 'mm/h', 1)],
            ['Hauteur cumulée', RI.unite(val('pluvio_hauteur_totale_mm'), 'mm', 1), RI.estNombre(val('pluvio_p24_mm')) ? `P24 = ${RI.unite(val('pluvio_p24_mm'), 'mm', 1)}` : ''],
            ['Durée simulée', RI.unite(meta.duree_heures, 'h', 1)],
            ['Loi intensité-durée', RI.esc(RI.premier(val('pluvio_montana'), RI.NC))],
            ['Source', RI.esc(RI.premier(val('pluvio_source'), RI.NC))],
        ]);
        const modele = RI.definitions([
            ['Sous-bassins (Voronoï)', RI.nb(meta.subcatchments_count)],
            ['Rayon tampon', RI.unite(RI.premier(hp.buffer_m, meta.buffer_m), 'm'), prov('buffer_m')],
            ['Imperméabilisation (C_imp)', RI.pct(RI.premier(hp.imperv_pct, val('imperv_pct')), 0), prov('imperv_pct')],
            ['Typologie du sol', RI.esc(RI.premier(val('typologie_nom'), RI.NC))],
            ['Infiltration Horton f₀', RI.unite(hp.horton_f0, 'mm/h', 1), prov('horton_f0')],
            ['Infiltration Horton f∞', RI.unite(hp.horton_fc, 'mm/h', 1), prov('horton_fc')],
            ['Décroissance Horton k', RI.unite(hp.horton_k, 'h⁻¹', 2), prov('horton_k')],
            ['Pente des sous-bassins', RI.pct(RI.premier(hp.pente_sous_bassin_pct, meta.pente_moyenne_pct), 1), prov('pente_sous_bassin_pct')],
            ['Source altimétrique', RI.esc(RI.premier(meta.source_altimetrique, RI.NC))],
            ['Coefficient de ruissellement', RI.nb(val('effective_runoff_coeff'), 2)],
            ['Erreur de continuité (ruissellement)', RI.pct(k.runoff_continuity_error_pct, 2)],
            ['Erreur de continuité (transport)', RI.pct(k.routing_continuity_error_pct, 2)],
        ]);
        const anomalies = (gf.anomalies || []).filter(a => ['critique', 'majeure'].includes(a.severite));
        const alertes = anomalies.length ? `<div class="alerte"><b>Contrôle du modèle — ${RI.esc(gf.fiabilite_modele || '')}</b><ul>${anomalies.map(a =>
            `<li>${RI.esc(a.code || '')} : ${RI.esc(a.message || a.description || '')}</li>`).join('')}</ul></div>` : '';
        return RI.section(2, "Cadre de validation hydrologique et modèle d'infiltration", 'Hypothèses et provenance',
            `<h3>Pluie de projet</h3>${pluie}<h3>Modèle hydrologique et qualité numérique</h3>${modele}${alertes}
             <p class="methode">Transformation pluie-débit par réservoir non linéaire (SWMM), pertes par infiltration de Horton, propagation par les équations complètes de Saint-Venant 1D (onde dynamique).</p>`);
    };

    RI.sectionDiagnostic = function (c) {
        const { diag } = c;
        const charge = [...(diag.surcharged_links || [])].sort((a, b) => (b.flow_ratio || 0) - (a.flow_ratio || 0));
        const deb = [...(diag.flooded_nodes || [])].sort((a, b) => (b.flood_volume_m3 || 0) - (a.flood_volume_m3 || 0));
        const goulots = diag.bottlenecks || [];
        const tCharge = RI.tableau(
            [{ libelle: 'Tronçon' }, { libelle: 'Amont → aval' }, { libelle: 'Q/Qcap', droite: 1 }, { libelle: 'h/D', droite: 1 },
             { libelle: 'Vitesse (m/s)', droite: 1 }, { libelle: 'Débit max (m³/s)', droite: 1 }, { libelle: 'Longueur (m)', droite: 1 }],
            charge.map(l => [`<b>${RI.esc(l.cid || l.conduit)}</b>`, (l.upstream || l.downstream) ? `${RI.esc(l.upstream || '?')} → ${RI.esc(l.downstream || '?')}` : '—',
                RI.pct(100 * l.flow_ratio, 0), RI.pct(100 * l.depth_ratio, 0), RI.nb(RI.premier(l.vitesse, l.max_velocity_ms), 2),
                RI.nb(RI.premier(l.q_max, l.max_flow_cms), 3), RI.nb(RI.premier(l.longueur_m, l.longueur), 1)]),
            'Aucun tronçon en charge pour cet événement.');
        const tDeb = RI.tableau(
            [{ libelle: 'Regard' }, { libelle: 'Volume débordé (m³)', droite: 1 }, { libelle: 'Durée (h)', droite: 1 }, { libelle: 'Débit de débordement (m³/s)', droite: 1 }],
            deb.map(f => [`<b>${RI.esc(f.node_id)}</b>`, RI.nb(f.flood_volume_m3, 1), RI.nb(f.hours_flooded, 2), RI.nb(f.peak_flow_cms, 3)]),
            'Aucun regard débordant.',
            deb.length ? `<tr><td><b>Total</b></td><td class="d"><b>${RI.nb(c.volDeb, 1)}</b></td><td></td><td></td></tr>` : '');
        const tGoul = goulots.length ? `<h3>Goulots d'étranglement (diamètre décroissant vers l'aval)</h3>${RI.tableau(
            [{ libelle: 'Regard' }, { libelle: 'Amont' }, { libelle: 'Aval' }, { libelle: 'Réduction (mm)', droite: 1 }],
            goulots.map(b => [RI.esc(b.regard), RI.esc(b.amont), RI.esc(b.aval), RI.nb(b.delta_mm)]))}` : '';
        const vit = `${RI.nb(diag.nb_autocurage_faible || 0)} tronçon(s) sous le seuil d'autocurage · ${RI.nb(diag.nb_erosion || 0)} tronçon(s) à risque d'érosion`;
        return RI.section(3, 'Diagnostic causal', `${RI.nb(c.nbCharge)} tronçons en charge · ${RI.nb(c.nbDeb)} regards débordants`, `
            ${RI.note("Analyse de l'agent diagnostic", diag.note_technique)}
            <h3>Tronçons en charge</h3>${tCharge}<h3>Regards débordants</h3>${tDeb}${tGoul}<p class="methode">${vit}.</p>`);
    };

    RI.sectionRisques = function (c) {
        const s = c.risk.synthese || {};
        const prio = c.risk.actions_priorisees;
        const actions = (c.risk.actions_liste && c.risk.actions_liste.length) ? c.risk.actions_liste
            : (prio && typeof prio === 'object' ? ['P1', 'P2', 'P3'].flatMap(p => (prio[p] || []).map(a => ({ priorite: p, ...a }))) : []);
        const nbTotal = ['nb_p1_critique', 'nb_p2_majeur', 'nb_p3_maintenance'].reduce((t, k) => t + (Number(s[k]) || 0), 0) || actions.length;
        const resume = RI.indicateurs([
            ['P1 — critique (3 mois)', RI.nb(s.nb_p1_critique), RI.sobre(RI.da(s.cout_p1_dzd)), s.nb_p1_critique ? 'crit' : ''],
            ['P2 — majeur (12 mois)', RI.nb(s.nb_p2_majeur), RI.sobre(RI.da(s.cout_p2_dzd)), s.nb_p2_majeur ? 'vigil' : ''],
            ['P3 — maintenance', RI.nb(s.nb_p3_maintenance), RI.sobre(RI.da(s.cout_p3_dzd))],
            ['Total du plan', RI.nb(nbTotal), RI.sobre(RI.da(s.cout_total_dzd))],
        ]);
        const t = RI.tableau(
            [{ libelle: 'Priorité', largeur: '52px' }, { libelle: 'Cible' }, { libelle: 'Risque identifié' }, { libelle: 'Action prescrite' },
             { libelle: 'Coût (DA)', droite: 1 }, { libelle: 'Délai' }],
            actions.map(a => [`<span class="badge ${String(a.priorite || '').toLowerCase()}">${RI.esc(a.priorite)}</span>`,
                `<b>${RI.esc(RI.premier(a.cible, a.conduite, '—'))}</b>`, RI.esc(RI.premier(a.type_risque, a.probleme, '—')),
                RI.esc(RI.premier(a.action_requise, a.action, '—')), RI.nb(a.estimation_cout_dzd, 2), RI.esc(a.delai_recommande || '—')]),
            'Aucune intervention à programmer pour cet événement.');
        const partiel = actions.length < nbTotal ? `<p class="methode">${RI.nb(actions.length)} actions détaillées sur ${RI.nb(nbTotal)} (simulation antérieure : relancer la simulation pour le plan complet).</p>` : '';
        return RI.section(4, "Plan d'action priorisé", `Budget total : ${RI.esc(RI.da(s.cout_total_dzd))}`,
            `${resume}${RI.note("Hiérarchisation de l'agent risques", c.risk.note_technique)}${t}${partiel}`);
    };

    // Assemblage : style et sections de décision dans rapport_sections_decision.js
    window._construireHtmlRapportDiagnostic = function (simData) {
        const c = RI.contexte(simData || window._dernierResultatSimulation || {});
        const corps = [RI.sectionSynthese(c), RI.sectionHypotheses(c), RI.sectionDiagnostic(c), RI.sectionRisques(c),
            RI.sectionGenieCivil(c), RI.sectionVariantes(c), RI.sectionGdo(c), RI.sectionTampon(c), RI.sectionConclusion(c)].join('');
        return `<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Rapport d'expertise hydraulique — ${RI.esc(c.bassin)}</title><style>${RI.STYLE}</style></head><body>
<div class="barre no-print"><span>Aperçu avant impression</span><span><button onclick="window.print()">Imprimer / enregistrer en PDF</button><button onclick="window.close()">Fermer</button></span></div>
<header class="entete"><div><div class="marque">DrainPilot</div><h1>Rapport d'expertise hydraulique — synthèse</h1>
<div class="sous-titre">Simulation EPA SWMM 5.2 · Collège d'agents d'expertise · ${RI.esc(c.bassin)}</div></div><div class="date">${RI.esc(c.date)}</div></header>
${RI.cartouche(c)}${corps}
<footer>DrainPilot 5.2 · Document d'aide à la décision généré automatiquement — à valider par un ingénieur hydraulicien · ${RI.esc(c.date)}</footer>
</body></html>`;
    };
})();

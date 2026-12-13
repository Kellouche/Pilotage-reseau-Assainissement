/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-11 (P3-38 : refonte globale du panneau)
 * Objet : Assemblage du panneau « Expertise multi-agents » : bandeau de
 *         synthèse (verdict, contexte, indicateurs clés, fiabilité du
 *         modèle, hypothèses), navigation latérale et sept sections (outils
 *         et sections dans panneau_expertise_*.js). Aucune valeur par
 *         défaut inventée : les grandeurs sont lues dans le résultat de
 *         simulation (niveau racine, kpis ou meta), « n.c. » sinon.
 * ================================================================================
 */

window._construireHtmlCorpsInterpretation = function(simData, k, cRes, nRes, meta, agents, bufferSens, diag, gc, lid, risk, finance, synth, variantes, ratios, contError, surchargedNodes, floodedNodes, peakOutflow, nbConduites, nbNormal, nbVigilance, nbSurcharge, verdict, verdictCouleur) {
    const PE = window.PE;
    const val = cle => PE.premier(simData && simData[cle], k && k[cle], meta && meta[cle]);
    const nbDeb = PE.premier(val('flooded_nodes_count'), floodedNodes);
    const niveau = Number(nbDeb) > 0 ? 'crit' : (Number(PE.premier(diag.nb_surcharges, nbSurcharge)) > 0 || Number(surchargedNodes) > 0 ? 'vigil' : 'ok');
    const bassin = PE.premier(meta.bassin_nom, meta.cluster_nom, synth.perimetre, meta.cluster_id !== undefined ? `Bassin ${meta.cluster_id}` : null, 'Bassin versant');
    // Tronçons en charge : définition de l'agent 1 (Q/Qcap ≥ 1 ou h/D ≥ 1), commune au rapport PDF
    const nbCharge = PE.premier(diag.nb_surcharges, nbSurcharge);
    const ctx = { bassin, niveau, verdict, nbDebordements: nbDeb, nbSurcharges: nbCharge };
    PE.contexte = ctx;
    const sousTitre = document.getElementById('pe-sous-titre');
    if (sousTitre) sousTitre.textContent = PE.sobre(`${bassin} · ${PE.premier(val('pluvio_scenario_nom'), meta.scenario, 'scénario de simulation')}`);

    // Variante recommandée : son coût est le « programme » du bandeau
    const vReco = (variantes || []).find(v => v.id === finance.variante_recommandee) || {};
    const continuite = Math.abs(Number(PE.premier(val('routing_continuity_error_pct'), contError, NaN)));
    const imax = val('pluvio_intensite_max_mmh');

    const bandeau = `
        <section class="pe-bandeau">
            <div class="pe-bandeau-tete">
                <div>
                    <div class="pe-verdict">${PE.point(niveau)} ${PE.esc(verdict)}</div>
                    <div class="pe-contexte">
                        <span>Bassin <b>${PE.esc(bassin)}</b></span>
                        <span>Pluie <b>${PE.estNombre(imax) ? PE.nb(imax, 1) + ' mm/h' : PE.NC}</b>${val('pluvio_periode_retour') ? ` · ${PE.esc(val('pluvio_periode_retour'))}` : ''}${PE.estNombre(val('pluvio_hauteur_totale_mm')) ? ` · ${PE.nb(val('pluvio_hauteur_totale_mm'), 1)} mm` : ''}</span>
                        <span>Station <b>${PE.esc(PE.premier(val('pluvio_station'), PE.NC))}</b></span>
                        <span>Modèle <b>${PE.nb(PE.premier(meta.conduits_count, nbConduites))} conduites · ${PE.nb(meta.junctions_count)} regards</b></span>
                    </div>
                </div>
                ${window._multiAgentsGardeFouBanner(agents)}
            </div>
            ${PE.kpis([
                PE.kpi('Regards débordants', PE.nb(nbDeb), '', 'Inondation de surface', Number(nbDeb) > 0 ? 'crit' : 'ok'),
                PE.kpi('Tronçons en charge', PE.nb(nbCharge), '', 'Q/Qcap ≥ 1 ou h/D ≥ 1', Number(nbCharge) > 0 ? 'vigil' : 'ok'),
                PE.kpi('Débit de pointe exutoire', PE.nb(PE.premier(val('peak_outflow_m3s'), peakOutflow), 3), 'm³/s'),
                PE.kpi('Erreur de continuité', isFinite(continuite) ? PE.nb(continuite, 2) : PE.NC, '%', 'Routage SWMM', isFinite(continuite) ? (continuite <= 2 ? 'ok' : (continuite <= 5 ? 'vigil' : 'crit')) : ''),
                PE.kpi('Programme recommandé', PE.da(vReco.cout_total_dzd), '', vReco.id ? `Variante ${vReco.id}` : 'Variante n.c.', 'accent'),
                PE.kpi('Volume tampon requis', PE.nb(lid.volume_tampon_requis_m3, 0), 'm³', 'Gestion durable des ouvrages'),
            ])}
            ${synth.recommandation_cle ? `<p class="pe-recommandation">${PE.esc(synth.recommandation_cle)}</p>` : ''}
            ${window._panneauHypotheses(simData, k, meta)}
        </section>`;

    const n = (v) => PE.estNombre(v) ? PE.nb(v) : '';
    const onglets = [
        ['diag', 'Diagnostic causal', 'fa-magnifying-glass-chart', n(PE.premier(diag.nb_debordements, nbDeb))],
        ['gc', 'Génie civil', 'fa-ruler-combined', n(PE.premier(gc.nb_troncons_a_recalibrer, (gc.prescriptions || []).length))],
        ['lid', 'Gestion durable', 'fa-leaf', PE.estNombre(lid.volume_tampon_requis_m3) ? `${PE.nb(lid.volume_tampon_requis_m3)} m³` : ''],
        ['risk', 'Risques et priorités', 'fa-triangle-exclamation', n((risk.synthese || {}).nb_p1_critique)],
        ['finance', 'Variantes et coûts', 'fa-scale-balanced', n((variantes || []).length)],
        ['synth', 'Note exécutive', 'fa-file-signature', ''],
        ['buffer', 'Rayon tampon', 'fa-draw-polygon', n((bufferSens.curve || []).length)],
    ];
    const nav = `<nav class="pe-nav" aria-label="Sections de l'expertise">
        <div class="pe-nav-titre">Collège d'agents</div>
        ${onglets.map(([id, libelle, icone, compte], i) => `
            <button type="button" id="btn-tab-agent-${id}" class="agent-tab-btn pe-nav-item" onclick="changerOngletAgent('agent-${id}')">
                <span class="pe-nav-num">${i + 1}</span>
                <span><i class="fas ${icone} pe-ico"></i>${PE.esc(libelle)}</span>
                ${compte ? `<span class="pe-nav-compte">${PE.esc(compte)}</span>` : '<span></span>'}
            </button>`).join('')}
    </nav>`;

    const sections = [
        PE.sectionDiagnostic(diag, ctx),
        PE.sectionGenieCivil(gc),
        PE.sectionGdo(lid),
        PE.sectionRisques(risk),
        PE.sectionFinance(finance, variantes, ratios),
        PE.sectionSynthese(synth, ctx),
        PE.sectionTampon(bufferSens, meta),
    ].join('');

    return `${bandeau}<div class="pe-mise-en-page">${nav}<div class="pe-contenu">${sections}</div></div>`;
};

// Hypothèses de modélisation (repliées) : valeurs et provenance réelles
window._panneauHypotheses = function(simData, k, meta) {
    const PE = window.PE;
    const hp = meta.hydro_params || {};
    const prov = meta.hydro_provenance || {};
    const lib = p => ({ defaut: 'défaut', saisie: 'saisie', calage: 'calage', gpkg: 'SIG' }[p] || p);
    const val = cle => PE.premier(simData && simData[cle], k && k[cle], meta[cle]);
    const paires = [
        ['Sous-bassins (Voronoï)', PE.nb(meta.subcatchments_count)],
        ['Surface drainée', PE.estNombre(PE.premier(meta.total_area_ha, meta.surface_totale_ha)) ? `${PE.nb(PE.premier(meta.total_area_ha, meta.surface_totale_ha), 2)} ha` : PE.NC],
        ['Rayon tampon', PE.estNombre(PE.premier(hp.buffer_m, meta.buffer_m)) ? `${PE.nb(PE.premier(hp.buffer_m, meta.buffer_m))} m` : PE.NC, lib(prov.buffer_m)],
        ['Imperméabilisation', PE.pct(PE.premier(hp.imperv_pct, val('imperv_pct')), 0), lib(prov.imperv_pct)],
        ['Typologie du sol', PE.premier(val('typologie_nom'), PE.NC)],
        ['Horton f₀', PE.estNombre(hp.horton_f0) ? `${PE.nb(hp.horton_f0, 1)} mm/h` : PE.NC, lib(prov.horton_f0)],
        ['Horton f∞', PE.estNombre(hp.horton_fc) ? `${PE.nb(hp.horton_fc, 1)} mm/h` : PE.NC, lib(prov.horton_fc)],
        ['Horton k', PE.estNombre(hp.horton_k) ? `${PE.nb(hp.horton_k, 2)} h⁻¹` : PE.NC, lib(prov.horton_k)],
        ['Pente des sous-bassins', PE.pct(PE.premier(hp.pente_sous_bassin_pct, meta.pente_moyenne_pct), 1), lib(prov.pente_sous_bassin_pct)],
        ['Source altimétrique', PE.premier(meta.source_altimetrique, PE.NC)],
        ['Loi pluie (Montana)', PE.premier(val('pluvio_montana'), PE.NC)],
        ['Coefficient de ruissellement', PE.estNombre(val('effective_runoff_coeff')) ? PE.nb(val('effective_runoff_coeff'), 2) : PE.NC],
    ];
    return `<details class="pe-note" style="margin: 12px 0 0; background: transparent;">
        <summary><span><i class="fas fa-sliders pe-ico"></i>Hypothèses de modélisation</span></summary>
        <div class="pe-note-corps">${PE.definitions(paires)}</div>
    </details>`;
};

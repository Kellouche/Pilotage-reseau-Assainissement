/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-11
 * Objet : Note de décision imprimable (bouton d'impression de l'expertise),
 *         partie 1 : contexte chiffré, en-tête, « L'essentiel » et « Où et
 *         pourquoi ». P3-42 — le document n'est plus une copie abrégée du
 *         rapport PDF (listes complètes, 10 pages) mais une note de 3 à 4
 *         pages pour le maître d'ouvrage : verdict, chiffres clés, points
 *         noirs, arbitrage des variantes, budget phasé, décisions attendues.
 *         Tous les chiffres viennent de la simulation et des agents.
 * ================================================================================
 */

(function () {
    const RI = window.RI;
    const nombre = v => (RI.estNombre(v) ? Number(v) : 0);

    RI.contexte = function (simData) {
        const k = simData.kpis || simData;
        const meta = simData.meta || {};
        const agents = simData.agents_expertise || k.agents_expertise || {};
        const finance = agents.analyse_variantes_financiere || {};
        const diag = agents.diagnostic_causal || {};
        const synth = agents.synthese_executive || {};
        const gc = agents.prescriptions_genie_civil || {};
        const risk = agents.matrice_risques || {};
        const detail = synth.detail_resilience || {};
        const deb = [...(diag.flooded_nodes || [])].sort((a, b) => nombre(b.flood_volume_m3) - nombre(a.flood_volume_m3));
        const deversants = deb.filter(f => nombre(f.flood_volume_m3) > 0);
        const variantes = (finance.variantes || []).filter(v => v.id !== 'V0');
        const sid = String(simData.simulation_id || simData.id || (simData.provenance || {}).inp_sha256 || '');
        return {
            simData, k, meta, agents, diag, synth, finance, gc, risk,
            lid: agents.solutions_hydrologie_durable || {},
            gf: agents.controle_modele_hydraulique || {},
            bufferSens: simData.buffer_sensitivity || k.buffer_sensitivity || {},
            plan: risk.synthese || {},
            variantes,
            rec: variantes.find(v => v.id === finance.variante_recommandee),
            ratios: finance.ratios_directeurs || {},
            // Regards hors exutoires (même décompte que le rapport PDF)
            nbRegards: RI.premier(Object.values(simData.node_results || {}).filter(n => String(n.type || '').toUpperCase() !== 'OUTFALL').length || undefined, detail.nb_regards, meta.junctions_count),
            nbTroncons: RI.premier(detail.nb_troncons, Object.keys(simData.conduit_results || {}).length || undefined, meta.conduits_count),
            nbDeb: Number(RI.premier(diag.nb_debordements, k.flooded_nodes_count, 0)),
            nbCharge: Number(RI.premier(diag.nb_surcharges, 0)),
            deb, deversants,
            volDeb: deversants.reduce((s, f) => s + nombre(f.flood_volume_m3), 0),
            bassin: RI.premier(meta.bassin_nom, meta.cluster_nom, meta.cluster_id !== undefined ? `Bassin ${meta.cluster_id}` : undefined, 'Réseau'),
            projet: RI.premier(simData.project_name, window._rawNetworkData && window._rawNetworkData.project_name, "Réseau d'assainissement"),
            reference: sid ? `DP-${sid.replace(/-/g, '').slice(0, 8).toUpperCase()}` : null,
            date: new Date().toLocaleDateString('fr-FR', { dateStyle: 'long' }),
        };
    };

    RI.nomCourt = v => RI.sobre((v && (v.nom || v.id)) || '').split(/\s—\s|\s\(/)[0];
    RI.mda = v => (RI.estNombre(v) ? `${RI.nb(Number(v) / 1e6, 1)} M DA` : RI.NC);

    /** Verdict factuel, même règle que le rapport PDF (rapport_pdf_indicateurs.verdict). */
    RI.verdict = function (c) {
        if (c.nbDeb > 0) return { etat: 'crit', titre: 'Insuffisance hydraulique avérée — débordements en surface' };
        if (c.nbCharge > 0) return { etat: 'vigil', titre: 'Capacité limite — mise en charge sans débordement' };
        return { etat: 'ok', titre: 'Réseau suffisant pour la pluie de projet' };
    };

    RI.entete = function (c) {
        const { k, meta } = c;
        const pluie = [RI.estNombre(k.pluvio_intensite_max_mmh) ? `${RI.unite(k.pluvio_intensite_max_mmh, 'mm/h', 1)} en pointe` : '',
            RI.estNombre(k.pluvio_hauteur_totale_mm) ? `${RI.unite(k.pluvio_hauteur_totale_mm, 'mm', 1)} cumulés` : '',
            RI.estNombre(meta.duree_heures) ? `sur ${RI.unite(meta.duree_heures, 'h', 0)}` : ''].filter(Boolean).join(', ');
        return `<header class="entete"><div><div class="marque">DrainPilot 5.2 · Note de décision</div>
            <h1>Assainissement pluvial du bassin ${RI.esc(c.bassin)}</h1>
            <div class="sous-titre">${RI.esc(c.projet)} · Pluie de projet : ${RI.esc(RI.premier(k.pluvio_periode_retour, meta.pluvio_periode_retour, RI.NC))}${pluie ? ` (${RI.esc(pluie)})` : ''}</div></div>
            <div class="date">${RI.esc(c.date)}${c.reference ? `<br>Rapport détaillé : ${RI.esc(c.reference)}` : ''}</div></header>`;
    };

    RI.sectionEssentiel = function (c) {
        const { k, plan, rec } = c;
        const v = RI.verdict(c);
        const lineaire = RI.estNombre(k.surcharged_length_m)
            ? ` (${RI.unite(k.surcharged_length_m, 'm')}${RI.estNombre(k.surcharged_length_pct) ? `, ${RI.pct(k.surcharged_length_pct, 0)} du linéaire` : ''})` : '';
        const constat = c.nbDeb > 0
            ? `${RI.nb(c.nbDeb)} regard(s) sur ${RI.nb(c.nbRegards)} atteignent la surface, dont ${RI.nb(c.deversants.length)} déversent au total ${RI.unite(c.volDeb, 'm³')} sur la voirie ; ${RI.nb(c.nbCharge)} tronçon(s) sur ${RI.nb(c.nbTroncons)} fonctionnent en charge${lineaire}.`
            : (c.nbCharge > 0 ? `Aucun débordement, mais ${RI.nb(c.nbCharge)} tronçon(s) sur ${RI.nb(c.nbTroncons)} fonctionnent en charge${lineaire} : la marge de sécurité est épuisée.`
                : "Le réseau évacue la pluie de projet à surface libre, sans mise en charge ni débordement.");
        const decision = rec
            ? `Retenir la ${RI.nomCourt(rec)} (${RI.mda(rec.cout_total_dzd)}), engager l'avant-projet des ${RI.nb(plan.nb_p1_critique)} action(s) urgentes P1 (${RI.mda(plan.cout_p1_dzd)}) et lancer les reconnaissances préalables (§5).`
            : "Aucun investissement n'est requis : entretien courant et surveillance des tronçons les plus sollicités.";
        const kpis = RI.indicateurs([
            ['Regards déversants', `${RI.nb(c.deversants.length)}`, `${RI.nb(c.nbDeb)} atteignent la surface`, c.deversants.length ? 'crit' : 'ok'],
            ['Volume débordé', RI.unite(c.volDeb, 'm³'), RI.estNombre(k.total_runoff_volume_m3) && k.total_runoff_volume_m3 > 0 ? `${RI.pct(100 * c.volDeb / k.total_runoff_volume_m3, 0)} du volume ruisselé` : '', c.volDeb > 0 ? 'crit' : 'ok'],
            ['Tronçons en charge', `${RI.nb(c.nbCharge)} / ${RI.nb(c.nbTroncons)}`, 'Q/Qcap ≥ 1 ou h/D ≥ 1', c.nbCharge ? 'vigil' : 'ok'],
            ["Débit de pointe à l'exutoire", RI.unite(k.peak_outflow_m3s, 'm³/s', 2), k.peak_time_str ? `atteint à ${k.peak_time_str}` : ''],
            ['Investissement recommandé', rec ? RI.mda(rec.cout_total_dzd) : '0 DA', rec ? RI.nomCourt(rec) : 'aucune variante requise'],
            ['dont urgences P1 (3 mois)', RI.mda(plan.cout_p1_dzd), `${RI.nb(plan.nb_p1_critique)} action(s)`, plan.nb_p1_critique ? 'crit' : ''],
        ]);
        return RI.section(1, "L'essentiel", '', `
            <div class="verdict ${v.etat}"><div class="verdict-t">${RI.esc(v.titre)}</div><p>${RI.esc(constat)}</p></div>
            ${kpis}<div class="decision"><div class="note-t">Décision proposée</div><p>${RI.esc(decision)}</p></div>`);
    };

    /** Action du plan rattachée à un regard (tronçon recalibré ou avaloir). */
    const actionDuRegard = (c, id) => (c.risk.actions_liste || []).find(a =>
        String(a.cible || '') === `Regard ${id}` || String(a.type_risque || '').toLowerCase().includes(`regard ${String(id).toLowerCase()} (`));

    RI.sectionCauses = function (c) {
        const { diag, gc } = c;
        const nbGc = nombre(gc.nb_troncons_a_recalibrer), nbRemous = nombre(gc.nb_troncons_suffisants_remous);
        const ratioMax = Math.max(0, ...(diag.surcharged_links || []).map(l => nombre(l.flow_ratio)));
        const causes = [
            nbGc ? `<b>Insuffisance de capacité</b> : ${RI.nb(nbGc)} tronçon(s) ne peuvent pas écouler le débit de pointe (taux de charge jusqu'à ${RI.pct(100 * ratioMax, 0)}) ; ils sont à recalibrer.` : '',
            nbRemous ? `<b>Mise en charge par remous</b> : ${RI.nb(nbRemous)} tronçon(s) de section suffisante sont noyés par la ligne d'eau de l'aval ; ils se rétablissent si l'aval est traité, sans travaux propres.` : '',
            nombre(diag.nb_goulots) ? `<b>Goulots d'étranglement</b> : ${RI.nb(diag.nb_goulots)} réduction(s) de diamètre vers l'aval.` : (c.nbCharge ? "Aucune réduction de diamètre vers l'aval n'est détectée." : ''),
            nombre(diag.nb_erosion) ? `<b>Vitesses érosives</b> : ${RI.nb(diag.nb_erosion)} tronçon(s) dépassent 4 m/s au pic (à vérifier : souvent une cote radier erronée).` : '',
        ].filter(Boolean);
        const top = c.deversants.slice(0, 5);
        const partTop = c.volDeb > 0 ? 100 * top.reduce((s, f) => s + nombre(f.flood_volume_m3), 0) / c.volDeb : null;
        const tPoints = top.length ? RI.tableau(
            [{ libelle: 'Regard' }, { libelle: 'Volume débordé', droite: 1 }, { libelle: 'Part du total', droite: 1 }, { libelle: 'Durée', droite: 1 }, { libelle: 'Traitement prévu' }],
            top.map(f => {
                const a = actionDuRegard(c, f.node_id);
                return [`<b>${RI.esc(f.node_id)}</b>`, RI.unite(f.flood_volume_m3, 'm³'), RI.pct(100 * nombre(f.flood_volume_m3) / c.volDeb, 0),
                    RI.unite(f.hours_flooded, 'h', 2), a ? `<span class="badge ${String(a.priorite).toLowerCase()}">${RI.esc(a.priorite)}</span> ${String(a.cible || '').startsWith('Regard') ? '' : `<b>${RI.esc(String(a.cible || '').split(' ')[0])}</b> : `}${RI.esc(RI.premier(a.action_requise, a.action, ''))}` : '—'];
            })) : '';
        const reste = c.deversants.length - top.length, sansVolume = c.nbDeb - c.deversants.length;
        const lecture = top.length ? `<p class="methode">Ces ${RI.nb(top.length)} regards concentrent ${RI.pct(partTop, 0)} du volume débordé.${reste > 0 ? ` ${RI.nb(reste)} autre(s) regard(s) déversent le reste.` : ''}${sansVolume > 0 ? ` ${RI.nb(sansVolume)} regard(s) atteignent le tampon sans déversement mesurable par SWMM (moins de 1 m³) : ils sont placés sous surveillance, sans travaux propres.` : ''}</p>` : '';
        const presc = Object.fromEntries((gc.prescriptions || []).map(p => [p.cid, p]));
        const charges = [...(diag.surcharged_links || [])].sort((a, b) => nombre(b.flow_ratio) - nombre(a.flow_ratio)).slice(0, 5);
        const tCharges = charges.length ? RI.tableau(
            [{ libelle: 'Tronçon' }, { libelle: 'Amont → aval' }, { libelle: 'Taux de charge', droite: 1 }, { libelle: 'Diamètre', droite: 1 }, { libelle: 'Prescription' }],
            charges.map(l => {
                const p = presc[l.cid];
                return [`<b>${RI.esc(l.cid)}</b>`, (l.upstream || l.downstream) ? `${RI.esc(l.upstream || '?')} → ${RI.esc(l.downstream || '?')}` : '—',
                    RI.pct(100 * nombre(l.flow_ratio), 0), p ? `Ø ${RI.nb(p.diam_actuel_mm)} → DN ${RI.nb(p.diam_prescrit_mm)}` : RI.esc(RI.premier(l.diam_mm && `Ø ${RI.nb(l.diam_mm)}`, '—')),
                    p ? `${RI.esc(p.materiau || '')}, ${RI.unite(p.longueur_m, 'm', 1)}` : 'section suffisante (remous)'];
            })) : '';
        return RI.section(2, 'Où et pourquoi', '', `
            ${causes.length ? `<ul class="causes">${causes.map(t => `<li>${t}</li>`).join('')}</ul>` : ''}
            ${tPoints ? `<div class="bloc"><h3>Points noirs : les regards qui déversent le plus</h3>${tPoints}${lecture}</div>` : ''}
            ${tCharges ? `<div class="bloc"><h3>Tronçons les plus surchargés</h3>${tCharges}</div>` : ''}`);
    };
})();

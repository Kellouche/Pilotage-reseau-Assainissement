/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Sections techniques du panneau « Expertise multi-agents » (P3-38) :
 *         1. diagnostic causal, 2. génie civil, 3. gestion durable des
 *         ouvrages (GDO), 4. priorisation des risques. Toutes les valeurs
 *         proviennent des sorties des agents ; « n.c. » si absentes.
 * ================================================================================
 */

(function () {
    const PE = window.PE;
    const liste = v => Array.isArray(v) ? v : [];

    // ── 1. Diagnostic causal ─────────────────────────────────────────────
    PE.sectionDiagnostic = function (diag, ctx) {
        const debord = liste(diag.flooded_nodes);
        const surch = liste(diag.surcharged_links);
        const goulots = liste(diag.bottlenecks);
        const lentes = liste(diag.low_velocity_links);
        const rapides = liste(diag.high_velocity_links);
        const nDeb = PE.premier(diag.nb_debordements, ctx.nbDebordements, debord.length);
        const nSur = PE.premier(diag.nb_surcharges, ctx.nbSurcharges, surch.length);
        const contenu = [
            PE.kpis([
                PE.kpi('Regards en débordement', PE.nb(nDeb), '', 'Inondation de surface', Number(nDeb) > 0 ? 'crit' : 'ok'),
                PE.kpi('Tronçons en charge', PE.nb(nSur), '', 'Q/Qcap ≥ 1 ou h/D ≥ 1', Number(nSur) > 0 ? 'vigil' : 'ok'),
                PE.kpi('Goulots d\'étranglement', PE.nb(PE.premier(diag.nb_goulots, goulots.length)), '', 'Réduction de section vers l\'aval'),
                PE.kpi('Autocurage insuffisant', PE.nb(PE.premier(diag.nb_autocurage_faible, lentes.length)), '', 'Vitesse < 0,6 m/s'),
                PE.kpi('Vitesses excessives', PE.nb(PE.premier(diag.nb_erosion, rapides.length)), '', 'Risque d\'abrasion'),
            ]),
            PE.note('Note de l\'agent 1 — diagnostic causal', diag.note_technique),
            PE.tableau({
                id: 'debordements', titre: 'Regards en débordement', lignes: debord,
                vide: 'Aucun débordement de surface pour cet événement.',
                colonnes: [
                    { cle: 'node_id', libelle: 'Regard', type: 'regard' },
                    { cle: 'hours_flooded', libelle: 'Durée (h)', type: 'nombre', decimales: 2 },
                    { cle: 'flood_volume_m3', libelle: 'Volume débordé (m³)', type: 'nombre', decimales: 1, somme: true },
                    { cle: 'peak_flow_cms', libelle: 'Débit de pointe (m³/s)', type: 'nombre', decimales: 3 },
                    { cle: 'diagnostic', libelle: 'Diagnostic', long: true },
                ],
            }),
            PE.tableau({
                id: 'surcharges', titre: 'Tronçons en charge', lignes: surch, total: diag.nb_surcharges,
                vide: 'Aucun tronçon en charge.',
                colonnes: [
                    { libelle: 'Tronçon', type: 'troncon', valeur: l => PE.premier(l.cid, l.conduit) },
                    { libelle: 'Amont → aval', valeur: l => (l.upstream || l.downstream) ? `${PE.idPropre(l.upstream)} → ${PE.idPropre(l.downstream)}` : null },
                    { cle: 'nom_voie', libelle: 'Voie' },
                    { cle: 'flow_ratio', libelle: 'Q/Qcap', type: 'nombre', decimales: 2 },
                    { cle: 'depth_ratio', libelle: 'h/D', type: 'nombre', decimales: 2 },
                    { libelle: 'DN (mm)', type: 'nombre', valeur: l => PE.premier(l.diam, l.diametre_mm) },
                    { libelle: 'Longueur (m)', type: 'nombre', decimales: 1, valeur: l => PE.premier(l.longueur_m, l.longueur) },
                    { cle: 'cause', libelle: 'Cause identifiée', long: true },
                ],
            }),
            PE.tableau({
                id: 'goulots', titre: 'Goulots d\'étranglement géométriques', lignes: goulots,
                vide: 'Aucune réduction de section vers l\'aval détectée.',
                colonnes: [
                    { libelle: 'Tronçon', type: 'troncon', valeur: l => PE.premier(l.cid, l.conduit, l.aval) },
                    { libelle: 'Description', long: true, valeur: l => PE.premier(l.description, l.cause) },
                ],
            }),
            PE.tableau({
                id: 'autocurage', titre: 'Tronçons à autocurage insuffisant', lignes: lentes, total: diag.nb_autocurage_faible,
                vide: 'Autocurage satisfaisant sur l\'ensemble du linéaire.',
                colonnes: [
                    { libelle: 'Tronçon', type: 'troncon', valeur: l => PE.premier(l.cid, l.conduit) },
                    { libelle: 'Vitesse max (m/s)', type: 'nombre', decimales: 2, valeur: l => PE.premier(l.velocity_ms, l.vitesse) },
                    { cle: 'flow_ratio', libelle: 'Q/Qcap', type: 'nombre', decimales: 2 },
                    { libelle: 'Longueur (m)', type: 'nombre', decimales: 1, valeur: l => PE.premier(l.longueur_m, l.longueur) },
                    { cle: 'cause', libelle: 'Cause', long: true },
                ],
            }),
            PE.tableau({
                id: 'vitesses', titre: 'Tronçons à vitesse excessive', lignes: rapides, total: diag.nb_erosion,
                vide: 'Aucune vitesse excessive.',
                colonnes: [
                    { libelle: 'Tronçon', type: 'troncon', valeur: l => PE.premier(l.cid, l.conduit) },
                    { libelle: 'Vitesse max (m/s)', type: 'nombre', decimales: 2, valeur: l => PE.premier(l.velocity_ms, l.vitesse) },
                    { cle: 'cause', libelle: 'Cause', long: true },
                ],
            }),
        ].join('');
        return PE.section('diag', 'Diagnostic causal', 'Agent 1 — régime d\'écoulement Saint-Venant 1D, causes racines des désordres', contenu);
    };

    // ── 2. Génie civil et dimensionnement ───────────────────────────────
    PE.sectionGenieCivil = function (gc) {
        const presc = liste(gc.prescriptions);
        const remous = liste(gc.conduites_suffisantes_remous);
        const bpu = gc.decomposition_bpu || {};
        const postes = [
            ['Terrassement et blindage', bpu.montant_terrassement_dzd, bpu.terrassement_blindage_pct],
            ['Fourniture des tuyaux', bpu.montant_fourniture_dzd, bpu.fourniture_tuyaux_pct],
            ['Pose et remblai compacté', bpu.montant_pose_remblai_dzd, bpu.pose_remblai_compacte_pct],
            ['Réfection de chaussée', bpu.montant_chaussee_dzd, bpu.refection_chaussee_enrobe_pct],
        ].filter(p => PE.estNombre(p[2]) && Number(p[2]) > 0);
        const nuances = ['#38bdf8', '#0ea5e9', '#0284c7', '#075985'];
        const repartition = postes.length ? PE.bloc('Décomposition du bordereau des prix (BPU)', `
            <div class="pe-repartition">${postes.map((p, i) => `<span style="width:${Number(p[2])}%;background:${nuances[i]}" title="${PE.esc(p[0])}"></span>`).join('')}</div>
            <div class="pe-legende">${postes.map((p, i) => `<div><span class="pe-pastille" style="background:${nuances[i]}"></span>${PE.esc(p[0])} : <b>${PE.pct(p[2], 0)}</b> · ${PE.da(p[1])}</div>`).join('')}</div>`) : '';
        const regles = gc.prescriptions_structurelles && typeof gc.prescriptions_structurelles === 'object'
            ? Object.entries(gc.prescriptions_structurelles) : [];
        const libelleRegle = k => ({
            regles_fascicule: 'Règles de calcul', charges_roulantes: 'Charges roulantes', pehd_sn8: 'PEHD SN8',
            beton_135a: 'Béton armé 135A', couverture_minimale: 'Couverture minimale',
            blindage_tranchee: 'Blindage de tranchée', compactage_remblai: 'Compactage du remblai',
        }[k] || k.replace(/_/g, ' '));
        const texteRegle = v => (v && typeof v === 'object') ? Object.values(v).join(' · ') : v;
        const contenu = [
            PE.kpis([
                PE.kpi('Tronçons à recalibrer', PE.nb(PE.premier(gc.nb_troncons_a_recalibrer, presc.length)), '', 'Déficit capacitaire propre', 'accent'),
                PE.kpi('Linéaire à renouveler', PE.nb(gc.metres_lineaires_totaux, 1), 'ml'),
                PE.kpi('Enveloppe travaux', PE.da(gc.cout_global_estime_dzd), '', 'Hors rétention'),
                PE.kpi('Tronçons préservés', PE.nb(PE.premier(gc.nb_troncons_suffisants_remous, remous.length)), '', 'En charge par remous aval'),
            ]),
            PE.note('Note de l\'agent 2 — génie civil', gc.note_technique),
            PE.tableau({
                id: 'prescriptions', titre: 'Prescriptions de recalibrage (Manning-Strickler, Q/Qcap ≤ 0,8)', lignes: presc,
                vide: 'Aucun tronçon ne requiert de recalibrage pour cet événement.',
                colonnes: [
                    { libelle: 'Tronçon', type: 'troncon', valeur: l => PE.premier(l.cid, l.conduit) },
                    { cle: 'nom_voie', libelle: 'Voie' },
                    { libelle: 'DN actuel (mm)', type: 'nombre', valeur: l => PE.premier(l.diam_actuel_mm, l.diametre_actuel_mm) },
                    { libelle: 'DN prescrit (mm)', type: 'nombre', valeur: l => PE.premier(l.diam_prescrit_mm, l.dn_normalise_mm, l.diametre_requis_mm) },
                    { cle: 'gain_capacite_pct', libelle: 'Gain de capacité', type: 'pct', decimales: 0 },
                    { libelle: 'Longueur (m)', type: 'nombre', decimales: 1, somme: true, valeur: l => PE.premier(l.longueur_m, l.longueur) },
                    { libelle: 'Matériau', valeur: l => PE.premier(l.materiau, l.materiau_recommande) },
                    { cle: 'classe_rigidite', libelle: 'Classe' },
                    { cle: 'cout_estime_dzd', libelle: 'Coût estimé', type: 'montant', somme: true },
                    { cle: 'type_travaux', libelle: 'Nature des travaux' },
                ],
            }),
            PE.tableau({
                id: 'recap_dn', titre: 'Récapitulatif par diamètre', lignes: liste(gc.recapitulatif_par_dn), recherche: false,
                colonnes: [
                    { libelle: 'DN', valeur: l => PE.premier(l.label, l.dn) },
                    { cle: 'materiau', libelle: 'Matériau' },
                    { cle: 'classe', libelle: 'Classe' },
                    { cle: 'nb_troncons', libelle: 'Tronçons', type: 'nombre', somme: true },
                    { cle: 'lineaire_ml', libelle: 'Linéaire (ml)', type: 'nombre', decimales: 1, somme: true },
                    { cle: 'pct_lineaire', libelle: 'Part du linéaire', type: 'pct' },
                    { cle: 'cout_unitaire_ml_dzd', libelle: 'Prix unitaire (DA/ml)', type: 'nombre' },
                    { cle: 'cout_total_dzd', libelle: 'Coût', type: 'montant', somme: true },
                    { cle: 'pct_budget', libelle: 'Part du budget', type: 'pct' },
                ],
            }),
            repartition,
            PE.tableau({
                id: 'remous', titre: 'Tronçons en charge préservés (section suffisante, remous aval)', lignes: remous,
                vide: 'Aucun tronçon préservé.',
                colonnes: [
                    { libelle: 'Tronçon', type: 'troncon', valeur: l => PE.premier(l.cid, l.conduit) },
                    { cle: 'diam_actuel_mm', libelle: 'DN actuel (mm)', type: 'nombre' },
                    { cle: 'diam_theorique_mm', libelle: 'DN théorique (mm)', type: 'nombre' },
                    { cle: 'longueur_m', libelle: 'Longueur (m)', type: 'nombre', decimales: 1 },
                    { cle: 'flow_ratio', libelle: 'Q/Qcap', type: 'nombre', decimales: 2 },
                    { cle: 'motif', libelle: 'Motif', long: true },
                ],
            }),
            regles.length ? PE.bloc('Prescriptions structurelles (fascicule 70)', PE.definitions(regles.map(([k, v]) => [libelleRegle(k), texteRegle(v)]))) : '',
        ].join('');
        return PE.section('gc', 'Génie civil et dimensionnement', 'Agent 2 — recalibrage des collecteurs, métrés et bordereau des prix', contenu);
    };

    // ── 3. Gestion durable des ouvrages (GDO) ───────────────────────────
    PE.sectionGdo = function (lid) {
        const sol = liste(lid.solutions);
        const contenu = [
            PE.kpis([
                PE.kpi('Volume tampon requis', PE.nb(lid.volume_tampon_requis_m3, 0), 'm³', 'Écrêtement de la pointe', 'accent'),
                PE.kpi('Emprise du bassin', PE.nb(lid.surface_bassin_m2, 0), 'm²'),
                PE.kpi('Solutions proposées', PE.nb(sol.length)),
            ]),
            PE.note('Note de l\'agent 3 — gestion durable des ouvrages', lid.note_technique),
            PE.tableau({
                id: 'gdo', titre: 'Solutions de rétention et d\'infiltration à la source', lignes: sol,
                vide: 'Aucune solution de gestion à la source proposée.',
                colonnes: [
                    { libelle: 'Solution', valeur: l => PE.premier(l.solution, l.designation) },
                    { cle: 'type', libelle: 'Type', long: true },
                    { cle: 'volume_utile_m3', libelle: 'Volume utile (m³)', type: 'nombre', somme: true },
                    { cle: 'emprise_au_sol_m2', libelle: 'Emprise (m²)', type: 'nombre', somme: true },
                    { cle: 'dimensionnement', libelle: 'Dimensionnement', long: true },
                    { cle: 'reduction_debit_pointe_estimee', libelle: 'Abattement de pointe' },
                    { libelle: 'Impact attendu', long: true, valeur: l => PE.premier(l.impact_attendu, l.avantage) },
                ],
            }),
        ].join('');
        return PE.section('lid', 'Gestion durable des ouvrages (GDO)', 'Agent 3 — rétention, infiltration et temporisation à la source', contenu);
    };

    // ── 4. Priorisation des risques ─────────────────────────────────────
    PE.sectionRisques = function (risk) {
        const s = risk.synthese || {};
        const ap = risk.actions_priorisees || {};
        let actions = liste(risk.actions_liste);
        if (!actions.length) {
            ['P1', 'P2', 'P3'].forEach(p => liste(ap[p]).forEach(a => actions.push(Object.assign({ priorite: p }, a))));
        }
        const niveau = p => ({ P1: 'crit', P2: 'vigil', P3: '' }[String(p).toUpperCase()] || '');
        const typeCible = a => /regard|n(œ|oe)ud|node/i.test(String(a.type_element || '')) ? 'regard' : 'troncon';
        const contenu = [
            PE.kpis([
                PE.kpi('P1 — urgence critique', PE.nb(PE.premier(s.nb_p1_critique, liste(ap.P1).length)), 'actions', PE.da(s.cout_p1_dzd), 'crit'),
                PE.kpi('P2 — alerte majeure', PE.nb(PE.premier(s.nb_p2_majeur, liste(ap.P2).length)), 'actions', PE.da(s.cout_p2_dzd), 'vigil'),
                PE.kpi('P3 — maintenance', PE.nb(PE.premier(s.nb_p3_maintenance, liste(ap.P3).length)), 'actions', PE.da(s.cout_p3_dzd)),
                PE.kpi('Programme total', PE.da(s.cout_total_dzd), '', 'Somme des trois horizons', 'accent'),
            ]),
            PE.note('Note de l\'agent 4 — priorisation des risques', risk.note_technique),
            PE.tableau({
                id: 'actions', titre: 'Programme d\'actions hiérarchisé', lignes: actions, filtres: ['P1', 'P2', 'P3'],
                vide: 'Aucune action requise.',
                colonnes: [
                    { libelle: 'Priorité', valeur: a => a.priorite, rendu: a => a.priorite ? PE.badge(niveau(a.priorite), a.priorite) : '—' },
                    { libelle: 'Cible', valeur: a => PE.premier(a.conduite, a.cible),
                      rendu: a => {
                          const libelle = PE.premier(a.conduite, a.cible);
                          if (!libelle) return '—';
                          const id = String(PE.premier(a.cible, a.conduite)).split(/[\s(]/)[0];   // « C_1 (2674➔2673) » → « C_1 »
                          return PE.tableauCellule(typeCible(a), id, libelle);
                      } },
                    { cle: 'type_risque', libelle: 'Type de risque' },
                    { libelle: 'Problème', long: true, valeur: a => PE.premier(a.probleme, a.type_risque) },
                    { libelle: 'Action requise', long: true, valeur: a => PE.premier(a.action_requise, a.action) },
                    { libelle: 'Délai', valeur: a => PE.premier(a.delai_recommande, a.urgence) },
                    { cle: 'estimation_cout_dzd', libelle: 'Coût estimé', type: 'montant', somme: true },
                ],
            }),
        ].join('');
        return PE.section('risk', 'Priorisation des risques', 'Agent 4 — hiérarchisation multicritère des interventions (P1 à 3 mois, P2 à 12 mois, P3 maintenance)', contenu);
    };

    // Lien de localisation réutilisable hors des colonnes typées
    PE.tableauCellule = function (type, id, libelle) {
        const propre = PE.idPropre(id);
        return `<button type="button" class="pe-lien" title="Localiser sur la carte" onclick="PE.localiser('${type === 'regard' ? 'regard' : 'conduite'}', '${propre.replace(/[^\w.:-]/g, '')}')">${PE.esc(libelle || propre)}<i class="fas fa-location-crosshairs"></i></button>`;
    };
})();

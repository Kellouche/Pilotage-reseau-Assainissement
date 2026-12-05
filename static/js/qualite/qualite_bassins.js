/**
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-05
Date de modification : 2026-12-05 (case N3 prime sur filtre sévérité)
Objet : Filtre « Bassin versant » du cockpit qualité — liste déroulante
        avec pastille score, filtrage carte/file par cle_anomalie et
        bascule des KPIs en vue bassin (extrait de qualite_etat_carte.js
        pour respecter la limite de 600 lignes).
================================================================================
*/

// Scores qualité par bassin versant (/qualite/scores-bassins) —
// alimente le filtre « Bassin » et la bascule des KPIs en mode basin.
let _bassinsData = null;
let _clesBassinActif = null;
// Texte KPI « Total · À traiter · Info » calculé pour le bassin
// courant — relu par mettreAJourCompteurQueue qui sinon réécrirait
// les totaux GLOBAUX de la synthèse à chaque filtrage.
let _kpiBassinTotalTexte = null;

function _cleBassin(b) {
    return String(b.cluster_id || b.bassin_ref || b.exutoire_noeud ||
        b.nom_bassin || 'inconnu');
}

function _nomBassin(b) {
    return b.nom_bassin || b.bassin_ref || `Bassin ${_cleBassin(b)}`;
}

async function chargerScoresBassins(headers) {
    try {
        const resp = await fetch(`${API_BASE}/scores-bassins`, {
            headers, credentials: 'include'
        });
        if (!resp.ok) return;
        _bassinsData = await resp.json();
        peuplerSelectBassins();
        // Si un bassin était déjà sélectionné (ex. rechargement),
        // resynchroniser les KPIs.
        majKpisBassin();
    } catch (err) {
        console.warn('[QUALITE] scores-bassins indisponible:', err);
    }
}

function peuplerSelectBassins() {
    const sel = document.getElementById('filter-bassin');
    if (!sel || !_bassinsData || !_bassinsData.bassins) return;
    const precedent = sel.value;
    sel.innerHTML = '<option value="">Tous les bassins</option>';
    // Tri alphabétique nature (« 16_… » avant « 34_… ») : 157 bassins
    // dans l'ordre du cache clusters étaient introuvables.
    [..._bassinsData.bassins]
        .sort((a, b) => _nomBassin(a).localeCompare(_nomBassin(b), 'fr', { numeric: true }))
        .forEach(b => {
            const opt = document.createElement('option');
            opt.value = _cleBassin(b);
            const score = b.score_qualite != null ? ` — ${b.score_qualite} %` : ' — non évalué';
            // nb_anomalies exclut « donnees_manquantes » (N3, informatif —
            // jamais anomalie) : le compteur colle avec la file et la carte.
            opt.textContent = `${_nomBassin(b)}${score} (${b.nb_anomalies ?? 0} anom.)`;
            sel.appendChild(opt);
        });
    if (precedent && [...sel.options].some(o => o.value === precedent)) {
        sel.value = precedent;
    }
}

function _bassinSelectionne() {
    const sel = document.getElementById('filter-bassin');
    if (!sel || !sel.value || !_bassinsData) return null;
    const cle = sel.value;
    return (_bassinsData.bassins || []).find(b => _cleBassin(b) === cle) || null;
}

// Bascule des KPIs : vue réseau (synthèse globale) ou vue bassin.
function majKpisBassin() {
    const b = _bassinSelectionne();
    if (!b) {
        _clesBassinActif = null;
        _kpiBassinTotalTexte = null;
        if (currentSynthese) afficherSynthese(currentSynthese);
        return;
    }
    _clesBassinActif = new Set(b.cles_anomalies || []);

    const score = b.score_qualite;
    const elVerdict = document.getElementById('kpi-verdict');
    let verdict = 'indetermine';
    if (score != null) {
        verdict = score >= 95 ? 'conforme'
            : score >= 80 ? 'a_surveiller' : 'action_requise';
    }
    elVerdict.textContent = verdict === 'indetermine'
        ? 'NON ÉVALUÉ' : verdict.toUpperCase().replace('_', ' ');
    elVerdict.className = verdict === 'conforme' ? 'kpi-pill pill-success'
        : verdict === 'a_surveiller' ? 'kpi-pill pill-warning'
        : 'kpi-pill pill-danger';

    const dims = b.dimensions || {};
    const topo = dims.topologie || {};
    document.getElementById('kpi-score-topo').textContent =
        `${topo.score_qualite ?? '--'}%`;
    document.getElementById('kpi-topo-detail').textContent =
        `Bassin : ${_nomBassin(b)} — ${topo.elements_penalises ?? 0} pénalisés`;

    const alti = dims.altimetrie || {};
    document.getElementById('kpi-score-alti').textContent =
        `${alti.score_qualite ?? '--'}%`;
    document.getElementById('kpi-alti-detail').textContent =
        `À compléter : ${alti.total_anomalies ?? 0}`;

    // Compteurs d'anomalies recalculés sur les features du bassin en
    // appliquant les MÊMES filtres que la file (catégorie, sévérité,
    // statut) : sinon le KPI affichait le total du bassin alors que la
    // liste en dessous était filtrée (ex. 44 au KPI vs 34 dans la file).
    const catF = document.getElementById('filter-categorie')?.value || '';
    const sevF = document.getElementById('filter-severite')?.value || '';
    const statF = document.getElementById('filter-statut')?.value || '';
    const inclureN3 = document.getElementById('chk-toggle-n3')?.checked || false;
    let ouvertes = 0, total = 0, info = 0;
    const cles = _clesBassinActif;
    (currentAnomaliesGeoJSON?.features || []).forEach(feat => {
        const p = feat.properties || {};
        if (!p.cle_anomalie || !cles.has(p.cle_anomalie)) return;
        if (catF && !catF.split(',').includes(p.categorie)) return;
        const estN3 = p.categorie === 'donnees_manquantes';
        // Même contournement que la file : la case N3 cochée prime
        // sur le filtre sévérité pour les « données manquantes ».
        if (sevF && p.severite !== sevF && !(estN3 && inclureN3)) return;
        if (statF && (p.statut || 'a_traiter') !== statF) return;
        total++;
        // N3 « jamais anomalie » : comptées en info, jamais « à traiter ».
        if (!estN3 && (p.statut || 'a_traiter') === 'a_traiter') ouvertes++;
        if (p.severite === 'informatif') info++;
    });
    document.getElementById('kpi-anom-ouvertes').textContent = ouvertes;
    _kpiBassinTotalTexte = `Total: ${total} · À traiter: ${ouvertes} · Info: ${info}`;
    document.getElementById('kpi-anom-total').textContent = _kpiBassinTotalTexte;
}

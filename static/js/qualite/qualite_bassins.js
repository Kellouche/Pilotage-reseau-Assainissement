/**
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-05
Date de modification : 2026-12-05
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
    _bassinsData.bassins.forEach(b => {
        const opt = document.createElement('option');
        opt.value = _cleBassin(b);
        const score = b.score_qualite != null ? ` — ${b.score_qualite} %` : ' — non évalué';
        // nb_anomalies inclut les « donnees_manquantes » (N3), catégorie
        // masquée par défaut dans la carte : on ventile pour que le
        // compteur colle avec ce que l'utilisateur voit à l'écran.
        const nbTotal = b.nb_anomalies ?? 0;
        const nbN3 = (b.anomalies_par_categorie || {}).donnees_manquantes || 0;
        const nbVisibles = Math.max(0, nbTotal - nbN3);
        const libAnom = nbN3 > 0
            ? `${nbVisibles} anom. + ${nbN3} N3`
            : `${nbTotal} anom.`;
        opt.textContent = `${_nomBassin(b)}${score} (${libAnom})`;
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

    // Compteurs d'anomalies recalculés sur les features du bassin
    // (statut « à traiter » = défaut, cohérent avec la synthèse globale).
    let ouvertes = 0, total = 0, info = 0;
    const cles = _clesBassinActif;
    (currentAnomaliesGeoJSON?.features || []).forEach(feat => {
        const p = feat.properties || {};
        if (!p.cle_anomalie || !cles.has(p.cle_anomalie)) return;
        total++;
        if ((p.statut || 'a_traiter') === 'a_traiter') ouvertes++;
        if (p.severite === 'informatif') info++;
    });
    document.getElementById('kpi-anom-ouvertes').textContent = ouvertes;
    document.getElementById('kpi-anom-total').textContent =
        `Total: ${total} · À traiter: ${ouvertes} · Info: ${info}`;
}

/**
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-05
Date de modification : 2026-12-05
Objet : Création des markers Leaflet d'anomalies (popup, tooltip, clic)
        — extrait de qualite_etat_carte.js pour respecter la limite de
        600 lignes et permettre la création par lots asynchrones.
================================================================================
*/

// Construit le marker circleMarker d'un item de file (item.marker est
// ensuite renseigné par l'appelant). item = { feature, properties, _latlng }.
function creerMarqueurAnomalie(item) {
    const p = item.properties;
    const latLng = item._latlng;

    // Couleur icône par sévérité
    let color = 'var(--sev-informatif)';
    if (p.severite === 'critique') color = 'var(--sev-critique)';
    else if (p.severite === 'majeure') color = 'var(--sev-majeure)';
    else if (p.severite === 'mineure') color = 'var(--sev-mineure)';

    const marker = L.circleMarker(latLng, {
        radius: p.severite === 'critique' ? 7 : (p.severite === 'majeure' ? 6 : 4),
        fillColor: color,
        color: '#ffffff',
        weight: 1.5,
        opacity: 1,
        fillOpacity: 0.9,
        severite: p.severite
    });

    // Popup rapide — pour les orphelins, version compacte : titre +
    // ID + une ligne de contexte (la description complète reste dans
    // la fiche). Pour les autres anomalies, affichage standard.
    if (p._orphelin) {
        const _estRegard = p._orphelin.genre === 'regard';
        const _typeLbl = _estRegard && p._orphelin.type_noeud
            ? ` ${String(p._orphelin.type_noeud).toLowerCase()}` : '';
        const _resume = p._orphelin.resume ? ` — ${p._orphelin.resume}` : '';
        marker.bindPopup(`
            <div style="font-size:12px; min-width:200px;">
                <div style="font-weight:700; margin-bottom:4px; color:${color};">${_estRegard ? 'Nœud' + _typeLbl + ' isolé' : 'Tronçon orphelin'}</div>
                <div><strong>ID :</strong> <span class="monospace-tag">${p._orphelin.id}</span></div>
                <div style="margin:4px 0; color:#334155;">Aucune connexion au réseau${_resume}</div>
                <div style="display:flex; justify-content:space-between; margin-top:6px; align-items:center;">
                    <span class="badge-sev badge-${p.severite}">${p.severite}</span>
                    <span style="font-size:11px; font-weight:600;">Statut: ${p.statut || 'a_traiter'}</span>
                </div>
            </div>
        `);
    } else {
    marker.bindPopup(`
        <div style="font-size:12px; min-width:200px;">
            <div style="font-weight:700; margin-bottom:4px; color:${color};">${libelleCategorie(p.categorie).toUpperCase()}</div>
            <div><strong>Tronçon:</strong> ${p.id_conduite || p.cle_anomalie?.substring(0,8)}</div>
            <div style="margin:4px 0; color:#334155;">${p.description || ''}</div>
            <div style="display:flex; justify-content:space-between; margin-top:6px; align-items:center;">
                <span class="badge-sev badge-${p.severite}">${p.severite}</span>
                <span style="font-size:11px; font-weight:600;">Statut: ${p.statut || 'a_traiter'}</span>
            </div>
        </div>
    `);
    }

    // Infobulle au survol : le numéro du nœud/tronçon sans ouvrir la fiche
    if (p._orphelin) {
        const _tip = p._orphelin.genre === 'regard'
            ? `Nœud isolé : ${p._orphelin.id}`
            : `Tronçon orphelin : ${p._orphelin.id}`;
        marker.bindTooltip(_tip, { permanent: false, direction: 'top', offset: [0, -6] });
    }

    marker.on('click', () => {
        const idx = currentQueueList.findIndex(it => it.properties.cle_anomalie === p.cle_anomalie);
        if (idx >= 0) {
            currentQueueIndex = idx;
            afficherFicheAnomalie(currentQueueList[currentQueueIndex], false);
            mettreAJourCompteurQueue();
        }
    });

    return marker;
}

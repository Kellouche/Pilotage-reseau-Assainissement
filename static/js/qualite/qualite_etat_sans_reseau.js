/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : Page /qualite — état « aucun réseau actif » (P0-19) : détection du
 *         projet actif de l'organisation et affichage d'un état vide explicite,
 *         sans appeler les routes d'audit vouées au 404.
 * ================================================================================
 */

// 3a. Réseau actif de l'organisation (P0-19). En cas de doute (erreur
// réseau, réponse inattendue), on poursuit le chargement normal.
async function organisationAReseauActif(headers) {
    try {
        const resp = await fetch('/api/v1/network/datasets', { headers, credentials: 'include' });
        if (!resp.ok) return true;
        const data = await resp.json();
        return !!(data && data.active_project);
    } catch (e) {
        return true;
    }
}

function afficherEtatSansReseau() {
    const texte = (id, valeur) => {
        const el = document.getElementById(id);
        if (el) el.textContent = valeur;
    };
    texte('header-projet-name', 'Aucun réseau');
    texte('header-gpkg-version', 'Version : —');
    texte('kpi-verdict', 'Aucun réseau');
    texte('kpi-score-topo', '— %');
    texte('kpi-topo-detail', 'Extrémités : —');
    texte('kpi-score-alti', '— %');
    texte('kpi-alti-detail', 'À compléter : —');
    texte('kpi-anom-ouvertes', '—');
    texte('kpi-anom-total', 'Total : —');
    texte('top-action-hint', 'Importez un réseau (.gpkg ou .inp) depuis le cockpit pour lancer l\'audit qualité.');
    const ficheEl = document.getElementById('fiche-container');
    if (ficheEl) {
        ficheEl.innerHTML = `
            <div class="etat-sans-reseau" style="border:1px solid var(--border, #334155); border-radius:8px; padding:20px; margin:15px; text-align:center;">
                <h4 style="margin-bottom:8px; font-size:1rem;">Aucun réseau actif pour votre organisation</h4>
                <p style="color:var(--text-muted); font-size:0.85rem; margin-bottom:15px;">
                    L'audit qualité porte sur le réseau actif. Importez votre réseau (GeoPackage ou modèle SWMM .inp)
                    ou chargez le réseau d'exemple depuis le catalogue du cockpit.
                </p>
                <a href="/map" class="btn-refresh" style="display:inline-flex; margin:0 auto; text-decoration:none;">
                    Ouvrir le catalogue de réseaux
                </a>
            </div>
        `;
    }
}

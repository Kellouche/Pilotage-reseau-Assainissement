/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-12
 * Date de modification : 2026-12-12
 * Objet : P2-39 — fiche de synthèse « Morphologie du bassin et transformation
 *         pluie-débit » : forme (Kc, rectangle équivalent, Rf, allongement),
 *         réseau (plus long cheminement, pentes), temps caractéristiques
 *         (temps d'entrée, parcours réseau, tc, Kirpich), réponse mesurée
 *         (décalages pic à pic avec résolution et barycentrique) et constats.
 *         Toutes les valeurs viennent de kpis.morphologie_bassin (calculé côté
 *         serveur depuis le modèle réellement simulé) ; rien n'est déduit de Ceff.
 * ================================================================================
 */

(function() {
    'use strict';

    const _esc = (t) => String(t == null ? '' : t)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    /** Nombre au format français ; « -- » si absent. */
    function _n(v, dec) {
        if (typeof v !== 'number' || !Number.isFinite(v)) return '--';
        return v.toLocaleString('fr-FR', { minimumFractionDigits: dec, maximumFractionDigits: dec });
    }

    function _hhmm(minutes) {
        if (typeof minutes !== 'number' || !Number.isFinite(minutes)) return '--:--';
        const m = Math.round(minutes);
        return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
    }

    function _ligne(libelle, valeur, aide) {
        const t = aide ? ` title="${_esc(aide)}"` : '';
        return `<div style="color:#94a3b8;"${t}>${libelle}</div><div style="text-align:right;font-weight:600;">${valeur}</div>`;
    }

    function _bloc(titre, lignes) {
        return `<div style="margin-bottom:12px;">
            <div style="font-size:0.72rem;color:#38bdf8;text-transform:uppercase;letter-spacing:0.05em;margin-bottom:4px;">${titre}</div>
            <div style="display:grid;grid-template-columns:1fr auto;gap:3px 16px;font-size:0.83rem;">${lignes.join('')}</div>
        </div>`;
    }

    /** Contenu HTML de la fiche (exporté pour les tests et la réutilisation). */
    window.construireHtmlFichePluieDebit = function(morpho, kpis) {
        kpis = kpis || {};
        if (!morpho || morpho.statut !== 'calcule') {
            const detail = (morpho && morpho.detail) || 'étude non disponible pour cette simulation — relancer la simulation';
            return `<p style="font-size:0.85rem;color:#fbbf24;">Morphologie du bassin non disponible : ${_esc(detail)}.</p>`;
        }
        const f = morpho.forme || {}, r = morpho.reseau || {}, s = morpho.surface || {};
        const tc = morpho.temps_concentration || {}, tr = morpho.transformation || {};
        const rect = f.rectangle_equivalent || {};
        const bloc = tr.bloc_pluie_max || {};
        const ceff = typeof kpis.effective_runoff_coeff === 'number' ? kpis.effective_runoff_coeff : null;

        const forme = _bloc('Forme du bassin modélisé', [
            _ligne('Surface', `${_n(f.surface_ha, 2)} ha`),
            _ligne('Périmètre', `${_n(f.perimetre_km, 2)} km`),
            _ligne('Indice de compacité K<sub>c</sub> (Gravelius)', `${_n(f.indice_compacite_kc, 2)} · ${_esc(f.interpretation_forme || '')}`,
                'Kc = 0,28·P/√A ; 1 = cercle, croît avec l\'allongement'),
            _ligne('Rectangle équivalent', rect.longueur_km != null
                ? `${_n(rect.longueur_km * 1000, 0)} × ${_n(rect.largeur_km * 1000, 0)} m` : '-- (bassin compact)'),
            _ligne('Facteur de forme R<sub>f</sub> (Horton)', _n(f.facteur_forme_horton_rf, 3), 'Rf = A / Lb², Lb plus grande dimension'),
            _ligne('Coefficient d\'allongement M', _n(r.coefficient_allongement_m, 2), 'M = L / √A (Caquot)'),
        ]);
        const reseau = _bloc('Réseau et relief', [
            _ligne('Plus long cheminement hydraulique', `${_n(r.longueur_plus_long_cheminement_m, 0)} m (${_n(r.nb_conduites_cheminement, 0)} conduites)`),
            _ligne('Dénivelé (radier amont → exutoire)', `${_n(r.denivele_m, 2)} m`),
            _ligne('Pente moyenne · pente pondérée', `${_n(r.pente_moyenne_pct, 2)} % · ${_n(r.pente_ponderee_pct, 2)} %`,
                'Pente pondérée I = (ΣL / Σ(L/√I))²'),
            _ligne('Densité de réseau', `${_n(r.densite_reseau_km_km2, 1)} km/km²`),
            _ligne('Imperméabilisation pondérée', `${_n(s.impermeabilisation_ponderee_pct, 0)} %`),
            _ligne('Pente des sous-bassins', `${_n(s.pente_ponderee_sous_bassins_pct, 2)} %${s.pente_uniforme ? ' (uniforme)' : ''}`),
        ]);
        const kirpich = tc.tc_kirpich_min != null
            ? `${_n(tc.tc_kirpich_min, 1)} min${(tc.kirpich_hors_domaine || []).length ? ` <small style="color:#fbbf24;">(hors domaine : ${_esc(tc.kirpich_hors_domaine.join(', '))})</small>` : ''}`
            : '--';
        const temps = _bloc('Temps caractéristiques', [
            _ligne('Temps d\'entrée (ruissellement de surface)', `${_n(tc.temps_entree_min, 1)} min`, tc.temps_entree_base || ''),
            _ligne('Temps de parcours dans le réseau', `${_n(tc.temps_parcours_reseau_min, 1)} min`, 'Σ L/V avec les vitesses maximales SWMM'),
            _ligne('<b>Temps de concentration t<sub>c</sub></b>', `<b>${_n(tc.tc_modele_min, 1)} min</b>`, tc.methode || ''),
            _ligne('t<sub>c</sub> Kirpich (comparaison)', kirpich),
        ]);
        const reponse = _bloc('Transformation pluie-débit mesurée', [
            _ligne('Bloc de pluie de pointe', `${_n(bloc.intensite_mm_h, 1)} mm/h de ${_hhmm(bloc.debut_min)} à ${_hhmm(bloc.fin_min)} (pas ${_n(tr.pas_pluie_min, 0)} min)`),
            _ligne('Débit de pointe à l\'exutoire', `${_n(tr.debit_max_m3s, 3)} m³/s à ${_hhmm(tr.instant_debit_max_min)}`),
            _ligne('<b>Décalage pic à pic</b>', `<b>${_n(tr.decalage_pic_a_pic_min, 1)} ± ${_n(tr.resolution_pic_a_pic_min, 1)} min</b>`,
                'Mesuré depuis le centre du bloc de pluie de pointe ; la résolution dépend du pas de la pluie'),
            _ligne('<b>Décalage barycentrique</b>', `<b>${_n(tr.decalage_barycentrique_min, 1)} min</b>`,
                'Barycentre du hyétogramme → barycentre de l\'hydrogramme'),
            _ligne('Temps de montée de l\'hydrogramme', `${_n(tr.temps_montee_min, 0)} min`),
            _ligne('Coefficient de ruissellement effectif', ceff !== null ? _n(ceff, 2) : '--'),
        ]);
        const constats = (morpho.constats || []).map(c => `<li style="margin-bottom:3px;">${_esc(c)}</li>`).join('');
        return `${forme}${reseau}${temps}${reponse}
            <div style="font-size:0.72rem;color:#38bdf8;text-transform:uppercase;letter-spacing:0.05em;margin-bottom:4px;">Constats</div>
            <ul style="margin:0 0 8px 16px;padding:0;font-size:0.8rem;color:#e2e8f0;">${constats}</ul>
            <div style="font-size:0.7rem;color:#64748b;">Périmètre : ${_esc(morpho.perimetre || '')} · méthode ${_esc(morpho.version_methode || '')}.</div>`;
    };

    /** Ouvre la fiche pour la simulation affichée. */
    window.afficherFichePluieDebit = function() {
        const res = window._dernierResultatSimulation || {};
        const kpis = res.kpis || {};
        const morpho = kpis.morphologie_bassin || res.morphologie_bassin || null;
        const modal = document.createElement('div');
        modal.className = 'fiche-synthese-modal';
        modal.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.7);display:flex;align-items:center;justify-content:center;z-index:9999;';
        modal.innerHTML = `
        <div style="background:rgba(15,23,42,0.97);border:1.5px solid #38bdf8;border-radius:10px;padding:16px 18px;width:min(640px,94vw);max-height:88vh;overflow-y:auto;color:#f8fafc;font-family:'Inter',sans-serif;">
            <div style="display:flex;align-items:center;gap:8px;margin-bottom:10px;">
                <i class="fas fa-file-alt" style="color:#38bdf8;font-size:1.2rem;"></i>
                <h2 style="margin:0;font-size:1.05rem;">Morphologie du bassin et transformation pluie-débit</h2>
            </div>
            <hr style="border:0;border-top:1px solid #334155;margin:6px 0 10px;">
            ${window.construireHtmlFichePluieDebit(morpho, kpis)}
            <div style="text-align:right;margin-top:10px;">
                <button type="button" class="fiche-synthese-fermer" style="background:#38bdf8;color:#0f172a;border:none;padding:6px 16px;border-radius:5px;font-weight:700;cursor:pointer;">Fermer</button>
            </div>
        </div>`;
        document.body.appendChild(modal);
        modal.querySelector('.fiche-synthese-fermer').addEventListener('click', () => modal.remove());
        modal.addEventListener('click', (e) => { if (e.target === modal) modal.remove(); });
    };

    /** Badge Δt du panneau hyéto-hydro : décalage pic à pic avec sa résolution. */
    window.completerBadgeDecalage = function() {
        const b = document.getElementById('badge-hyeto-lag');
        const res = window._dernierResultatSimulation || {};
        // morphologie_bassin est renvoyée au premier niveau de la réponse API (hors liste fermée des kpis)
        const m = (res.kpis || {}).morphologie_bassin || res.morphologie_bassin;
        const tr = m && m.statut === 'calcule' ? (m.transformation || {}) : null;
        if (!b || !tr || tr.statut !== 'calcule') return;
        b.innerHTML = `⏱️ <b>Δt pic à pic :</b> ${_n(tr.decalage_pic_a_pic_min, 1)} ± ${_n(tr.resolution_pic_a_pic_min, 1)} min`
            + ` &bull; <b>barycentrique :</b> ${_n(tr.decalage_barycentrique_min, 1)} min`;
        b.title = 'Pic à pic : depuis le centre du bloc de pluie de pointe. Barycentrique : centre de masse de la pluie → du débit.';
    };
})();

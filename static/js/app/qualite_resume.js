/**
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-05
Date de modification : 2026-12-05
Objet : Panneau « qualité du bassin » non bloquant dans la modale de
        simulation — lit /api/v1/qualite/resume (cache d'audit, jamais de
        recalcul côté affichage) et propose le lancement de l'audit.
================================================================================
*/
(function () {
    'use strict';

    const DIM_LABELS = {
        completude: 'Complétude',
        topologie: 'Topologie',
        geometrie: 'Géométrie',
        hydraulique: 'Hydraulique',
        altimetrie: 'Altimétrie'
    };

    function _esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function _couleurScore(score) {
        if (score === null || score === undefined) return '#94a3b8';
        if (score >= 95) return '#34d399';
        if (score >= 80) return '#fbbf24';
        return '#f87171';
    }

    /** « JJ/MM HH:MM » depuis un timestamp ISO (repli : chaîne brute). */
    function _fmtDateAnalyse(iso) {
        if (!iso) return '';
        const d = new Date(iso);
        if (isNaN(d)) return String(iso);
        return d.toLocaleString('fr-FR', {
            day: '2-digit', month: '2-digit',
            hour: '2-digit', minute: '2-digit'
        });
    }

    function _pill(score, suffixe) {
        const s = (score === null || score === undefined) ? '—' : score + '%';
        return `<span style="font-size:0.72rem;font-weight:800;color:${_couleurScore(score)};background:rgba(255,255,255,0.06);border:1px solid ${_couleurScore(score)}55;border-radius:9999px;padding:2px 8px;">${_esc(s)}${suffixe || ''}</span>`;
    }

    /** Identité du bassin sélectionné dans la modale (exutoire_id >
     *  bassin_ref > valeur brute du select). */
    function _identiteBassin() {
        const sel = document.getElementById('sim-select-bassin');
        const cid = sel ? String(sel.value || '').trim() : '';
        if (!cid) return null;
        const props = (window._bassinProperties && window._bassinProperties[cid]) || null;
        if (props) {
            return props.exutoire_id || props.bassin_ref || props.exutoire_noeud || cid;
        }
        return cid;
    }

    function _rendre(html) {
        const panel = document.getElementById('sim-qualite-panel');
        const box = document.getElementById('sim-qualite-contenu');
        if (!panel || !box) return;
        box.innerHTML = html;
        panel.style.display = html ? 'block' : 'none';
    }

    function _rendreDimensions(dimensions) {
        if (!dimensions) return '';
        return Object.keys(DIM_LABELS).map((k) => {
            const d = dimensions[k] || {};
            const sc = d.score_qualite;
            return `<div style="display:flex;align-items:center;gap:6px;font-size:0.7rem;color:#cbd5e1;">
                <span style="width:78px;color:#94a3b8;">${DIM_LABELS[k]}</span>
                ${_pill(sc)}
                ${(d.total_anomalies > 0) ? `<span style="color:#64748b;">(${d.total_anomalies})</span>` : ''}
            </div>`;
        }).join('');
    }

    async function _fetchResume(bassin) {
        const url = '/api/v1/qualite/resume'
            + (bassin ? ('?bassin=' + encodeURIComponent(bassin)) : '');
        const r = await fetch(url, { credentials: 'include' });
        if (r.status === 404) return { absent: true };
        if (!r.ok) return { erreur: true };
        return await r.json();
    }

    /** Bouton « Lancer l'audit » — audit complet (~30 s à froid), puis
     *  rafraîchit le panneau. Jamais bloquant pour la simulation. */
    window.lancerAuditQualiteDepuisSimulation = async function () {
        const btn = document.getElementById('sim-qualite-btn-audit');
        if (btn) { btn.disabled = true; btn.textContent = 'Audit en cours…'; }
        if (typeof window.montrerChargement === 'function') {
            window.montrerChargement(true, 'Audit qualité du réseau en cours (~30 s)…', 5 * 60 * 1000);
        }
        try {
            const r = await fetch('/api/v1/qualite/analyse?force_refresh=true',
                { credentials: 'include' });
            if (!r.ok) throw new Error('HTTP ' + r.status);
            if (typeof window.showToast === 'function') {
                window.showToast('Audit qualité terminé.', 'succes');
            }
        } catch (e) {
            if (typeof window.showToast === 'function') {
                window.showToast("Échec de l'audit qualité : " + e.message, 'erreur');
            }
        } finally {
            if (typeof window.montrerChargement === 'function') {
                window.montrerChargement(false);
            }
            window.majPanneauQualiteBassin();
        }
    };

    window.voirRapportQualiteBassin = function () {
        if (typeof window.fermerModalSimulation === 'function') {
            window.fermerModalSimulation();
        }
        if (typeof window.basculerVueCockpit === 'function') {
            window.basculerVueCockpit('qualite');
        }
    };

    window.majPanneauQualiteBassin = async function () {
        const identite = _identiteBassin();
        if (!identite) { _rendre(''); return; }
        _rendre(`<div style="font-size:0.75rem;color:#94a3b8;"><i class="fas fa-circle-notch fa-spin me-1"></i> Synthèse qualité du bassin…</div>`);
        let d;
        try {
            d = await _fetchResume(identite);
        } catch (e) {
            _rendre('');
            return;
        }

        if (d.absent) {
            _rendre(`
                <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
                    <i class="fas fa-clipboard-check" style="color:#64748b;font-size:1rem;"></i>
                    <div style="flex:1;min-width:220px;font-size:0.78rem;color:#94a3b8;">
                        Aucun audit qualité pour ce réseau. Un réseau non audité peut donner des résultats de simulation trompeurs.
                    </div>
                    <button type="button" id="sim-qualite-btn-audit" onclick="lancerAuditQualiteDepuisSimulation()" style="padding:6px 12px;background:rgba(52,211,153,0.15);border:1px solid rgba(52,211,153,0.45);color:#34d399;border-radius:7px;font-size:0.75rem;font-weight:700;cursor:pointer;">
                        <i class="fas fa-clipboard-check me-1"></i>Auditer le réseau
                    </button>
                </div>`);
            return;
        }
        if (d.erreur || !d.global) { _rendre(''); return; }

        const g = d.global;
        const score = g.score_qualite;
        const anom = g.total_anomalies;
        const obsolete = d.obsolete === true;
        const b = (d.bassins && d.bassins[0]) || null;
        const scoreB = b ? b.score_qualite : score;
        const dimsB = (b && b.dimensions) || g.dimensions;
        const anomB = b ? b.nb_anomalies : anom;

        const entete = obsolete
            ? `<div style="font-size:0.72rem;color:#fbbf24;margin-bottom:6px;"><i class="fas fa-exclamation-triangle me-1"></i>Audit antérieur à la version actuelle du réseau — résultats à relativiser.</div>`
            : '';

        _rendre(`
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
                <i class="fas fa-clipboard-check" style="color:${_couleurScore(scoreB)};font-size:1rem;"></i>
                <div style="flex:1;min-width:200px;">
                    <div style="font-size:0.8rem;font-weight:800;color:#e2e8f0;display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                        Qualité du bassin ${_esc((b && b.nom_bassin) || '')}
                        ${_pill(scoreB)}
                        ${_pill(score, ' réseau')}
                    </div>
                    <div style="font-size:0.72rem;color:#94a3b8;margin-top:4px;">
                        ${anomB != null ? anomB + ' anomalie(s) active(s) dans ce bassin' : ''}
                        ${d.date_analyse ? ' · audité le ' + _esc(_fmtDateAnalyse(d.date_analyse)) : ''}
                    </div>
                    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:6px;">${_rendreDimensions(dimsB)}</div>
                </div>
                <div style="display:flex;flex-direction:column;gap:6px;">
                    <button type="button" onclick="voirRapportQualiteBassin()" style="padding:6px 12px;background:rgba(56,189,248,0.15);border:1px solid rgba(56,189,248,0.4);color:#38bdf8;border-radius:7px;font-size:0.75rem;font-weight:700;cursor:pointer;white-space:nowrap;">
                        <i class="fas fa-chart-bar me-1"></i>Voir le rapport
                    </button>
                    ${obsolete ? `<button type="button" id="sim-qualite-btn-audit" onclick="lancerAuditQualiteDepuisSimulation()" style="padding:6px 12px;background:rgba(251,191,36,0.15);border:1px solid rgba(251,191,36,0.45);color:#fbbf24;border-radius:7px;font-size:0.75rem;font-weight:700;cursor:pointer;white-space:nowrap;">
                        <i class="fas fa-rotate me-1"></i>Ré-auditer
                    </button>` : ''}
                </div>
            </div>
            ${entete}`);
    };

    // Branchement : changement de bassin + ouverture de la modale.
    function _brancher() {
        const selB = document.getElementById('sim-select-bassin');
        if (selB && !selB.dataset.qualiteResumeBranche) {
            selB.dataset.qualiteResumeBranche = '1';
            selB.addEventListener('change', () => window.majPanneauQualiteBassin());
        }
        const m = document.getElementById('modal-simulation');
        if (m && !m.dataset.qualiteResumeObserve) {
            m.dataset.qualiteResumeObserve = '1';
            new MutationObserver(() => {
                if (m.style.display !== 'none' && m.style.display !== '') {
                    window.majPanneauQualiteBassin();
                }
            }).observe(m, { attributes: true, attributeFilter: ['style'] });
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', _brancher);
    } else {
        _brancher();
    }
})();

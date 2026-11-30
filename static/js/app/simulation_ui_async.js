/**
 * ==============================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-01
 * Date de modification : 2026-12-01
 * Objet : Suivi asynchrone des simulations SWMM (LOT P1-39).
 *
 * POST /simulations/run renvoie 202 + job_id : ce module interroge
 * GET /api/v1/jobs/{id} jusqu'à l'état terminal, affiche la progression
 * dans l'overlay de blocage, puis charge le résultat via
 * GET /api/v1/simulations/{simulation_id}/resultat. Le job courant est
 * persisté dans localStorage pour reprise après rechargement de page.
 * ==============================================================================
 */
(function () {
    'use strict';

    var CLE_JOB = 'swmm_sim_job_courant';
    var POLL_MS = 1500;
    var MAX_MS = 40 * 60 * 1000; // borne haute : task_time_limit Celery = 30 min

    function _lireJob() {
        try { return JSON.parse(localStorage.getItem(CLE_JOB) || 'null'); }
        catch (e) { return null; }
    }

    function _ecrireJob(ctx) {
        try { localStorage.setItem(CLE_JOB, JSON.stringify(ctx)); } catch (e) {}
    }

    function _effacerJob() {
        try { localStorage.removeItem(CLE_JOB); } catch (e) {}
    }

    function _headersAuth() {
        var h = { 'Content-Type': 'application/json' };
        var t = localStorage.getItem('swmm_access_token');
        if (t) h['Authorization'] = 'Bearer ' + t;
        return h;
    }

    function _esc(s) {
        return String(s == null ? '' : s)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function _majProgression(j, ui) {
        if (!ui) return;
        var pct = (j && typeof j.progress === 'number') ? j.progress : null;
        var msg = (j && j.message) ? j.message : 'Calcul en cours...';
        if (ui.statusDiv) {
            ui.statusDiv.innerHTML =
                '⏳ <b>Simulation en file d\'attente / calcul...</b> ' +
                '<span style="color:#38bdf8;">' + _esc(msg) + '</span>' +
                (pct !== null ? ' — <b>' + pct + '%</b>' : '');
        }
        var phaseEl = document.getElementById('sim-blocking-phase');
        if (phaseEl) {
            phaseEl.innerHTML =
                '<i class="fas fa-circle-notch fa-spin" style="color:#38bdf8;"></i>' +
                '<span>' + _esc(msg) + (pct !== null ? ' (' + pct + '%)' : '') + '</span>';
        }
    }

    function _masquerOverlay() {
        var overlay = document.getElementById('sim-blocking-overlay');
        if (overlay) overlay.style.display = 'none';
    }

    /**
     * Interroge GET /jobs/{id} jusqu'à completed/failed.
     * Renvoie le payload résultat (même contrat que POST /run synchrone).
     */
    window.suivreJobSimulationAsync = async function (accepted, ui) {
        var jobId = accepted.job_id;
        var simId = accepted.simulation_id || jobId;
        _ecrireJob({
            job_id: jobId,
            simulation_id: simId,
            cluster_id: accepted.cluster_id || null,
            ts: Date.now()
        });

        var deadline = Date.now() + MAX_MS;
        var delai = POLL_MS;
        while (Date.now() < deadline) {
            await new Promise(function (r) { setTimeout(r, delai); });
            delai = Math.min(delai + 500, 5000);

            var j;
            try {
                var jr = await fetch('/api/v1/jobs/' + encodeURIComponent(jobId),
                    { headers: _headersAuth(), credentials: 'include' });
                if (jr.status === 401 || jr.status === 403) {
                    _effacerJob();
                    throw new Error('Session expirée. Veuillez vous reconnecter.');
                }
                if (jr.status === 404) {
                    _effacerJob();
                    throw new Error('Tâche de simulation introuvable.');
                }
                if (!jr.ok) continue; // erreur transitoire : réessayer
                j = await jr.json();
            } catch (e) {
                if (e && (e.message || '').indexOf('Session expirée') === 0) throw e;
                if (e && (e.message || '').indexOf('introuvable') > 0) throw e;
                continue; // erreur réseau transitoire : réessayer
            }

            _majProgression(j, ui);

            if (j.status === 'completed') {
                _effacerJob();
                try {
                    var rr = await fetch(
                        '/api/v1/simulations/' + encodeURIComponent(simId) + '/resultat',
                        { headers: _headersAuth(), credentials: 'include' });
                    if (rr.ok) return await rr.json();
                } catch (e) { /* repli latest ci-dessous */ }
                try {
                    var rl = await fetch('/api/v1/simulations/latest',
                        { headers: _headersAuth(), credentials: 'include' });
                    if (rl.ok) {
                        var dl = await rl.json();
                        if (dl && dl.status === 'success') return dl;
                    }
                } catch (e2) { /* ignoré */ }
                throw new Error('Résultat de simulation introuvable après calcul.');
            }
            if (j.status === 'failed' || j.status === 'cancelled') {
                _effacerJob();
                var err = new Error(
                    (j.error_message || j.message ||
                     'La simulation asynchrone a échoué.'));
                err.jobId = jobId;
                throw err;
            }
        }
        _effacerJob();
        throw new Error('Délai maximal de simulation dépassé.');
    };

    /**
     * Reprise après rechargement de page : si un job de simulation est
     * encore connu, on réaffiche l'overlay et on reprend le suivi ; à la
     * complétion, chargerDerniereSimulation() restaure toute la couche
     * résultats (même chemin que le chargement initial du cockpit).
     */
    window.reprendreJobSimulationAsync = async function () {
        var ctx = _lireJob();
        if (!ctx || !ctx.job_id) return;
        // Job trop ancien (> 45 min) : on considère le suivi perdu.
        if (ctx.ts && (Date.now() - ctx.ts) > 45 * 60 * 1000) {
            _effacerJob();
            return;
        }

        var statusDiv = document.getElementById('sim-status-message');
        var overlay = document.getElementById('sim-blocking-overlay');
        var phaseEl = document.getElementById('sim-blocking-phase');

        // Premier sondage : si le job est déjà terminal, on restaure
        // silencieusement sans afficher l'overlay.
        var j = null;
        try {
            var jr = await fetch('/api/v1/jobs/' + encodeURIComponent(ctx.job_id),
                { headers: _headersAuth(), credentials: 'include' });
            if (jr.ok) j = await jr.json();
        } catch (e) { /* réseau indisponible : on réessaie via la boucle */ }

        var dejaTermine = j && (j.status === 'completed' ||
                                j.status === 'failed' || j.status === 'cancelled');
        if (!dejaTermine) {
            if (overlay) overlay.style.display = 'flex';
            if (statusDiv) {
                statusDiv.style.display = 'block';
                statusDiv.innerHTML =
                    '⏳ <b>Reprise du suivi de la simulation en cours...</b>';
            }
            if (phaseEl && j && j.message) {
                phaseEl.innerHTML =
                    '<i class="fas fa-circle-notch fa-spin" style="color:#38bdf8;"></i>' +
                    '<span>' + _esc(j.message) + '</span>';
            }
        }

        try {
            var data = await window.suivreJobSimulationAsync(
                { job_id: ctx.job_id, simulation_id: ctx.simulation_id,
                  cluster_id: ctx.cluster_id },
                { statusDiv: statusDiv });
            _masquerOverlay();
            if (data && typeof window.chargerDerniereSimulation === 'function') {
                window.chargerDerniereSimulation();
            }
            if (statusDiv) {
                statusDiv.innerHTML =
                    '<span style="color:#10b981;font-weight:600;">' +
                    '<i class="fas fa-check-circle me-1"></i> ' +
                    'Simulation terminée — résultats affichés.</span>';
                setTimeout(function () { statusDiv.style.display = 'none'; }, 5000);
            }
        } catch (err) {
            _masquerOverlay();
            if (statusDiv) {
                statusDiv.style.display = 'block';
                statusDiv.innerHTML =
                    '<span style="color:#ef4444;"><i class="fas fa-exclamation-triangle me-1"></i> ' +
                    'Erreur : ' + _esc(err && err.message ? err.message : err) + '</span>';
            }
        }
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () {
            setTimeout(window.reprendreJobSimulationAsync, 900);
        });
    } else {
        setTimeout(window.reprendreJobSimulationAsync, 900);
    }
})();

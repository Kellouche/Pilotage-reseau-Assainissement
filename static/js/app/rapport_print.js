/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-04-20
 * Date de modification : 2026-12-11
 * Objet : Impression de la synthèse d'expertise (A4) et téléchargement du
 *         rapport PDF. P3-41 — le document imprimable est construit par
 *         rapport_sections*.js à partir des seules données de la simulation.
 * ================================================================================
 */

// ==========================================
        // IMPRESSION DE LA SYNTHÈSE D'EXPERTISE (« Imprimer la synthèse »)
        // ==========================================
        window.imprimerDiagnosticTechniqueComplet = function() {
            const simData = window._dernierResultatSimulation;
            if (!simData) {
                window.dialogueAlerte("Aucun résultat de simulation active à imprimer. Veuillez d'abord exécuter une simulation SWMM 5.2.", 'info');
                return;
            }
            let docHtml;
            try {
                docHtml = window._construireHtmlRapportDiagnostic(simData);
            } catch (err) {
                console.error("Erreur génération rapport diagnostic:", err);
                window.dialogueAlerte("Impossible de générer le rapport d'expertise :\n" + (err && err.message ? err.message : err), 'erreur');
                return;
            }
            const printWin = window.open('', '_blank');
            if (!printWin) {
                window.dialogueAlerte("Veuillez autoriser l'ouverture des fenêtres pop-up dans votre navigateur pour imprimer la synthèse.", 'info');
                return;
            }
            printWin.document.open();
            printWin.document.write(docHtml);
            printWin.document.close();
            printWin.focus();
            setTimeout(() => {
                try { printWin.print(); } catch (e) { console.warn("Impression auto popup:", e); }
            }, 350);
        };

// ==========================================
        // TÉLÉCHARGEMENT DU RAPPORT D'EXPERTISE OFFICIEL (PDF ReportLab)
        // ==========================================
        window.telechargerRapportDiagnosticPDF = async function() {
            const simData = window._dernierResultatSimulation;
            if (!simData) {
                window.dialogueAlerte("Aucun résultat de simulation active. Veuillez d'abord exécuter une simulation SWMM 5.2.", 'info');
                return;
            }

            // Récupérer le cluster_id si disponible
            const clusterId = simData.meta && simData.meta.cluster_id ? simData.meta.cluster_id : null;
            const url = clusterId
                ? `/api/v1/simulations/rapport-diagnostic-pdf?cluster_id=${encodeURIComponent(clusterId)}`
                : '/api/v1/simulations/rapport-diagnostic-pdf';

            // Overlay de verrouillage (même composant que la simulation)
            const overlay = document.getElementById('sim-blocking-overlay');
            const chronoEl = document.getElementById('sim-chrono-display');
            const phaseEl = document.getElementById('sim-blocking-phase');
            const titreEl = document.getElementById('sim-blocking-title');
            const sousTitreEl = document.getElementById('sim-blocking-subtitle');

            const textesOriginaux = {
                titre: titreEl ? titreEl.innerHTML : null,
                sousTitre: sousTitreEl ? sousTitreEl.innerHTML : null,
                phase: phaseEl ? phaseEl.innerHTML : null
            };

            if (titreEl) titreEl.innerHTML = "Rapport d'expertise hydraulique officiel";
            if (sousTitreEl) sousTitreEl.innerHTML = "Rédaction du PDF professionnel (ReportLab) &amp; cartographie du réseau";
            if (phaseEl) phaseEl.innerHTML = '<i class="fas fa-circle-notch fa-spin" style="color: #38bdf8;"></i><span>Compilation des résultats &amp; génération du document...</span>';
            if (chronoEl) chronoEl.textContent = '00:00.0';

            const t0 = Date.now();
            const chronoInterval = setInterval(() => {
                const elapsedMs = Date.now() - t0;
                const totalSec = Math.floor(elapsedMs / 1000);
                const mins = String(Math.floor(totalSec / 60)).padStart(2, '0');
                const secs = String(totalSec % 60).padStart(2, '0');
                const tenths = Math.floor((elapsedMs % 1000) / 100);
                if (chronoEl) chronoEl.textContent = `${mins}:${secs}.${tenths}`;
                if (phaseEl && totalSec >= 8) {
                    phaseEl.innerHTML = '<i class="fas fa-map-marked-alt" style="color: #38bdf8;"></i><span>Génération de la cartographie &amp; mise en page...</span>';
                }
            }, 100);
            if (overlay) overlay.style.display = 'flex';

            try {
                const token = localStorage.getItem('swmm_access_token');
                const headers = {};
                if (token) headers['Authorization'] = `Bearer ${token}`;

                const resp = await fetch(url, { headers });
                if (!resp.ok) {
                    throw new Error(`Erreur serveur HTTP ${resp.status}`);
                }
                const blob = await resp.blob();
                const objUrl = URL.createObjectURL(blob);

                const a = document.createElement('a');
                a.href = objUrl;
                const cd = resp.headers.get('Content-Disposition') || '';
                const m = cd.match(/filename="?([^";]+)"?/);
                a.download = m ? m[1] : 'Rapport_Expertise_Hydraulique.pdf';
                document.body.appendChild(a);
                a.click();
                a.remove();
                setTimeout(() => URL.revokeObjectURL(objUrl), 10000);
            } catch (err) {
                console.error("Erreur génération rapport PDF:", err);
                window.dialogueAlerte("Impossible de générer le rapport d'expertise :\n" + (err && err.message ? err.message : err), 'erreur');
            } finally {
                clearInterval(chronoInterval);
                if (overlay) overlay.style.display = 'none';
                if (titreEl && textesOriginaux.titre !== null) titreEl.innerHTML = textesOriginaux.titre;
                if (sousTitreEl && textesOriginaux.sousTitre !== null) sousTitreEl.innerHTML = textesOriginaux.sousTitre;
                if (phaseEl && textesOriginaux.phase !== null) phaseEl.innerHTML = textesOriginaux.phase;
            }
        };

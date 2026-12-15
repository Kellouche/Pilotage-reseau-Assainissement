/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-15
 * Date de modification : 2026-12-15
 * Objet : P6-13 — enregistreur d'écrans : à chaque image (requestAnimationFrame),
 *         note l'écran visible (fond cockpit / qualité, modales, dialogue, overlay)
 *         et détecte les écrans parasites (« flashs ») entre une action et l'écran
 *         cible demandé.
 * ================================================================================
 */
import { Page } from '@playwright/test';

/**
 * Script injecté avant le chargement de la page (page.addInitScript).
 * Signature d'écran : « fond>modales>dialogue>overlay », par exemple
 * « cockpit>modal-simulation>overlay ». Seuls les changements sont enregistrés.
 */
export const SCRIPT_ENREGISTREUR = `(() => {
  if (window.__ecrans) return;
  const journal = [];
  let derniere = null;
  const visible = el => {
    if (!el || !el.isConnected) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const signature = () => {
    if (!document.body) return 'vide';
    const q = document.getElementById('container-qualite-cockpit');
    const w = document.getElementById('app-workspace');
    let s = visible(q) ? 'qualite' : (visible(w) ? 'cockpit' : 'vide');
    const modales = Array.from(document.querySelectorAll('[id^="modal-"],#edit-modal'))
      .filter(e => e.id !== 'modal-dialogue-app'
        && !(e.parentElement && e.parentElement.closest('[id^="modal-"],#edit-modal'))
        && visible(e))
      .map(e => e.id).sort();
    if (modales.length) s += '>' + modales.join('+');
    if (visible(document.getElementById('modal-dialogue-app'))) s += '>dialogue';
    if (visible(document.getElementById('loading-overlay'))
        || visible(document.getElementById('sim-blocking-overlay'))) s += '>overlay';
    return s;
  };
  const image = () => {
    try {
      const s = signature();
      if (s !== derniere) { journal.push({ t: performance.now(), ecran: s }); derniere = s; }
    } catch (e) { /* jamais bloquant */ }
    requestAnimationFrame(image);
  };
  window.__ecrans = {
    journal,
    marque(libelle) { journal.push({ t: performance.now(), marque: libelle }); },
    courant: () => derniere,
  };
  requestAnimationFrame(image);
})();`;

export interface Entree { t: number; ecran?: string; marque?: string }

export interface Mesure {
  sequence: { ecran: string; ms: number }[];
  parasites: { ecran: string; ms: number }[];
}

/** Injecte l'enregistreur pour toutes les pages chargées ensuite. */
export async function installerEnregistreur(page: Page): Promise<void> {
  await page.addInitScript(SCRIPT_ENREGISTREUR);
}

/** Pose une marque de début d'action dans le journal. */
export async function marquer(page: Page, libelle: string): Promise<void> {
  await page.evaluate(l => (window as any).__ecrans.marque(l), libelle);
}

/** Écran courant (signature de la dernière image). */
export async function ecranCourant(page: Page): Promise<string | null> {
  return page.evaluate(() => (window as any).__ecrans.courant());
}

/**
 * Séquence d'écrans depuis la marque `libelle`, avec la durée de chaque
 * écran, et les écrans parasites : ceux qui ne correspondent à aucun motif
 * autorisé (écran de départ, overlay de chargement, cible…).
 */
export async function mesurer(page: Page, libelle: string, autorises: RegExp[]): Promise<Mesure> {
  const journal: Entree[] = await page.evaluate(() => (window as any).__ecrans.journal.slice());
  const debut = journal.findIndex(e => e.marque === libelle);
  const ecrans = journal.slice(debut + 1).filter(e => e.ecran !== undefined);
  const fin = await page.evaluate(() => performance.now());
  const sequence = ecrans.map((e, i) => ({
    ecran: e.ecran as string,
    ms: Math.round(((i + 1 < ecrans.length ? ecrans[i + 1].t : fin) - e.t) * 10) / 10,
  }));
  return { sequence, parasites: sequence.filter(s => !autorises.some(r => r.test(s.ecran))) };
}

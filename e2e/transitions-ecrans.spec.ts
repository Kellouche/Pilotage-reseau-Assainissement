/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-15
 * Date de modification : 2026-12-15
 * Objet : P6-13 — transitions entre écrans sans écran parasite (« flash ») :
 *         chargement de projet → dialogue d'audit → Qualité / cockpit,
 *         navigation Qualité ↔ Carto, simulation → résultats (ouverture
 *         automatique activée ou non), fenêtre → fenêtre. Chaque étape mesure
 *         la séquence d'écrans image par image ; seuls l'écran de départ,
 *         l'overlay de chargement et l'écran cible sont autorisés.
 * ================================================================================
 */
import { Page, expect, test } from '@playwright/test';
import { ecranCourant, installerEnregistreur, marquer, mesurer } from './enregistreur-ecrans';
import {
  RESEAU_TEMOIN,
  ouvrirCockpit,
  ouvrirModaleSimulation,
  premierBassin,
  provisionSession,
  urlDeBase,
} from './helpers';

test.setTimeout(240_000);

type Rapport = { etape: string; sequence: string; parasites: string }[];

/**
 * Exécute `action`, attend que l'écran courant corresponde à `cible` et y
 * reste 600 ms, puis vérifie qu'aucun écran hors `autorises` n'a été rendu.
 */
async function etape(
  page: Page, rapport: Rapport, nom: string,
  action: () => Promise<unknown>, cible: RegExp, autorises: RegExp[],
): Promise<void> {
  await marquer(page, nom);
  await action();
  let stableDepuis = 0;
  await expect.poll(async () => {
    const e = await ecranCourant(page);
    if (!e || !cible.test(e)) { stableDepuis = 0; return false; }
    stableDepuis = stableDepuis || Date.now();
    return Date.now() - stableDepuis >= 600;
  }, { message: `${nom} : écran cible ${cible}`, timeout: 120_000, intervals: [100] }).toBe(true);
  const m = await mesurer(page, nom, [cible, ...autorises]);
  rapport.push({
    etape: nom,
    sequence: m.sequence.map(s => `${s.ecran} (${s.ms} ms)`).join(' → '),
    parasites: m.parasites.map(s => `${s.ecran} (${s.ms} ms)`).join(', '),
  });
  expect.soft(m.parasites, `${nom} : écran(s) parasite(s)`).toEqual([]);
}

async function joindre(rapport: Rapport): Promise<void> {
  const texte = rapport.map(r =>
    `• ${r.etape}\n    séquence : ${r.sequence || '(aucun changement)'}\n    parasites : ${r.parasites || 'aucun'}`,
  ).join('\n');
  console.log(`\n[P6-13] ${test.info().title}\n${texte}`);
  await test.info().attach('sequences-ecrans.txt', { body: texte, contentType: 'text/plain' });
}

/** Cockpit avec catalogue ouvert, session neuve, aucun réseau chargé côté navigateur. */
async function cockpitAvecCatalogue(page: Page, request: Parameters<typeof provisionSession>[0]) {
  await provisionSession(request, page.context(), urlDeBase());
  // Le cache d'audit du jeu de démo peut déjà être à jour côté serveur (autre
  // test) : la première lecture du résumé simule « aucun audit » pour que le
  // dialogue soit toujours proposé.
  await page.route('**/api/v1/qualite/resume*',
    route => route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"aucun audit"}' }),
    { times: 1 });
  await page.goto('/cockpit', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#modal-project')).toBeVisible();
}

const SOURCE_CATALOGUE = /^cockpit>modal-project(>overlay)?$/;
const OVERLAY_COCKPIT = /^cockpit>overlay$/;

test('chargement de projet → audit qualité → Qualité ↔ Carto', async ({ page, request }) => {
  const rapport: Rapport = [];
  await installerEnregistreur(page);
  await cockpitAvecCatalogue(page, request);

  // Message → fenêtre : le jeu de données chargé, le dialogue d'audit
  // s'affiche sur la carte prête (jamais la carte nue avant lui).
  await etape(page, rapport, 'catalogue → réseau chargé + dialogue d\'audit',
    () => page.evaluate(id => (window as any).chargerJeuDeDonnees(id), RESEAU_TEMOIN),
    /^cockpit>dialogue$/, [SOURCE_CATALOGUE, OVERLAY_COCKPIT]);

  // Dialogue → Qualité : vue Qualité sous l'overlay dès le clic, jamais le cockpit pendant l'audit.
  await etape(page, rapport, 'dialogue « Lancer l\'audit » → Qualité',
    () => page.locator('#modal-dialogue-app button', { hasText: 'Lancer l\'audit' }).click(),
    /^qualite$/, [/^cockpit>dialogue(>overlay)?$/, /^qualite>overlay$/]);

  await etape(page, rapport, 'Qualité → Carto (retour cockpit)',
    () => page.evaluate(() => (window as any).basculerVueCockpit('carto')),
    /^cockpit$/, [/^qualite$/]);

  await etape(page, rapport, 'Carto → Qualité (menu Actions)',
    () => page.evaluate(() => (window as any).basculerVueCockpit('qualite')),
    /^qualite$/, [/^cockpit$/, /^qualite>overlay$/]);

  await joindre(rapport);
});

test('chargement de projet → dialogue d\'audit « Plus tard » → cockpit', async ({ page, request }) => {
  const rapport: Rapport = [];
  await installerEnregistreur(page);
  await cockpitAvecCatalogue(page, request);
  await etape(page, rapport, 'catalogue → réseau chargé + dialogue d\'audit',
    () => page.evaluate(id => (window as any).chargerJeuDeDonnees(id), RESEAU_TEMOIN),
    /^cockpit>dialogue$/, [SOURCE_CATALOGUE, OVERLAY_COCKPIT]);
  await etape(page, rapport, 'dialogue « Plus tard » → cockpit',
    () => page.locator('#modal-dialogue-app button', { hasText: 'Plus tard' }).click(),
    /^cockpit$/, [/^cockpit>dialogue$/]);
  await joindre(rapport);
});

test('ouverture à froid de /map?tab=qualite', async ({ page, request }) => {
  const rapport: Rapport = [];
  await installerEnregistreur(page);
  await ouvrirCockpit(page, request);
  await etape(page, rapport, '/map?tab=qualite (chargement de page)',
    // Nouvelle page : la marque posée avant goto est perdue, la mesure
    // couvre donc tout le journal depuis la première image.
    () => page.goto('/map?tab=qualite', { waitUntil: 'domcontentloaded' }),
    /^qualite$/, [/^vide$/, /^qualite>overlay$/]);
  await joindre(rapport);
});

test('simulation → résultats, et fenêtre → fenêtre depuis les résultats', async ({ page, request }) => {
  const rapport: Rapport = [];
  await installerEnregistreur(page);
  await ouvrirCockpit(page, request);
  const bassin = await premierBassin(page);
  await ouvrirModaleSimulation(page, bassin);

  // Ouverture automatique (défaut) : seule la modale des résultats apparaît.
  await etape(page, rapport, 'simulation (ouverture auto) → modale des résultats',
    () => page.locator('#btn-run-sim-action').click(),
    /^cockpit>modal-resultats-simulation$/, [/^cockpit>modal-simulation(>overlay)?$/,
      /^cockpit>modal-resultats-simulation\+modal-simulation(>overlay)?$/]);

  await etape(page, rapport, 'résultats « × » → carte',
    () => page.locator('#modal-resultats-simulation button[title="Fermer et explorer la carte"]').click(),
    /^cockpit$/, [/^cockpit>modal-resultats-simulation(>overlay)?$/, OVERLAY_COCKPIT]);

  await page.evaluate(() => (window as any).ouvrirModalResultatsSimulation());
  await expect(page.locator('#modal-resultats-simulation')).toBeVisible();
  await etape(page, rapport, 'résultats « Relancer » → historique / simulation',
    () => page.locator('#modal-resultats-simulation button[onclick*="ouvrirSimulationOuHistorique"]').click(),
    /^cockpit>modal-(simulations-bassin|simulation)$/, [/^cockpit>modal-resultats-simulation$/]);

  // Historique → « Afficher » une simulation sauvegardée (résultats sur la carte).
  const afficher = page.locator('#modal-simulations-bassin button[onclick*="executerSimulationHistorique"]').first();
  if (await afficher.isVisible()) {
    await etape(page, rapport, 'historique « Afficher » → carte des résultats',
      () => afficher.click(),
      /^cockpit$/, [/^cockpit>modal-simulations-bassin(>overlay)?$/, OVERLAY_COCKPIT]);
  }
  // Historique vide → « Simuler (paramètres par défaut) » → résultats.
  if (await page.locator('#modal-simulations-bassin button[onclick*="simulerDefautsDepuisHistorique"]').isVisible()) {
    await etape(page, rapport, 'historique « Simuler (défauts) » → modale des résultats',
      () => page.locator('#modal-simulations-bassin button[onclick*="simulerDefautsDepuisHistorique"]').click(),
      /^cockpit>modal-resultats-simulation$/, [/^cockpit>modal-simulations-bassin(>overlay)?$/,
        /^cockpit>modal-simulation(>overlay)?$/]);
  }
  await joindre(rapport);
});

test('simulation sans ouverture automatique → carte, et simulation → rapport qualité', async ({ page, request }) => {
  const rapport: Rapport = [];
  await installerEnregistreur(page);
  await ouvrirCockpit(page, request);
  await page.evaluate(() => localStorage.setItem('swmm_auto_open_results', 'false'));
  const bassin = await premierBassin(page);
  await ouvrirModaleSimulation(page, bassin);
  await etape(page, rapport, 'simulation (ouverture auto désactivée) → carte',
    () => page.locator('#btn-run-sim-action').click(),
    /^cockpit$/, [/^cockpit>modal-simulation(>overlay)?$/, OVERLAY_COCKPIT]);

  await page.evaluate(() => (window as any).ouvrirModalSimulation());
  await expect(page.locator('#modal-simulation')).toBeVisible();
  await etape(page, rapport, 'modale simulation « Voir le rapport qualité » → Qualité',
    () => page.evaluate(() => (window as any).voirRapportQualiteBassin()),
    /^qualite$/, [/^cockpit>modal-simulation$/, /^qualite>overlay$/]);
  await joindre(rapport);
});

/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-16
 * Objet : Helpers e2e Playwright — session provisionnée, réseau versionné,
 *         parcours cockpit réel (Ouvrir le projet → bassin → Simuler → résultats),
 *         capture du rapport imprimable. Aucun jeton ni chemin machine en dur :
 *         chaque test crée son compte et charge un jeu de données du dépôt.
 * ================================================================================
 */
import { APIRequestContext, BrowserContext, Page, expect, test } from '@playwright/test';

export interface Session {
  accessToken: string;
  refreshToken: string;
}

/**
 * Provisionne un utilisateur vérifié via l'API (parcours réel :
 * register → dev_code → verify-email) et injecte les cookies de session
 * dans le contexte navigateur. Nécessite APP_ENV=development (dev_code exposé).
 */
export async function provisionSession(
  request: APIRequestContext,
  context: BrowserContext,
  baseURL: string,
): Promise<Session> {
  const email = `e2e_${Date.now()}_${Math.random().toString(36).slice(2, 8)}@drainpilot.dev`;
  const password = 'E2ePassw0rd!2026';

  const reg = await request.post(`${baseURL}/api/v1/auth/register`, {
    data: {
      email,
      password,
      full_name: 'E2E Playwright',
      org_name: 'Org E2E',
      billing_plan: 'demo',
      org_type: 'bet',
    },
  });
  if (!reg.ok()) {
    throw new Error(`register a échoué : ${reg.status()} ${await reg.text()}`);
  }
  const regJson = await reg.json();
  const code = regJson.dev_code as string | null;
  if (!code) {
    throw new Error('dev_code absent — APP_ENV=development requis pour les tests e2e');
  }

  const ver = await request.post(`${baseURL}/api/v1/auth/verify-email`, {
    data: { email, code },
  });
  if (!ver.ok()) {
    throw new Error(`verify-email a échoué : ${ver.status()} ${await ver.text()}`);
  }
  const tokens = await ver.json();

  await context.addCookies([
    { name: 'access_token', value: tokens.access_token as string, url: baseURL },
    { name: 'refresh_token', value: tokens.refresh_token as string, url: baseURL },
  ]);
  return { accessToken: tokens.access_token, refreshToken: tokens.refresh_token };
}

/** Jeu de données versionné dans le dépôt (data/demo_reseau.gpkg, 58 conduites, 1 bassin). */
export const RESEAU_TEMOIN = 'demo_temoin';

/**
 * Ouvre le cockpit sur un réseau chargé, comme un utilisateur qui reprend son
 * projet : session neuve → chargement du jeu de données → /cockpit →
 * « Ouvrir » (projet en cours) → attente du partitionnement automatique des bassins.
 * Retourne la liste des erreurs JavaScript non interceptées (pageerror).
 */
export async function ouvrirCockpit(
  page: Page,
  request: APIRequestContext,
  datasetId: string = RESEAU_TEMOIN,
): Promise<string[]> {
  const baseURL = urlDeBase();
  const erreursJs: string[] = [];
  page.on('pageerror', e => erreursJs.push(e.message));

  const session = await provisionSession(request, page.context(), baseURL);
  const load = await request.post(`${baseURL}/api/v1/network/load-dataset/${datasetId}`, {
    headers: { Authorization: `Bearer ${session.accessToken}` },
  });
  expect(load.status(), await load.text()).toBe(200);

  await page.goto('/cockpit', { waitUntil: 'domcontentloaded' });
  await page.locator('#modal-project button[onclick*="reprendreProjetEnCours"]').click();
  await expect(page.locator('#modal-project')).toBeHidden();
  await expect.poll(
    () => page.locator('#bassin-select option').count(),
    { message: 'partitionnement des bassins', timeout: 60_000 },
  ).toBeGreaterThan(1);
  return erreursJs;
}

/** baseURL du projet Playwright courant (playwright.config.ts). */
export function urlDeBase(): string {
  return (test.info().project.use.baseURL as string) || 'http://127.0.0.1:5002';
}

/**
 * Choisit un bassin dans la liste du panneau latéral. Le groupe « 2. Hydrologie
 * et surfaces » est replié à l'ouverture d'un projet (P3-50) : il est d'abord
 * déplié, comme le ferait l'utilisateur.
 */
export async function choisirBassin(page: Page, bassin: string): Promise<void> {
  await page.evaluate(() => (window as unknown as { deplierVoletSidebar(n: string): void })
    .deplierVoletSidebar('hydrologie'));
  await page.selectOption('#bassin-select', bassin);
}

/** Valeur du premier bassin sectorisé de #bassin-select. */
export async function premierBassin(page: Page): Promise<string> {
  const valeurs = await page.locator('#bassin-select option').evaluateAll(
    opts => (opts as HTMLOptionElement[]).map(o => o.value).filter(v => v !== ''),
  );
  expect(valeurs.length).toBeGreaterThan(0);
  return valeurs[0];
}

/** Attend la fin du chargement asynchrone des scénarios de la station. */
async function attendreStation(page: Page): Promise<void> {
  await expect(page.locator('#sim-pluvio-station-badge')).not.toHaveText(/Chargement/, { timeout: 15_000 });
}

/**
 * Sélectionne un bassin puis ouvre la modale de simulation par le menu de la
 * pastille bassin (topbar → « Simuler »), comme dans l'interface.
 */
export async function ouvrirModaleSimulation(page: Page, bassin: string): Promise<void> {
  await choisirBassin(page, bassin);
  await expect(page.locator('#topbar-bassin-pill')).not.toContainText('Tous les bassins');
  await page.locator('#topbar-bassin-pill').click();
  await page.locator('#topbar-bassin-dropdown button', { hasText: /^\s*Simuler\s*$/ }).click();
  await expect(page.locator('#modal-simulation')).toBeVisible();
  await attendreStation(page);
  await expect(page.locator('#sim-select-bassin')).toHaveValue(bassin);
}

/** Change de station et attend le rechargement de ses scénarios. */
export async function choisirStation(page: Page, stationId: string): Promise<void> {
  await page.locator('#sim-select-station').selectOption(stationId);
  await attendreStation(page);
}

/** Saisit une intensité de pointe (mm/h) : bascule le scénario en « personnalise ». */
export async function saisirIntensite(page: Page, mmh: string): Promise<void> {
  const champ = page.locator('#sim-input-intensite-max');
  await champ.fill(mmh);
  await champ.dispatchEvent('change');
  await expect(page.locator('#sim-select-scenario')).toHaveValue('personnalise');
}

/** Lance le calcul et attend l'ouverture de la modale de résultats. */
export async function lancerSimulation(page: Page): Promise<void> {
  await page.locator('#btn-run-sim-action').click();
  await expect(page.locator('#modal-resultats-simulation')).toBeVisible({ timeout: 120_000 });
}

/** Résultat brut de la dernière simulation (window._dernierResultatSimulation). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function dernierResultat(page: Page): Promise<any> {
  return page.evaluate(() => (window as unknown as { _dernierResultatSimulation: unknown })._dernierResultatSimulation);
}

/**
 * Génère le rapport d'expertise imprimable et renvoie son texte (HTML sans
 * balises, entités décodées, espaces normalisés). window.open est remplacé
 * le temps de l'appel pour capturer le document au lieu d'ouvrir un onglet.
 */
export async function texteRapport(page: Page): Promise<string> {
  return page.evaluate(() => {
    let html = '';
    const origine = window.open;
    window.open = (() => ({
      document: { open() {}, write(s: string) { html += s; }, close() {} },
      focus() {},
      print() {},
    })) as unknown as typeof window.open;
    try {
      (window as unknown as { imprimerDiagnosticTechniqueComplet: () => void }).imprimerDiagnosticTechniqueComplet();
    } finally {
      window.open = origine;
    }
    const doc = new DOMParser().parseFromString(html, 'text/html');
    doc.querySelectorAll('style, script').forEach(n => n.remove());
    return (doc.body.textContent || '').replace(/[  ]/g, ' ').replace(/\s+/g, ' ');
  });
}

/** Formate un nombre à la française (« 1 613,8 »), espaces normalisés. */
export function nombreRapport(valeur: number, decimales: number): string {
  return Number(valeur).toLocaleString('fr-FR', { minimumFractionDigits: decimales, maximumFractionDigits: decimales })
    .replace(/[\u00a0\u202f]/g, ' ');
}

/** Formate un montant comme le rapport (« 330 964 500,00 »). */
export function montantRapport(valeur: number): string {
  return Number(valeur).toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    .replace(/[  ]/g, ' ');
}

/** Pluie de projet (mm/h) qui met le réseau témoin en surcharge : débordements,
 *  recalibrages et variantes d'aménagement sont alors produits par les agents. */
export const INTENSITE_SURCHARGE = '250';

/**
 * Parcours complet jusqu'à une simulation en surcharge du premier bassin.
 * Retourne les erreurs JavaScript collectées et le résultat brut.
 */
export async function simulerEnSurcharge(
  page: Page,
  request: APIRequestContext,
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
): Promise<{ erreursJs: string[]; res: any }> {
  const erreursJs = await ouvrirCockpit(page, request);
  await ouvrirModaleSimulation(page, await premierBassin(page));
  await saisirIntensite(page, INTENSITE_SURCHARGE);
  await lancerSimulation(page);
  const res = await dernierResultat(page);
  expect(res.kpis.pluvio_intensite_max_mmh ?? res.meta.pluvio_intensite_max_mmh,
    'intensité réellement simulée').toBeCloseTo(Number(INTENSITE_SURCHARGE), 0);
  return { erreursJs, res };
}

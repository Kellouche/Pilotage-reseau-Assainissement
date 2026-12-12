/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-10
 * Objet : e2e — référentiel pluviométrique de la wilaya de Chlef dans la
 *         modale de simulation : stations, intensités issues de l'API,
 *         saisie ingénieur préservée, restitution dans les KPI de résultat.
 * ================================================================================
 */
import { test, expect, Page } from '@playwright/test';
import {
  choisirStation, lancerSimulation, ouvrirCockpit, ouvrirModaleSimulation,
  premierBassin, saisirIntensite,
} from './helpers';

const STATIONS_CHLEF = [
  'chlef_anrh_siege', 'chlef_ponteba_oum_drou', 'chlef_oued_fodda', 'chlef_benairia_dahra',
  'chlef_domaine_si_tayeb', 'chlef_tenes_littoral', 'chlef_boukadir',
];

interface Scenario { key: string; intensite_max_defaut: number | null }

/** Intensité de pointe du scénario décennal telle que servie par l'API pour une station. */
async function imaxDecennaleApi(page: Page, station: string): Promise<number> {
  const scenarios: Scenario[] = await page.evaluate(async s => {
    const r = await fetch(`/api/v1/simulations/scenarios?station_id=${encodeURIComponent(s)}`);
    return (await r.json()).scenarios;
  }, station);
  const dec = scenarios.find(sc => sc.key === 'pluie_decennale');
  expect(dec, `scénario décennal pour ${station}`).toBeDefined();
  return Number(dec!.intensite_max_defaut);
}

/**
 * L'intensité du scénario arrive de l'API : le champ reste vide (jamais de valeur
 * de repli inventée, P2-15/P2-31) jusqu'à la réponse — on attend la valeur attendue.
 */
async function attendreIntensite(page: Page, attendue: number): Promise<void> {
  await expect.poll(
    async () => Number(await page.locator('#sim-input-intensite-max').inputValue()),
    { message: `intensité attendue ${attendue} mm/h`, timeout: 15_000 },
  ).toBeCloseTo(attendue, 2);
}

test('pluviométrie Chlef : stations, intensités API, saisie préservée et KPI', async ({ page, request }) => {
  test.setTimeout(180_000);
  const erreursJs = await ouvrirCockpit(page, request);
  await ouvrirModaleSimulation(page, await premierBassin(page));

  // 1. Les 7 stations ANRH de la wilaya de Chlef sont proposées.
  const stations = await page.locator('#sim-select-station option').evaluateAll(
    opts => (opts as HTMLOptionElement[]).map(o => o.value),
  );
  for (const s of STATIONS_CHLEF) expect(stations).toContain(s);

  // 2. Station par défaut : Chlef Siège, décennale, intensité = valeur API.
  await expect(page.locator('#sim-select-station')).toHaveValue('chlef_anrh_siege');
  await expect(page.locator('#sim-select-scenario')).toHaveValue('pluie_decennale');
  const imaxSiege = await imaxDecennaleApi(page, 'chlef_anrh_siege');
  await attendreIntensite(page, imaxSiege);
  await expect(page.locator('#sim-pluvio-note-text')).toContainText('Chlef Siège');

  // 3. Changer de station recharge ses propres paramètres.
  await choisirStation(page, 'chlef_oued_fodda');
  const imaxFodda = await imaxDecennaleApi(page, 'chlef_oued_fodda');
  expect(imaxFodda).not.toBeCloseTo(imaxSiege, 1);
  await attendreIntensite(page, imaxFodda);
  await expect(page.locator('#sim-pluvio-station-badge')).toContainText('Oued Fodda');
  await expect(page.locator('#sim-pluvio-note-text')).toContainText('Oued Fodda');

  // 4. Une intensité saisie par l'ingénieur bascule en « personnalisé » et
  //    survit au rechargement asynchrone des scénarios (régression : elle
  //    était écrasée par le défaut du scénario au retour de la requête).
  await saisirIntensite(page, '85');
  await choisirStation(page, 'chlef_anrh_siege');
  await expect(page.locator('#sim-select-scenario')).toHaveValue('personnalise');
  await expect(page.locator('#sim-input-intensite-max')).toHaveValue('85');

  // 5. Retour au scénario réglementaire et simulation : les KPI restituent
  //    la station et l'intensité réellement utilisées.
  await page.locator('#sim-select-scenario').selectOption('pluie_decennale');
  await attendreIntensite(page, imaxSiege);
  await lancerSimulation(page);

  // P2-15 : la carte thématique et la fiche de la fenêtre de simulation sont différées ;
  // les KPI vérifiés ici sont ceux de la fenêtre de résultats, ouverte après le calcul.
  await expect(page.locator('#modal-kpi-pluvio-station-badge')).toContainText('Chlef Siège');
  const kpiImax = parseFloat((await page.locator('#modal-kpi-pluvio-imax').innerText()).replace(',', '.'));
  expect(kpiImax).toBeCloseTo(imaxSiege, 1);
  await expect(page.locator('#modal-kpi-pluvio-montana')).toContainText(/I\(t\) = [\d.]+ · t\^\(-[\d.]+\)/);
  expect(erreursJs).toEqual([]);
});

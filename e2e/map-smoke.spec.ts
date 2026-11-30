import { test, expect } from '@playwright/test';
import { provisionSession } from './helpers';

test('cockpit loads map workspace and exposes engineering globals', async ({ page, request }) => {
  const baseURL = test.info().project.use.baseURL as string;
  await provisionSession(request, page.context(), baseURL);
  await page.goto('/map', { waitUntil: 'domcontentloaded' });

  // Structure du cockpit unifié (index.html)
  await expect(page.locator('#app-workspace')).toBeVisible();
  await expect(page.locator('#carte-workspace')).toBeVisible();
  await expect(page.locator('#map')).toBeVisible();

  // La carte Leaflet est initialisée dans le conteneur #map
  await expect(page.locator('#map.leaflet-container')).toHaveCount(1);

  // Globals exposés par les modules statiques (contrat frontend)
  const globals = await page.evaluate(() => {
    const win = window as typeof window & Record<string, unknown>;
    return {
      chargerDonneesInitiales: typeof win.chargerDonneesInitiales === 'function',
      lancerPartitionnementBassins: typeof win.lancerPartitionnementBassins === 'function',
    };
  });
  expect(globals.chargerDonneesInitiales).toBeTruthy();
  expect(globals.lancerPartitionnementBassins).toBeTruthy();
});

/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-10
 * Objet : e2e — la sélection d'un bassin dans le panneau latéral cadre la
 *         carte sur l'emprise de ce bassin et met à jour la pastille topbar.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import { ouvrirCockpit, premierBassin } from './helpers';

test('sélectionner un bassin cadre la carte sur son emprise', async ({ page, request }) => {
  const erreursJs = await ouvrirCockpit(page, request);
  const bassin = await premierBassin(page);
  const nomBassin = (await page.locator(`#bassin-select option[value="${bassin}"]`).innerText()).split(' (')[0];

  await page.selectOption('#bassin-select', bassin);
  await expect(page.locator('#topbar-bassin-pill')).toContainText(nomBassin);

  // L'emprise du bassin est connue et entièrement visible à l'écran.
  await expect.poll(() => page.evaluate(b => {
    const w = window as unknown as {
      carte: { getBounds(): { contains(x: unknown): boolean } };
      _bassinBounds?: Record<string, unknown>;
    };
    const emprise = w._bassinBounds && w._bassinBounds[b];
    return emprise ? w.carte.getBounds().contains(emprise) : 'emprise-absente';
  }, bassin), { timeout: 10_000 }).toBe(true);

  // Niveau de zoom de rue, pas une vue d'ensemble de la ville.
  const zoom = await page.evaluate(() => (window as unknown as { carte: { getZoom(): number } }).carte.getZoom());
  expect(zoom).toBeGreaterThanOrEqual(15);
  expect(erreursJs).toEqual([]);
});

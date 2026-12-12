/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-10
 * Objet : e2e — détection des bassins versants. Le bouton historique
 *         #detect-cluster-btn n'existe plus dans le cockpit unifié : le
 *         partitionnement est lancé automatiquement à la reprise du projet.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import { ouvrirCockpit } from './helpers';

test('le cockpit partitionne automatiquement les bassins à la reprise du projet', async ({ page, request }) => {
  const erreursJs = await ouvrirCockpit(page, request);

  await expect(page.locator('#cluster-status')).toContainText('Partitionnement terminé');
  await expect(page.locator('#cluster-status')).not.toContainText('Erreur');

  // Chaque bassin listé porte un nom, une surface et un nombre de regards.
  const libelles = await page.locator('#bassin-select option').evaluateAll(
    opts => (opts as HTMLOptionElement[]).filter(o => o.value !== '').map(o => o.text),
  );
  expect(libelles.length).toBeGreaterThan(0);
  for (const libelle of libelles) {
    // P2-31 : surface nommée « emprise » avant simulation
    expect(libelle).toMatch(/\((emprise )?\d+(\.\d+)? ha\) • \d+ reg\./);
  }

  // Le compteur de la pastille topbar reflète le nombre de bassins détectés.
  await expect(page.locator('#topbar-bassin-pill')).toContainText(`${libelles.length} BV`);
  expect(erreursJs).toEqual([]);
});

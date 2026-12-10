/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-10
 * Objet : e2e — marque DrainPilot et cohérence des compteurs d'un bassin
 *         (conduites / regards) entre la sectorisation, le bandeau de
 *         statistiques et le résultat de simulation. Remplace la version
 *         « 709 conduites » liée au réseau Ville, non versionné.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import {
  dernierResultat, lancerSimulation, ouvrirCockpit, ouvrirModaleSimulation, premierBassin,
} from './helpers';

test('marque DrainPilot et compteurs du bassin cohérents avant et après simulation', async ({ page, request }) => {
  test.setTimeout(180_000);
  const erreursJs = await ouvrirCockpit(page, request);

  // 1. Marque SaaS.
  await expect(page).toHaveTitle(/DrainPilot/);
  await expect(page.locator('.nav-brand-title')).toContainText('DrainPilot');

  // 2. Compteurs de référence issus de la sectorisation.
  const bassin = await premierBassin(page);
  const option = await page.locator(`#bassin-select option[value="${bassin}"]`).innerText();
  const nomBassin = option.split(' (')[0];
  const regards = Number(option.match(/• (\d+) reg\./)![1]);
  const conduites: number = await page.evaluate(b => {
    const d = (window as unknown as { _clustersData: { resultats: Array<{ cluster: { id?: unknown } | unknown; troncons: number }> } })._clustersData;
    const r = d.resultats.find(x => String((x.cluster as { id?: unknown })?.id ?? x.cluster) === b);
    return r ? r.troncons : -1;
  }, bassin);
  expect(conduites).toBeGreaterThan(0);

  // 3. Simulation du bassin.
  await ouvrirModaleSimulation(page, bassin);
  await lancerSimulation(page);
  const res = await dernierResultat(page);

  // 4. Le moteur a simulé exactement le périmètre sectorisé : même nombre de
  //    conduites, et regards = nœuds de jonction + l'exutoire.
  expect(res.meta.conduits_count).toBe(conduites);
  expect(res.meta.junctions_count + 1).toBe(regards);
  expect(res.meta.cluster_nom).toBe(nomBassin);

  // 5. Le bandeau de statistiques affiche le bassin simulé avec ces mêmes compteurs.
  await expect(page.locator('#mini-stats')).toContainText(`Bassin : ${nomBassin}`);
  await expect(page.locator('#mini-stats')).toContainText(`Conduites: ${conduites}`);
  await expect(page.locator('#mini-stats')).toContainText(`Regards: ${regards}`);
  await expect(page.locator('#modal-resultats-simulation')).toContainText(nomBassin);
  expect(erreursJs).toEqual([]);
});

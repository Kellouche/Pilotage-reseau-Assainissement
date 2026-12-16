/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : P2-44 (M6) : parcours réel de la fenêtre « Configuration des couches
 *         GPKG ». Import d'un GPKG aux couches anonymes (layer_0, layer_1,
 *         layer_2, fabriqué à la volée depuis le Golden Master), ouverture
 *         automatique de la fenêtre, affectation des rôles, validation, carte
 *         et bassins disponibles, bandeau retiré, réouverture par le bouton
 *         du panneau (affectation restaurée), puis simulation.
 * ================================================================================
 */
import { execFileSync } from 'child_process';
import * as os from 'os';
import * as path from 'path';
import { expect, test } from '@playwright/test';
import { lancerSimulation, ouvrirModaleSimulation, premierBassin, provisionSession, urlDeBase } from './helpers';

/** Interpréteur Python du projet (E2E_PYTHON pour un worktree sans .venv local). */
function python(): string {
  if (process.env.E2E_PYTHON) return process.env.E2E_PYTHON;
  return process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : 'python';
}

test('GPKG aux couches anonymes : configuration des couches puis simulation', async ({ page, request }) => {
  test.setTimeout(240_000);
  const erreursJs: string[] = [];
  page.on('pageerror', e => erreursJs.push(e.message));
  // Proposition d'audit qualité (après la validation des couches) : « Plus tard ».
  const propositionAudit = page.locator('#modal-dialogue-app').filter({ hasText: 'Audit qualité recommandé' });
  await page.addLocatorHandler(propositionAudit, async () => {
    await propositionAudit.getByRole('button', { name: 'Plus tard' }).click();
  });

  const gpkg = path.join(os.tmpdir(), `e2e_couches_${Date.now()}`, 'reseau_anonyme.gpkg');
  execFileSync(python(), ['scripts/e2e_gpkg_couches_anonymes.py', gpkg]);

  await provisionSession(request, page.context(), urlDeBase());
  await page.goto('/cockpit', { waitUntil: 'domcontentloaded' });
  await page.locator('#input-upload-gpkg').setInputFiles(gpkg);

  // Ouverture automatique juste après l'import (configuration non validée).
  const fenetre = page.locator('#modal-config-couches');
  await expect(fenetre).toBeVisible({ timeout: 90_000 });
  await expect(fenetre.locator('select[data-role="regards"]')).toBeVisible({ timeout: 30_000 });
  await expect(fenetre).toContainText('layer_2');

  await fenetre.locator('select[data-role="regards"]').selectOption('layer_1');
  await fenetre.locator('select[data-role="canalisations"]').selectOption('layer_0');
  await fenetre.locator('select[data-role="rejets"]').selectOption('layer_2');
  await fenetre.locator('#cc-valider').click();
  await expect(fenetre.locator('#cc-message')).toContainText('Configuration validée', { timeout: 30_000 });
  await fenetre.locator('#cc-fermer').click();
  await expect(fenetre).toBeHidden();

  // La carte lit les couches choisies ; plus aucun signal « à valider ».
  await expect.poll(async () => page.evaluate(async () => {
    const r = await fetch('/api/v1/layers', { credentials: 'include' });
    const j = await r.json();
    return j.compteurs && j.compteurs.regards;
  }), { timeout: 30_000 }).toBeGreaterThan(0);
  await expect(page.locator('#bandeau-config-couches')).toBeHidden({ timeout: 15_000 });
  await expect(page.locator('#btn-config-couches .cc-pastille')).toHaveCount(0);

  // Réouverture par le bouton permanent : affectation restaurée.
  await page.locator('#btn-config-couches').click();
  await expect(fenetre.locator('select[data-role="regards"]')).toHaveValue('layer_1', { timeout: 30_000 });
  await expect(fenetre.locator('select[data-role="canalisations"]')).toHaveValue('layer_0');
  await expect(fenetre).toContainText('Validée');
  await fenetre.locator('#cc-fermer').click();

  // Simulation sur le réseau configuré.
  await expect.poll(
    () => page.locator('#bassin-select option').count(),
    { message: 'partitionnement des bassins', timeout: 60_000 },
  ).toBeGreaterThan(1);
  await ouvrirModaleSimulation(page, await premierBassin(page));
  await lancerSimulation(page);

  expect(erreursJs).toEqual([]);
});

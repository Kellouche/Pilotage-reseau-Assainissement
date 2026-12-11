/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-11
 * Objet : e2e Phase 1 — opposabilité juridique et validation hydrologique :
 *         note pluviométrique sans LaTeX brut, surface drainée cohérente avec
 *         la courbe de sensibilité du tampon, formulation prudente de la
 *         recommandation, cadre hydrologique présent dans le rapport.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import { nombreRapport, ouvrirCockpit, ouvrirModaleSimulation, premierBassin, simulerEnSurcharge, texteRapport } from './helpers';

test('note pluviométrique lisible, sans notation LaTeX brute', async ({ page, request }) => {
  const erreursJs = await ouvrirCockpit(page, request);
  await ouvrirModaleSimulation(page, await premierBassin(page));
  const note = await page.locator('#sim-pluvio-note-text').innerText();
  expect(note.length).toBeGreaterThan(20);
  expect(note).not.toContain('$');
  expect(note).not.toContain('\\cdot');
  expect(note).not.toContain('\\text');
  expect(erreursJs).toEqual([]);
});

test('Phase 1 : surface harmonisée, formulation prudente et cadre hydrologique du rapport', async ({ page, request }) => {
  test.setTimeout(180_000);
  const { erreursJs, res } = await simulerEnSurcharge(page, request);
  const surface = res.meta.total_area_ha;
  expect(surface).toBeGreaterThan(0);

  // La surface simulée est celle du tampon de 35 m de la courbe de sensibilité.
  const tampon35 = (res.buffer_sensitivity.curve as Array<{ buffer_m: number; surface_ha: number }>)
    .find(c => Math.round(c.buffer_m) === 35);
  expect(tampon35, 'point 35 m de la courbe de sensibilité').toBeDefined();
  expect(tampon35!.surface_ha).toBeCloseTo(surface, 1);

  // Formulation juridique prudente (pas de promesse d'élimination totale).
  const recommandation: string = res.agents_expertise.synthese_executive.recommandation_cle;
  expect(recommandation).not.toContain('éliminera 100%');
  expect(recommandation).toContain('résorption théorique intégrale');

  const rapport = await texteRapport(page);
  expect(rapport).toContain("Rapport d'expertise hydraulique");
  expect(rapport).toContain("Cadre de validation hydrologique et modèle d'infiltration");
  expect(rapport).toContain('Horton');
  // Format indifférent : « C_imp = 65% » ou « Imperméabilisation (C_imp) 65 % »
  expect(rapport).toMatch(/C_imp\)?\s*=?\s*\d+\s*%/);
  expect(rapport).toContain('Station ANRH Chlef Siège');
  expect([`${surface} ha`, `${nombreRapport(surface, 2)} ha`].some(s => rapport.includes(s))).toBe(true);
  expect(rapport).toContain('résorption théorique intégrale');
  expect(rapport).not.toContain('éliminera 100%');
  expect(erreursJs).toEqual([]);
});

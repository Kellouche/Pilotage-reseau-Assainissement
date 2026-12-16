/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : e2e P3-50 : les trois groupes du panneau latéral sont repliés par
 *         défaut, s'ouvrent et se ferment par un clic ou au clavier sur leur
 *         titre, et le choix de l'utilisateur survit au rechargement.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import { ouvrirCockpit } from './helpers';

const VOLETS = [
  { nom: 'reseau', controle: '#f-conduites' },
  { nom: 'hydrologie', controle: '#bassin-select' },
  { nom: 'satellite', controle: '#aux-layers-vide' },
];

test('groupes du panneau latéral repliés par défaut et pliables', async ({ page, request }) => {
  // Navigateur vierge : aucun choix mémorisé, donc l'état par défaut.
  const erreursJs = await ouvrirCockpit(page, request);

  const titre = (nom: string) => page.locator(`#sidebar .volet[data-volet="${nom}"] .volet-titre`);

  // Par défaut : les trois groupes sont repliés, leurs titres restent visibles.
  for (const v of VOLETS) {
    await expect(titre(v.nom)).toBeVisible();
    await expect(titre(v.nom)).toHaveAttribute('aria-expanded', 'false');
    await expect(page.locator(v.controle)).toBeHidden();
  }

  // Clic : ouverture du seul groupe visé.
  await titre('reseau').click();
  await expect(titre('reseau')).toHaveAttribute('aria-expanded', 'true');
  await expect(page.locator('#f-conduites')).toBeVisible();
  await expect(page.locator('#bassin-select')).toBeHidden();

  // Clavier : Entrée ouvre le groupe 3.
  await titre('satellite').focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('#aux-layers-vide')).toBeVisible();

  // Le choix de l'utilisateur survit au rechargement.
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.locator('#f-conduites')).toBeVisible();
  await expect(page.locator('#aux-layers-vide')).toBeVisible();
  await expect(page.locator('#bassin-select')).toBeHidden();

  // Second clic : fermeture.
  await titre('reseau').click();
  await expect(page.locator('#f-conduites')).toBeHidden();
  await expect(titre('reseau')).toHaveAttribute('aria-expanded', 'false');

  expect(erreursJs).toEqual([]);
});

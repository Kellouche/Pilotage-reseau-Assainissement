/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-16
 * Date de modification : 2026-12-16
 * Objet : e2e P3-50 : groupes du panneau latéral en accordéon. À l'ouverture
 *         d'un projet, le groupe 1 est ouvert et les autres repliés ; ouvrir un
 *         groupe referme les autres (clic ou clavier) ; le groupe ouvert est
 *         conservé au rechargement ; rouvrir un projet revient au groupe 1.
 * ================================================================================
 */
import { test, expect, Page } from '@playwright/test';
import { ouvrirCockpit } from './helpers';

const CONTROLES: Record<string, string> = {
  reseau: '#f-conduites',
  hydrologie: '#bassin-select',
  satellite: '#aux-layers-vide',
};

/** Vérifie que seul `ouvert` est déplié ('' = tous repliés). */
async function seulOuvert(page: Page, ouvert: string): Promise<void> {
  for (const [nom, controle] of Object.entries(CONTROLES)) {
    const titre = page.locator(`#sidebar .volet[data-volet="${nom}"] .volet-titre`);
    await expect(titre).toBeVisible();
    await expect(titre).toHaveAttribute('aria-expanded', nom === ouvert ? 'true' : 'false');
    if (nom === ouvert) await expect(page.locator(controle)).toBeVisible();
    else await expect(page.locator(controle)).toBeHidden();
  }
}

test('groupes du panneau latéral en accordéon, groupe 1 ouvert à l ouverture du projet', async ({ page, request }) => {
  const erreursJs = await ouvrirCockpit(page, request);
  const titre = (nom: string) => page.locator(`#sidebar .volet[data-volet="${nom}"] .volet-titre`);

  // Ouverture du projet : groupe 1 ouvert, groupes 2 et 3 repliés.
  await seulOuvert(page, 'reseau');

  // Ouvrir le groupe 2 referme le groupe 1.
  await titre('hydrologie').click();
  await seulOuvert(page, 'hydrologie');

  // Clavier : Entrée sur le groupe 3 l'ouvre et referme le groupe 2.
  await titre('satellite').focus();
  await page.keyboard.press('Enter');
  await seulOuvert(page, 'satellite');

  // Rechargement de la page : le groupe ouvert est conservé.
  await page.reload({ waitUntil: 'domcontentloaded' });
  await seulOuvert(page, 'satellite');

  // Recliquer sur le groupe ouvert le referme : tout est replié.
  await titre('satellite').click();
  await seulOuvert(page, '');

  // Rouvrir le projet depuis le catalogue : retour au groupe 1.
  await page.evaluate(() => (window as unknown as { montrerModalProjet(v: boolean): void }).montrerModalProjet(true));
  await page.locator('#modal-project button[onclick*="reprendreProjetEnCours"]').click();
  await expect(page.locator('#modal-project')).toBeHidden();
  await seulOuvert(page, 'reseau');

  expect(erreursJs).toEqual([]);
});

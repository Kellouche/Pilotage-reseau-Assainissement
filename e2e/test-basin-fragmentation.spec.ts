/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-10
 * Objet : e2e — chaque bassin issu de la sectorisation est d'un seul tenant :
 *         ses conduites forment une composante connexe unique, sans îlot
 *         orphelin déconnecté, et leur nombre correspond aux statistiques.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import { ouvrirCockpit } from './helpers';

interface BilanBassin {
  cluster: unknown;
  nbConduites: number;
  troncons: number;
  orphelines: number;
  composantes: number;
}

test('les bassins sectorisés sont contigus, sans îlot orphelin', async ({ page, request }) => {
  const erreursJs = await ouvrirCockpit(page, request);

  const bilans: BilanBassin[] = await page.evaluate(() => {
    type Feature = { properties: Record<string, unknown>; geometry: { type: string; coordinates: number[][] | number[][][] } };
    const donnees = (window as unknown as { _clustersData: { resultats: Array<{ cluster: unknown; troncons: number; geojson: { features: Feature[] } }> } })._clustersData;
    // Extrémités arrondies à ~1 m (1e-5°) : deux conduites qui partagent un regard
    // partagent la même clé de sommet.
    const cle = (p: number[]) => `${p[0].toFixed(5)},${p[1].toFixed(5)}`;
    return donnees.resultats.map(r => {
      const conduites = r.geojson.features.filter(f => f.properties.type === 'conduite');
      const parent = new Map<string, string>();
      const racine = (x: string): string => {
        while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x)!)!); x = parent.get(x)!; }
        return x;
      };
      const ajouter = (x: string) => { if (!parent.has(x)) parent.set(x, x); };
      for (const c of conduites) {
        const lignes = (c.geometry.type === 'MultiLineString' ? c.geometry.coordinates : [c.geometry.coordinates]) as number[][][];
        for (const ligne of lignes) {
          const a = cle(ligne[0]);
          const b = cle(ligne[ligne.length - 1]);
          ajouter(a); ajouter(b);
          parent.set(racine(a), racine(b));
        }
      }
      const composantes = new Set([...parent.keys()].map(racine)).size;
      return {
        cluster: r.cluster,
        nbConduites: conduites.length,
        troncons: r.troncons,
        orphelines: conduites.filter(c => Number(c.properties.is_orphelin) === 1).length,
        composantes,
      };
    });
  });

  expect(bilans.length).toBeGreaterThan(0);
  for (const b of bilans) {
    expect(b.nbConduites, `bassin ${JSON.stringify(b.cluster)}`).toBeGreaterThan(0);
    expect(b.nbConduites, 'conduites affichées = tronçons comptés').toBe(b.troncons);
    expect(b.orphelines, 'aucune conduite orpheline rattachée au bassin').toBe(0);
    expect(b.composantes, 'réseau du bassin d’un seul tenant').toBe(1);
  }
  expect(erreursJs).toEqual([]);
});

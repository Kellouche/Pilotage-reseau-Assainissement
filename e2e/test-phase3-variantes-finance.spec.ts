/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-10
 * Objet : e2e Phase 3 — variantes d'aménagement et analyse financière :
 *         V1 tout-réseau / V2 GDO / V3 mixte, économie = V1 − V3, ratios
 *         directeurs, et restitution de ces montants dans le rapport.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import { montantRapport, simulerEnSurcharge, texteRapport } from './helpers';

interface Variante { id: string; nom: string; cout_total_dzd: number }

test('Phase 3 : variantes, économie du scénario mixte et ratios financiers', async ({ page, request }) => {
  test.setTimeout(180_000);
  const { erreursJs, res } = await simulerEnSurcharge(page, request);
  const fin = res.agents_expertise.analyse_variantes_financiere;
  const variantes = fin.variantes as Variante[];
  const parNumero = (n: number) => {
    const v = variantes.find(x => x.nom.startsWith(`Variante ${n} :`));
    expect(v, `Variante ${n}`).toBeDefined();
    return v!;
  };
  const v1 = parNumero(1);
  const v2 = parNumero(2);
  const v3 = parNumero(3);
  expect(v1.nom).toMatch(/tout-réseau/i);
  expect(v2.nom).toMatch(/gestion durable|GDO/i);
  expect(v3.nom).toMatch(/Mixte optimisée/i);

  // Le scénario mixte est recommandé et l'économie se déduit des coûts.
  expect(fin.variante_recommandee).toBe(v3.id);
  for (const v of [v1, v2, v3]) expect(v.cout_total_dzd).toBeGreaterThan(0);
  expect(v3.cout_total_dzd).toBeLessThan(v1.cout_total_dzd);
  expect(fin.economie_realisee_dzd).toBeCloseTo(v1.cout_total_dzd - v3.cout_total_dzd, 0);
  expect(fin.economie_pourcentage).toBeCloseTo(100 * fin.economie_realisee_dzd / v1.cout_total_dzd, 0);

  const ratios = fin.ratios_directeurs;
  for (const k of ['cout_par_ml_renove_dzd', 'cout_par_habitant_protege_dzd',
    'dommages_annuels_evites_dzd', 'payback_annees', 'tri_pourcentage', 'van_actualisee_20ans_dzd']) {
    expect(ratios[k], k).toBeGreaterThan(0);
  }

  // Rapport : section multicritère, libellés des variantes et montants exacts.
  const rapport = await texteRapport(page);
  expect(rapport).toContain("Analyse multicritère des variantes d'aménagement et décision d'investissement");
  for (const v of [v1, v2]) expect(rapport).toContain(v.nom);
  expect(rapport).toContain('Variante 3 (Mixte Optimisée)');
  expect(rapport).toContain(`${montantRapport(v1.cout_total_dzd)} DZD`);
  expect(rapport).toContain(`${montantRapport(v3.cout_total_dzd)} DZD`);
  expect(rapport).toContain(`${montantRapport(fin.economie_realisee_dzd)} DA (-${fin.economie_pourcentage}%)`);
  expect(rapport).toContain(`(TRI) de ${ratios.tri_pourcentage}%`);
  expect(erreursJs).toEqual([]);
});

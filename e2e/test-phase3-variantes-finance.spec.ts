/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-11
 * Objet : e2e Phase 3 — variantes d'aménagement et analyse financière :
 *         V1 tout-réseau / V2 GDO / V3 mixte, écart = V1 − V3 (économie ou
 *         surcoût selon le bassin — P3-32 : coûts dérivés du bassin), ratios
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

  // Le scénario mixte est recommandé ; l'écart V1 − V3 (économie si positif,
  // surcoût sinon) se déduit des coûts dérivés du bassin simulé.
  expect(fin.variante_recommandee).toBe(v3.id);
  for (const v of [v1, v2, v3]) expect(v.cout_total_dzd).toBeGreaterThan(0);
  expect(fin.economie_realisee_dzd).toBeCloseTo(v1.cout_total_dzd - v3.cout_total_dzd, 0);
  expect(fin.economie_pourcentage).toBeCloseTo(100 * fin.economie_realisee_dzd / v1.cout_total_dzd, 0);

  const ratios = fin.ratios_directeurs;
  for (const k of ['cout_par_ml_renove_dzd', 'cout_par_habitant_protege_dzd',
    'dommages_annuels_evites_dzd', 'payback_annees']) {
    expect(ratios[k], k).toBeGreaterThan(0);
  }
  // TRI et VAN cohérents : un TRI n'existe que si l'investissement est
  // amorti sur 20 ans, et la VAN @ 6 % a alors le signe de (TRI − 6 %).
  if (ratios.tri_pourcentage === null) {
    expect(ratios.van_actualisee_20ans_dzd).toBeLessThanOrEqual(0);
  } else {
    expect(ratios.tri_pourcentage).toBeGreaterThan(0);
    expect(ratios.van_actualisee_20ans_dzd >= 0).toBe(ratios.tri_pourcentage >= 6);
  }

  // Rapport : section multicritère, libellés des variantes et montants exacts.
  const rapport = await texteRapport(page);
  expect(rapport).toContain("Analyse multicritère des variantes d'aménagement et décision d'investissement");
  for (const v of [v1, v2]) expect(rapport).toContain(v.nom);
  expect(rapport).toContain('Variante 3 (Mixte Optimisée)');
  expect(rapport).toContain(`${montantRapport(v1.cout_total_dzd)} DZD`);
  expect(rapport).toContain(`${montantRapport(v3.cout_total_dzd)} DZD`);
  const eco = fin.economie_realisee_dzd as number;
  const pct = Math.abs(fin.economie_pourcentage as number);
  expect(rapport).toContain(eco >= 0
    ? `${montantRapport(eco)} DA (-${pct}%)`
    : `${montantRapport(-eco)} DA (+${pct}%)`);
  expect(rapport).toContain(ratios.tri_pourcentage === null
    ? 'sans taux de rentabilité interne positif sur 20 ans'
    : `(TRI) de ${ratios.tri_pourcentage}%`);
  expect(erreursJs).toEqual([]);
});

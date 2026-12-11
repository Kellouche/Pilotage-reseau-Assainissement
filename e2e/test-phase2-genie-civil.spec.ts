/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-30
 * Date de modification : 2026-12-11
 * Objet : e2e Phase 2 — génie civil : programme de recalibrage, métrés par
 *         diamètre, décomposition BPU cohérente avec le coût global, et
 *         restitution fidèle de ces valeurs dans le rapport imprimable.
 * ================================================================================
 */
import { test, expect } from '@playwright/test';
import { montantRapport, nombreRapport, simulerEnSurcharge, texteRapport } from './helpers';

test('Phase 2 : programme génie civil, BPU et métrés restitués dans le rapport', async ({ page, request }) => {
  test.setTimeout(180_000);
  const { erreursJs, res } = await simulerEnSurcharge(page, request);
  const gc = res.agents_expertise.prescriptions_genie_civil;

  // Programme non vide pour un réseau en surcharge.
  expect(gc.nb_troncons_a_recalibrer).toBeGreaterThan(0);
  expect(gc.metres_lineaires_totaux).toBeGreaterThan(0);
  expect(gc.cout_global_estime_dzd).toBeGreaterThan(0);
  expect(Array.isArray(gc.recapitulatif_par_dn) && gc.recapitulatif_par_dn.length).toBeGreaterThan(0);
  expect(gc.prescriptions_structurelles).toBeDefined();

  // La décomposition BPU (30/35/20/15 %) reconstitue le coût global.
  const bpu = gc.decomposition_bpu;
  const postes = [bpu.montant_terrassement_dzd, bpu.montant_fourniture_dzd,
    bpu.montant_pose_remblai_dzd, bpu.montant_chaussee_dzd];
  for (const m of postes) expect(m).toBeGreaterThan(0);
  expect(postes.reduce((a, b) => a + b, 0)).toBeCloseTo(gc.cout_global_estime_dzd, -1);

  // Le rapport restitue les mêmes chiffres que l'agent (régression : un
  // programme à 0 conduite / 0,00 DA alors que l'agent en prescrivait).
  // P3-42 — la note de décision reprend le programme (le BPU détaillé et les
  // prescriptions de pose restent dans le rapport PDF).
  const rapport = await texteRapport(page);
  expect(rapport).toContain('Programme et budget');
  expect(rapport).toContain(`${gc.nb_troncons_a_recalibrer} tronçon(s) ne peuvent pas écouler le débit de pointe`);
  const ml = Number(gc.metres_lineaires_totaux);
  expect(rapport).toContain(`de recalibrage sur ${nombreRapport(ml, 1)} m (${gc.nb_troncons_a_recalibrer} tronçons`);
  expect(rapport).toContain(`${montantRapport(gc.cout_global_estime_dzd)} DA`);
  expect(rapport).not.toContain('Bordereau récapitulatif');
  expect(erreursJs).toEqual([]);
});

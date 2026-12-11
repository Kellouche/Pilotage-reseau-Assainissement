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
  const rapport = await texteRapport(page);
  expect(rapport).toContain('Prescriptions structurelles de pose et justification des matériaux');
  expect(rapport).toContain('Fascicule 70');
  expect(rapport).toMatch(/convoi (lourd type )?Bc \(?30 t/i);
  expect(rapport).toContain('Bordereau récapitulatif des métrés par diamètre et matériau');
  const ml = Number(gc.metres_lineaires_totaux);
  expect([ml.toFixed(1), nombreRapport(ml, 1)].some(m =>
    rapport.includes(`Total du programme : ${gc.nb_troncons_a_recalibrer} conduites (${m} ml)`))).toBe(true);
  expect(rapport).toContain(`Terrassement et blindage (30 %) ${montantRapport(bpu.montant_terrassement_dzd)} DA`);
  expect(rapport).toContain(`Fourniture des tuyaux (35 %) ${montantRapport(bpu.montant_fourniture_dzd)} DA`);
  expect(rapport).toContain(`Pose et remblai à 95 % OPM (20 %) ${montantRapport(bpu.montant_pose_remblai_dzd)} DA`);
  expect(rapport).toContain(`Réfection de chaussée en béton bitumineux (15 %) ${montantRapport(bpu.montant_chaussee_dzd)} DA`);
  expect(erreursJs).toEqual([]);
});

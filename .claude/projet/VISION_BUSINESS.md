# DrainPilot 5.2 — Vision produit & modèle économique

> Synthèse de travail pour Claude. Les documents qui font foi restent
> [docs/01_PRODUIT_CADRAGE_ET_TARIFICATION.md](../../docs/01_PRODUIT_CADRAGE_ET_TARIFICATION.md) (produit, tarifs)
> et [docs/03_INGENIERIE_HYDRAULIQUE_ET_SWMM.md](../../docs/03_INGENIERIE_HYDRAULIQUE_ET_SWMM.md) (science).
> En cas d'écart, ce sont eux qui ont raison : corriger ce fichier.

## 1. Le problème

Les gestionnaires de réseaux d'assainissement (régies ONA, communes, bureaux d'études VRD) :

1. **ont des données SIG inexploitables** : contre-pentes, regards orphelins, doublons, cotes de radier manquantes.
   Construire un modèle hydraulique demande des semaines de nettoyage manuel.
2. **ne savent pas modéliser** : EPA SWMM est la référence mondiale mais son fichier `.inp` se construit à la main,
   par des experts rares.
3. **subissent les inondations urbaines** sans outil rapide pour localiser les goulots, chiffrer les travaux
   ni anticiper une alerte météo (BMS de l'ONM).
4. **travaillent en silos** : le terrain (curage, ITV) reste sur papier, déconnecté du modèle.

Les outils existants (InfoWorks ICM, Mike URBAN, PCSWMM) sont chers, sous licence étrangère et pensés pour l'expert.

## 2. La solution

Une plateforme web (et mobile) qui va **de la donnée SIG brute au rapport d'aide à la décision chiffré** :

```
GeoPackage / .inp / Shapefile
  → Contrôle qualité (anomalies géolocalisées, score de santé 0-100, corrections supervisées)
  → Sectorisation automatique (bassins, exutoires, sous-bassins Voronoï + Horton)
  → Simulation EPA SWMM 5.2 (Saint-Venant 1D, pluies de projet Montana/Chicago, DWF, BMS)
  → Cockpit (carte Leaflet, profil en long HGL, animation de crue, hydrogrammes)
  → Expertise : 7 agents de règles déterministes (diagnostic, génie civil, variante 0, risques, finance/BPU en DA, synthèse)
  → Rapport PDF A4 opposable + export .inp / GPKG corrigé
```

**Promesse centrale** : *le moteur de calcul certifié EPA, rendu accessible à un ingénieur non spécialiste, avec une
traçabilité totale.* « On déménage l'usine, on ne touche pas aux machines » : la physique SWMM n'est jamais altérée
(Golden Master).

## 3. Différenciateurs

| Différenciateur | Preuve dans le produit |
|---|---|
| Rigueur scientifique | Binaires EPA SWMM 5.2.4 via `pyswmm`, continuité de masse < 0,2 %, Golden Master en CI |
| Données sales acceptées | Découverte adaptative des conventions GPKG, chaîne de résolution à 6 provenances, réconciliation 1:1 |
| Expertise reproductible | Agents = règles versionnées (pas de LLM), chaque conclusion est auditée et rejouable |
| Contexte algérien natif | Référentiel pluviométrique ANRH/ONA, alertes BMS ONM, chiffrage en DZD, facturation B2G par bon de commande |
| Souveraineté | Stack 100 % libre, on-premise possible, licences Ed25519 vérifiables hors ligne |
| Bureau + terrain | Passerelle mobile Flutter offline-first (en cours, phase P4) |

## 4. Clients cibles (personas)

| Segment | Qui | Ce qu'il achète |
|---|---|---|
| **Régie / exploitant** (cœur de cible payante) | ONA, régies communales, délégataires | Priorisation des curages, carte des débordements, ordres de mission BMS, mobile terrain |
| **Bureau d'études (BET)** | BET VRD, experts hydraulique | Génération `.inp` automatique, audit de cotes, rapports certifiés à son logo |
| **Collectivité / élu** | Directeurs techniques, wilaya | Score de santé du réseau, plan d'investissement chiffré |
| **Académique** (acquisition, notoriété) | Universités (UHBC Chlef…), doctorants | Moteur SWMM réel gratuit sur petits réseaux |

## 5. Modèle économique (détail : `docs/01` §5)

| Offre | Prix | Plafond |
|---|---|---|
| Essai démo | 0 DZD, 14 jours | 2 000 regards, 1 calcul |
| Académique | 0 DZD (non commercial, email institutionnel, filigrane) | 500 regards |
| Bureau d'études | 45 000 DZD/mois ou 450 000 DZD/an | 15 000 regards/projet, 3 calculs simultanés, 5 comptes |
| Régie (modulaire) | Mobile 250 k · Diagnostics 200 k · SWMM 350 k DZD/an ; pack 3 modules 650 000 DZD/an | réseau communal complet |

- Vente B2G **documentaire** : devis proforma → bon de commande → validation opérateur → licence `SP-LIC2` signée.
- Quotas appliqués dans `api/core/quotas.py` (plans `demo`, `education`, `bet`, `exploitation`).
- Indicateur d'étape commerciale : **≥ 2 clients pilotes payants** (`docs/TODO_ROADMAP_V2.md` §10).

## 6. Où en est-on (décembre 2026)

- Le cœur technique est **solide** : ~1 000 tests verts, Golden Master, CI en 9 jobs, Docker, Celery, S3, observabilité.
- La **sécurité/industrialisation** (P0, P1) est quasi bouclée.
- La **fiabilité métier** (P2 : vérité terrain, métriques de détection) est en cours.
- L'**UX** (P3) a commencé par les irritants révélés à l'usage (rapport PDF, panneau d'expertise, performances).
- **Mobile terrain (P4)** et **API publique / IA copilote (P5)** ne sont pas démarrés.

## 7. Risques principaux

1. **Confiance dans les chiffres** : un seul chiffre faux dans un rapport ruine la crédibilité → règle « chiffres mesurés
   uniquement », relecture hydraulique systématique (sous-agent `relecteur-hydraulique`).
2. **Dette frontend** : 34 scripts sans build, fichiers > 600 lignes, `alert()` → P3-01/P3-07/P2-24.
3. **Dépendance à un seul jeu réel** (« Ville », Chlef) → élargir les références (P5-11).
4. **Cycle de vente B2G long** → l'offre BET mensuelle et l'académique servent de vitrine.
5. **Mobile non durci** (jeton en clair, pas de file de mutations durable) → ne pas vendre le module A avant P4.

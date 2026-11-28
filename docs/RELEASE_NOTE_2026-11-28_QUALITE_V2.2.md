<!--
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-28
Objet : Note de release — unification du module qualité réseau (moteur V2.2)
================================================================================
-->

# Note de release — Qualité réseau unifiée (moteur V2.2)

**Date :** 28 novembre 2026
**Périmètre :** module « Contrôle Qualité Réseau » (API `/api/v1/qualite`, cockpit `/qualite` et `/map?tab=qualite`)

## ⚠️ Changement de verdict visible pour les utilisateurs

Le verdict de synthèse qualité est **volontairement durci**. Sur les réseaux
comportant des anomalies majeures ou une altimétrie très incomplète, le verdict
passe de `CONFORME` à `À SURVEILLER` ou `ACTION REQUISE`.

**Exemple mesuré** (`Assainissement_Ville`) : verdict `CONFORME` → `ACTION
REQUISE`, tout en passant de 9 490 « anomalies à traiter » affichées à
**472 anomalies réelles** (les 9 018 anomalies `informatif` de complétude
d'altimétrie ne sont plus comptées comme du travail à faire).

Cette correction est **vouée** : l'ancien verdict « CONFORME » était calculé
sur `min(topologie, hydraulique)` uniquement et ignorait l'altimétrie et les
anomalies critiques.

## Ce qui change

### Moteur d'analyse (V2.1 → V2.2)

- **Sous-scores pondérés par sévérité** et dédupliqués par tronçon
  (grille `critique=4, majeure=3, mineure=1, informatif=0`, exposée dans
  `scores_qualite.grille_poids_appliquee`).
- **4 catégories orphelines raccordées** aux sous-scores :
  `deconnexions_spatiales` → topologie ; `incoherences_amont_aval`,
  `discontinuites_pose`, `capacite_debit` → hydraulique.
- **Nouveau `scores_qualite.criticite_troncons`** : score de criticité par
  tronçon (`Σ poids + sévérité max`) pour prioriser les chantiers.
- Les anomalies `informatif` (lacunes altimétriques) sont exclues des
  compteurs « à traiter » et restent consultables via un filtre dédié.

### Cockpit `/qualite` (aussi visible via `/map?tab=qualite`)

- **Bug corrigé** : le KPI « Complétude Altimétrique » affichait le score
  hydraulique (96,4 %) au lieu du vrai score altimétrique (12,4 %).
- **File d'anomalies triée par criticité tronçon** décroissante ; la fiche
  affiche la criticité du tronçon.
- **Orphelins réseau intégrés** : regards isolés et tronçons hors graphe
  (242 nœuds + 14 tronçons sur le projet de référence) rejoignent la file
  et les compteurs topologiques.
- **Export CSV** « Exporter le rapport » : synthèse par dimension, anomalies
  par catégorie/sévérité, criticité top 20 tronçons, orphelins — format
  adapté au reporting MOA/MOE.
- Compteurs clarifiés : `Total / À traiter / Info`.

### Décommissionnement

- **`/carte` supprimée** : la route redirige (301) vers `/qualite`. L'ancienne
  page de diagnostic qualité et ses modules JS sont retirés ; le cockpit
  `/qualite` en reprend toutes les fonctions (anomalies, corrections,
  orphelins) en plus complet.
- **Correction connue non portée** : la « suggestion hybride » du modal de
  correction `/carte` (endpoint `/api/v1/corrections/hybride/suggest` +
  profil altimétrique canvas) n'est pas reprise dans `/qualite` — elle
  nécessite d'abord un mapping identifiants GPKG↔base. Ticket de suivi dans
  `TODO_Qualite.md`.
- **Session dev unifiée** : `localhost` et `127.0.0.1` redirigent vers
  l'hôte canonique (`APP_CANONICAL_HOST`, défaut `127.0.0.1`) — fin des
  erreurs 401 croisées entre les deux adresses.

### Correctifs connexes

- `zoomerSurZoneSimulee` : garde-fous anti-NaN (bounds invalides et carte
  masquée) — fin des erreurs console `Invalid LatLng (NaN, NaN)` sur
  `/map` au chargement des résultats de simulation.

## Données & caches

- Le champ `moteur` du rapport passe à `v2.2` : les caches
  `*.qualite_cache.json` existants sont **invalidés automatiquement** et
  le rapport est recalculé à la première consultation (compter ~30 s sur
  les gros réseaux).
- Aucune migration de base de données requise ; les statuts d'anomalies
  (`a_traiter`, `revu`, `corrige`) sont préservés.

## Validation

- 676/676 tests automatisés verts.
- Validation navigateur sur `Assainissement_Ville` : 0 erreur console sur
  `/map?tab=qualite` et `/qualite` ; cohérence vérifiée entre
  `/api/v1/qualite/synthese`, les KPIs affichés et la fiche tronçon.

## Points à valider avec l'exploitant

- Grille de poids par défaut (`4/3/1/0`) et seuils du verdict (95 % / 80 %).
- Traitement des anomalies `informatif` : indicateur de complétude séparé
  (recommandation retenue) plutôt que bruit dans les scores.
- Ventilation du reporting MOA par commune/bassin (non couverte par
  l'export CSV actuel).

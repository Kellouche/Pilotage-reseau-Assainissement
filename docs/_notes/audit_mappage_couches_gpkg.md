# Audit — mappage universel des couches GPKG (phase A, 2026-12-15)

Note de travail (non normative, hors `docs/01`→`04`). Aucun code n'a été modifié pour cet audit.
Base examinée : `feat/P2-43-sous-bassins-gpkg-prioritaires` @ `5615ab4` (= `origin/master` 4ac8385 + P2-43).
Remplace la note préparatoire du même jour (inventaire alors partiel : « au moins 25 sites »).

## 1. État du dépôt

- `origin/master` = `4ac8385`. P2-43 poussé sur `feat/P2-43-sous-bassins-gpkg-prioritaires` (`5615ab4`), **non fusionné**.
- Copie principale : branche `chore/conteneur-5003-p6-10-p6-12`, 48 fichiers modifiés/non suivis d'autres chantiers
  (P6-10, P6-12, BPU, barre de statut…) + recopie de P2-43. **Inutilisable comme base** du chantier.
- Worktrees : `swmm-wt-p2-43` (propre), `baseline` (master, « prunable »).
- Aucune branche créée pour le mappage (phase A = audit seul).

## 2. Constat

Aucune résolution centralisée. Chaque module relit le catalogue (`gpd.list_layers`, `pyogrio.list_layers`,
`SELECT … FROM gpkg_contents`) et prend **la première couche dont le nom contient un fragment**. Les listes de
fragments divergent d'un module à l'autre ; le choix dépend de l'**ordre du catalogue**. Les champs sont, eux,
lus par noms codés en dur (`Code`, `ID_AMONT`, `ID_AVAL`, `DIAMETRE`…) : le mapping de colonnes existant n'est
consommé que par un seul service (`aux_altimetrie_ecoulement.py:276-291`).

## 3. Rôles fonctionnels réellement exploités

| Rôle | Statut | Géométrie | Champs requis (actuels) | Champs facultatifs | Relations / contrôles |
|---|---|---|---|---|---|
| `regards` | obligatoire | Point | identifiant (`Code`) | `COTTN`/`COTETN`, `COTRAD`, `Profondeur`, `NOMVOIE`, `COMMUNE` | ids uniques ; extrémités de conduites ; CRS commun |
| `canalisations` | obligatoire | (Multi)LineString | `ID_AMONT`, `ID_AVAL` | `DIAMETRE`, `MATERIAU`, `FORMESECT`, `FONCTIONMT`, cotes, `Longeur` | amont/aval ∈ nœuds (regards ∪ rejets ∪ stations ∪ step ∪ ouvrages) |
| `rejets` (exutoires) | facultatif (exutoires implicites sinon) | Point | identifiant (`Code`/`CODE`/`NOM`) | `NOM`, `COMMUNE` | référencés par les conduites |
| `stations_relevage` | facultatif | Point | identifiant (`Code`/`CODEPRR`/`NOMOUVR`) | — | pompes SWMM dérivées ; refoulement sortant |
| `ouvrages_speciaux` | facultatif | Point | — | `TYPEOUVR` (déversoirs DVO) | nœuds du graphe |
| `step` | facultatif | Point | — | `NOM` | exutoire typé STEP (graphe, carte ; **non lu par le moteur**) |
| `sous_bassins` (contributifs) | facultatif — Voronoï sinon | (Multi)Polygon | `subcatchment_id`, `outlet_node` | `area_ha`, `imperv_pct`, `width_m`, `slope_pct`, Horton… | règles P2-43 (A/B/C) |
| `pochoir` | facultatif | (Multi)Polygon | — | — | emprise de découpage Voronoï / extraction |

**Ne sont pas des rôles** : `sous_bassins_voronoi`, `bassins_versants_79`, `elements_orphelins_regards`
(couches **produites** par `generateur_bassins_79.py:291-304`), pompes (dérivées des stations), macro-bassins
(calculés par la sectorisation), oueds (aucun lecteur), couches auxiliaires occupation du sol / MNT
(téléversements séparés, `ProjectAuxLayer`, couche `data`). Conduites désaffectées : exclues aujourd'hui par
leur nom (`désaffect`) — ce n'est pas un rôle mais une **exclusion** à rendre explicite.

## 4. Dépendances directes aux noms de couches (inventaire exhaustif du code applicatif)

### 4.1 Lecture par fragments — domaine (`src/`)
| Fichier:lignes | Rôles | Remarque |
|---|---|---|
| `src/domain/moteur_swmm/assemblage_inp.py:173-179` | regards, canalisations, rejets, stations (`station,pompe,relevage`), ouvrages (`ouvrage,special,speciaux`) | moteur SWMM |
| `src/domain/moteur_swmm/sous_bassins_gpkg.py` (`COUCHE_SOUS_BASSINS`, `emprise_pochoir` l.514) | sous_bassins (nom exact), pochoir | P2-43 |
| `src/domain/graphe_reseau.py:385-405` | 6 rôles ; stations = `station,pompage,relevage` | ≠ moteur (`pompe`) |
| `src/domain/generateur_bassins_79.py:155-157` | regards, canalisations | + écritures fixes l.291-304 |
| `src/domain/topologie/decouverte_conventions.py:472-474, 531` | 5 rôles de nœuds, canalisations | conventions de topologie |
| `src/domain/ouvrages_orphelins.py:162, 211-213` | regards, ouvrages (`ouvrage`+`specia`), stations (`station`), rejets (`rejet`) | 4e variante |
| `src/analyse_qualite_gpkg.py:100-102` | regards, canalisations, rejets | audit qualité |
| `src/analyse_qualite_helpers.py:214-216` | stations/step/ouvrages (`station,step,ouvrage`) | résolveur d'ids |
| `src/infrastructure/chargeur_geopackage.py:25-30, 64-72` | 6 rôles, **sous-chaîne sensible à la casse** (`Regards`, `Canalisations`…) | chargeur POC (référencé par `workers/swmm_worker.py:36` en commentaire) — à confirmer obsolète |

### 4.2 Lecture par fragments — API (`api/`)
| Fichier:lignes | Rôles | Remarque |
|---|---|---|
| `api/routes/layers.py:212-228` | carte : `canalisations`, `regards`, `station_de_relevage`, `step`, `ouvrages_speciaux`, `rejets` | **sous-chaînes longues** : `Conduites_EP` simulée mais absente de la carte |
| `api/routes/network_export_geojson.py:29, 65-70` | `regards`, `canalisations` **noms exacts** | export BET (P2-42) |
| `api/routes/network_geo.py:128` | `elements_orphelins_regards` (couche produite) | |
| `api/services/sous_bassins_carte_service.py:118-121` | regards, canalisations | carte cas B (P2-43) |
| `api/routes/qualite_conduites.py:47-57` (SQL), `:337-339` | canalisations ; regards, rejets | **repli `tables[0]`** si aucun nom ne correspond |
| `api/routes/network_raccordement.py:215` | canalisations via `_resoudre_table_canalisations_gpkg` | **écriture** dans le GPKG |
| `api/routes/apports.py:85, 116` | regards ; canalisations (`canal,troncon,pipe`) | 5e variante |
| `api/routes/apports_read.py:133`, `api/services/apports_dwf_service.py:101` | regards | |
| `api/routes/corrections_suggestions.py:438, 473` | canalisations (`canalis,canali,cana`), regards | 6e variante |
| `api/services/aux_altimetrie_apercu.py:260-264`, `aux_altimetrie_ecoulement.py:260-264`, `aux_altimetrie_regards.py:68` | regards, canalisations | |
| `api/services/profil_topo_service.py:129-130` | regards (**repli `"regards"`**), canalisations | |
| `api/services/gpkg_versions.py:43-46, 152-158` | regards, canalisations, rejets | **validation d'import : rejet bloquant** si aucun nom ne contient `regard` / `canalisat…` |
| `api/services/gpkg_versions_resolve.py:148-150` | regards + rejets (SQL) | résolution d'un exutoire |

### 4.3 Écritures à noms fixes (noms d'écriture, pas des rôles à mapper)
`src/domain/inp_parser.py:561-567` (`canalisations`, `regards`, `rejets`, `sous_bassins`) ;
`src/domain/generateur_bassins_79.py:291-304` (couches produites, `sauvegarder_gpkg=True` par défaut, l'API passe `False` :
`api/routes/clusters_calcul.py:200`) ; `api/services/aux_layers_service.py:234` (couche `data` des couches auxiliaires).

### 4.4 Parcours de toutes les couches (neutres vis-à-vis des rôles, à garder)
`api/services/gpkg_versions_crs.py:83, 125` (CRS), `api/services/extraction_pochoir_service.py:123, 260, 344`
(recopie toutes les couches sous leur nom → **le mappage doit être transféré au projet extrait**),
`src/domain/rapport_carte_geometrie.py:154` (CRS de la première couche), `api/services/mapping_colonnes_service.py:62`.

### 4.5 Interface
`static/js/app/gestion_projet.js:380-392` : verdict d'import fondé sur `inventaire.couche_regards/_canalisations/_rejets`.

### 4.6 Hors périmètre (ne sont pas des noms de couches GPKG)
`api/routes/sync.py` (`layer` = tables BD de la synchro mobile), `src/domain/moteur_swmm/timeseries_extractor.py:408`
(ids SWMM), routes `simulations_*` (préfixes `exutoire:`), `scripts/build_golden_dataset.py`,
`scripts/generate_demo_network.py` (outils hors exécution ; le Golden Master ne doit pas bouger).

### 4.7 Caches indexés par le fichier GPKG (à rendre dépendants du mappage)
`.subcatchments_cache.json` (`network_geo.py:78`), `.clusters_cache.json` (`apports.py:184`),
`.qualite_cache.json` (`qualite_cache_service.py:74`), conventions (`decouverte_conventions.py:46`),
caches partagés `graphe_reseau` (`clusters.py:152`), `layers_gdf` / `layers_json` (`layers.py:171-172`),
`profil_topo` (`profil_topo_service.py:154`), clé de cache de simulation (`simulation_cache_service.py:145`).

## 5. Défauts concrets mis en évidence par l'audit (lecture du code, non reproduits)

1. **Ordre du catalogue** : `elements_orphelins_regards` contient `regard` ; si elle précède `regards` dans le
   catalogue d'un GPKG ancien (écrit par `sauvegarder_gpkg=True`), ~15 sites la prennent pour la couche de regards.
2. **Carte ≠ simulation** : `layers.py` cherche `canalisations` / `station_de_relevage` ; une couche
   `Conduites_EP` ou `stations` est simulée mais pas affichée ni exportée.
3. **Écriture dans une mauvaise couche** : `_resoudre_table_canalisations_gpkg` retombe sur `tables[0]` ;
   le raccordement manuel (`network_raccordement.py:215`) peut alors écrire dans une autre couche.
4. **Import refusé** : un GPKG `junctions` / `conduits` / `layer_0` est rejeté par `valider_gpkg` avant toute
   possibilité de mappage.
5. **Stations** : `pompe` (moteur) vs `pompage` (graphe) — une couche `pompes` est lue par l'un, pas par l'autre.
6. **STEP** lue par le graphe et la carte, ignorée par le moteur.
7. **Multi-tenant** : les GPKG versionnés sont servis depuis `data/.gpkg_cache/<sha256>.gpkg`
   (`gpkg_versions.py:212`) et `conventions_reseau` est indexée par SHA-256 **sans `org_id`**
   (`models_domaine.py:351-366`). Le mapping de colonnes existant y est déjà stocké : deux organisations
   important le même fichier partagent ce mapping (défaut préexistant). Un mappage de couches stocké de la même
   façon fuiterait d'une organisation à l'autre, et les caches ci-dessus aussi.

## 6. Architecture proposée

### 6.1 Domaine — `src/domain/couches/` (pur, sans BD)
- `roles.py` : catalogue déclaratif `RoleCouche` (code, libellé, obligatoire, géométries admises, champs requis /
  facultatifs exprimés en **thèmes** de `colonnes_semantiques.py`, mots-clés historiques = **union** des listes
  actuelles, exclusions, contrôles). Ajouter un rôle = ajouter une entrée.
- `inventaire.py` : `inventorier(gpkg_path)` → par couche : nom, géométrie, champs + types, nb d'entités, CRS
  (via `pyogrio.read_info`, sans charger les géométries) ; tables système et **couches produites par DrainPilot**
  classées à part.
- `detection.py` : score multi-critères par (couche, rôle) — nom (FR/EN, mots-clés historiques), géométrie
  (éliminatoire), champs (thèmes requis), identifiants, relations (part des `ID_AMONT/ID_AVAL` retrouvés dans la
  couche de nœuds candidate). Niveaux **certaine / probable / incertaine / manquante** ; deux candidats proches →
  incertaine ; une incertaine n'est **jamais** affectée automatiquement.
- `resolution.py` : `ResolutionCouches` (immuable) : `nom(role)`, `lire(role, colonnes=None)`, `champs(role)`,
  `empreinte` (hash du mappage, pour les clés de cache) ; `valider(gpkg_path, config)` → anomalies / avertissements
  (couche ou champ disparu, géométrie, CRS, relations) ; `resolution_historique(gpkg_path)` = reproduction
  **à l'identique** des choix actuels (mode compatibilité).

### 6.2 Transmission explicite (pas de recherche par chemin)
Le fichier étant partagé par empreinte entre organisations (§5.7), la résolution **ne peut pas** être retrouvée
à partir du seul chemin. La couche API construit `ResolutionCouches` depuis le projet (`org_id` filtré) et la passe
aux fonctions du domaine par un paramètre optionnel `couches=` ; `None` → `resolution_historique` (comportement
actuel inchangé, compatibilité et Golden Master). Helper API unique : `resolution_projet(db, project, gpkg_path)`.
Toutes les clés de cache du §4.7 intègrent `ResolutionCouches.empreinte`.

### 6.3 Garde-fou « une fois pour toutes »
Test statique qui échoue si un motif `in l.lower()` / `layer="regards"` de recherche de couche réapparaît hors de
`src/domain/couches/` (liste blanche : écritures du §4.3, parcours neutres du §4.4).

## 7. Interface

- **Fenêtre « Configuration des couches GPKG »** (style des modales existantes, ex. `mapping_colonnes.js`) :
  une ligne par rôle (obligatoires d'abord) : couche choisie (liste : candidats classés, puis toutes les couches de
  géométrie compatible, dont `layer_0`…), badge de confiance, géométrie, entités, CRS, champs clés (dépliable :
  correspondance des champs, réutilisant le mapping de colonnes). Blocs repliés : « Couches non affectées »,
  « Couches produites par DrainPilot (ignorées) ». Actions : Retirer, Redétecter, Valider ; anomalies et
  avertissements en pied.
- **Première ouverture** : après import, si le statut n'est pas `valide`, ouverture automatique ; les données
  ne sont pas exploitables (simulation, qualité) tant que les rôles obligatoires ne sont pas validés.
- **Accès permanent** : menu Projet → « Configuration des couches GPKG » (bouton voisin de « Mapping des
  colonnes », `templates/partials/sidebar_engineering.html:18`) ; bandeau discret « mappage à valider ».

## 8. Persistance et migration

- `projects.couches_config` (JSON, source de vérité) : `{version_schema, gpkg_version_id, gpkg_sha256,
  signature_schema, roles: {role: {couche, geometrie, champs: {theme: colonne}, crs, nb_entites, confiance}},
  ignorees: [...], statut: valide|migre_auto|a_valider|incomplet, valide_par, valide_le}`.
- Copie par version : `gpkg_versions.couches_config` (ligne déjà rattachée à `org_id` / `project_id`) —
  **au lieu de `conventions_reseau`** (§5.7).
- Cycle de vie : nouvelle version → si `signature_schema` (noms, géométries, champs) identique → mappage reporté
  (tracé) ; sinon `a_valider`. À chaque lecture : `valider()` vérifie l'existence des couches et des champs ;
  jamais de confiance aveugle dans un ancien mappage.
- Migration Alembic : deux colonnes JSON nullables, sans rétro-remplissage. Projets existants : à la première
  lecture, `resolution_historique` ; si chaque rôle obligatoire a un candidat unique non dérivé → `migre_auto`
  (utilisable, badge « migré automatiquement ») ; sinon `a_valider`. Aucun réimport.
- Producteurs à noms fixes (import `.inp`, jeu démo, extraction pochoir) : écrivent directement une config
  `valide` (extraction : config du projet source transposée).

## 9. Intégration P2-43
Rôle `sous_bassins` résolu (remplace `COUCHE_SOUS_BASSINS`) ; affectée + valide → prioritaire ; non affectée →
Voronoï ; affectée + invalide → blocage. `sous_bassins_voronoi` et `bassins_versants_79` sont des couches produites,
jamais candidates. Carte et simulation reçoivent la même `ResolutionCouches`.

## 10. Plan de tests
- Unitaires : inventaire ; détection (FR/EN, `layer_0`, géométrie seule, champs, relations, deux candidats →
  incertaine, couches produites exclues, désaffectées) ; validation (couche / champ disparus, CRS) ; empreinte.
- **Parité** : pour chaque GPKG de `tests/data/`, `resolution_historique` = choix actuels de chaque module.
- **Invariant fort** : GPKG aux couches renommées (`junctions/conduits/outfalls`, puis `layer_0/1/2`) mappé →
  `.inp` **identique** à celui du GPKG d'origine. Golden Master inchangé.
- Persistance / migration ; multi-tenant (404 furtif ; deux organisations, même SHA, mappages différents →
  aucun cache partagé) ; P2-43 via le rôle.
- E2E : import à noms génériques → fenêtre → affectation → validation → carte + simulation ; réouverture ;
  modification ; projet ancien migré automatiquement.

## 11. Découpage

| Id | Prio | Tâche |
|---|---|---|
| M1 | P1 | Catalogue des rôles, inventaire, détection (domaine pur) + tests |
| M2 | P1 | `ResolutionCouches`, `resolution_historique` + test de parité |
| M3 | P1 | Persistance (Alembic), service, routes GET/PUT/détecter/valider (org_id, 404 furtif), `docs/02` |
| M4 | P1 | Import : `valider_gpkg` non bloquant sur les noms, statut à valider ; producteurs à noms fixes |
| M5 | P1 | Migration des sites critiques : moteur, graphe, carte `layers.py`, sous-bassins (carte + simulation), qualité, export, validation d'import ; clés de cache |
| M6 | P1 | Interface (fenêtre, accès permanent, bandeau) + validation navigateur + e2e |
| M7 | P2 | Sites restants : apports, DWF, altimétrie ×3, profil, corrections, orphelins, bassins 79, conventions, résolution d'exutoire, raccordement (écriture) |
| M8 | P2 | Intégration et vérification de compatibilité entre le résolveur de couches et le **mapping de colonnes existant** (réutilisé tel quel, ni reconstruit ni remplacé) : colonnes résolues par couche physique affectée au rôle, cohérence rôle / couche / champs, statut « champs pris en charge par le moteur » distinct de « champs reconnus » |
| M9 | P2 | Garde-fou statique (§6.3) |
| M10 | P2 | Défaut préexistant : mapping de colonnes indexé par SHA sans `org_id` (§5.7) |

## 12. Décisions soumises à arbitrage (historique — tranchées au §13, qui prévaut)
1. Base de branche : empiler sur `feat/P2-43-…` (non fusionnée) ou attendre la fusion de P2-43 dans `master`.
2. Copie par version dans `gpkg_versions.couches_config` plutôt que `conventions_reseau` (raison multi-tenant).
3. Projet incomplet : rôle obligatoire manquant → simulation et audit bloqués explicitement ; facultatif incertain
   → non affecté + avertissement.
4. Champs — **décidé** : le mapping de colonnes existant (`mapping_colonnes_service.py`, `colonnes_semantiques.py`)
   est conservé tel quel ; le résolveur le récupère pour la couche affectée à chaque rôle. M8 = intégration et
   vérification de compatibilité, pas une reconstruction. Stockage par SHA sans `org_id` : audité, corrigé
   (M10) sans changer son fonctionnement métier.
5. Une seule couche par rôle (statu quo) ; plusieurs couches pour un même rôle (ex. regards EU + EP) = plus tard.
6. Conduites désaffectées : proposées « ignorées » par défaut (nom contenant `désaffect`), modifiable.
7. Migration automatique silencieuse des projets au mappage évident (`migre_auto`, badge visible) : accord ?

## 13. Arbitrages définitifs du propriétaire (2026-12-15) — font foi pour la phase B

En cas de divergence avec les §6 à §12, **ce §13 prévaut**.

### 13.0 Base Git et préparation du chantier
- P2-43 doit d'abord être validé par sa CI et intégré dans `master`.
- Si la CI est verte et que P2-43 a été intégré dans `master`, créer la nouvelle branche depuis ce `master`
  actualisé, dans un nouveau worktree isolé.
- Si P2-43 n'est pas encore intégré : ne pas partir de la copie principale, ne pas créer une branche présentée
  comme autonome ; présenter la situation au propriétaire avant de commencer.
- La copie principale contient 48 fichiers d'autres chantiers : elle ne doit absolument pas servir de base.
- Transférer cette note dans le nouveau worktree au démarrage de la phase B (référence de travail).
- Aucun commit, push ou merge sans autorisation explicite du propriétaire.

### 13.A Persistance du mapping des couches
- Validé : `projects.couches_config` comme source de configuration du projet ; `gpkg_versions.couches_config`
  comme copie du mapping associé à chaque version.
- **Rejeté** : le stockage de cette configuration dans `conventions_reseau`.
- Sécurité multi-tenant impérative :
  - une empreinte SHA-256 identique ne permet jamais de partager une configuration entre organisations ;
  - les accès doivent être isolés par organisation, projet et version ;
  - les caches doivent intégrer l'empreinte du mapping et respecter le même cloisonnement.
- Traiter le risque de fuite identifié dans l'audit sans refonte étrangère au chantier.

### 13.B Rôles obligatoires
- Les deux rôles obligatoires sont `regards` et `canalisations`.
- Si l'un manque ou est invalide, le projet ne doit pas être déclaré opérationnel pour une simulation SWMM.
- Ne pas bloquer indistinctement toutes les fonctionnalités : une consultation ou un diagnostic partiel peut
  rester possible si les données nécessaires à cette opération sont disponibles.
- **Le contrôle doit dépendre de l'opération demandée.**

### 13.C Mappage des colonnes : réutiliser l'existant
- DrainPilot dispose déjà d'un mécanisme de mappage des colonnes qui fonctionne correctement ; ne pas le
  reconstruire, ne pas le remplacer, ne pas lancer de refonte. Ne pas créer de nouveau système de mapping des
  colonnes.
- Le chantier concerne le mappage universel des **couches** GPKG. Le résolveur central doit :
  1. identifier la couche physique correspondant à chaque rôle fonctionnel ;
  2. récupérer et réutiliser le mappage des colonnes existant pour cette couche ;
  3. garantir la cohérence entre rôle fonctionnel, couche physique et champs associés ;
  4. préserver la compatibilité des projets existants.
- Les correspondances de champs déjà disponibles sont conservées et utilisées par le nouveau résolveur.
- Les conditions de stockage et d'isolation multi-tenant du mécanisme actuel (problème `conventions_reseau`)
  peuvent être auditées, sans modifier inutilement son fonctionnement métier. Toute incompatibilité réellement
  constatée est documentée et soumise à l'arbitrage du propriétaire avant une modification importante.
- Précaution : tant que M8 n'est pas terminé, un schéma de champs non standard ne doit pas être présenté comme
  pleinement compatible avec les opérations qui utilisent ces champs. Distinguer clairement : **couche reconnue**,
  **couche affectée**, **champs reconnus**, **champs effectivement pris en charge par le moteur**. Ne pas donner
  de fausse garantie de compatibilité.

### 13.D Une couche par rôle
- V1 : une seule couche physique par rôle fonctionnel.
- Plusieurs couches pour un même rôle (ex. regards EU et EP séparés) : évolution ultérieure.

### 13.E Conduites désaffectées
- Exclusion par défaut **uniquement** lorsqu'un attribut de statut reconnu permet de les identifier sans
  ambiguïté.
- Statut absent, inconnu ou ambigu → ne pas déduire qu'une conduite est désaffectée.
- L'utilisateur doit pouvoir modifier le choix d'exclusion.
- (Remplace la proposition §12.6 fondée sur le nom de couche.)

### 13.F Migration automatique
- Migration automatique des projets existants validée lorsque la correspondance historique est **certaine** et
  que les géométries, les champs et les relations sont cohérents.
- Migration traçable et visible dans l'interface.
- Correspondances probables ou incertaines : à confirmer par l'utilisateur.
- Aucune réimportation forcée des projets existants.

### 13.G Architecture générale validée
- Module central `src/domain/couches/` contenant : catalogue des rôles, inventaire des couches, détection
  multicritère, résolution fonctionnelle, validation, informations de provenance et de compatibilité.
- Transmission explicite de `ResolutionCouches` depuis l'API vers le domaine via le paramètre `couches=`.
- Le domaine ne retrouve jamais lui-même une configuration à partir du seul chemin ou hash du GPKG.
- Compatibilité historique préservée pendant la migration, notamment par le comportement `couches=None`.

### 13.H Ordre de réalisation (remplace le §11)
- **V1 — M1 à M6** : M1 catalogue des rôles et détection multicritère ; M2 résolveur central et tests de parité
  avec le comportement historique ; M3 persistance, routes API et isolation multi-tenant ; M4 import non
  bloquant et migration des anciens projets ; M5 intégration dans les sites critiques (moteur SWMM, graphe,
  carte, sous-bassins, qualité, export, import) ; M6 interface de configuration, parcours utilisateur, E2E.
- **V1.1 — M7 à M9** : M7 sites secondaires ; M8 vérification et intégration complète du résolveur avec le
  mécanisme de mappage des colonnes **existant** (intégration et compatibilité, pas une reconstruction) ;
  M9 garde-fou statique contre les nouvelles recherches par fragments de noms.
- Première livraison : **M1 à M3 seulement**, puis arrêt et rapport (fichiers créés/modifiés, architecture
  effective, migrations, routes API, intégration prévue avec le mappage des colonnes existant, tests et
  résultats, risques ou arbitrages restants). Pas de modification massive des modules avant cette vérification.
  M4 et suivants uniquement avec l'accord du propriétaire.

### 13.I Méthode de travail
Par lot : identifier les fichiers ; présenter brièvement l'intervention ; implémenter uniquement le périmètre ;
tests ciblés ; vérifier les régressions des fonctionnalités concernées ; mettre à jour documentation et roadmap ;
présenter les résultats avant de poursuivre si le lot introduit une décision structurante. Pas de
refactorisation opportuniste ni d'optimisation hors mapping. Le Golden Master reste un garde-fou de
compatibilité, jamais modifié pour faire passer de nouveaux tests.

### 13.J Invariants fonctionnels à démontrer par les tests
- Un GPKG avec `junctions` et `pipes` est utilisable sans renommage.
- Un GPKG avec `layer_0` et `layer_1` est configurable manuellement.
- Deux GPKG identiques en contenu, appartenant à deux organisations différentes, ne partagent pas leur
  configuration.
- L'ordre physique des couches ne change jamais le résultat de la détection validée.
- Carte, graphe, export et simulation utilisent les mêmes rôles fonctionnels.
- Une couche obligatoire absente bloque les opérations qui en dépendent.
- Une couche facultative absente ne bloque pas inutilement le projet.
- Une couche affectée mais invalide ne provoque jamais de repli silencieux vers une autre couche.
- Les anciens projets restent utilisables sans réimportation.
- La réouverture du projet restaure son mapping.
- Le remplacement ou la modification du GPKG déclenche les contrôles appropriés.
- Le mappage des colonnes existant continue de fonctionner après intégration du nouveau résolveur.
- P2-43 intégralement conservé : priorité aux sous-bassins contributifs GPKG, Voronoï uniquement en leur
  absence, blocage en cas de couche invalide, cohérence carte/simulation.

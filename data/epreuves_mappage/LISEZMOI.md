# Fichiers d'épreuve du mappage des couches GPKG

Trois GeoPackage pour éprouver soi-même le mappage des couches (P2-44) : on les importe dans le cockpit, on regarde
ce que DrainPilot propose, on corrige, puis on vérifie la carte, les bassins, la qualité et la simulation.

Ils tiennent tous dans la Version Démo, sauf C, qui est fait pour être refusé.

## Origine

Les trois fichiers sont tirés du fichier ville du dépôt, `tests/data/network_Assainissement_Ville.gpkg` (EPSG:32631),
par le script `scripts/fabriquer_epreuves_mappage.py` :

```
.venv/Scripts/python scripts/fabriquer_epreuves_mappage.py
```

Le sous-réseau commun est le bassin amont réel de l'exutoire `RJ17`, obtenu en remontant les canalisations par
`ID_AMONT` et `ID_AVAL`. Attributs et géométries sont ceux du fichier d'origine : aucune valeur n'est inventée.

| Élément | Nombre | Origine |
|---|---|---|
| Regards | 1 587 | sous le plafond de 2 000 de la Version Démo |
| Canalisations | 1 595 | les deux extrémités sont dans le bassin |
| Rejets | 28 | dans l'emprise du réseau, tampon de 50 m |
| Ouvrages spéciaux | 22 | idem |
| Stations de relevage | 2 | idem |
| STEP | 0 | aucune dans l'emprise : couche vide |
| Oueds et chaabats | 60 | idem |
| Canalisations désaffectées | 15 | toutes celles du fichier ville |

Les 8 tables techniques `log_*` (journal d'édition QGIS, sans géométrie) sont conservées dans A et B. Les couches
vides perdent leur type de géométrie à l'écriture : elles apparaissent en « Unknown ».

## Comment faire l'exercice

1. Ouvrir le catalogue des projets, bloc « Importer un réseau (.inp ou .gpkg) », ligne « Fichier .gpkg », bouton « Parcourir ».
2. La fenêtre « Couches du GeoPackage » s'ouvre seule. Le menu de gauche signale les rôles à traiter :
   « requis » (rôle obligatoire sans couche), « ! » (détection à confirmer), ✓ (couche choisie).
3. Pour chaque rôle, choisir la bonne couche parmi les cartes (tableaux ci-dessous), puis « Valider ».
4. Le volet « Vérification » donne le bilan : constats et opérations possibles (carte, qualité, graphe, simulation, export).
5. Contrôler la carte (décomptes ci-dessus), la liste des bassins, l'audit qualité et une simulation.

## A_couches_anonymes.gpkg : noms neutres seulement

Aucun nom ne contient de mot-clé ; les colonnes sont intactes ; l'ordre des couches est mélangé.

| Couche d'origine | Nom dans A | Rôle à affecter |
|---|---|---|
| Regards | `Calque_P1` | Regards |
| Canalisations | `Calque_L1` | Canalisations |
| Rejets | `Calque_P2` | Rejets |
| Ouvrages spéciaux | `Calque_P3` | Ouvrages spéciaux |
| Stations de relevage | `Calque_P4` | Stations de relevage |
| STEP (vide) | `Calque_P5` | aucun |
| Oueds et chaabats | `Calque_L2` | aucun |
| Canalisations désaffectées | `Calque_L3` | aucun |
| Couches vides | `Calque_L4`, `Calque_L5` | aucun |

**Réaction attendue.** Import accepté « à valider », rien d'affecté d'office. Avant validation, qualité, bassins,
simulation et export sont refusés (bandeau « à valider »). Après affectation et validation : 1 587 regards et
1 595 conduites sur la carte, bassins proposés, audit qualité et simulation possibles.

## B_difficulte_maximale.gpkg : tous les pièges cumulés

L'ordre des couches est inversé.

| Couche d'origine | Nom dans B | Piège | Bonne affectation |
|---|---|---|---|
| Regards, `Code` renommé `IDENT` | `collecteurs_2019` | nom de canalisation sur des points | Regards |
| Canalisations, `ID_AMONT`/`ID_AVAL` renommés `N_DEB`/`N_FIN` | `regards_lineaires` | nom de regard sur des lignes ; colonnes d'extrémité non standard | Canalisations |
| Rejets | `Station Nord` | nom de station de relevage | Rejets |
| Ouvrages spéciaux | `Réseau EU (copie) l'été-2024` | espaces, accents, apostrophe, parenthèses, tiret | Ouvrages spéciaux |
| Stations de relevage | `Calque P4` | espace dans le nom | Stations de relevage |
| 300 des 1 587 regards | `regards` | **leurre** : bon nom, bons champs, couche incomplète | aucun |
| Emprise convexe du réseau | `Calque_Z1` (polygone) | leurre pour sous-bassins et pochoir | aucun |
| Oueds et chaabats | `Calque_L2` | | aucun |
| Canalisations désaffectées | `Calque_L3` | aucun attribut de statut | aucun |
| STEP (vide), couches vides | `Calque_P5`, `Calque_L4`, `Calque_L5` | | aucun |

**Réaction attendue.**
- Le leurre `regards` peut être proposé en tête : c'est à l'utilisateur de le voir (300 entités contre 1 587) et de
  choisir `collecteurs_2019`.
- `Station Nord` n'est jamais affectée d'office (le seul mot « station » ne suffit pas).
- Aucun nom difficile ne provoque d'erreur.
- Les colonnes `N_DEB`/`N_FIN` sont reconnues, mais le moteur de simulation ne lit pas encore ces noms : la validation
  passe « avec réserve », la simulation est refusée avec un message explicite, jamais en silence. La carte, la
  qualité et le graphe fonctionnent.

## C_piege_quota.gpkg : le quota ne se contourne pas par un renommage

| Couche | Nom | Contenu |
|---|---|---|
| Regards | `Calque_P1` | 1 587 regards (sous le plafond) |
| Canalisations | `Calque_L1` | 1 595 |
| Leurre | `Calque_P9` | 2 841 points échantillonnés tous les 25 m le long des oueds de toute la ville |

**Réaction attendue.** Faute de couche de regards identifiée par son nom, le quota compte la plus grande couche de
points : l'import est refusé au plan Démo, même si le réseau réel tient dans le plafond.

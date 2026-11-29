<!--
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Objet : Note de release — exploitabilité UX du cockpit qualité et
        raccordement manuel des nœuds isolés
================================================================================
-->

# Note de release — Cockpit qualité : guides, contexte orphelins & raccordement manuel

**Date :** 29 novembre 2026
**Périmètre :** cockpit `/qualite` (aussi `/map?tab=qualite`), endpoints
`/api/v1/network/orphelins/*` et `/api/v1/network/orphelins/noeud/{id}/raccordement`

## Pourquoi

Retours utilisateurs : les KPI étaient corrects mais **muets sur leur
signification**, les 242 « regards isolés » incompréhensibles sans contexte
spatial, et aucun outil pour corriger un nœud isolé depuis la fiche.

## Ce qui change

### Compréhension de l'écran

- **Infobulles `ⓘ` sur chaque KPI** : verdict = pire score des dimensions ;
  « Extrémités résolues » = % d'extrémités rattachées à un nœud ; le
  compteur de file dépend du filtre « Majeure » pré-sélectionné.
- **Bandeau « Comment lire cet écran »** repliable (6 encarts).
- **Popup orphelin compact** : titre + ID + une ligne de contexte (la
  description longue reste dans la fiche). L'ID du nœud est aussi visible
  en infobulle sur le marqueur, sans ouvrir la fiche.

### Contexte de proximité des nœuds isolés

- Nouvel endpoint `GET /network/orphelins/noeud/{id}/contexte?rayon_m=10` :
  tronçons dans un rayon de **10 m**, **filés par compatibilité de pente**
  (le regard doit pouvoir être amont, aval ou inséré sans écoulement
  montant ; cotes radier prioritaires, repli surface terrain IDW,
  tolérances 1 m / 3 m), nœud connecté le plus proche et nœuds riverains
  avec leur rôle. Les tronçons à pente incompatible sont écartés et
  comptés ; les non vérifiables restent affichés en pointillé.
- Sur la carte : tronçons compatibles en orange, nœuds riverains bleus /
  rejets verts, périmètre de recherche.

### Raccordement manuel (nouveau)

- `POST /network/orphelins/noeud/{id}/raccordement` `{conduite_id, role}` :
  - `amont` : liaison `isolé → amont du tronçon choisi` ;
  - `aval` : liaison `aval du tronçon → isolé` ;
  - `insertion` : le tronçon est **coupé à la verticale de l'isolé** et la
    seconde moitié devient la liaison — l'isolé devient un nœud de passage.
- Le tronçon de liaison est **inséré dans le GeoPackage** (attributs
  copiés du tronçon de référence : diamètre, matériau…), index spatial
  rtree maintenu, caches qualité et graphe (clé SHA-256) purgés
  automatiquement.
- **Garde-fou doublon** : liaison < 0,5 m refusée — un nœud quasi-confondu
  avec une extrémité est un doublon de déclaration (dérogation ou fusion,
  pas raccordement).
- Côté fiche : bloc « Rattachement manuel » listant les tronçons du rayon
  à pente compatible, chacun avec le bouton correspondant à son rôle.

### Filtre des catégories — audit complet

- **8 options, chacune un problème distinct** (chevauchements vérifiés :
  ensembles disjoints) :
  - Sens d'écoulement suspect (vs terrain)
  - Extrémités rattachées au mauvais nœud
  - Pentes incohérentes (NGF ou terrain)
  - Diamètre / matériau / longueur manquants
  - Extrémités sans nœud correspondant
  - Tronçons isolés du réseau *(fusion des capteurs moteur + topologie)*
  - Ouvrages isolés (sans connexion) *(regards + ouvrages spéciaux +
    rejets + station — plus seulement des « regards »)*
  - Altimétrie incomplète *(masquée par défaut)*
- Le filtre accepte les valeurs multi-catégories (`a,b`).

### Correctifs

- **Crash markercluster** `_leaflet_id` : suppression de l'auto-zoom au
  rebuild des filtres + garde `hasLayer` — 0 erreur console.
- 404 `contexte-reseau` sur les pseudo-anomalies orphelins (`ligne_xxx`).

## Données & caches

- Le raccordement **modifie le GeoPackage** : nouvelle ligne dans la
  couche canalisations (type `LIAISON_<noeud>`), ou coupure + liaison
  pour `insertion`. Vérifier la géométrie dans un SIG après usage.
- Le graphe réseau est indexé par SHA-256 du fichier : il se reconstruit
  automatiquement après écriture ; l'orphelin raccordé disparaît de la
  file au prochain chargement.
- Réservé au rôle `engineer` ; jeton JWT ou clé API requis.

## Validation

- 676/676 tests automatisés verts à chaque commit.
- Endpoint raccordement testé sur copie GPKG : degré 0 → 1, liaison
  205,6 m créée, graphe reconstruit, index rtree à jour.
- Validation navigateur : fiche orphelin avec 3 candidats de pente
  compatible, 0 erreur console.

## Points connus

- ~42 orphelins co-localisés (<2 m d'un nœud connecté) sont des
  **doublons de déclaration** : le raccordement les refuse — un outil de
  fusion d'identifiants reste à prévoir.
- Le filtre « pente compatible » utilise la surface terrain en repli
  (pas de cotes radier dans le GPKG actuel) : il rejette les
  incohérences franches (>3 m), pas les cas limites.

---

## Ajout — Seuils & grille de poids configurables par projet

**`GET/PUT /api/v1/qualite/config`** — les seuils de l'audit ne sont plus
des constantes enfouillées dans le code :

- **11 seuils détecteurs** (verdict 95/80, déconnexion spatiale
  `max(50 m, 2×L)`, écart de pose 3 m, pente faible 0,1 %, sinuosité
  3,0, Δz NGF/terrain 0,05 m, longueur min…) et la **grille de poids
  sévérité** (4/3/1/0) sont surchargeables par projet via
  `projects.qualite_config` (JSON) — sans redéploiement.
- Défauts documentés et justifiés dans `src/qualite_seuils.py` ; le GET
  expose le catalogue complet.
- **Traçabilité** : `config_qualite` effective renvoyée par `/synthese`
  et stockée dans chaque rapport ; un changement de config invalide
  automatiquement les caches mémoire et disque (empreinte SHA-1).
- PUT réservé au rôle `engineer`, clés inconnues filtrées, isolation
  par `org_id` (stealth 404).
- Migration : colonne `projects.qualite_config` (douce + alembic
  `a3b4c5d6e7f8`).

**Côté interface** : badge « Seuils : défauts / personnalisés » dans
l'en-tête du cockpit, ouvrant un **panneau déroulant** (plus de modale
bloquante). Seuls les réglages courants sont visibles — seuils du
verdict (95/80) et grille de poids (4/3/1/0) ; les seuils détecteurs
sont repliés sous « Avancé » (`pente_autocurage_pct` reste un repère
documentaire en lecture seule). Sauvegarde PUT, bouton « Défauts » de
réinitialisation, recalcul automatique de l'audit.

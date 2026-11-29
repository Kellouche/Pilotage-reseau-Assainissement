# TODO — Unification & Refonte des Modules « Qualité Réseau » (DrainPilot 5.2)

> **Décision d'architecture retenue : Option C** — Unification sur le **Cockpit Qualité V2.1** (`/qualite`, embarqué dans `/map?tab=qualite`) et retrait progressif des onglets qualité legacy de `/carte` + suppression du code mort `map_quality.js`.  
> **Base factuelle (audit sur `Assainissement_Ville` — 20 912 éléments, 9 490 anomalies brutes)** :
> - `9 018` anomalies (`95,03 %`) sont `informatif` (`donnees_manquantes`) et écrasent `score_global` (`54,8 %` vs `97,79 %` hors `informatif`).
> - `/carte` (`tabMappings`) ne couvre que `118 / 472` (`25,00 %`) des anomalies réelles (`inversions_sens_ecoulement` `297` et `deconnexions_spatiales` `57` absentes) et déclenche des `HTTP 404` sur `/api/v1/corrections/hybride/suggest`.
> - `/map?tab=qualite` (`/qualite`) affiche `Verdict : CONFORME` malgré `383` anomalies majeures, et affiche `96,4 %` (`hydraulique`) sous le libellé `Complétude Altimétrique` au lieu de `12,4 %` (`altimetrie.score_qualite`).

---

## Règles transverses & Grille de poids locale configurable

- [x] **Définir la configuration de grille de poids par défaut (modifiable par organisation/projet)** — ✅ Lot 7
  - Grille par défaut retenue (revue experte 29/11) : `critique=4`, `majeure=3`, `mineure=1`, `informatif=0` — le score de dimension est normalisé par le poids max, donc seul le **ratio** compte ; `10` n'aurait changé ni scores ni classements. `informatif=0` exclut le bruit de complétude.
  - Surcharge par projet via `projects.qualite_config` (JSON) — endpoints `GET/PUT /api/v1/qualite/config` ; les seuils détecteurs et du verdict sont configurables dans le même JSON (catalogue documenté dans la réponse GET).
  - `grille_poids_appliquee` exposée dans `scores_qualite` **et** `config_qualite` complète dans `/synthese` + chaque rapport pour traçabilité ; l'empreinte de config invalide les caches mémoire/disque.

---

## Lot 1 — Compteurs, Verdict & Contrat `/api/v1/qualite/synthese` (~1 j/h) ✅ FAIT

Fichier cible : `api/routes/qualite.py` (`get_synthese_qualite`)

- [x] Exclure les anomalies `informatif` (`donnees_manquantes`) du compteur `nb_a_traiter` (`9 490` → `472` sur `Assainissement_Ville`) et exposer `nb_informatif` séparément.
- [x] Exposer `altimetrie.score_qualite` (ex. `12,4 %`) dans la réponse de `/api/v1/qualite/synthese` (actuellement absent).
- [x] Durcir le calcul de `verdict` :
  - Inclure toutes les dimensions déterministes : `topologie`, `hydraulique`, `completude`, `geometrie` (+ `altimetrie` quand le contexte terrain existe).
  - Interdire `verdict = "conforme"` si `critique > 0` ou `deconnexions_spatiales > 0` (verrou → au mieux `a_surveiller`).
- [x] Mettre à jour `docs/05_CONTROLE_QUALITE_V2.md` — contrat `/synthese` v2.2 documenté.

> **Validation live (27/11→28/11)** : `/synthese` retourne `verdict=action_requise`, `nb_a_traiter=472`, `nb_informatif=9018`, `altimetrie.score_qualite=12.4`. Tests `test_qualite_*` : 19/19 verts.

---

## Lot 2 — Moteur de scoring V2.2 (~2 j/h) ✅ FAIT

Fichiers cibles : `src/analyse_qualite_gpkg.py`, `api/services/qualite_cache_service.py`

- [x] **Raccorder les 4 catégories orphelines** aux sous-scores de `scores_qualite` :
  - `deconnexions_spatiales` → `topologie`
  - `incoherences_amont_aval` → `hydraulique`
  - `discontinuites_pose` → `hydraulique` *(choix : rupture de continuité de pose = doute d'écoulement ; `altimetrie` reste une métrique de couverture/évaluabilité, pas de comptage d'anomalies)*
  - `capacite_debit` → `hydraulique`
- [x] **Calculer des sous-scores dédupliqués par tronçon et pondérés par sévérité** (grille `4/3/1/0` exposée dans `scores_qualite.grille_poids_appliquee` ; pénalité/tronçon = poids max / 4, dénominateur `nb_conduites`).
- [x] **Ajouter `score_criticite_troncon`** : `scores_qualite.criticite_troncons[id_conduite] = {score (Σpoids + sev_max), nb_anomalies, severite_max}` — 463 tronçons sur `Assainissement_Ville`.
- [x] **Invalider / versionner les caches** : `moteur` passé à `v2.2` ; `_charger_cache_disque` n'accepte que `v2.2` → régénération automatique.

> **Validation live** : `topologie 99.5` (inclut désormais les 57 `deconnexions_spatiales`), `hydraulique 97.7` (pondéré, inclut `incoherences`/`capacite`/`discontinuites`), verdict `action_requise` (altimétrie 12.4 % prise en compte). Tests qualite : 22/22 verts.

---

## Lot 3 — Correctifs & enrichissement Cockpit V2.2 `/qualite` (~2 j/h) ✅ FAIT

Fichiers cibles : `templates/qualite.html`, `static/js/qualite/qualite_etat_carte.js`, `static/js/qualite/qualite_file_fiche.js`, `static/js/qualite/qualite_table_modals.js`

- [x] **Corriger le bug `#kpi-score-alti`** : affiche désormais `altimetrie.score_qualite` (**12,4 %** vérifié en live, était `96,4 %` = `scores.hydraulique`).
- [x] **Séparer visuellement le bruit `informatif`** : pastille `Total: 9 490 · À traiter: 472 · Info: 9 018` ; lacunes altimétriques déjà derrière le toggle opt-in `chk-toggle-n3` (« Afficher tronçons sans altimétrie », désactivé par défaut).
- [x] **Trier la file d'anomalies** par `criticite_troncons` décroissant (exposé via `/synthese`, additif) puis sévérité ; la fiche affiche « Criticité tronçon (audit V2.2) : score — nb anomalie(s), sévérité max » (vérifié : C_159 en tête de file, score 9).
- [x] **Intégrer les orphelins réseau** (`/api/v1/network/orphelins`) : 242 nœuds + 14 tronçons fusionnés en pseudo-anomalies `orphelins_regards`/`orphelins_troncons` (mapping identique à `/carte`), filtre dédié, KPI topo `Orphelins: 242 nœuds / 14 tronçons`, statut géré localement (pas de persistance moteur).
- [x] **Volet pilotage MOA/MOE** : bouton « Exporter le rapport » → CSV (`qualite_<projet>_<date>.csv`) avec sections Synthèse / Réseau / Scores par dimension / Anomalies / Criticité top 20 tronçons / Orphelins. *Ventilation par commune/bassin non couverte : non disponible dans la synthèse (à prévoir si besoin MOA).*

> **Validation live** : `/qualite` → verdict `ACTION REQUISE`, 0 erreur console, export CSV téléchargé. Tests qualite : 19/19 verts.

---

## Lot 4 — Décommissionnement qualité sur `/carte` & nettoyage legacy (~1 j/h) ✅ FAIT

Fichiers cibles : `templates/carte.html`, `static/js/carte_anomalies.js`, `static/js/carte_core.js`, `static/js/map/map_quality.js`, `templates/map.html`

- [x] **`/carte` supprimée** : route → redirection 301 vers `/qualite` ; `templates/carte.html` + 8 modules `static/js/carte_*.js` + 2 CSS `carte_style*.css` supprimés ; spec e2e `phase0-auto-diagnostic.spec.ts` (spécifique `/carte`) supprimée. *Décision : suppression totale — la recherche d'ouvrage de `/carte` était du code mort (`#search-input` inexistant) et `/map` offre une vraie palette de recherche ; le modal de correction hybride (`/corrections/hybride/suggest` + canvas profil) n'est **pas** porté → voir ticket futur ci-dessous.*
- [x] **Code mort supprimé** : `static/js/map/map_quality.js` (`window.initQuality` jamais appelé) + bloc `#quality-score-container` (`display:none`) retirés de `templates/map.html`.
- [x] **Harmonisation session dev** : middleware `canonical_host_redirect_middleware` dans `api/main.py` — GET/HEAD sur `localhost`/`::1` → 301 vers l'hôte canonique `APP_CANONICAL_HOST` (défaut `127.0.0.1`), ce qui unifie cookies + localStorage et élimine les 401 croisés.

### Ticket futur (hors périmètre Lot 4)

- [ ] **Porter la suggestion hybride altimétrique** dans la fiche `/qualite` : l'endpoint `/api/v1/corrections/hybride/suggest` attend un `fid` DB alors que les anomalies référencent des `id_conduite` GPKG → nécessite d'abord un mapping GPKG↔DB. Code de référence dans l'historique git (`carte_ui_correction.js`, `carte_ui_modal.js`).

---

## Lot 5 — Recette automatisée & validation (~1 j/h) ✅ FAIT

- [x] **Tests adaptés** : `tests/test_qualite_v2.py` (moteur v2.2), contrats `/synthese` et UI inchangés-cumulatifs vérifiés.
- [x] **Suite complète** : `.venv\Scripts\pytest -q` → **676/676 verts** ; syntaxe JS validée (`node --check`).
- [x] **Validation Playwright** sur `Assainissement_Ville` :
  - `/map?tab=qualite` et `/qualite` : **0 erreur console** (bug NaN `zoomerSurZoneSimulee` corrigé en passant — carte masquée/conteneur 0×0) ; `/carte` → 301 `/qualite` ; `localhost` → 301 `127.0.0.1`.
  - Cohérence vérifiée : `C_10016` (criticité 7 = 1 mineure + 1 majeure + sev_max 3), `C_78` (6), `C_1127` (6, informatif pondéré 0) — formule `Σpoids + sev_max` exacte ; KPIs = synthèse.
- [x] **Note de release** : `docs/RELEASE_NOTE_2026-11-28_QUALITE_V2.2.md` — explique le durcissement du verdict (`CONFORME` → `ACTION REQUISE`), les nouveaux compteurs et la suppression de `/carte`.

---

## Lot 6 — Exploitabilité UX & raccordement manuel des orphelins (~2 j/h) ✅ FAIT

Suite de retours utilisateur sur `/qualite` (commits `66eecc3` → `586fce8`).

- [x] **Guides de lecture** : infobulles `ⓘ` sur les 4 KPI + bandeau repliable « Comment lire cet écran » (`<details>` natif) — verdict = min des dimensions, « Résolu » = extrémités de conduites, d'où vient le compteur de file (filtre « Majeure » pré-sélectionné).
- [x] **Contexte de proximité des nœuds isolés** : `GET /network/orphelins/noeud/{id}/contexte?rayon_m=10` — tronçons dans un rayon de **10 m**, filtrés par **compatibilité de pente** (rôle amont/aval/insertion ; source radier prioritaire, repli `regards_terrain` IDW avec tolérances 1 m / 3 m), nœud connecté le plus proche, nœuds riverains avec rôle. Incompatibles avérés écartés, non vérifiables en pointillé.
- [x] **Raccordement manuel** : `POST /network/orphelins/noeud/{id}/raccordement` (nouveau `api/routes/network_raccordement.py`) — crée un **tronçon de liaison** dans le GPKG (rôles `amont`/`aval`/`insertion` avec coupure du tronçon candidat), blobs GPKG natifs + fonctions spatiales réelles pour les triggers rtree. **Garde-fou doublon** : liaison < 0,5 m refusée (dérogation conseillée). Fiche : bloc « Rattachement manuel » listant les tronçons à pente compatible.
- [x] **Audit des 8 catégories du filtre** : chevauchements vérifiés (ensembles disjoints) + renommage exhaustif en libellés parlants ; fusion « Tronçons orphelins » (moteur, 2) + « hors graphe » (topologie, 14) en « Tronçons isolés du réseau » via valeur multi-catégories ; « Regards isolés » → « Ouvrages isolés » (inclut ouvrages spéciaux, rejets, station).
- [x] **Popup orphelin compact** + ID du nœud visible sans ouvrir la fiche (infobulle marqueur).
- [x] **Bug markercluster corrigé** : plus d'auto-`zoomToShowLayer` au rebuild des filtres + garde `hasLayer` — fin du crash `_leaflet_id`.

> **Validation** : 676/676 tests à chaque commit, 0 erreur console, endpoint raccordement testé sur copie GPKG (degré 0→1, liaison créée, graphe reconstruit).

### Ticket futur issu du Lot 6

- [ ] **Doublons co-localisés** (~42 orphelins à <2 m d'un nœud connecté) : outil de fusion d'identifiants — le raccordement les refuse volontairement.
- [ ] **Raccordement des extrémités non résolues** (catégorie « Extrémités sans nœud correspondant », 16 cas) : brancher `noeuds-candidats` + PATCH `id_amont`/`id_aval` dans la même fiche.
- [ ] **Catégories moteur hors filtre** : `geometries_invalides`, `discontinuites_pose`, `incoherences_amont_aval`, `capacite_debit` (0 occurrence sur `Assainissement_Ville` — à ajouter au filtre si elles apparaissent).

---

## Lot 7 — Seuils & grille de poids configurables par projet (~1 j/h) ✅ FAIT

Suite de la décision « choisir les seuils en expert et attaquer le code » (29/11).

- [x] **Module domaine `src/qualite_seuils.py`** : catalogue des 11 seuils détecteurs + grille de poids + fusion/surcharge (`config_effective`, `config_bare`, `catalogue`) — chaque défaut documenté avec sa justification.
- [x] **Persistance** : colonne `projects.qualite_config` (JSON nullable) — modèle + migration douce `database.py` + alembic `a3b4c5d6e7f8`.
- [x] **Moteur paramétré** : `analyser_qualite_gpkg(..., config_qualite=...)` — les 8 littéraux de seuils (longueur min, Δz NGF/terrain, pente faible, sinuosité, déconnexion max(50 m, 2×L), écart de pose) et la grille de poids sont injectés ; `rapport["config_qualite"]` expose la config effective.
- [x] **Verdict paramétré** : `/synthese` lit `verdict_conforme_min` (95) / `verdict_surveillance_min` (80) et la grille de poids depuis la config du rapport ; `config_qualite` renvoyée dans la réponse.
- [x] **Endpoints** `GET/PUT /api/v1/qualite/config` (nouveau `api/routes/qualite_config.py`) — catalogue + config effective ; PUT `engineer`, clés inconnues filtrées.
- [x] **Invalidation de cache** : empreinte SHA-1 de la config effective comparée dans les caches mémoire **et** disque (`_empreinte_config`) — un changement de seuil force le recalcul.
- [x] **Tests** : `tests/test_qualite_config.py` (7 tests — fusion, filtrage, empreinte, moteur avec/sans config).
- [x] **UI cockpit** : badge « Seuils : défauts / personnalisés » dans l'en-tête de `/qualite` ouvrant un **panneau déroulant** (`qualite_config.js`) — seuls les réglages courants sont visibles (verdict 95/80 + 4 poids), les seuils détecteurs sont repliés sous « Avancé » (dont `pente_autocurage_pct` en lecture seule, repère documentaire). Sauvegarde PUT, réinitialisation, recalcul automatique de l'audit. Bug corrigé : double-merge de la config effective (source erronée) + empreinte salée `v2` pour purger le cache obsolète.

> **Choix d'expert actés** : poids `4/3/1/0` conservés (normalisation par poids max → seul le ratio compte ; `10` n'aurait rien changé) ; verdict `95/80` conservés (seuils usuels d'audit, verrou critique/déconnexions maintenu) ; seuils détecteurs repris de la spec V2.1 — tous surchargeables sans redéploiement.

---

## Points à valider avec l'exploitant & les partenaires (MOA / Agence de l'eau)

> **État 29/11** : les seuils par défaut ont été choisis en revue experte et sont **surchargeables par projet** via `PUT /api/v1/qualite/config` — ces points deviennent des ajustements métier, plus des blocages techniques.

- [ ] **Grille de poids par défaut** (`4 / 3 / 1 / 0` acté vs `10 / 3 / 1 / 0`) et pondération éventuelle par diamètre/linéaire dans `score_criticite_troncon`.
- [ ] **Seuils du verdict SWMM** (`95 %` / `80 %` et règles de blocage sur `deconnexions_spatiales` / `champs_manquants`).
- [ ] **Seuils détecteurs terrain** : tolérance snap (`0,5 m`), déconnexion spatiale (`max(50 m, 2×L)`), écart profondeur (`3 m`), pente minimale (`0,1 %` vs `0,2 %`).
- [ ] **Gouvernance des statuts** : habilitation pour passer une anomalie en `revu` (faux positif accepté) vs `corrige`.

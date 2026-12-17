# Audit d'usage par personas — DrainPilot 5.2

- **Date** : 2026-12-11
- **Méthode** : parcours réel dans le navigateur (Playwright, Chromium) sur une instance isolée
  (`127.0.0.1:5077`, base SQLite vierge `audit_personas.db`, stockage `uploads/audit_personas`,
  Celery en mode synchrone), complété par la lecture des réponses de l'API et du code quand un
  écran posait question.
- **Données** : `tests/data/network_HAY_GAZ_HASSANIA.gpkg` (101 conduites, 126 regards, réseau réel),
  réseau témoin `demo_temoin`, modèle `.inp` exporté par le BET puis réimporté par la régie.
- **Règle suivie** : constater sans corriger en cours de route ; chaque chiffre ci-dessous a été lu
  à l'écran ou dans la réponse de l'API pendant l'audit.
- **Captures** : `captures/audit_personas/` (01 à 40).
- **Ne fait pas foi** au sens du §7 de `CLAUDE.md` : document d'audit, les décisions passent par la
  roadmap.

## 1. Synthèse

| Critère | BET | Exploitant | Verdict en une phrase |
|---|:-:|:-:|---|
| Facilité d'utilisation | 3,5/5 | 2,5/5 | Prise en main guidée pour un ingénieur, trop dense pour un exploitant. |
| Ergonomie | 3,5/5 | 3/5 | Interface soignée ; fonctions clés cachées, libellés et valeurs par défaut piégeux. |
| Utilité | 4/5 | 2,5/5 | Vraie valeur pour un diagnostic BET ; la boucle terrain → bureau ne fonctionne pas. |
| Cohérence tableau de bord ↔ rapports | 2/5 | 2/5 | Le moteur est cohérent, l'affichage ne l'est pas : 8 contradictions chiffrées. |
| Stabilité technique | 4/5 | 4/5 | 0 erreur 500 sur plus de 500 requêtes, rejets propres, calculs concurrents sans casse. |
| Stabilité fonctionnelle | 2,5/5 | 2,5/5 | Saisies perdues sans avertissement, corrections proposées mais inapplicables. |

**À traiter en priorité** (détail au §5) :

1. **P0 sécurité — fuite inter-organisations** : une organisation sans réseau reçoit le rapport
   qualité de la dernière organisation analysée, coordonnées GPS des anomalies comprises.
2. **Contrôle d'accès inversé** : un observateur ou un agent de terrain peut lancer des simulations,
   mais un agent de terrain ne peut **ni** déclarer un incident, **ni** saisir une inspection, **ni**
   synchroniser le mobile.
3. **Verdicts plus affirmatifs que les données** : « Insuffisance hydraulique avérée », « modèle
   SAIN » et un budget de 72,89 M DA sont produits sur une altimétrie entièrement synthétique
   (pente uniforme de 1 %).

**Ce qui fonctionne et doit être conservé** : l'enchaînement import → audit proposé → simulation ;
la carte des saturations après calcul ; le profil en long avec le badge « Altimétrie : synthétique » ;
le rapport PDF de 19 pages avec annexes honnêtes ; l'export `.inp`/`.rpt` rejouable dans EPA SWMM ;
le bouton « Simuler (paramètres par défaut) » de l'historique du bassin.

## 2. Parcours A — Ingénieur de BET (offre `bet`, rôle `owner`)

| Étape | Durée mesurée | Constat |
|---|---|---|
| Accueil → inscription BET → code e-mail → cockpit | < 1 min | Fluide. Le catalogue s'ouvre directement après l'activation. |
| Import du GPKG | ~2 s | Réseau affiché ; un seul clic sur « Parcourir » a envoyé **deux** requêtes `POST /network/upload`. |
| Audit qualité proposé automatiquement | ~4 s | Bonne idée ; l'écran est clair (file d'inspection, raccourcis J/K, constat en langage métier). |
| Dérogation sur un regard isolé | 1 clic | « Dérogation active », mais perdue au rechargement (§5, F-07). |
| Correction des cotes de C_14 | — | Échec : « Aucun attribut reconnu correspondant aux colonnes de la couche » (F-08). |
| Dérogation « pente conforme » sur C_14 | 1 clic | Persistée (statut `revu`), mais sans aucun champ de justification. |
| Simulation T = 10 ans, station ANRH Chlef | ~25 s | Chronomètre et bouton d'annulation : bonne expérience d'attente. |
| Carte des résultats | immédiat | Point fort : on voit en un coup d'œil où le réseau sature. |
| Profil en long | — | Utile et honnête, mais inutilisable tant que la couche « Regards » est éteinte (F-12). |
| Rapport PDF | 14 s | 19 pages, présentation professionnelle, traçabilité complète. |
| Export `.inp` / `.rpt` | immédiat | 213 Ko / 72 Ko, SWMM 5.2.4 : calcul rejouable et opposable. |

## 3. Parcours B — Régie d'exploitation (offre `exploitation`, modules A + B)

| Étape | Constat |
|---|---|
| Inscription avec 2 modules sur 3 | Total affiché juste (450 000 DZD/an) ; le choix des modules n'est pas enregistré (F-05). |
| Cloisonnement vis-à-vis du BET | Simulation, job, projet, `.inp` et PDF du BET → 404 ✅ ; **rapport qualité → 200 ❌** (F-01). |
| Chargement du « Quartier Témoin » | ~10 s ; simulation possible alors que le module C (SWMM) n'est pas souscrit. |
| Simulation sur le réseau témoin | Verdict « CONFORME » malgré une vitesse maximale de 9,47 m/s signalée « Excessif » (F-15). |
| Gestion de l'équipe | Aucun écran ; l'API existe (`/organization/collaborators`) mais n'est jamais appelée par l'interface. |
| Collaborateurs ajoutés par l'API | Mot de passe par défaut codé en dur ; compte du BET rattaché sans son accord (F-03, F-04). |
| Agent de terrain | 403 sur incidents, inspections et `/sync/push` ; 202 sur `/simulations/run` (F-02). |
| Observateur (`viewer`) | 202 sur `/simulations/run` (F-02). |
| Import du `.inp` livré par le BET | OK en 9 s, mais résultats différents de ceux du BET (F-11). |
| Fichiers piégés (GPKG texte, `.inp` vide) | Rejet propre (400), projet actif intact ; diagnostics erronés (« projection non détectée »). |
| Deux simulations simultanées | Les deux aboutissent (15 s) ; aucune déduplication, d'où des doublons dans l'historique. |

## 4. Cohérence des chiffres (même calcul, écrans différents)

| # | Grandeur | Écran 1 | Écran 2 | Cause établie |
|---|---|---|---|---|
| C1 | Surface du bassin OUT_55 | Cockpit et sélecteur : **20,72 ha** | Simulation, PDF : **31,01 ha** | L'interface affiche la surface Voronoï sans le tampon de 35 m utilisé par le calcul. |
| C2 | « Regards en charge » | Bandeau de résultats : **51** | API : `surcharged_nodes_count` = **61** | Le bandeau affiche le nombre de regards **débordants** sous le libellé « en charge ». |
| C3 | Regards en débordement | 51 | 8 des 15 regards détaillés ont un volume débordé de **0 m³** | Le décompte ne filtre pas les débordements nuls. |
| C4 | Verdict qualité | « **CONFORME** », score 99,6 | 25 regards sur 126 (20 %) isolés, classés « Majeure » | Les orphelins (`/network/orphelins`) n'entrent ni dans le score ni dans le verdict. |
| C5 | Anomalies actives | Ouvert depuis le cockpit : **25** | Ouvert directement (`/qualite`) : **1** | Deux sources différentes selon le chemin d'accès. |
| C6 | Pointe à l'exutoire, tampon 35 m | Tableau de bord : **2,743 m³/s** | Sensibilité « 35 m actif » et OAT (PDF tableau 3) : **1,832 m³/s** | La sensibilité est calculée sans le raccordement virtuel coché par défaut (sur le réseau témoin sans raccordement, les deux valeurs coïncident : 1,685). |
| C7 | Altimétrie | Qualité : complétude 100 %, pente C_14 « **certifiée NGF mesurée** » | Simulation : « le réseau ne dispose pas d'altimétrie SIG exploitable », pente uniforme de 1 % | Le contrôle qualité et le moteur ne lisent pas la même information altimétrique. |
| C8 | Même modèle, même pluie | BET (GPKG) : **2,743 m³/s**, 51 débordants, 61 en charge | Régie (`.inp` du BET) : **5,582 m³/s**, 49 débordants, 57 en charge | L'aller-retour `.inp` transforme le raccordement virtuel en ouvrage réel ; 5,582 dépasse i·A ≈ 5,19 m³/s (le contrôle interne le signale « SUR-EVALUE » mais la fiabilité reste « SAIN »). |

Le moteur SWMM n'est pas en cause : avec la surface réellement simulée (31,01 ha), le bilan se
referme (41,9 mm, soit 12 990 m³ de pluie, pour 8 710 m³ ruisselés et 4 010 m³ infiltrés ;
erreurs de continuité de −0,05 % et −0,33 %). Les écarts viennent des **libellés**, des **sources
multiples** et des **hypothèses ajoutées par défaut**.

## 5. Constats détaillés

### P0 — Sécurité

- **F-01 — Fuite inter-organisations du rapport qualité.** `_assurer_rapport`
  ([api/routes/qualite.py:308-310](../api/routes/qualite.py#L308-L310)) renvoie le cache global
  `_cache_qualite["rapport"]` quand l'organisation n'a pas de GPKG actif. Reproduit : l'organisation
  « Régie », sans réseau, a reçu en 200 les réponses de `/qualite/synthese`, `/qualite/resume`,
  `/qualite/scores-bassins` et `/qualite/anomalies.geojson` (avec les coordonnées GPS de
  l'anomalie C_14) du réseau `network_HAY_GAZ_HASSANIA` du BET. Contredit l'invariant
  « stealth 404 » du §5 de `CLAUDE.md`.

### P1 — Sécurité, droits et offres

- **F-02 — Contrôle d'accès inversé.** `/simulations/run` ne demande que l'authentification
  ([api/routes/simulations_run.py:77-82](../api/routes/simulations_run.py#L77-L82)) : `viewer` et
  `field_operator` → 202. À l'inverse, `POST /terrain/incidents`, `POST /terrain/inspections` et
  `POST /sync/push` exigent `engineer` : `field_operator` → 403. L'agent de terrain ne peut pas
  faire son métier.
- **F-03 — Mot de passe par défaut codé en dur** (`SwmmPass2026!`) attribué à tout collaborateur
  ajouté sans mot de passe temporaire, sans changement imposé à la première connexion (vérifié :
  connexion réussie).
- **F-04 — Rattachement sans consentement** : `POST /organization/collaborators` avec l'e-mail d'un
  utilisateur d'une autre organisation l'ajoute directement (201), sans invitation à accepter.
- **F-05 — Modules souscrits non appliqués** : inscription avec A + B ; `/auth/me` renvoie
  `has_mnt_analysis: true` et la simulation SWMM est accessible.
- **F-06 — Chemins absolus du serveur exposés** : `/network/datasets` (`D:\IA Water Data
  Analysis\...\Assainissement_Ville.gpkg`) et la réponse de `/network/upload` (`inp_path`, `gpkg_path`).

### P1 — Fiabilité des décisions

- **F-07 — Dérogation perdue sans avertissement** : pour un regard isolé, le statut est « appliqué
  localement à la session courante uniquement »
  ([static/js/qualite/qualite_file_fiche.js:509-511](../static/js/qualite/qualite_file_fiche.js#L509-L511)),
  alors que l'écran affiche « Dérogation active ».
- **F-08 — Correction proposée mais inapplicable** : « Ajuster les profondeurs de fil d'eau » sur
  C_14 → `PATCH /qualite/conduites/C_14` 400 « Aucun attribut reconnu correspondant aux colonnes de
  la couche ». Valeurs actuelles non pré-remplies, erreur affichée par `alert()` natif, justification
  saisie perdue.
- **F-09 — Altimétrie synthétique jugée « info »** : le garde-fou classe `ALTIMETRIE_SYNTHETIQUE` en
  sévérité `info` et conclut « SAIN ». Le PDF titre « Insuffisance hydraulique avérée » et chiffre
  72,89 M DA, alors que ses propres annexes déclarent les résultats « conditionnels à la pente
  adoptée ».
- **F-10 — Raccordement virtuel coché par défaut** : dans la fenêtre de simulation, l'ouvrage
  spécial détecté à 7,1 m est coché d'office ; une hypothèse de modélisation entre dans le calcul
  sans décision de l'ingénieur (origine de C6 et C8). Coût affiché « 318 198,00 DA », une précision
  au centime trompeuse pour une estimation.
- **F-11 — Aller-retour `.inp` non reproductible** (C8) et préfixe d'exutoire cumulatif
  (`OUT_55` → `OUT_OUT_55` → `OUT_OUT_OUT_55`).
- **F-15 — Verdict qui ignore les vitesses** : « CONFORME — aucun débordement » avec Vmax = 9,47 m/s
  sur le réseau témoin ; l'agent conclut « dimensionnement adapté ».
- **F-16 — « Maître d'ouvrage : BET Hydro Conseil Chlef »** en page de garde du PDF : le BET est
  l'auteur, pas le maître d'ouvrage ; aucun champ ne permet de saisir le client.
- **F-17 — Prescription discutable** : « surélévation de tampons sur 51 regards » pour supprimer les
  inondations (déplace le problème) ; à faire relire par `relecteur-hydraulique`.

### P2 — Ergonomie et interface

- **F-12 — Profil en long** : la consigne « cliquez sur le regard amont / aval » est placée dans
  `#panel-profil-long`, encore masqué (`display: none`), donc jamais visible ; la sélection aval
  ne fonctionne que si la couche « Regards de visite » est allumée, sans que rien ne le dise.
- **F-13 — Double envoi à l'import** : un clic sur « Parcourir » (GPKG) a ouvert deux fois le
  sélecteur de fichier et envoyé deux `POST /network/upload`.
- **F-14 — Couches « Conduites » et « Regards » éteintes par défaut** : on voit les sous-bassins
  sans le réseau.
- **F-18 — Aucun écran de gestion d'équipe**, alors que la page d'accueil promet une « gestion
  granulaire des collaborateurs ».
- **F-19 — Dérogations sans justification** : `#statut-comment` n'existe pas dans la page, le
  commentaire envoyé est toujours vide.
- **F-20 — Fiche de regard vide** à sa réouverture (« Mise en charge : », « Volume total inondé : »
  sans valeur).
- **F-21 — Fenêtre de simulation** : une quinzaine de blocs d'options ; pas de mode simple pour un
  exploitant (le bouton « Simuler (paramètres par défaut) » existe mais seulement dans l'historique
  du bassin).
- **F-22 — Libellés internes visibles par le client** : carte « Métropole Chlef — SUPERADMIN /
  Restreint » dans le catalogue ; « Agents IA » pour des règles déterministes ; projet « 0
  canalisation • 0 regard » dans « reprendre vos travaux » (`pipes_count: 0`).
- **F-23 — Messages d'import** : fichier texte diagnostiqué « GeoPackage sans projection », `.inp`
  vide « projection indéterminée » puis « GeoPackage invalide ».
- **F-24 — Divers** : « Recalculer l'audit » sans changement de date ni retour visible ;
  `email_verified: false` après validation du code ; slug d'organisation accentué
  (`régie-assainissement-chlef-test`) ; requêtes répétées (`ouvrages-proches` ×4,
  `simulations/latest` ×3) ; `404 /qualite/resume` toujours présent au chargement (déjà relevé le
  2026-12-06) ; sens de pose « ? → ? » sur la fiche C_14 ; « Regards en charge : 0 (Aucun) » affiché en rouge.

### Hors produit (environnement de test)

- `run_api.py` tue tout processus qui écoute sur le port cible (`kill_process_on_port`). Pendant
  l'audit, deux sessions sur la même machine se sont arrêtées mutuellement leur serveur sur le
  port 5003 (jeton JWT invalidé, 401 puis retour à `/login`). Pas un défaut de DrainPilot, mais un
  risque en poste partagé ; l'audit a été poursuivi sur `uvicorn` direct, port 5077.

## 6. Utilité métier

**Pour un BET** — l'outil tient sa promesse sur un réseau existant : en moins de 5 minutes on passe
d'un GPKG à une carte de saturation, un profil en long et un rapport de 19 pages traçable (empreintes
SHA-256 du `.inp` et du GPKG, version du moteur). L'export `.inp`/`.rpt` le rend opposable. Ce qui
manque pour qu'un BET signe le rapport : la maîtrise des hypothèses ajoutées par défaut (F-10), un
niveau de confiance qui suit la qualité de l'altimétrie (F-09), des corrections de données qui
s'enregistrent réellement (F-07, F-08), le bon maître d'ouvrage (F-16).

**Pour un exploitant** — la carte des résultats répond bien à la question « où le réseau
sature-t-il ? ». En revanche, la question « où envoyer les équipes demain ? » reste sans réponse :
pas de liste priorisée d'interventions hors alerte BMS, pas de gestion d'équipe, et surtout aucun
signalement terrain possible pour le rôle prévu à cet effet (F-02). Aujourd'hui, DrainPilot est un
outil d'**ingénieur** qu'un exploitant peut consulter, pas encore un outil de **pilotage
d'exploitation**.

## 7. Suites proposées

Lignes ajoutées au backlog (§8 de [TODO_ROADMAP_V2.md](TODO_ROADMAP_V2.md)). Ordre suggéré :
F-01, puis F-02 à F-06 (sécurité et offres), puis F-09, F-10 et la série C1-C8 (une seule source par
chiffre affiché), puis F-07, F-08 et F-12.

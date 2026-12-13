# Audit & Test Exhaustif — DrainPilot 5.2

- **Date d'exécution** : 2026-12-06
- **Serveur cible** : `http://127.0.0.1:5002` (`API_RELOAD=false`, SQLite local de repli)
- **Outils utilisés** : Sondage HTTP direct (Python `urllib`, hors proxy), Playwright `1.60.0` (Chromium headless), analyse statique AST + `node --check`

## 1. Synthèse Globale

| Périmètre | Volume testé | Résultat clé | Latence / Durée |
| :--- | :--- | :--- | :--- |
| **Endpoints Backend (API + Pages + WS)** | 196 routes (46 fichiers) | 2× HTTP `500`, 83× `200`, 1× `204`, 49× `404` (ressource absente), 35× `422` (validation), 17× ignorés (DELETE/Auth/WS) | Moyenne : **179.7 ms** / Max : **8136.7 ms** |
| **Pages Frontend (Playwright)** | 10 vues | 10/10 HTTP `200`, **0** `pageerror`, erreurs console sur `/qualite` (404 `orphelins`) et `/docs` (CSP favicon) | 2 633 ms – 5 528 ms |
| **Cockpit `/map` (Playwright interactif)** | 13 actions | Chargement `epa_example1` OK, 2 erreurs console/HTTP (`404 qualite/resume`, `409 simulations/latest`) | Chargement : 2 699 ms / Menus : ~350 ms |
| **Suite E2E existante (`e2e/*.spec.ts`)** | 9 tests | **1** passé (`map-smoke.spec.ts`), **8** échoués (7× timeout `networkidle` sur `/cockpit`, 1× `#detect-cluster-btn` absent) | 5,1 s (passé) / 1,5–4,0 min (timeouts) |
| **Intégrité JS & Templates** | 70 JS / 31 HTML | **0** erreur syntaxe (`node --check`), **0** JS orphelin, **0** template orphelin | — |
| **Code mort & dette** | — | **27** endpoints non référencés (front + tests), **10** fichiers > 600 lignes | — |

## 2. Erreurs & Bugs à Corriger (Priorisés)

### P0 — Erreurs HTTP 500 (Backend)
1. **`GET /api/v1/qualite/diagnostic` → HTTP `500` (14,5 ms)**
   - **Fichier** : [`api/routes/qualite.py#L245-L247`](../api/routes/qualite.py#L245-L247) (`diagnostic_tunnel`)
   - **Erreur observée** : `{"detail":"_get_graph() got an unexpected keyword argument 'org_id'"}`
   - **Cause** : Appel à `_get_graph(db, org_id=ctx.org_id)` alors que la signature actuelle attend le chemin GPKG (cf. `api/routes/qualite_scores.py:329` : `_get_graph(str(gpkg_path))`).
2. **`POST /api/v1/corrections/automatique` → HTTP `500` (3 396,0 ms)**
   - **Fichier** : [`api/routes/corrections.py#L154-L157`](../api/routes/corrections.py#L154-L157) (`correction_automatique`)
   - **Cause** : Expression `(Canalisation.id_amont is None) | (Canalisation.id_amont == "")` — en Python `is None` retourne un booléen `False`, provoquant `TypeError` avec l'opérateur `|` sur une expression SQLAlchemy. Remplacer par `Canalisation.id_amont.is_(None)`.

### P1 — Erreurs Console / Réseau Frontend & E2E
1. **Page `/qualite` : `GET /api/v1/network/orphelins` → HTTP `404` + erreur console**
   - **Fichier** : [`static/js/qualite/qualite_etat_carte.js#L204`](../static/js/qualite/qualite_etat_carte.js#L204)
   - **Impact** : Lorsqu'aucun réseau GPKG n'est actif pour l'organisation, l'endpoint renvoie `404`, générant une erreur console `Failed to load resource`.
2. **Cockpit `/map` : `GET /api/v1/qualite/resume` (`404`) et `GET /api/v1/simulations/latest` (`409`)**
   - **Impact** : Au chargement du dataset `epa_example1`, ces deux appels produisent 2 erreurs console (`404` et `409 Conflict`).
3. **Page `/docs` (Swagger UI) : violation CSP sur `https://fastapi.tiangolo.com/img/favicon.png`**
   - **Impact** : Erreur console CSP `img-src` sur `/docs`.
4. **Suite E2E `e2e/*.spec.ts` : 8/9 tests en échec**
   - 7 tests (`test-basin-fragmentation`, `test-drainpilot-conduites`, `test-phase1`, `test-phase2`, `test-phase3`, `test-pluviometrie-chlef`, `test-zoom-e2e`) expirent sur `page.goto('http://localhost:5002/cockpit', { waitUntil: 'networkidle' })`.
   - `e2e/map-detect-basins.spec.ts:7` échoue en timeout sur `#detect-cluster-btn` (sélecteur introuvable ou bloqué par `#modal-project`).

## 3. Optimisations de Performance

### Endpoints lents (> 500 ms)
| Méthode | Endpoint | Statut | Latence (ms) | Fichier source |
| :--- | :--- | :---: | :---: | :--- |
| `GET` | `/ready` | `200` | **8136.7** | `api/main.py:572` |
| `GET` | `/metrics` | `200` | **4292.2** | `api/main.py:636` |
| `GET` | `/api/v1/corrections/profile/{fid}` | `404` | **3805.1** | `api/routes/corrections_suggestions.py:353` |
| `POST` | `/api/v1/corrections/automatique` | `500` | **3396.0** | `api/routes/corrections.py:147` |
| `POST` | `/api/v1/corrections/manuel/{fid}` | `404` | **1088.3** | `api/routes/corrections.py:108` |
| `GET` | `/api/v1/qualite/analyse` | `200` | **968.5** | `api/routes/qualite.py:163` |
| `POST` | `/api/v1/projets/{project_id}/extraction-pochoir` | `422` | **565.9** | `api/routes/extractions.py:36` |
| `GET` | `/api/v1/simulations/bassin/{cluster_id}` | `200` | **556.4** | `api/routes/simulations_bassin.py:64` |

### Optimisations Frontend identifiées
- **Appels dupliqués au chargement de `/map`** (observés dans `logs/api_server.log`) : `GET /api/v1/network/datasets` et `GET /api/v1/auth/me` sont déclenchés **2 fois simultanément** à l'initialisation.
- **`GET /ready` (8 136,7 ms) et `GET /metrics` (4 292,2 ms)** : latence critique pour des sondes de supervision ; mettre en cache ou alléger les vérifications synchrones.

## 4. Code Mort, Routes Non Référencées & Dette Technique

### Endpoints non référencés dans le Frontend ni dans les Tests (`27` routes)
| Méthode | Endpoint | Fichier | Fonction |
| :--- | :--- | :--- | :--- |
| `GET` | `/favicon.ico` | `api/main.py` | `favicon` |
| `GET` | `/tarifs` | `api/main.py` | `page_pricing` |
| `GET` | `/api/info` | `api/main.py` | `get_api_info` |
| `GET` | `/tunnel` | `api/main.py` | `page_tunnel` |
| `GET` | `/api/v1/admin/orders` | `api/routes/admin.py` | `list_all_orders` |
| `POST` | `/api/v1/admin/orders/{order_id}/approve` | `api/routes/admin.py` | `approve_order_endpoint` |
| `POST` | `/api/v1/admin/orders/{order_id}/reject` | `api/routes/admin.py` | `reject_order_endpoint` |
| `POST` | `/api/v1/admin/licenses/revoke` | `api/routes/admin.py` | `revoke_license_endpoint` |
| `GET` | `/api/v1/admin/organizations` | `api/routes/admin.py` | `list_all_organizations` |
| `POST` | `/api/v1/admin/organizations/{org_id}/extend-trial` | `api/routes/admin.py` | `extend_trial_period` |
| `GET` | `/api/v1/auth/me/export` | `api/routes/auth_profile.py` | `export_personal_data` |
| `GET` | `/api/v1/auth/api-keys` | `api/routes/auth_profile.py` | `list_api_keys` |
| `POST` | `/api/v1/auth/api-keys` | `api/routes/auth_profile.py` | `create_new_api_key` |
| `DELETE` | `/api/v1/auth/api-keys/{key_id}` | `api/routes/auth_profile.py` | `revoke_api_key` |
| `WEBSOCKET` | `/api/v1/jobs/ws/{job_id}` | `api/routes/jobs.py` | `websocket_job_progress` |
| `GET` | `/api/v1/license/status` | `api/routes/licensing.py` | `get_license_status` |
| `GET` | `/api/v1/license/orders` | `api/routes/licensing.py` | `list_organization_orders` |
| `POST` | `/api/v1/license/order` | `api/routes/licensing.py` | `create_purchase_order` |
| `POST` | `/api/v1/license/activate` | `api/routes/licensing.py` | `activate_license` |
| `POST` | `/api/v1/network/load-master` | `api/routes/network_datasets.py` | `load_master_network` |
| `GET` | `/api/v1/organization/collaborators` | `api/routes/organization.py` | `list_collaborators` |
| `POST` | `/api/v1/organization/collaborators` | `api/routes/organization.py` | `add_collaborator` |
| `DELETE` | `/api/v1/organization/collaborators/{user_id}` | `api/routes/organization.py` | `remove_collaborator` |
| `POST` | `/api/v1/qualite/anomalies/statut` | `api/routes/qualite.py` | `definir_statut_anomalie` |
| `GET` | `/api/v1/simulations/cluster/{cluster_id}` | `api/routes/simulations_consultation.py` | `list_cluster_simulations` |
| `GET` | `/api/v1/simulations/reconciliation` | `api/routes/simulations_exports.py` | `get_simulation_reconciliation` |
| `GET` | `/api/v1/simulations/ouvrages-proches` | `api/routes/simulations_scenarios.py` | `get_simulation_ouvrages_proches` |

### Fichiers dépassant la limite de 600 lignes (`docs/CONVENTIONS_CODE.md`)
| Fichier | Lignes |
| :--- | :---: |
| `static/js/app/common.js` | **846** |
| `api/routes/network_geo.py` | **831** |
| `api/main.py` | **747** |
| `api/routes/qualite_scores.py` | **707** |
| `api/routes/network.py` | **696** |
| `static/js/app/bassins_selection_affichage.js` | **674** |
| `api/routes/qualite.py` | **667** |
| `api/services/simulation_execution_service.py` | **637** |
| `static/js/app/resultats_statistiques_remplir.js` | **618** |
| `static/js/app/carte_reseau.js` | **606** |

### Fichiers temporaires / résiduels détectés à la racine
- `_tmp_import_inp_test.inp`, `_tmp_local_test.inp`, `_t_dwf_const.*`, `_t_dwf_hebdo.*`, `_t_dwf_jour.*`, `_t_dwf_multi.*`, `nul`, `server.log`, `server_restart.log` (à nettoyer ou déplacer dans `tests/data/` / `.gitignore`).

## 5. Détail des Tests Frontend (Playwright)

### 5.1 Pages HTML
| Page | URL | HTTP | Durée (ms) | Err Console | Err Page | Err Réseau | Observation |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| Landing (/) | `/` | `200` | 5528 | 0 | 0 | 0 | OK |
| Login (/login) | `/login` | `200` | 3141 | 0 | 0 | 0 | OK |
| Register (/register) | `/register` | `200` | 3096 | 0 | 0 | 0 | OK |
| Tarifs (/tarifs) | `/tarifs` | `200` | 2712 | 0 | 0 | 0 | OK |
| Cockpit (/map) | `/map` | `200` | 3114 | 0 | 0 | 0 | OK |
| Cockpit alias (/cockpit) | `/cockpit` | `200` | 3299 | 0 | 0 | 0 | OK |
| Qualité (/qualite) | `/qualite` | `200` | 3060 | 1 | 0 | 1 | 404 GET http://127.0.0.1:5002/api/v1/network/orphelins |
| Aide (/aide) | `/aide` | `200` | 2633 | 0 | 0 | 0 | OK |
| Tunnel (/tunnel) | `/tunnel` | `200` | 2638 | 0 | 0 | 0 | OK |
| OpenAPI Docs (/docs) | `/docs` | `200` | 3077 | 1 | 0 | 0 | Loading the image 'https://fastapi.tiangolo.com/img/favicon.png' violates the following Co |

### 5.2 Interactions Cockpit (`/map` avec `epa_example1`)
| Action testée | Durée (ms) | Résultat | Détail |
| :--- | :---: | :---: | :--- |
| Load /map | 2699 | **OK** |  |
| Load demo dataset from #modal-project | 2577 | **OK** |  |
| Click #btn-project-state (Drainage de Site) | 2523 | **ECHEC** | locator.click: Timeout 2500ms exceeded. Call log: [2m  - waiting for locator('#btn-projec |
| Click #btn-actions-menu (Actions) | 346 | **OK** |  |
| Click #btn-resources-menu (Aide) | 366 | **OK** |  |
| Click #btn-user-profile-menu (P
PW Deep) | 370 | **OK** |  |
| Click #btn-sidebar-edge () | 372 | **OK** |  |
| Click #btn-collapse-toolbar () | 347 | **OK** |  |
| Click #btn-centre-carte () | 2504 | **ECHEC** | locator.click: Timeout 2500ms exceeded. Call log: [2m  - waiting for locator('#btn-centre |
| Click #btn-recherche-ouvrage () | 2510 | **ECHEC** | locator.click: Timeout 2500ms exceeded. Call log: [2m  - waiting for locator('#btn-recher |
| Click #btn-pochoir () | 2507 | **ECHEC** | locator.click: Timeout 2500ms exceeded. Call log: [2m  - waiting for locator('#btn-pochoi |
| Click #btn-plus-outils () | 2507 | **ECHEC** | locator.click: Timeout 2500ms exceeded. Call log: [2m  - waiting for locator('#btn-plus-o |
| Keyboard Ctrl+K (Search Palette) | 369 | **ECHEC** |  |

### 5.3 Parcours Réel Navigateur Visible — Jeu de données `Quartier Témoin` (`demo_temoin`) & Simulation SWMM 5.2

Test réalisé en direct dans le navigateur visible (`1440×900`, compte `BET Test Hydraulics [DEMO]`, 0 erreur console JS) :

| Étape / Fonctionnalité testée | Endpoint / Élément | Statut & Durée | Résultat réel observé à l'écran | Anomalies / Défauts UI relevés |
| :--- | :--- | :---: | :--- | :--- |
| Catalogue : **Métropole Chlef** (`ville_complete`) | `POST /api/v1/network/load-dataset/ville_complete` | `403` | Refus attendu pour un rôle non-SuperAdmin (`"Seul un SuperAdmin peut charger le réseau réel complet de la ville."`) | — |
| Catalogue : **Quartier Témoin** (`demo_temoin`) | `POST /api/v1/network/load-dataset/demo_temoin` | `200` (**857 ms**) | `58` conduites, `59` regards, `1` BV (`HAY- NASR Zone 03`, `15,08 ha`), `59` sous-bassins Voronoï, `0` orphelin | Incohérence mineure d'affichage surface (`15,08 ha` carte vs `12,46 ha` menu simulation) |
| **Simulation SWMM 5.2** (DYNWAVE `5 s`, Horton, ANRH Chlef `T = 10 ans`, `4 h`) | `POST /api/v1/simulations/run` → `GET /api/v1/simulations/{id}/resultat` | `202` → `200` (~30 s incl. Voronoï & OAT) | Verdict `CONFORME — AUCUN DÉBORDEMENT` · Continuité `-0,01 %` · `Qmax = 1,685 m³/s` (`Tp = 01:15`) · `Vmax = 9,47 m/s` (`Excessif > 4.0 m/s`) · `Vruiss = 4 250 m³` · `Ceff = 0,67` · `0 %` surcharge · Cohérence `✅` (`Ratio: 1`) | — |
| **Coloration carte `Q/Qmax`** & popup conduite (`C_4`) | Couches résultats Leaflet | **OK** | Légende `SWMM 5.2 — HAY- NASR Zone 03`, popup `Q/Qmax 79 %`, `H/D 63 %`, `0,090 m³/s`, `1,91 m/s`, `DN 300 mm` | — |
| **Time Slider** (`240` pas de temps `00:00`–`03:59`) | `GET /api/v1/simulations/timeseries` (`#btn-time-slider`) | `200` (**OK**) | À `T = 01h 15m` : `Exutoire : 1,685 m³/s`, `Tronçons en charge : 1`, `Regards débordants : 0` | **Bug UI** : le badge `"CHARGEMENT..."` reste affiché après chargement ; bouton `×` masqué par `#main-edit-toolbar` |
| **Hyétogramme / Hydrogramme** | `#btn-hyeto-hydro` | **OK** | `Imax = 60,2 mm/h (01:00)`, `Qmax = 1,685 m³/s (01:15)`, `Δt = 15 min`, `Vpluie = 6 317 m³`, `Ceff = 67 %` | — |
| **Profil en long** | `#btn-profil-long` | **À CORRIGER** | Bouton présent dans `#btn-plus-outils`, mais le clic direct n'ouvre pas de panneau/modale visible | Action non déclenchée ou nécessitant une sélection préalable non guidée |
| **Historique des simulations** | `GET /api/v1/simulations/bassin/3479/historique` | `200` (**OK**) | `#1 SWMM_Quartier Témoin...` (`Pic : 1,685 m³/s`, `terminée`) | — |
| **Audit Qualité** (`/qualite`, bouton *"Recalculer l'audit"*) | `GET /api/v1/qualite/synthese?force_refresh=true`, `anomalies.geojson`, `scores-bassins` | `200` (**1 279 ms**) | Verdict `CONFORME` · Topologie `100%` · `1` anomalie active (`MAJEURE — Ouvrage isolé` sur `REJ-DEMO-01`, `a_traiter`) | **Bugs UI** : sous-libellé KPI affiche encore `Total: 0 • À traiter: 0` ; chevauchement boutons `"Centrer sélection Z"` / `"Légende Sévérité"` |

## 6. Listing Exhaustif des 196 Endpoints API & Routes

| # | Méthode | Route complète | Fichier & Ligne | Fonction | Statut | Latence (ms) | Résultat / Observation |
| :---: | :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| 1 | `GET` | `/` | `api/main.py:418` | `read_root` | `200` | 40.1 | <!-- ================================================================================ Projet : Drain |
| 2 | `GET` | `/login` | `api/main.py:453` | `page_login` | `200` | 33.3 | <!-- ================================================================================ Projet : Drain |
| 3 | `GET` | `/register` | `api/main.py:465` | `page_register` | `200` | 37.2 | <!-- ================================================================================ Projet : Drain |
| 4 | `GET` | `/logout` | `api/main.py:477` | `page_logout` | `200` | 22.4 | <!-- ================================================================================ Projet : Drain |
| 5 | `GET` | `/favicon.ico` | `api/main.py:486` | `favicon` | `204` | 14.4 |  |
| 6 | `GET` | `/pricing` | `api/main.py:492` | `page_pricing` | `200` | 46.9 | <!-- ================================================================================ Projet : Drain |
| 7 | `GET` | `/tarifs` | `api/main.py:492` | `page_pricing` | `200` | 5.4 | <!-- ================================================================================ Projet : Drain |
| 8 | `GET` | `/cockpit` | `api/main.py:506` | `get_cockpit` | `200` | 19.1 | <!-- ================================================================================ Projet : Drain |
| 9 | `GET` | `/map` | `api/main.py:506` | `get_cockpit` | `200` | 16.4 | <!-- ================================================================================ Projet : Drain |
| 10 | `GET` | `/api/info` | `api/main.py:525` | `get_api_info` | `200` | 12.5 | {"application":"SWMM Platform POC","version":"0.1.0","status":"running","documentation":"/docs","end |
| 11 | `GET` | `/health` | `api/main.py:549` | `health_check` | `200` | 16.9 | {"status":"healthy","database":"connected","graph_cache":"ready","api":"ok"} |
| 12 | `GET` | `/ready` | `api/main.py:572` | `ready_check` | `200` | 8136.7 | {"status":"degraded","checks":{"database":{"status":"ok"},"redis":{"status":"error","detail":"client |
| 13 | `GET` | `/metrics` | `api/main.py:636` | `metrics_endpoint` | `200` | 4292.2 | # HELP drainpilot_http_requests_total Requêtes HTTP par méthode, route et code de statut. # TYPE dra |
| 14 | `GET` | `/qualite` | `api/main.py:656` | `page_qualite` | `200` | 60.3 | <!-- ================================================================================ Projet : Drain |
| 15 | `GET` | `/carte` | `api/main.py:673` | `page_carte` | `200` | 27.2 | <!-- ================================================================================ Projet : Drain |
| 16 | `GET` | `/tunnel` | `api/main.py:685` | `page_tunnel` | `200` | 33.6 | <!-- ================================================================================ Projet : Drain |
| 17 | `GET` | `/api/v1/admin/orders` | `api/routes/admin.py:94` | `list_all_orders` | `404` | 19.1 | {"detail":"Ressource non trouvée."} |
| 18 | `POST` | `/api/v1/admin/orders/{order_id}/approve` | `api/routes/admin.py:131` | `approve_order_endpoint` | `SKIPPED_AUTH_ADMIN` | 0 | Skipped destructive/admin mutation |
| 19 | `POST` | `/api/v1/admin/orders/{order_id}/reject` | `api/routes/admin.py:176` | `reject_order_endpoint` | `SKIPPED_AUTH_ADMIN` | 0 | Skipped destructive/admin mutation |
| 20 | `POST` | `/api/v1/admin/licenses/revoke` | `api/routes/admin.py:217` | `revoke_license_endpoint` | `SKIPPED_AUTH_ADMIN` | 0 | Skipped destructive/admin mutation |
| 21 | `GET` | `/api/v1/admin/organizations` | `api/routes/admin.py:247` | `list_all_organizations` | `404` | 15.2 | {"detail":"Ressource non trouvée."} |
| 22 | `POST` | `/api/v1/admin/organizations/{org_id}/extend-trial` | `api/routes/admin.py:275` | `extend_trial_period` | `SKIPPED_AUTH_ADMIN` | 0 | Skipped destructive/admin mutation |
| 23 | `GET` | `/aide` | `api/routes/aide.py:54` | `page_aide` | `200` | 28.8 | <!DOCTYPE html> <html lang="fr"> <head>     <meta charset="UTF-8">     <meta name="viewport" content |
| 24 | `GET` | `/aide/docs` | `api/routes/aide.py:72` | `aide_docs_index` | `200` | 476.6 | {"documents":[{"id":"01_PRODUIT_CADRAGE_ET_TARIFICATION.md","titre":"01 — Produit, Cadrage & Tarific |
| 25 | `GET` | `/aide/doc/{doc_path:path}` | `api/routes/aide.py:83` | `aide_doc_render` | `404` | 181.2 | {"detail":"Ressource introuvable"} |
| 26 | `GET` | `/api/v1/apports/profils` | `api/routes/apports_read.py:44` | `lister_profils_dwf` | `200` | 16.8 | [{"key":"constant","nom":"Débit constant","description":"Apport uniforme : facteur 1.0 à chaque pas  |
| 27 | `GET` | `/api/v1/apports` | `api/routes/apports_read.py:55` | `lister_apports` | `200` | 17.4 | [] |
| 28 | `GET` | `/api/v1/apports/noeuds` | `api/routes/apports_read.py:108` | `lister_noeuds_disponibles` | `422` | 10.5 | {"detail":"Réseau GeoPackage indisponible pour ce projet : la validation des nœuds est impossible."} |
| 29 | `GET` | `/api/v1/apports/a-reconcilier` | `api/routes/apports_read.py:176` | `lister_apports_a_reconcilier` | `200` | 17.3 | {"project_id":"e1701bce-3b46-4cf4-8e0c-ebcdb03bdf11","apports":[],"incompatibles":[],"count":0,"rese |
| 30 | `POST` | `/api/v1/apports` | `api/routes/apports_write.py:44` | `creer_apport` | `422` | 38.8 | {"detail":[{"type":"missing","loc":["body","node_id"],"msg":"Field required","input":{}}]} |
| 31 | `GET` | `/api/v1/apports/history` | `api/routes/apports_write.py:127` | `lister_historique_projet` | `200` | 16.8 | {"items":[],"total":0,"skip":0,"limit":50} |
| 32 | `GET` | `/api/v1/apports/{apport_id}/history` | `api/routes/apports_write.py:161` | `lister_historique_unitaire` | `404` | 17.0 | {"detail":"Apport introuvable."} |
| 33 | `GET` | `/api/v1/apports/{apport_id}` | `api/routes/apports_write.py:196` | `lire_apport` | `404` | 8.7 | {"detail":"Apport introuvable."} |
| 34 | `PUT` | `/api/v1/apports/{apport_id}` | `api/routes/apports_write.py:206` | `modifier_apport` | `404` | 18.9 | {"detail":"Apport introuvable."} |
| 35 | `POST` | `/api/v1/apports/{apport_id}/revalider` | `api/routes/apports_write.py:307` | `revalider_apport` | `404` | 15.3 | {"detail":"Apport introuvable."} |
| 36 | `DELETE` | `/api/v1/apports/{apport_id}` | `api/routes/apports_write.py:351` | `supprimer_apport` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 37 | `POST` | `/api/v1/apports/purger-orphelins` | `api/routes/apports_write.py:376` | `purger_apports_orphelins` | `422` | 16.8 | {"detail":"Réseau GeoPackage indisponible pour ce projet : la validation des nœuds est impossible."} |
| 38 | `GET` | `/api/v1/artifacts/download` | `api/routes/artifacts.py:27` | `download_artifact` | `422` | 29.6 | {"detail":[{"type":"missing","loc":["query","key"],"msg":"Field required","input":null}]} |
| 39 | `GET` | `/api/v1/audit/logs` | `api/routes/audit.py:25` | `list_audit_logs` | `200` | 22.8 | [] |
| 40 | `GET` | `/api/v1/audit/logs/{record_id}` | `api/routes/audit.py:65` | `get_audit_logs_for_record` | `200` | 31.7 | [] |
| 41 | `GET` | `/api/v1/audit/regards/{regard_id}/history` | `api/routes/audit.py:89` | `get_regard_history` | `404` | 20.2 | {"detail":"Regard non trouvé."} |
| 42 | `GET` | `/api/v1/audit/conduites/{conduite_id}/history` | `api/routes/audit.py:122` | `get_conduite_history` | `404` | 33.9 | {"detail":"Canalisation non trouvée."} |
| 43 | `GET` | `/api/v1/auth/check-email` | `api/routes/auth.py:152` | `check_email` | `422` | 8.3 | {"detail":[{"type":"missing","loc":["query","email"],"msg":"Field required","input":null}]} |
| 44 | `POST` | `/api/v1/auth/register` | `api/routes/auth.py:165` | `register` | `422` | 16.5 | {"detail":[{"type":"missing","loc":["body","email"],"msg":"Field required","input":{}},{"type":"miss |
| 45 | `POST` | `/api/v1/auth/verify-email` | `api/routes/auth.py:242` | `verify_email_code` | `422` | 10.2 | {"detail":[{"type":"missing","loc":["body","email"],"msg":"Field required","input":{}},{"type":"miss |
| 46 | `POST` | `/api/v1/auth/resend-code` | `api/routes/auth.py:334` | `resend_verification_code` | `422` | 7.8 | {"detail":[{"type":"missing","loc":["body","email"],"msg":"Field required","input":{}}]} |
| 47 | `POST` | `/api/v1/auth/login` | `api/routes/auth.py:371` | `login` | `422` | 15.7 | {"detail":[{"type":"missing","loc":["body","email"],"msg":"Field required","input":{}},{"type":"miss |
| 48 | `POST` | `/api/v1/auth/refresh` | `api/routes/auth.py:491` | `refresh_token` | `401` | 4.9 | {"detail":"Jeton de rafraîchissement manquant."} |
| 49 | `POST` | `/api/v1/auth/logout` | `api/routes/auth.py:557` | `logout` | `SKIPPED_AUTH_ADMIN` | 0 | Skipped destructive/admin mutation |
| 50 | `GET` | `/api/v1/auth/me/export` | `api/routes/auth_profile.py:63` | `export_personal_data` | `200` | 75.2 | {"export_generated_at":"2026-12-06T05:50:27.099363+00:00","profile":{"id":"a1a64951-6218-409a-84cc-8 |
| 51 | `DELETE` | `/api/v1/auth/me` | `api/routes/auth_profile.py:153` | `delete_my_account` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 52 | `PATCH` | `/api/v1/auth/profile` | `api/routes/auth_profile.py:238` | `update_user_profile` | `422` | 22.2 | {"detail":[{"type":"missing","loc":["body","full_name"],"msg":"Field required","input":{}}]} |
| 53 | `POST` | `/api/v1/auth/change-password` | `api/routes/auth_profile.py:264` | `change_user_password` | `422` | 16.1 | {"detail":[{"type":"missing","loc":["body","current_password"],"msg":"Field required","input":{}},{" |
| 54 | `GET` | `/api/v1/auth/me` | `api/routes/auth_profile.py:288` | `get_current_user_profile` | `200` | 15.9 | {"user":{"id":"a1a64951-6218-409a-84cc-8b8b8dea85b6","email":"audit2_1796536211@drainpilot.dev","ful |
| 55 | `GET` | `/api/v1/auth/api-keys` | `api/routes/auth_profile.py:346` | `list_api_keys` | `200` | 18.1 | [] |
| 56 | `POST` | `/api/v1/auth/api-keys` | `api/routes/auth_profile.py:371` | `create_new_api_key` | `422` | 15.5 | {"detail":[{"type":"missing","loc":["body","label"],"msg":"Field required","input":{}}]} |
| 57 | `DELETE` | `/api/v1/auth/api-keys/{key_id}` | `api/routes/auth_profile.py:408` | `revoke_api_key` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 58 | `POST` | `/api/v1/projets/{project_id}/aux-layers` | `api/routes/aux_layers.py:105` | `upload_aux_layer` | `422` | 17.2 | {"detail":[{"type":"missing","loc":["body","files"],"msg":"Field required","input":null},{"type":"mi |
| 59 | `GET` | `/api/v1/projets/{project_id}/aux-layers` | `api/routes/aux_layers.py:238` | `list_aux_layers` | `404` | 14.4 | {"detail":"Projet introuvable."} |
| 60 | `GET` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}` | `api/routes/aux_layers.py:260` | `get_aux_layer` | `404` | 17.7 | {"detail":"Projet introuvable."} |
| 61 | `DELETE` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}` | `api/routes/aux_layers.py:272` | `delete_aux_layer` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 62 | `GET` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}/geojson` | `api/routes/aux_layers.py:292` | `get_aux_layer_geojson` | `404` | 16.3 | {"detail":"Projet introuvable."} |
| 63 | `GET` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}/elevation` | `api/routes/aux_layers.py:336` | `get_aux_layer_elevation` | `422` | 17.0 | {"detail":[{"type":"missing","loc":["query","lng"],"msg":"Field required","input":null},{"type":"mis |
| 64 | `GET` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}/regards-terrain` | `api/routes/aux_layers.py:383` | `get_regards_terrain` | `404` | 15.8 | {"detail":"Projet introuvable."} |
| 65 | `POST` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}/regards-terrain/recalculer` | `api/routes/aux_layers.py:417` | `recalculer_regards_terrain` | `404` | 17.4 | {"detail":"Projet introuvable."} |
| 66 | `GET` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}/apercu-inp` | `api/routes/aux_layers.py:446` | `apercu_injection_altimetrie` | `404` | 15.9 | {"detail":"Projet introuvable."} |
| 67 | `GET` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}/suspects-ecoulement` | `api/routes/aux_layers.py:474` | `suspects_ecoulement` | `404` | 17.2 | {"detail":"Projet introuvable."} |
| 68 | `GET` | `/api/v1/projets/{project_id}/aux-layers/{layer_id}/raccordements-orphelins` | `api/routes/aux_layers.py:501` | `raccordements_orphelins` | `404` | 16.2 | {"detail":"Projet introuvable."} |
| 69 | `GET` | `/api/v1/clusters` | `api/routes/clusters.py:157` | `list_clusters` | `200` | 20.4 | {"clusters":[],"total":0} |
| 70 | `GET` | `/api/v1/clusters/status` | `api/routes/clusters.py:170` | `get_cluster_status` | `200` | 28.6 | {"graph_cache":"ready"} |
| 71 | `POST` | `/api/v1/clusters/graph/rebuild` | `api/routes/clusters.py:176` | `rebuild_graph_cache` | `200` | 99.4 | {"status":"scheduled","message":"Reconstruction du graphe programmée"} |
| 72 | `GET` | `/api/v1/clusters/recalculate-all` | `api/routes/clusters.py:188` | `recalculate_all_clusters_async_precedence` | `200` | 17.3 | {"status":"scheduled"} |
| 73 | `POST` | `/api/v1/clusters/manual-basin` | `api/routes/clusters.py:203` | `save_cluster_manual_basin` | `200` | 88.8 | {"id":1,"org_id":"b8cfb567-dd21-4920-8342-51ff99098672"} |
| 74 | `DELETE` | `/api/v1/clusters/manual-basin/{bassin_id}` | `api/routes/clusters.py:213` | `delete_cluster_manual_basin` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 75 | `GET` | `/api/v1/clusters/manual-basin` | `api/routes/clusters.py:226` | `get_cluster_manual_basins` | `200` | 12.0 | [{"id":1,"org_id":"b8cfb567-dd21-4920-8342-51ff99098672"}] |
| 76 | `GET` | `/api/v1/clusters/exutoires` | `api/routes/clusters.py:260` | `lister_exutoires_reseau` | `404` | 7.4 | {"detail":"Ressource introuvable"} |
| 77 | `PUT` | `/api/v1/clusters/exutoires/overrides` | `api/routes/clusters.py:272` | `enregistrer_overrides_exutoires` | `404` | 11.1 | {"detail":"Ressource introuvable"} |
| 78 | `POST` | `/api/v1/clusters/exutoires/snap` | `api/routes/clusters.py:297` | `snap_noeud_exutoire` | `404` | 14.8 | {"detail":"Ressource introuvable"} |
| 79 | `GET` | `/api/v1/clusters/{cluster_id}` | `api/routes/clusters.py:317` | `get_cluster` | `404` | 18.8 | {"detail":"Ressource introuvable"} |
| 80 | `POST` | `/api/v1/clusters/recalculate-all` | `api/routes/clusters.py:330` | `recalculate_all_clusters` | `404` | 13.5 | {"detail":"Ressource introuvable"} |
| 81 | `POST` | `/api/v1/clusters/{cluster_id}/recalculate` | `api/routes/clusters.py:389` | `recalculate_cluster` | `404` | 18.3 | {"detail":"Ressource introuvable"} |
| 82 | `GET` | `/api/v1/clusters/{cluster_id}/geojson` | `api/routes/clusters.py:403` | `export_cluster_geojson` | `404` | 22.2 | {"detail":"Ressource introuvable"} |
| 83 | `GET` | `/api/v1/clusters/{cluster_id}/ouvrages-proches` | `api/routes/clusters.py:458` | `get_cluster_ouvrages_proches` | `404` | 16.1 | {"detail":"Ressource introuvable"} |
| 84 | `POST` | `/api/v1/corrections/manuel/{fid}` | `api/routes/corrections.py:108` | `correction_manuelle` | `404` | 1088.3 | {"detail":"Ressource introuvable"} |
| 85 | `POST` | `/api/v1/corrections/automatique` | `api/routes/corrections.py:147` | `correction_automatique` | `500` | 3396.0 | Internal Server Error |
| 86 | `GET` | `/api/v1/corrections/hybride/suggestable_fids` | `api/routes/corrections_suggestions.py:35` | `suggestable_fids` | `200` | 50.5 | {"suggestable_fids":[]} |
| 87 | `GET` | `/api/v1/corrections/hybride/suggest` | `api/routes/corrections_suggestions.py:91` | `suggestion_hybride` | `422` | 12.1 | {"detail":[{"type":"missing","loc":["query","fid"],"msg":"Field required","input":null},{"type":"mis |
| 88 | `GET` | `/api/v1/corrections/profile/{fid}` | `api/routes/corrections_suggestions.py:353` | `profil_conduite` | `404` | 3805.1 | {"detail":"Ressource introuvable"} |
| 89 | `POST` | `/api/v1/projets/{project_id}/extraction-pochoir` | `api/routes/extractions.py:36` | `extraire_par_pochoir` | `422` | 565.9 | {"detail":[{"type":"missing","loc":["body","nom"],"msg":"Field required","input":{}},{"type":"missin |
| 90 | `GET` | `/api/v1/projets/{project_id}/garde-fou` | `api/routes/garde_fou.py:66` | `lire_config_garde_fou` | `404` | 206.6 | {"detail":"Projet introuvable ou non autorisé."} |
| 91 | `PUT` | `/api/v1/projets/{project_id}/garde-fou` | `api/routes/garde_fou.py:84` | `ecrire_config_garde_fou` | `404` | 401.4 | {"detail":"Projet introuvable ou non autorisé."} |
| 92 | `POST` | `/api/v1/projets/{project_id}/garde-fou/reaudit` | `api/routes/garde_fou.py:107` | `reaudit_garde_fou` | `404` | 345.2 | {"detail":"Projet introuvable ou non autorisé."} |
| 93 | `GET` | `/api/v1/jobs` | `api/routes/jobs.py:29` | `get_jobs_list` | `200` | 369.4 | [] |
| 94 | `GET` | `/api/v1/jobs/{job_id}` | `api/routes/jobs.py:57` | `get_job_status` | `404` | 447.2 | {"detail":"Tâche introuvable"} |
| 95 | `POST` | `/api/v1/jobs/{job_id}/cancel` | `api/routes/jobs.py:76` | `cancel_job` | `404` | 278.6 | {"detail":"Tâche introuvable"} |
| 96 | `WEBSOCKET` | `/api/v1/jobs/ws/{job_id}` | `api/routes/jobs.py:126` | `websocket_job_progress` | `WS_SKIP` | 0 | WebSocket route (tested separately) |
| 97 | `GET` | `/api/v1/layers` | `api/routes/layers.py:50` | `get_layers` | `200` | 252.7 | {"statut":"ok","is_empty":true,"project_name":"Réseau Pilote - Démonstration","compteurs":{"conduite |
| 98 | `GET` | `/api/v1/license/status` | `api/routes/licensing.py:72` | `get_license_status` | `200` | 321.5 | {"is_valid":true,"is_expired":false,"days_remaining":13,"plan":"demo","valid_until":"2026-12-20T05:5 |
| 99 | `GET` | `/api/v1/license/orders` | `api/routes/licensing.py:81` | `list_organization_orders` | `200` | 358.3 | [] |
| 100 | `POST` | `/api/v1/license/order` | `api/routes/licensing.py:112` | `create_purchase_order` | `422` | 450.5 | {"detail":[{"type":"missing","loc":["body","order_ref"],"msg":"Field required","input":null},{"type" |
| 101 | `POST` | `/api/v1/license/activate` | `api/routes/licensing.py:177` | `activate_license` | `422` | 489.8 | {"detail":[{"type":"missing","loc":["body","license_token"],"msg":"Field required","input":{}}]} |
| 102 | `GET` | `/api/v1/license/proforma` | `api/routes/licensing.py:204` | `download_proforma_pdf` | `200` | 338.3 | %PDF-1.4 %���� ReportLab Generated PDF document (opensource) 1 0 obj << /F1 2 0 R /F2 3 0 R /F3 4 0  |
| 103 | `POST` | `/api/v1/mnt/analyser-bassins` | `api/routes/mnt.py:34` | `analyser_bassins_mnt` | `422` | 11.8 | {"detail":[{"type":"missing","loc":["query","dem_path"],"msg":"Field required","input":null}]} |
| 104 | `GET` | `/api/v1/mnt/cache/status` | `api/routes/mnt.py:156` | `get_cache_mnt_status` | `200` | 16.5 | {"status_cache":"vide","age_cache_secondes":null,"duree_validite_secondes":3600,"derniere_mise_a_jou |
| 105 | `DELETE` | `/api/v1/mnt/cache` | `api/routes/mnt.py:186` | `clear_cache_mnt` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 106 | `GET` | `/api/v1/mnt/statut` | `api/routes/mnt.py:202` | `get_mnt_statut` | `200` | 6.5 | {"dependances":{"rasterio":true,"geopandas":true,"numpy":true,"skimage":true},"pret":true,"message": |
| 107 | `GET` | `/api/v1/network/regards` | `api/routes/network.py:62` | `list_regards` | `200` | 11.1 | {"regards":[],"total":0,"page":1,"page_size":100} |
| 108 | `GET` | `/api/v1/network/regards/{regard_id}` | `api/routes/network.py:89` | `get_regard` | `404` | 16.3 | {"detail":"Ressource introuvable"} |
| 109 | `POST` | `/api/v1/network/regards` | `api/routes/network.py:102` | `create_regard` | `422` | 15.9 | {"detail":[{"type":"missing","loc":["body","code"],"msg":"Field required","input":{}},{"type":"missi |
| 110 | `PATCH` | `/api/v1/network/regards/{regard_id}` | `api/routes/network.py:125` | `update_regard` | `404` | 19.9 | {"detail":"Ressource introuvable"} |
| 111 | `DELETE` | `/api/v1/network/regards/{regard_id}` | `api/routes/network.py:150` | `delete_regard` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 112 | `GET` | `/api/v1/network/conduites` | `api/routes/network.py:168` | `list_conduites` | `200` | 13.5 | [] |
| 113 | `GET` | `/api/v1/network/conduites/{conduite_id}` | `api/routes/network.py:187` | `get_conduite` | `404` | 17.5 | {"detail":"Ressource introuvable"} |
| 114 | `POST` | `/api/v1/network/conduites` | `api/routes/network.py:200` | `create_conduite` | `422` | 16.3 | {"detail":[{"type":"missing","loc":["body","fid"],"msg":"Field required","input":{}},{"type":"missin |
| 115 | `PATCH` | `/api/v1/network/conduites/{conduite_id}` | `api/routes/network.py:220` | `update_conduite` | `404` | 16.1 | {"detail":"Ressource introuvable"} |
| 116 | `DELETE` | `/api/v1/network/conduites/{conduite_id}` | `api/routes/network.py:245` | `delete_conduite` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 117 | `GET` | `/api/v1/network/rejets` | `api/routes/network.py:263` | `list_rejets` | `200` | 27.7 | [] |
| 118 | `POST` | `/api/v1/network/rejets` | `api/routes/network.py:276` | `create_rejet` | `422` | 21.9 | {"detail":[{"type":"missing","loc":["body","nom"],"msg":"Field required","input":{}},{"type":"missin |
| 119 | `POST` | `/api/v1/network/reset` | `api/routes/network.py:292` | `reset_project_network` | `200` | 141.8 | {"status":"ok","message":"Projet réinitialisé vers un espace vierge."} |
| 120 | `POST` | `/api/v1/network/upload` | `api/routes/network.py:335` | `upload_network_gpkg` | `422` | 9.5 | {"detail":[{"type":"missing","loc":["body","file"],"msg":"Field required","input":null}]} |
| 121 | `GET` | `/api/v1/network/datasets` | `api/routes/network_datasets.py:155` | `list_available_datasets` | `200` | 14.1 | {"status":"ok","datasets":[{"id":"epa_example1","title":"Drainage de Site","short_name":"Drainage de |
| 122 | `POST` | `/api/v1/network/load-dataset/{dataset_id}` | `api/routes/network_datasets.py:186` | `load_benchmark_dataset` | `404` | 6.3 | {"detail":"Jeu de données introuvable."} |
| 123 | `POST` | `/api/v1/network/load-demo` | `api/routes/network_datasets.py:259` | `load_demo_network` | `200` | 113.4 | {"status":"ok","message":"Réseau d'exemple Démo chargé avec succès.","project":{"id":"e1701bce-3b46- |
| 124 | `POST` | `/api/v1/network/load-master` | `api/routes/network_datasets.py:322` | `load_master_network` | `403` | 14.3 | {"detail":"Accès restreint. Seul le SuperAdmin peut charger le réseau réel complet de la ville."} |
| 125 | `GET` | `/api/v1/network/subcatchments` | `api/routes/network_geo.py:34` | `get_network_subcatchments` | `200` | 56.3 | {"type":"FeatureCollection","features":[{"id":"0","type":"Feature","properties":{"subcatchment_id":" |
| 126 | `GET` | `/api/v1/network/orphelins/geojson` | `api/routes/network_geo.py:163` | `get_network_orphelins_geojson` | `200` | 30.7 | {"type":"FeatureCollection","name":"elements_orphelins","crs":{"type":"name","properties":{"name":"u |
| 127 | `GET` | `/api/v1/network/orphelins` | `api/routes/network_geo.py:202` | `get_network_orphelins` | `200` | 127.8 | {"noeuds_orphelins":[{"id":"REJ-DEMO-01","type_noeud":"rejets","nom":"Exutoire Hay En-Nasr","nom_voi |
| 128 | `GET` | `/api/v1/network/orphelins/noeud/{noeud_id}/contexte` | `api/routes/network_geo.py:401` | `contexte_noeud_orphelin` | `404` | 23.7 | {"detail":"Nœud introuvable"} |
| 129 | `GET` | `/api/v1/network/export/inp` | `api/routes/network_geo.py:774` | `export_network_inp` | `200` | 325.8 | [TITLE] ;; SWMM Platform SaaS - Simulation Hydrodynamique Native 5.2 ;; Scénario : Station ANRH Chle |
| 130 | `POST` | `/api/v1/network/orphelins/noeud/{noeud_id}/raccordement` | `api/routes/network_raccordement.py:93` | `raccorder_noeud_orphelin` | `400` | 21.5 | {"detail":"Rôle invalide (attendu : amont, aval ou insertion)."} |
| 131 | `GET` | `/api/v1/organization/collaborators` | `api/routes/organization.py:60` | `list_collaborators` | `200` | 13.4 | [{"user_id":"a1a64951-6218-409a-84cc-8b8b8dea85b6","email":"audit2_1796536211@drainpilot.dev","full_ |
| 132 | `POST` | `/api/v1/organization/collaborators` | `api/routes/organization.py:89` | `add_collaborator` | `422` | 17.7 | {"detail":[{"type":"missing","loc":["body","email"],"msg":"Field required","input":{}},{"type":"miss |
| 133 | `DELETE` | `/api/v1/organization/collaborators/{user_id}` | `api/routes/organization.py:164` | `remove_collaborator` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 134 | `POST` | `/api/v1/qualite/anomalies/statut` | `api/routes/qualite.py:59` | `definir_statut_anomalie` | `400` | 16.3 | {"detail":"cle_anomalie invalide (SHA-1 attendu)"} |
| 135 | `POST` | `/api/v1/qualite/anomalies/{cle_anomalie}/statut` | `api/routes/qualite.py:118` | `definir_statut_anomalie_par_cle` | `400` | 15.7 | {"detail":"cle_anomalie invalide (SHA-1 attendu)"} |
| 136 | `GET` | `/api/v1/qualite/statuts` | `api/routes/qualite.py:135` | `lister_statuts_anomalies` | `200` | 19.6 | {"gpkg_version_id":"11da39b0-0e48-4440-b61c-fabac57e1bb9","nb_statuts":0,"distribution":{"a_traiter" |
| 137 | `GET` | `/api/v1/qualite/analyse` | `api/routes/qualite.py:163` | `analyser_qualite_reseau` | `200` | 968.5 | {"moteur":"v2.3","date_analyse":"2026-12-06T06:50:43.064034","project_name":"Projet Démo — Quartier  |
| 138 | `GET` | `/api/v1/qualite/diagnostic` | `api/routes/qualite.py:235` | `diagnostic_tunnel` | `500` | 14.5 | {"detail":"_get_graph() got an unexpected keyword argument 'org_id'"} |
| 139 | `GET` | `/api/v1/qualite/anomalies/{type_anomalie}` | `api/routes/qualite.py:352` | `get_anomalies_par_type` | `404` | 36.2 | {"detail":"Type d'anomalie '1' non trouvé. Types disponibles: ['conduites_sans_regards', 'troncons_o |
| 140 | `GET` | `/api/v1/qualite/anomalies.geojson` | `api/routes/qualite.py:407` | `get_anomalies_geojson` | `200` | 20.2 | {"type":"FeatureCollection","features":[],"nb_features":0,"filtres":{"type":null,"severite":null,"st |
| 141 | `GET` | `/api/v1/qualite/synthese` | `api/routes/qualite.py:471` | `get_synthese_qualite` | `200` | 24.4 | {"verdict":"conforme","date_analyse":"2026-12-06T06:50:43.064034","obsolete":false,"moteur":"v2.3"," |
| 142 | `PATCH` | `/api/v1/qualite/conduites/{id_conduite}` | `api/routes/qualite_conduites.py:114` | `modifier_attributs_conduite` | `400` | 9.7 | {"detail":"Aucune donnée à modifier fournie."} |
| 143 | `POST` | `/api/v1/qualite/conduites/{id_conduite}/inverser-sens` | `api/routes/qualite_conduites.py:218` | `inverser_sens_conduite` | `200` | 71.3 | {"status":"success","message":"Sens d'écoulement inversé avec succès pour 1 (2674➔2673 inversé en 26 |
| 144 | `GET` | `/api/v1/qualite/conduites/{id_conduite}/noeuds-candidats` | `api/routes/qualite_conduites.py:394` | `obtenir_noeuds_candidats_conduite` | `200` | 97.6 | {"status":"success","id_conduite":"1","amont_actuel":"2674","aval_actuel":"2673","amont_proche":{"id |
| 145 | `GET` | `/api/v1/qualite/conduites/{id_conduite}/contexte-reseau` | `api/routes/qualite_conduites.py:437` | `contexte_reseau_local_conduite` | `200` | 31.1 | {"type":"FeatureCollection","rayon_m":20.0,"id_conduite":"C_1","nb_conduites_voisines":2,"nb_noeuds" |
| 146 | `GET` | `/api/v1/qualite/config` | `api/routes/qualite_config.py:41` | `lire_config_qualite` | `200` | 11.4 | {"project_id":"e1701bce-3b46-4cf4-8e0c-ebcdb03bdf11","project_name":"Projet Démo — Quartier Témoin", |
| 147 | `PUT` | `/api/v1/qualite/config` | `api/routes/qualite_config.py:63` | `ecrire_config_qualite` | `200` | 14.8 | {"status":"success","project_id":"e1701bce-3b46-4cf4-8e0c-ebcdb03bdf11","config_brute":null,"config_ |
| 148 | `GET` | `/api/v1/qualite/scores` | `api/routes/qualite_scores.py:54` | `get_scores_qualite` | `200` | 86.6 | {"global":{"score_qualite":100.0,"total_elements":118,"total_anomalies":0,"total_anomalies_brutes":0 |
| 149 | `GET` | `/api/v1/qualite/statistiques` | `api/routes/qualite_scores.py:83` | `get_statistiques_reseau` | `200` | 10.6 | {"nb_regards":59,"nb_conduites":58,"nb_rejets":1,"nb_communes":1,"longueur_totale_m":1857.3,"nom_pro |
| 150 | `POST` | `/api/v1/qualite/valider-incremental` | `api/routes/qualite_scores.py:112` | `valider_incremental` | `400` | 15.2 | {"detail":"ids_conduites requis (liste d'entiers)"} |
| 151 | `GET` | `/api/v1/qualite/scores-bassins` | `api/routes/qualite_scores.py:495` | `get_scores_qualite_par_bassin` | `200` | 153.5 | {"date_analyse":"2026-12-06T06:50:43.480527","nb_bassins":1,"score_moyen":100.0,"bassins":[{"cluster |
| 152 | `GET` | `/api/v1/qualite/resume` | `api/routes/qualite_scores.py:543` | `resume_qualite_bassin` | `200` | 31.5 | {"date_analyse":"2026-12-06T06:50:43.480527","obsolete":true,"global":{"score_qualite":100.0,"dimens |
| 153 | `POST` | `/api/v1/qualite/export-csv` | `api/routes/qualite_scores.py:601` | `exporter_anomalies_csv` | `200` | 14.7 | {"message":"Export CSV lancé en arrière-plan","fichier_destination":"exports/anomalies_qualite_20261 |
| 154 | `GET` | `/api/v1/qualite/cache/status` | `api/routes/qualite_scores.py:634` | `get_cache_status` | `200` | 6.8 | {"status_cache":"valide","age_cache_secondes":0.24092507362365723,"duree_validite_secondes":3600,"de |
| 155 | `DELETE` | `/api/v1/qualite/cache` | `api/routes/qualite_scores.py:664` | `clear_cache` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 156 | `GET` | `/api/v1/simulations` | `api/routes/simulations.py:34` | `list_simulations` | `200` | 7.5 | [] |
| 157 | `POST` | `/api/v1/simulations` | `api/routes/simulations.py:46` | `launch_simulation` | `422` | 21.4 | {"detail":[{"type":"missing","loc":["body","cluster_id"],"msg":"Field required","input":{}}]} |
| 158 | `GET` | `/api/v1/simulations/bassin/{cluster_id}` | `api/routes/simulations_bassin.py:64` | `get_bassin_simulation` | `200` | 556.4 | {"status":"none","message":"Aucune simulation enregistrée pour le bassin 1."} |
| 159 | `GET` | `/api/v1/simulations/bassin/{cluster_id}/historique` | `api/routes/simulations_bassin.py:270` | `list_bassin_simulations_historique` | `200` | 15.9 | {"status":"success","cluster_id":"1","nb_simulations":0,"simulations":[]} |
| 160 | `POST` | `/api/v1/simulations/validate-buffer` | `api/routes/simulations_bassin.py:406` | `validate_simulation_buffer` | `200` | 8.8 | {"status":"success","validated_buffer_m":45.0,"message":"Buffer Voronoï 45.0m validé avec succès com |
| 161 | `GET` | `/api/v1/simulations/agents/interpretation` | `api/routes/simulations_bassin.py:447` | `get_agents_interpretation` | `404` | 17.1 | {"detail":"Aucune simulation active disponible pour l'équipe multi-agents. Veuillez lancer une simul |
| 162 | `GET` | `/api/v1/simulations/cotes-suspectes` | `api/routes/simulations_bassin.py:500` | `lister_cotes_suspectes_endpoint` | `200` | 146.0 | {"status":"success","project_id":"e1701bce-3b46-4cf4-8e0c-ebcdb03bdf11","total":0,"items":[]} |
| 163 | `POST` | `/api/v1/simulations/cotes-suspectes/valider` | `api/routes/simulations_bassin.py:526` | `valider_cotes_suspectes_endpoint` | `422` | 19.0 | {"detail":[{"type":"missing","loc":["body","validations"],"msg":"Field required","input":{}}]} |
| 164 | `GET` | `/api/v1/simulations/recherche-element` | `api/routes/simulations_consultation.py:64` | `rechercher_element_reseau` | `422` | 17.0 | {"detail":[{"type":"missing","loc":["query","q"],"msg":"Field required","input":null}]} |
| 165 | `GET` | `/api/v1/simulations/timeseries` | `api/routes/simulations_consultation.py:209` | `get_simulation_timeseries` | `404` | 18.8 | {"detail":"Aucune simulation active disponible. Veuillez lancer une simulation SWMM au préalable pou |
| 166 | `GET` | `/api/v1/simulations/{simulation_id}/resultat` | `api/routes/simulations_consultation.py:337` | `get_simulation_resultat` | `404` | 15.6 | {"detail":"Résultat de simulation introuvable ou invalide pour ce contexte."} |
| 167 | `GET` | `/api/v1/simulations/{simulation_id}` | `api/routes/simulations_consultation.py:381` | `get_simulation` | `404` | 32.2 | {"detail":"Simulation non trouvée"} |
| 168 | `GET` | `/api/v1/simulations/job/{job_id}` | `api/routes/simulations_consultation.py:396` | `get_simulation_by_job` | `404` | 17.1 | {"detail":"Job non trouvé"} |
| 169 | `GET` | `/api/v1/simulations/cluster/{cluster_id}` | `api/routes/simulations_consultation.py:409` | `list_cluster_simulations` | `200` | 7.9 | [] |
| 170 | `GET` | `/api/v1/simulations/status/{job_id}` | `api/routes/simulations_consultation.py:462` | `get_simulation_status` | `404` | 10.3 | {"detail":"Job non trouvé"} |
| 171 | `DELETE` | `/api/v1/simulations/{simulation_id}` | `api/routes/simulations_consultation.py:486` | `cancel_simulation` | `SKIPPED_DELETE` | 0 | Skipped blind DELETE |
| 172 | `GET` | `/api/v1/simulations/download/inp` | `api/routes/simulations_exports.py:64` | `download_latest_inp` | `404` | 20.5 | {"detail":"Aucun fichier de modèle disponible. Veuillez d'abord exécuter une simulation ou sélection |
| 173 | `GET` | `/api/v1/simulations/download/rpt` | `api/routes/simulations_exports.py:150` | `download_latest_rpt` | `404` | 11.8 | {"detail":"Aucun rapport de simulation disponible. Veuillez d'abord exécuter une simulation pour ce  |
| 174 | `GET` | `/api/v1/simulations/reconciliation` | `api/routes/simulations_exports.py:221` | `get_simulation_reconciliation` | `404` | 15.0 | {"detail":"Aucune simulation disponible pour ce contexte."} |
| 175 | `GET` | `/api/v1/simulations/bms/ordre-mission-pdf` | `api/routes/simulations_exports.py:262` | `telecharger_ordre_mission_bms_pdf` | `200` | 70.1 | %PDF-1.4 %���� ReportLab Generated PDF document (opensource) 1 0 obj << /F1 2 0 R /F2 3 0 R /F3 4 0  |
| 176 | `GET` | `/api/v1/simulations/rapport-diagnostic-pdf` | `api/routes/simulations_exports.py:314` | `telecharger_rapport_diagnostic_pdf` | `404` | 72.2 | {"detail":"Aucune simulation active disponible pour générer le rapport. Veuillez lancer une simulati |
| 177 | `GET` | `/api/v1/simulations/hydro-config` | `api/routes/simulations_hydro.py:44` | `lire_config_hydro` | `200` | 29.8 | {"project_id":"e1701bce-3b46-4cf4-8e0c-ebcdb03bdf11","project_name":"Projet Démo — Quartier Témoin", |
| 178 | `PUT` | `/api/v1/simulations/hydro-config` | `api/routes/simulations_hydro.py:69` | `ecrire_config_hydro` | `200` | 15.4 | {"status":"success","project_id":"e1701bce-3b46-4cf4-8e0c-ebcdb03bdf11","config_brute":null,"config_ |
| 179 | `GET` | `/api/v1/simulations/profil-en-long` | `api/routes/simulations_profil.py:108` | `get_profil_en_long` | `422` | 10.4 | {"detail":[{"type":"missing","loc":["query","node_amont"],"msg":"Field required","input":null},{"typ |
| 180 | `POST` | `/api/v1/simulations/run` | `api/routes/simulations_run.py:79` | `run_native_swmm_simulation` | `400` | 41.4 | {"detail":"Règle hydraulique d'ingénierie : La sectorisation préalable en bassins versants d'exutoir |
| 181 | `GET` | `/api/v1/simulations/latest` | `api/routes/simulations_run.py:429` | `get_latest_simulation` | `409` | 53.3 | {"detail":"Version GPKG de la simulation incohérente avec le projet/tenant courant."} |
| 182 | `GET` | `/api/v1/simulations/typologies-sol` | `api/routes/simulations_scenarios.py:34` | `get_simulation_typologies_sol` | `200` | 7.9 | {"typologies":[{"key":"centre_urbain_dense","nom":"Centre urbain dense / Commercial (85%)","descript |
| 183 | `GET` | `/api/v1/simulations/pluviometrie/referentiel` | `api/routes/simulations_scenarios.py:55` | `get_pluviometrie_referentiel` | `200` | 14.2 | {"metadata":{"titre":"Référentiel National des Données Pluviométriques et Paramètres IDF d'Algérie", |
| 184 | `GET` | `/api/v1/simulations/pluviometrie/stations` | `api/routes/simulations_scenarios.py:71` | `get_pluviometrie_stations` | `200` | 16.8 | {"stations":[{"id":"chlef_anrh_siege","code_anrh":"010501","code_omm":"60425","nom":"Station ANRH Ch |
| 185 | `GET` | `/api/v1/simulations/scenarios` | `api/routes/simulations_scenarios.py:81` | `get_simulation_scenarios` | `200` | 16.6 | {"station":{"id":"chlef_anrh_siege","code_anrh":"010501","code_omm":"60425","nom":"Station ANRH Chle |
| 186 | `POST` | `/api/v1/simulations/pluviometrie/bms-preview` | `api/routes/simulations_scenarios.py:136` | `preview_bms_scenario` | `200` | 35.2 | {"nom":"🟠 Alerte météo BMS Orange — 30 mm sur 14 h (07:00 → 21:00)","station":"Cellule de crise — Wi |
| 187 | `GET` | `/api/v1/simulations/ouvrages-proches` | `api/routes/simulations_scenarios.py:156` | `get_simulation_ouvrages_proches` | `422` | 14.9 | {"detail":[{"type":"missing","loc":["query","cluster_id"],"msg":"Field required","input":null}]} |
| 188 | `GET` | `/api/v1/sync/delta` | `api/routes/sync.py:32` | `get_delta` | `422` | 15.8 | {"detail":[{"type":"missing","loc":["query","since_version"],"msg":"Field required","input":null}]} |
| 189 | `POST` | `/api/v1/sync/push` | `api/routes/sync.py:145` | `push_changes` | `422` | 19.5 | {"detail":[{"type":"missing","loc":["body","device_id"],"msg":"Field required","input":{}},{"type":" |
| 190 | `POST` | `/api/v1/sync/session` | `api/routes/sync.py:400` | `register_sync_session` | `422` | 13.5 | {"detail":[{"type":"missing","loc":["query","device_id"],"msg":"Field required","input":null}]} |
| 191 | `POST` | `/api/v1/terrain/inspections` | `api/routes/terrain.py:28` | `create_inspection` | `422` | 17.7 | {"detail":[{"type":"missing","loc":["body","object_type"],"msg":"Field required","input":{}},{"type" |
| 192 | `GET` | `/api/v1/terrain/inspections` | `api/routes/terrain.py:53` | `list_inspections` | `200` | 23.3 | [] |
| 193 | `GET` | `/api/v1/terrain/inspections/{object_type}/{object_id}` | `api/routes/terrain.py:64` | `get_inspections_for_object` | `200` | 11.2 | [] |
| 194 | `POST` | `/api/v1/terrain/incidents` | `api/routes/terrain.py:83` | `create_incident` | `422` | 32.2 | {"detail":[{"type":"missing","loc":["body","type_incident"],"msg":"Field required","input":{}},{"typ |
| 195 | `GET` | `/api/v1/terrain/incidents` | `api/routes/terrain.py:108` | `list_incidents` | `200` | 16.1 | [] |
| 196 | `PATCH` | `/api/v1/terrain/incidents/{incident_id}` | `api/routes/terrain.py:119` | `update_incident_status` | `422` | 32.4 | {"detail":[{"type":"missing","loc":["query","statut"],"msg":"Field required","input":null}]} |

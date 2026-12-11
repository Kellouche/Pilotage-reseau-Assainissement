# DrainPilot 5.2 — Carte du code (orientation rapide)

> But : savoir **où chercher** sans réexplorer le dépôt. Détail des endpoints :
> [docs/02](../../docs/02_ARCHITECTURE_SYSTEME_ET_API.md) §4. Science : [docs/03](../../docs/03_INGENIERIE_HYDRAULIQUE_ET_SWMM.md).

## Flux principal

```
templates/index.html (cockpit) + static/js/**  ──HTTP /api/v1──▶  api/main.py (FastAPI, middlewares CSRF/sécu/métriques)
                                                                    │
     api/routes/*  (endpoints, Depends(get_tenant_context) → org_id) │
     api/services/* (logique applicative)                           │
     src/domain/*   (cœur métier hydraulique, sans FastAPI)          │
     workers/tasks/swmm_tasks.py (Celery ; eager en dev/tests)      ▼
     api/database.py (PostgreSQL ou repli SQLite) · api/core/storage.py (Local/S3)
```

## Backend — `api/`

| Zone | Fichiers clés |
|---|---|
| Application | `api/main.py` (routeurs, pages `/`, `/qualite`, `/carte`, `/tunnel`, `/health`, `/ready`, `/metrics`) |
| Sécurité / tenant | `api/core/security.py` : `get_tenant_context`, `require_role`, `require_feature`, `require_network_access` ; `api/core/auth.py` (Argon2id, JWT) |
| Plans & licences | `api/core/quotas.py`, `api/core/licensing.py`, `api/core/license_token.py` (Ed25519), `api/core/proforma.py` |
| Jobs async | `api/core/jobs.py`, `api/routes/simulations_run_async.py`, `api/websocket.py` |
| Modèles | `api/models_core.py` (org, user), `models_network.py`, `models_simulation.py`, `models_terrain.py` ; migrations `alembic/` |
| Simulations | `api/routes/simulations*.py` (run, profil, bassin, exports, scénarios) → `api/services/simulation_*_service.py` |
| Qualité réseau | `api/routes/qualite*.py`, `src/qualite_reseau*.py`, `src/analyse_qualite_*.py`, `src/validateurs/topologie.py` |
| Réseau / GPKG | `api/routes/network*.py`, `api/services/gpkg_versions*.py`, `src/infrastructure/chargeur_geopackage.py` |
| Graphe & caches | `src/domain/graphe_reseau.py`, `api/services/invalidation_graphe_service.py`, `prechauffage_graphe_service.py` |
| Altimétrie / MNT | `api/services/aux_altimetrie_*.py`, `api/routes/mnt.py`, `src/domain/pente_mnt.py` |
| Terrain / mobile | `api/routes/sync.py`, `api/routes/terrain.py`, `api/services/sync_conflits_service.py` |

Règle stealth 404 : les routes lèvent `HTTPException(404, "Ressource introuvable")` quand l'objet n'appartient pas à
l'`org_id` du contexte (ex. `api/routes/network.py`). Garde-fou testé par `tests/test_tenant_guard.py`.

## Cœur métier — `src/domain/`

| Zone | Fichiers clés |
|---|---|
| Moteur SWMM | `src/domain/moteur_swmm/` : `moteur.py`, `assemblage_inp.py`, `sections_inp*.py`, `execution_solver.py`, `lecteur_out_vectorise.py`, `verificateur_invariants.py`, `bilan_hydraulique.py` |
| Hydrologie | `hydrologie.py`, `generateur_bassins_79*.py` (Voronoï/Horton), `occupation_sol.py` |
| Sectorisation | `detecteur_bassins.py`, `detecteur_clusters.py`, `detecteur_exutoires.py`, `ouvrages_orphelins.py` |
| Agents d'expertise (déterministes) | `agents_expertise/orchestrateur.py` → `agent_hydraulicien_garde_fou.py`, `agent1_diagnostic.py` … `agent6_synthese.py`, `indicateurs_performance.py` |
| Rapport PDF | `rapport_diagnostic*.py`, `pdf_filigrane.py` |
| Temps sec / alertes | `apports_dwf.py`, `bms_module.py`, `bms_ordre_mission.py` |
| Import `.inp` | `inp_parser.py`, `src/infrastructure/parseur_inp.py` |

## Frontend — `templates/` + `static/` (JS ES6 sans build, scripts chargés dans l'ordre par le template)

| Zone | Fichiers |
|---|---|
| Pages | `templates/index.html` (cockpit), `qualite.html`, `tunnel.html`, `landing.html`, `aide.html`, `auth/` |
| Carte | `static/js/map/map_*.js` (init, couches, état, clusters, bassins manuels) |
| Cockpit | `static/js/app/` : simulation (`simulation_ui*.js`), résultats (`resultats_*.js`), profil en long (`profil_long*.js`), time slider, multi-agents (`multi_agents_*.js`), rapport imprimable (`rapport_*.js`), DWF (`apports_dwf*.js`) |
| Qualité | `static/js/qualite/*.js` |
| Styles | `static/css/*.css` |

## Tests

- `tests/` (pytest, ~1 000 tests, ordre aléatoire, hermétiques) ; `tests/conftest.py` fixe `APP_ENV=test`.
- **Golden Master** : `tests/test_golden_master.py` + `tests/data/golden_dataset/` (379 conduites, 372 regards, MNT).
- e2e Playwright : `e2e/*.spec.ts` sur le réseau témoin `demo_temoin` (`playwright.config.ts`).

## Exploitation

`docker-compose*.yml`, `Dockerfile`, `Caddyfile`, `monitoring/` (Prometheus/Grafana), `scripts/backup.sh`,
[docs/RUNBOOK.md](../../docs/RUNBOOK.md), CI : `.github/workflows/ci.yml`.

## Pièges connus

- Windows : `OPENBLAS_NUM_THREADS=1` avant numpy (sinon échecs d'allocation).
- Le graphe du réseau « Ville » (11 000 nœuds) coûte ~30 s à froid : passer par le cache (`_get_graph`, verrou single-flight).
- Le GPKG « Ville » réel est hors dépôt ; les tests et l'e2e utilisent `demo_temoin` et le golden dataset.
- `local/integration` contient des merges non encore sur `master` : partir de `master` pour une nouvelle branche.

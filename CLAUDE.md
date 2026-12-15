# CLAUDE.md — DrainPilot 5.2

Instructions de travail de **Claude Code** sur ce dépôt (seul agent IA utilisé sur le projet).
Langue de travail : **français** (code, commentaires, commits, docs, réponses).

> **Contexte projet** : [.claude/projet/VISION_BUSINESS.md](.claude/projet/VISION_BUSINESS.md) (produit, marché, modèle économique) ·
> [.claude/projet/ROADMAP.md](.claude/projet/ROADMAP.md) (état et prochaines étapes) ·
> [.claude/projet/CARTE_CODE.md](.claude/projet/CARTE_CODE.md) (où se trouve quoi).
> Source de vérité de l'avancement : [docs/TODO_ROADMAP_V2.md](docs/TODO_ROADMAP_V2.md).

## 0. Le projet en 30 secondes

SaaS multi-tenant d'ingénierie des réseaux d'assainissement (Algérie d'abord) : import GeoPackage / `.inp`,
contrôle qualité des données SIG (score 0-100), simulation **EPA SWMM 5.2** (Saint-Venant 1D, `pyswmm`),
expertise par 7 agents **déterministes** (règles versionnées, pas de LLM), rapport PDF, mobile terrain Flutter.
Stack : FastAPI · SQLAlchemy/Alembic · PostgreSQL+PostGIS (repli SQLite en dev) · Celery/Redis · MinIO · Leaflet (JS ES6 sans build).

## 1. Commandes essentielles

| Besoin | Commande (toujours l'interpréteur du venv) |
|---|---|
| Tests complets | `.venv/Scripts/python -m pytest -q` |
| Golden Master seul | `.venv/Scripts/python -m pytest -q tests/test_golden_master.py` |
| Syntaxe JS | `find static -name '*.js' -print0 \| xargs -0 -n1 node --check` |
| Lint | `.venv/Scripts/python -m ruff check api src workers tests scripts` |
| Taille des fichiers | `.venv/Scripts/python scripts/check_file_size.py` |
| Liens Markdown | `.venv/Scripts/python scripts/check_docs_links.py docs README.md CLAUDE.md .claude TODO.md TODO_Qualite.md` |
| API silencieuse | `API_PORT=5004 API_RELOAD=false .venv/Scripts/python run_api.py > logs/api_server.log 2>&1 &` |
| Santé API | `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5004/health` → `200` |
| e2e Playwright | `npx playwright test` (serveur lancé) |

Le Python système n'a pas les dépendances : ne jamais lancer `python …` hors `.venv`.
Port : `API_PORT` dans `config/settings.py` (**5004 par défaut**).

**Règle serveur (sans demander)** : en début de session et avant tout appel API ou test navigateur, vérifier
`/health` sur le port 5004. Si le serveur ne répond pas, ou s'il tourne autrement qu'en mode silencieux
(reload actif, sortie dans une console), le (re)démarrer **en mode silencieux** avec la commande « API silencieuse »
ci-dessus (en arrière-plan, sans reload, logs dans `logs/api_server.log`), puis attendre `/health` → 200.
Skill dédiée : `/demarrer-api`. Les serveurs de validation lancés dans un worktree utilisent un autre port libre
(`API_PORT=50xx`) et sont arrêtés par leur PID à la fin.

**Règle Docker (sans demander)** : si Docker Desktop est installé (sur ce poste : `D:\Docker\Desktop\Docker Desktop.exe`)
et que `docker info` ne répond pas, le démarrer soi-même, puis attendre que `docker info` réponde, avant toute tâche
qui touche au conteneur (`docker compose`, images) ou qui a besoin de PostgreSQL/PostGIS, Redis ou MinIO.
Si Docker n'est **pas installé**, ne pas l'installer : chercher une autre solution (serveur local avec repli SQLite,
services natifs) et le signaler au propriétaire.

Skills disponibles : `/demarrer-api`, `/livrer`, `/tache-roadmap`, `/valider-ui`.
Sous-agents : `relecteur-hydraulique`, `auditeur-multitenant`, `validateur-navigateur`, `gardien-conventions`.

## 2. Livraison (Git) — autonome, par branche + PR

- `master` est **protégé** (ruleset GitHub) : push direct interdit, PR + CI verte obligatoires
  (lint, js-syntax, docs-links, migrations, security, tests, tests-postgres, e2e, docker), historique linéaire.
- Travail sur une branche `feat|fix|docs|refactor|test|chore/Px-yy-description` créée **depuis `master`**.
- Dès que la suite locale est **100 % verte** : commit + `git push -u origin <branche>` **sans demander de confirmation**
  (approbation permanente du propriétaire), puis donner le lien
  `https://github.com/Kellouche/Pilotage-reseau-Assainissement/compare/master...<branche>?expand=1` (`gh` n'est pas installé).
- Commits **Conventional Commits** référencés par l'identifiant roadmap : `fix(P3-31): …`, avec le bilan de tests
  (ex. « 1003 tests verts ; e2e 10/10 »).
- Jamais de `--force`, jamais de push sur `master`, jamais de `--no-verify`.
- Intégration locale : la branche `local/integration` agrège les branches en attente de PR (`git merge` de la branche).
- Les branches parallèles vivent dans des worktrees `../swmm-wt-<id>`.

## 3. Validation obligatoire avant tout commit

1. `pytest -q` complet vert (inclut le **Golden Master**) — en cas d'échec : bloquer, diagnostiquer, corriger.
2. `node --check` sur tout `static/**/*.js` modifié (un hook le fait automatiquement après chaque édition).
3. `ruff check` + `scripts/check_file_size.py` + liens docs si Markdown touché.
4. **Toute modification visible** (UI, carte, couches, formulaires, workflows) : validation navigateur (§4).
5. Mettre à jour la roadmap : case cochée + ligne de journal §9 de `docs/TODO_ROADMAP_V2.md`.

## 4. Validation navigateur

1. Serveur actif : `/health` → 200 ; sinon le démarrer en silencieux (§1) **sans demander**. Après toute modification
   backend : **redémarrer** le serveur avant de valider. Jamais de `--reload` en validation.
2. Ouvrir `http://127.0.0.1:5004/` avec le MCP Playwright (`.mcp.json`), dérouler le scénario de la zone touchée.
3. **0 erreur console**. Toute erreur est corrigée ; si impossible dans le périmètre : compte rendu exhaustif
   (erreur, trace, cause, contournement, nouvelle ligne au backlog §8 de la roadmap) — jamais un silence.

Une modification visible non testée dans le navigateur n'est pas validée.

## 5. Invariants non négociables

- **Hydraulique** : calculs SWMM 5.2 invariants (Saint-Venant 1D, continuité de masse < 0,2 %).
  `tests/test_golden_master.py` + `tests/data/golden_dataset/` = filet de sécurité absolu.
  Re-baseliner uniquement pour un changement physique **volontaire et documenté**, jamais pour faire passer un test.
- **Multi-tenant** : chaque endpoint et chaque requête filtre par `org_id`. Ressource d'une autre organisation
  → **404 (stealth 404)**, jamais 403, aucune fuite d'existence.
- **Chiffres mesurés uniquement** dans docs, rapports et UI : pas de valeur figée ou inventée
  (cf. P3-39/40/41 : les agents d'expertise lisent les résultats réels de la simulation).
- **Secrets** : jamais lire ni committer `.env`, clés, `*.db`, `*.gpkg`, `uploads/`, `output/`, `exports/`.

## 6. Conventions de code ([docs/CONVENTIONS_CODE.md](docs/CONVENTIONS_CODE.md))

- En-tête obligatoire en tête de chaque `.py/.js/.html/.css` (Projet / Auteur `Dr Abdelhakim KELLOUCHE` /
  Date de création / Date de modification / Objet) ; `Date de modification` mise à jour à chaque modification substantielle.
- **600 lignes max** par fichier : au-delà, découpage modulaire (fichiers historiques tolérés, à réduire — P2-24).
- Noms de modules, fonctions et variables métier en **français** (`calculer_pente`, `regards`, `canalisations`).
- Windows : variables `OPENBLAS_NUM_THREADS=1` etc. avant import numpy/geopandas (déjà dans `run_api.py`).

## 7. Documentation

- Les 4 documents `docs/01`→`04` font foi ; « un fait = un endroit » ; les ADR (`docs/adr/`) sont immuables ;
  `docs/_archive_historique/` ne fait jamais foi.
- Toute route ajoutée → consignée dans `docs/02` §4.

## 8. Collaboration, périmètre et suivi de la mémoire

- **Agent approuvé = travail confié** : tant qu'un agent extérieur est approuvé par le propriétaire, lui réserver du travail
  en continu. Claude Code **ne lance jamais lui-même** un agent ou sous-agent pour déléguer : il rédige un **prompt autonome**
  ([docs/PROMPT_AGENT_EXTERNE.md](docs/PROMPT_AGENT_EXTERNE.md)) que le propriétaire remet à l'agent extérieur. Les tâches sont
  suivies dans [docs/TACHES_AGENT_DELEGUE.md](docs/TACHES_AGENT_DELEGUE.md). Claude Code relit les livrables rendus, valide et pousse ;
  aucun agent ne livre sans cette relecture.
- **Périmètre strict** : ne jamais aller au-delà de la discussion ouverte. Pas de correction, de refactor, de commit ni de push
  que la demande en cours ne couvre pas ; ce qui est découvert en dehors est signalé (audit, roadmap §8), pas exécuté.
- **Mémoire** : dès que la fenêtre de contexte atteint **70 %**, le signaler explicitement au propriétaire (pourcentage et
  ce qui reste à faire) avant de poursuivre.

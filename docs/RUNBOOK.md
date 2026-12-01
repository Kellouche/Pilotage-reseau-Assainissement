# Runbook d'exploitation — DrainPilot 5.2

> Document opérationnel (P1-59). Cible : exploitation d'une instance déployée
> via `docker compose` (voir `docker-compose.yml`, profil `monitoring` optionnel).
> Toute procédure suppose `cd` à la racine du dépôt et un `.env` renseigné
> (modèle : `.env.production.example`).

## 1. Démarrage / arrêt

```bash
# Démarrage complet (prod)
docker compose up -d

# Avec monitoring (Prometheus + Grafana sur 127.0.0.1:3000)
docker compose --profile monitoring up -d

# Arrêt (les données persistent dans les volumes nommés)
docker compose down            # conserve les volumes
docker compose down -v         # DESTRUCTEUR : efface pgdata/miniodata/…
```

Vérifications post-démarrage :

```bash
curl -fsS http://127.0.0.1/health    # via Caddy (80/443) ou web:5002 en interne
curl -fsS http://127.0.0.1/ready     # sondes : database, redis, storage, celery_workers
```

`/ready` renvoie `healthy` / `degraded` (dépendance non bloquante) /
`unhealthy` (base injoignable → HTTP 503).

## 2. Mise à jour (sans interruption notable — P1-60)

Ordre obligatoire : **migration → web → worker**. Les migrations Alembic sont
conçues ascendantes (un schéma reste compatible avec la version N-1 du code
pendant le basculement).

```bash
git pull
docker compose build
docker compose run --rm web alembic upgrade head     # 1. schéma
docker compose up -d web                              # 2. API (healthcheck /ready)
docker compose up -d worker                           # 3. workers Celery
```

Rollback : `git checkout <tag-précédent>` puis `docker compose build &&
docker compose up -d`. **Attention** : ne revenir à une version antérieure
qu'avec un schéma compatible ; sinon restaurer la sauvegarde la plus récente
(§4) ou appliquer un `alembic downgrade` maîtrisé.

## 3. Rotation des secrets

| Secret | Procédure |
|---|---|
| `DB_PASSWORD` | `ALTER ROLE swmm_app WITH PASSWORD '…'` dans postgres, puis maj `.env` + `docker compose up -d` |
| `MINIO_ROOT_PASSWORD` | console MinIO / `mc admin user`, puis maj `.env` + recréer `minio`, `minio-init`, `web`, `worker` |
| `METRICS_TOKEN` | maj `.env`, `docker compose up -d web` (rechargement à chaud des env impossible → recreate) |
| `SENTRY_DSN` | maj `.env`, recreate `web`/`worker` ; la DSN peut être révoquée côté Sentry sans coupure |
| Clés API utilisateurs | interface profil (`/api/v1/auth/keys`) — révocation immédiate |
| `GRAFANA_ADMIN_PASSWORD` | maj `.env`, recreate `grafana` (profil monitoring) |

Règle : après rotation, vérifier `/ready` et un login applicatif.

## 4. Sauvegarde & restauration (P1-57 / P1-58)

### Sauvegarde planifiée

`scripts/backup.sh` (cron quotidien 02:30 — voir en-tête du script) produit
dans `BACKUP_DIR` :

- `daily/drainpilot-db-*.sql.gz.enc` — `pg_dump` gzip + AES-256-CBC/PBKDF2 ;
- `daily/drainpilot-s3-*.tar.gz.enc` — miroir du bucket MinIO, chiffré ;
- promotions `weekly/` (dimanche) et `monthly/` (1er) par liens durs ;
- rétention : 7 quotidiennes / 4 hebdomadaires / 6 mensuelles ;
- chiffrement obligatoire : `BACKUP_PASSPHRASE`.

`BACKUP_DIR` doit être **hors de l'hôte de production** : monter un volume
réseau (NFS/SMB) ou synchroniser ensuite (`rclone sync`, `restic`, `rsync`).

### Restauration

```bash
# 1. Base — déchiffrer puis restaurer dans une base vierge
openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE \
  -in daily/drainpilot-db-AAAA-MM-JJ-HHMMSS.sql.gz.enc \
  | gunzip | docker compose exec -T db psql -U swmm_app -d swmm_platform

# 2. Objets MinIO — déchiffrer, extraire, repousser via mc
openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE \
  -in daily/drainpilot-s3-*.tar.gz.enc | tar -xz -C /tmp/restore-s3
docker run --rm --network drainpilot_backend -v /tmp/restore-s3:/data minio/mc \
  sh -c 'mc alias set local http://minio:9000 "$U" "$P" && mc mirror /data "local/swmm-platform-artifacts"'
```

> **Exercice de restauration** : rejouer cette procédure sur un environnement
> vierge et consigner RTO/RPO dans ce document (voir §8 journal des exercices).

## 5. Ajout d'une organisation

```bash
# Créer un superadmin / owner via le script dédié (hachage argon2 interne)
docker compose exec web python scripts/bootstrap.py \
  --email admin@exemple.dz --org "Ma Collectivité" --plan business
```

Les organisations sont isolées par `org_id` (RLS évaluée en ADR 0010) ; le
quota de jobs et la rétention des artefacts découlent du `billing_plan`
(`free`, `pro`, `business`, `enterprise` — voir `api/core/` profils).

## 6. Purge & rétention applicative

- **Artefacts de simulation** : purge automatique quotidienne (beat Celery
  `purger_resultats_expires`) selon la rétention du plan.
- **Caches reconstruisibles** (`data/.gpkg_cache`, `data/.shared_cache`) :
  purge quotidienne `purger_caches_locaux` (rétention 7 j) — jamais des données.
- **État local → DB** : `scripts/migrer_etat_local_vers_db.py` (idempotent,
  `--dry-run` disponible) pour les bassins manuels et conventions déjà en base.
- **Purge manuelle d'une org** : supprimer les lignes `organizations` en cascade
  SQL **uniquement** après export validé — procédure à documenter par tenant.

## 7. Diagnostic d'un job bloqué

```bash
# État des jobs (file + workers)
docker compose exec web python -c "from workers.celery_app import celery_app as c; \
  i=c.control.inspect(); print(i.active()); print(i.reserved())"

# Job en base : status / progress / dernière MAJ
docker compose exec db psql -U swmm_app -d swmm_platform \
  -c "SELECT id, job_type, status, progress, updated_at FROM jobs ORDER BY created_at DESC LIMIT 10;"
```

- `pending` sans worker : vérifier `celery_workers` dans `/ready`, puis
  `docker compose logs worker`.
- `running` figé : le worker réconcilie les orphelins au démarrage
  (`worker_ready` → `reconcilier_jobs_orphelins`) ; au-delà de
  `max_simulation_minutes`, la tâche s'auto-interrompt (contrôle coopératif).
- Annulation : `POST /api/v1/jobs/{id}/cancel` (révoque la tâche Celery).
- File Redis pleine : `docker compose exec redis redis-cli INFO memory` ;
  purger avec précaution (`FLUSHDB` détruit les jobs en file — à n'utiliser
  qu'après constat d'incohérence avérée).

## 8. Incidents types

| Symptôme | Cause probable | Action |
|---|---|---|
| `/ready` → `unhealthy`, base | Postgres saturé ou arrêté | `docker compose logs db` ; disque (§disque) ; redémarrer `db` |
| `degraded` redis | Redis down | `docker compose restart redis` ; jobs restent `pending` (reprise auto) |
| `degraded` storage | MinIO indisponible | `docker compose restart minio` ; vérifier `MINIO_ROOT_PASSWORD` |
| `degraded` celery_workers | worker mort/bloqué | `docker compose logs worker` ; `docker compose restart worker` ; jobs orphelins soldés au redémarrage |
| Disque plein | logs/volumes/artefacts | `docker system df` ; rotation json-file déjà bornée (10 Mo ×3) ; purger `data/.shared_cache` ; agrandir volume |
| 429 sur login/sync/upload | rate limiter Redis ou mémoire | normal — fenêtre glissante ; si Redis down, repli mémoire par process |
| `/metrics` → 404 | normal hors réseau interne | scrape depuis le réseau Docker ou `Authorization: Bearer $METRICS_TOKEN` |
| Simulation 422 « apports DWF » | apports estampillés sur ancienne version GPKG | `POST /api/v1/apports/{id}/revalider` après revérification du nœud |
| Job `failed` masqué en 503 (dev eager) | corrigé — le endpoint renvoie 202 si le job est `failed` | lire `GET /api/v1/jobs/{id}` pour la cause réelle |

## 9. Observabilité

- **Logs** : JSON structurés (`LOG_FORMAT=json`), `X-Request-ID` propagé
  jusqu'aux tâches Celery ; `docker compose logs -f web worker`.
- **Métriques** : `GET /metrics` (P1-53) — HTTP, jobs, simulations par plan,
  état Celery ; protégé loopback/IP privées ou `METRICS_TOKEN`.
- **Tableau de bord** : `docker compose --profile monitoring up -d` →
  Grafana `http://127.0.0.1:3000` (admin : `GRAFANA_ADMIN_PASSWORD`),
  4 vues : API, jobs, base, stockage.
- **Erreurs externes** : `SENTRY_DSN` facultatif (P1-54) — filtrage des
  secrets systématique (`api/core/error_tracking.py`).

## 10. Journal des exercices

| Date | Exercice | RTO | RPO | Constat |
|---|---|---|---|---|
| 2026-12-01 | Restauration complète P1-58 | ~40 s main + exécution (base témoin `swmm_restore_test` sur pile compose dev) | quotidien (cron 02:30) | **Succès** — `backup.sh` : pg_dump chiffré + miroir MinIO chiffré ; restauration DB : 26 tables, comptages identiques ; archive S3 : sentinelle `restore-test.txt` restaurée à l'identique. Correctifs apportés au script : variable `MC_HOST_*` → `MINIO_ENDPOINT` (conflit avec l'alias implicite `mc`), `--overwrite` retiré, `weekly/`/`monthly/` créés avant rétention. Reste : rejouer sur sauvegarde de production réelle et stockage `BACKUP_DIR` externe |

## 11. Contacts

- Mainteneur applicatif : Dr Abdelhakim KELLOUCHE
- Escalade infrastructure : à compléter par l'exploitant

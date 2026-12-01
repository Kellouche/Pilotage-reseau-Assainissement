# ADR 0012 — Déploiement : compose mono-hôte d'abord, orchestrateur plus tard ; sauvegarde pg_dump + MinIO chiffrée

- **Statut :** Acceptée
- **Date :** 2026-12-01
- **Portée :** infrastructure de production, exploitation, reprise

## Contexte

La cible initiale est un mono-hôte (VPS/serveur de l'exploitant) sans
équipe DevOps dédiée. Il faut un chemin de mise en production simple,
réversible et documenté, sans préjuger d'une migration vers un
orchestrateur (Kubernetes) dont les contraintes (stockage objet,
ordonnanceur, ingress) sont déjà couvertes par les abstraction
existantes (ADR 0004 stockage S3, ADR 0005 conteneurisation).

## Décision

1. **Mono-hôte `docker compose`** : 7 services (`caddy`, `web` ×N
   workers uvicorn, `worker` Celery, `db` PostGIS, `redis`, `minio` +
   `minio-init`), profils `dev` (code monté, mailpit) et `monitoring`
   (Prometheus, postgres-exporter, Grafana — P1-55). Un seul `docker
   compose up -d` ; secrets par `.env` ou `*_FILE` (P1-13).
2. **Orchestrateur différé** : le passage à Kubernetes n'est pas
   engagé ; les prérequis sont déjà en place (stateless, secrets par
   environnement, healthchecks `/health` `/ready`, métriques
   `/metrics`). Réévaluation déclenchée par multi-hôte ou SLA élevé.
3. **Sauvegarde** (`scripts/backup.sh`, P1-57) : `pg_dump` compressé +
   **chiffrement AES-256-CBC/PBKDF2** (`BACKUP_PASSPHRASE` obligatoire),
   miroir du bucket MinIO archivé chiffré, rétention 3 niveaux par liens
   durs (7 j / 4 sem / 6 mois), destination `BACKUP_DIR` hors hôte
   (resynchronisation objet du choix de l'exploitant).
4. **Restauration** : exercice complet documenté dans
   `docs/RUNBOOK.md` (P1-58) — déchiffrement `openssl enc -d`,
   `psql`/`pg_restore` dans une base vierge, re-mirror MinIO, mesure
   RTO/RPO.

## Conséquences

- Exploitation simple : un hôte, un `compose up`, un cron de backup.
- La sauvegarde est chiffrée au repos → le support de backup peut être
  externalisé sans exposer les données.
- Le journal des exercices de restauration dans `RUNBOOK.md` conditionne
  la porte de sortie P1 (RTO/RPO mesurés, pas supposés).

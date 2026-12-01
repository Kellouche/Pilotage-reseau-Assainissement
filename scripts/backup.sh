#!/usr/bin/env bash
# =============================================================================
# DrainPilot 5.2 — Sauvegarde planifiée (P1-57)
#
# Produit, dans $BACKUP_DIR :
#   daily/    — pg_dump (gzip + AES-256) et archive du bucket MinIO, datés ;
#   weekly/   — promotion le dimanche (dimanche = %u == 7) ;
#   monthly/  — promotion le 1er du mois.
# Rétention : 7 quotidiennes / 4 hebdomadaires / 6 mensuelles.
#
# Variables d'environnement requises :
#   BACKUP_DIR            répertoire de destination (hors hôte de prod idéalement,
#                         synchronisé ensuite par rclone/restic/rsync) ;
#   BACKUP_PASSPHRASE     phrase de passe openssl (OBLIGATOIRE — jamais en clair) ;
#   DB_USER / DB_NAME     identifiants PostgreSQL (défauts : .env via compose) ;
#   MINIO_ROOT_USER / MINIO_ROOT_PASSWORD  credentials MinIO.
#
# Planification (cron exemple, tous les jours à 02:30) :
#   30 2 * * *  cd /opt/drainpilot && BACKUP_DIR=/mnt/backup BACKUP_PASSPHRASE=... \
#               scripts/backup.sh >> /var/log/drainpilot-backup.log 2>&1
#
# Le chiffrement utilise `openssl enc -aes-256-cbc -pbkdf2`. Pour restaurer :
#   openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in X.dump.enc | gunzip | psql ...
# =============================================================================
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:?Définir BACKUP_DIR}"
BACKUP_PASSPHRASE="${BACKUP_PASSPHRASE:?Définir BACKUP_PASSPHRASE (chiffrement obligatoire)}"
DB_USER="${DB_USER:-swmm_app}"
DB_NAME="${DB_NAME:-swmm_platform}"
MINIO_ROOT_USER="${MINIO_ROOT_USER:-swmm_minio}"
MINIO_ROOT_PASSWORD="${MINIO_ROOT_PASSWORD:?Définir MINIO_ROOT_PASSWORD}"
S3_BUCKET_NAME="${S3_BUCKET_NAME:-swmm-platform-artifacts}"
COMPOSE="docker compose"

STAMP="$(date +%Y%m%d-%H%M%S)"
JOUR_SEMAINE="$(date +%u)"   # 1=lundi … 7=dimanche
JOUR_MOIS="$(date +%-d)"

mkdir -p "$BACKUP_DIR/daily" "$BACKUP_DIR/weekly" "$BACKUP_DIR/monthly"

log() { echo "[$(date -Is)] $*"; }

# ---------------------------------------------------------------------------
# 1. PostgreSQL — pg_dump compressé puis chiffré
# ---------------------------------------------------------------------------
DUMP_DB="$BACKUP_DIR/daily/drainpilot-db-$STAMP.sql.gz.enc"
log "pg_dump -> $DUMP_DB"
$COMPOSE exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" \
  | gzip -9 \
  | openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_PASSPHRASE \
      -out "$DUMP_DB"
log "pg_dump OK ($(du -h "$DUMP_DB" | cut -f1))"

# ---------------------------------------------------------------------------
# 2. Bucket MinIO — miroir puis archive chiffrée
# ---------------------------------------------------------------------------
DUMP_S3_STAGE="$BACKUP_DIR/.staging-s3-$STAMP"
DUMP_S3="$BACKUP_DIR/daily/drainpilot-s3-$STAMP.tar.gz.enc"
log "mirror MinIO $S3_BUCKET_NAME -> staging"
rm -rf "$DUMP_S3_STAGE"
mkdir -p "$DUMP_S3_STAGE"
$COMPOSE exec -T minio sh -c 'true' >/dev/null 2>&1 || true   # minio sans mc : miroir via conteneur mc
# NB : ne pas nommer la variable MC_HOST_* — mc l'interpréterait comme un
# alias implicite sans credentials et écraserait le `mc alias set` ci-dessous.
MINIO_ENDPOINT="${MINIO_ENDPOINT:-http://minio:9000}"
MC_IMAGE="${MC_IMAGE:-bitnamilegacy/minio-client:latest}"
MC_NET="${MC_NETWORK:-drainpilot_backend}"
# MSYS_NO_PATHCONV : sous Git Bash, /bin/sh et /backup seraient convertis
# en chemins Windows — le montage -v utilise déjà un chemin hôte Windows.
MSYS_NO_PATHCONV=1 docker run --rm --entrypoint /bin/sh --network "$MC_NET" \
  -e MINIO_ENDPOINT="$MINIO_ENDPOINT" \
  -e MINIO_ROOT_USER="$MINIO_ROOT_USER" \
  -e MINIO_ROOT_PASSWORD="$MINIO_ROOT_PASSWORD" \
  -v "$DUMP_S3_STAGE:/backup" \
  "$MC_IMAGE" -c '
    mc alias set local "$MINIO_ENDPOINT" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" &&
    mc mirror "local/'"$S3_BUCKET_NAME"'" /backup
  '
tar -C "$DUMP_S3_STAGE" -czf - . \
  | openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_PASSPHRASE \
      -out "$DUMP_S3"
rm -rf "$DUMP_S3_STAGE"
log "minio OK ($(du -h "$DUMP_S3" | cut -f1))"

# ---------------------------------------------------------------------------
# 3. Promotions hebdomadaire / mensuelle (liens durs — pas de double espace)
# ---------------------------------------------------------------------------
if [ "$JOUR_SEMAINE" = "7" ]; then
  mkdir -p "$BACKUP_DIR/weekly"
  for f in "$BACKUP_DIR"/daily/drainpilot-*"$STAMP"*; do
    [ -e "$f" ] && ln -f "$f" "$BACKUP_DIR/weekly/$(basename "$f")"
  done
  log "promotion hebdomadaire"
fi
if [ "$JOUR_MOIS" = "1" ]; then
  mkdir -p "$BACKUP_DIR/monthly"
  for f in "$BACKUP_DIR"/daily/drainpilot-*"$STAMP"*; do
    [ -e "$f" ] && ln -f "$f" "$BACKUP_DIR/monthly/$(basename "$f")"
  done
  log "promotion mensuelle"
fi

# ---------------------------------------------------------------------------
# 4. Rétention — 7 quotidiennes / 4 hebdomadaires / 6 mensuelles
# ---------------------------------------------------------------------------
find "$BACKUP_DIR/daily"   -name 'drainpilot-*' -mtime +7  -delete
find "$BACKUP_DIR/weekly"  -name 'drainpilot-*' -mtime +28 -delete
find "$BACKUP_DIR/monthly" -name 'drainpilot-*' -mtime +186 -delete

log "Sauvegarde terminée."

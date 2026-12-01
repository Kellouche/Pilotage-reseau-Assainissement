# ADR 0009 — Stockage et cache des GPKG en environnement multi-conteneurs

- **Statut :** Acceptée
- **Date :** 2026-12-30
- **Portée :** GeoPackage, fichiers d'état locaux, caches, workers Celery

## Contexte

Le produit doit fonctionner avec plusieurs conteneurs sans volume partagé
(ADR 0004 : applications stateless, artefacts sur S3/MinIO). Trois sources de
vérité locales ont été identifiées :

- **Versions GPKG** : déjà content-addressed dans l'`ArtifactStore`
  (`gis/versions/<sha256>/network.gpkg`) avec matérialisation atomique dans
  `data/.gpkg_cache/<sha256>.gpkg` (voir `api/services/gpkg_versions.py`).
  Conforme — le cache local est reconstituable depuis le store.
- **`<gpkg>.conventions.json`** : cache de conventions de topologie,
  signature `(taille, mtime)` **locale au conteneur** → inutilisable entre
  workers, et le mtime diffère après matérialisation.
- **`manual_overrides*.json`** : bassins manuels, état **utilisateur**
  partitionné par `org_id`, non partagé entre conteneurs → perte/divergence.

## Décision

1. **GPKG** : référence durable = `ArtifactStore` (S3/MinIO ou filesystem) ;
   copie de travail = `data/.gpkg_cache/<sha256>.gpkg`, purgeable sans perte
   (re-téléchargement + revérification SHA-256 à la demande).
2. **`conventions_reseau`** (table) : conventions découvertes persistées en
   base, clé = **SHA-256 du contenu GPKG** (content-addressed, identique
   entre conteneurs ; nom `<sha>.gpkg` du cache exploité sans re-hachage,
   repli signature `sig:<taille>:<mtime>`). Le fichier `.conventions.json`
   reste un cache local de second niveau et de repli hors-ligne.
3. **`bassins_manuels`** (table) : état utilisateur en base, séquence
   `bassin_id` par `org_id` (ex-`M_<id>`), `payload` JSON complet. Le JSON
   `data/manual_overrides*` devient un repli hors-ligne et la source de la
   migration initiale (P1-47).
4. **Purge** : tâche Celery `workers.tasks.maintenance.purger_caches_locaux`
   (beat quotidien, rétention 7 j) bornant `.gpkg_cache` et
   `.shared_cache` — répertoires reconstituables uniquement.

## Conséquences

- `web` et `worker` servent le même réseau sans volume partagé ; le
  redémarrage des conteneurs ne perd que des caches reconstituables.
- Toute nouvelle persistance « fichier local » est proscrite : état → base,
  gros objet → `ArtifactStore`, dérivé → cache répertoire purgeable.
- Les tables `bassins_manuels` / `conventions_reseau` sont créées par la
  migration Alembic `g7h8i9j0k1l2` (idempotente, downgrade drop).

# ADR 0011 — État partagé : Redis pour les compteurs, PostgreSQL pour les données, disque pour les caches

- **Statut :** Acceptée
- **Date :** 2026-12-01
- **Portée :** workers uvicorn, workers Celery, limiteur de débit, caches de calcul

## Contexte

En multi-workers (uvicorn `--workers N`, plusieurs réplicas), tout état
conservé en mémoire de process est invisible des autres workers. Trois
besoins coexistent :

- **Compteurs de débit** (rate limiting, anti force-brute login, quotas
  d'upload) : doivent être partagés à l'identique par tous les workers,
  fenêtre glissante, tolérance à la perte acceptable.
- **Données métier** (projets, simulations, jobs, apports DWF) : source
  de vérité unique, cohérence transactionnelle requise.
- **Caches de calcul coûteux** (graphe réseau ~10 000 nœuds, GeoJSON de
  couches, topologie profil) : volumineux, reconstituables, à partager
  entre workers sans les sérialiser en base.

## Décision

1. **Données métier → PostgreSQL** (unique source de vérité, RLS/tenant
   applicatif — ADR 0002/0010). Jamais d'état utilisateur dans Redis.
2. **Compteurs éphémères → Redis** (`api/core/rate_limit.py`, fenêtre
   glissante ZSET, clés `rl:{namespace}:{cle}`). Repli dégradé automatique
   vers une deque en mémoire quand Redis est injoignable (dev/tests) —
   le quota est alors par process, comportement documenté.
3. **Caches de calcul → deux niveaux** (`api/core/shared_cache.py`) :
   L1 mémoire par process + L2 disque `data/.shared_cache/<ns>/` en
   pickle, **clé content-adressée** (SHA-256 du GPKG ou chemin|mtime).
   Une nouvelle version de réseau produit une nouvelle clé → jamais de
   lecture périmée entre workers ; l'éviction est bornée (`max_items`).
   Les répertoires sont reconstituables → purgeables (ADR 0009).
4. **Jobs asynchrones → Redis (broker/result) + table `jobs`** : le
   suivi d'état interroge la base (source unique), le broker ne porte
   que la file.

## Conséquences

- Validé par `scripts/test_multi_workers.py` (P1-61) : 429 login à la
  11ᵉ tentative **cumulée** sur 2 workers ; services L2 « cache
  partage » constatés dans les logs des deux workers.
- Redis indisponible : l'API reste fonctionnelle (repli mémoire pour le
  débit, jobs dégradés) mais les quotas sont multipliés par le nombre de
  workers — alerte `/ready` `degraded` déjà en place.
- Toute nouvelle donnée devant être partagée entre workers passe par la
  base ou par un cache content-adressé ; un dict module-level n'est
  qu'un cache L1, jamais une source de vérité.

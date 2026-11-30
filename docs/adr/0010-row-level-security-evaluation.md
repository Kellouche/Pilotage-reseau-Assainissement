# ADR 0010 — Évaluation Row-Level Security (RLS) PostgreSQL comme défense en profondeur

- **Statut :** Proposée (évaluation documentée — prototype non déployé)
- **Date :** 2026-12-01
- **Portée :** Base de données, isolation multi-tenant (complète ADR 0002)

## Contexte

ADR 0002 a retenu l'isolation logique par `org_id` appliquée côté applicatif
(SQLAlchemy + dépendance `get_current_tenant_org` + stealth 404). C'est la
défense principale et elle est couverte par des tests d'isolation
(`test_auth_multitenant.py`, `test_*_isolation.py`).

La question P1-37 : falloir-il une **seconde ligne de défense** au niveau base
— les politiques **Row-Level Security** de PostgreSQL — de sorte qu'une requête
métier écrite sans filtre `org_id` (bug applicatif futur) soit rejetée par la
base elle-même ?

## Prototype évalué (2 tables représentatives)

```sql
-- Rôle applicatif sans BYPASSRLS
CREATE ROLE swmm_app NOLOGIN;
GRANT swmm_app TO swmm_app_login;

ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_projects ON projects
  USING (org_id = current_setting('app.current_org_id', true)::uuid)
  WITH CHECK (org_id = current_setting('app.current_org_id', true)::uuid);

-- Idem sur simulations (table la plus lue/écrite)
ALTER TABLE simulations ENABLE ROW LEVEL SECURITY;
ALTER TABLE simulations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_simulations ON simulations
  USING (org_id = current_setting('app.current_org_id', true)::uuid)
  WITH CHECK (org_id = current_setting('app.current_org_id', true)::uuid);
```

Côté applicatif, un `event.listens_for(Engine, "begin")` poserait
`SET LOCAL app.current_org_id = '<org>'` par transaction — la valeur devant
être injectée **par session authentifiée**, jamais depuis une entrée
utilisateur.

## Analyse d'impact

| Dimension | Évaluation |
|---|---|
| **Gains** | Une requête oubliant `org_id` ne fuit plus rien (fail-safe) ; protection contre SQLi/ORM bypass ; audit DB possible (`pg_stat_activity`) |
| **Coûts** | `SET LOCAL` par transaction → +1 aller-retour ou hook SQLAlchemy sur chaque `begin()` ; `current_setting` non indexable → le planificateur doit évaluer la policy par ligne (surcoût mesurable sur grosses tables) ; rôles DB à gérer (migration `swmm_app` sans `BYPASSRLS`) ; `FORCE RLS` casse les scripts admin/superuser tant que `app.current_org_id` n'est pas posé ; tests doivent ouvrir des sessions « tenant » |
| **Compatibilité** | Alembic OK (DDL standard) ; SQLite des tests **non concerné** (RLS = PG only) → les tests d'isolation existants restent sur le chemin applicatif ; Celery workers doivent propager `org_id` dans le contexte tâche |
| **Risques** | Oubli de `SET LOCAL` → policy avec `current_setting(..., true)` NULL → **0 ligne** (fail-closed, sécuritaire mais pannes silencieuses difficiles à diagnostiquer) ; connexion poolée réutilisée entre tenants → obligation de `SET LOCAL` **à chaque transaction** (pas `SET` de session) |

## Mesure à réaliser avant généralisation (plan)

1. Activer RLS sur `projects` + `simulations` sur une copie de la base de
   production-type ; rejouer les 10 requêtes les plus fréquentes avec
   `EXPLAIN (ANALYZE, BUFFERS)` policies on/off → seuil d'acceptation :
   surcoût < 15 %.
2. Injecter volontairement une requête sans filtre `org_id` → doit renvoyer
   0 ligne (preuve du fail-safe).
3. Vérifier qu'un worker Celery peut traiter une tâche cross-org
   (maintenance) via un rôle `swmm_admin` avec `BYPASSRLS` ou une policy
   `USING (true)` dédiée.

## Décision

**Différée — non généralisée.** L'isolation applicative par `org_id` +
stealth 404 + la suite de tests d'isolation constituent aujourd'hui la
défense suffisante pour le MVP (cf. porte de sortie P0/P1). RLS reste une
**seconde ligne de défense** à activer lorsque :

- la charge le permet (mesure < 15 % sur requêtes chaudes), et
- le contexte tenant est propagé de façon fiable jusqu'aux workers Celery.

En attendant, deux garde-fous immédiats et peu coûteux sont retenus :

1. **Revue obligatoire** des requêtes métier sans `org_id` (lint SQLAlchemy
   ou revue de code — déjà partiellement couverte par les tests d'isolation).
2. **`pg_stat_activity` / audit** : activer `log_statement` sélectif ou
   pgAudit sur les tables critiques pour détecter toute lecture transverse.

Le prototype SQL ci-dessus et le plan de mesure sont conservés pour une
activation future sans nouvelle conception.

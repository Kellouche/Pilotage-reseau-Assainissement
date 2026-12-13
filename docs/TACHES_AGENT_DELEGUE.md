# Tâches réservées à l'agent délégué

Règles de collaboration : [CLAUDE.md](../CLAUDE.md) §8. Claude Code rédige le prompt ([PROMPT_AGENT_EXTERNE.md](PROMPT_AGENT_EXTERNE.md)), relit, valide et pousse ; l'agent extérieur exécute le périmètre ci-dessous, **rien de plus**.

> D-01 à D-07 ont été exécutées par un sous-agent lancé à tort par Claude Code (écart à la règle corrigée le 2026-12-13). Leurs livrables restent soumis à la relecture de Claude Code. Les tâches suivantes (E-01 à E-03) passent par l'agent extérieur.

Périmètre commun : écrire des **tests** (pytest, `tests/`) qui prouvent ou réfutent les constats de [AUDIT_OFFRE_BET.md](AUDIT_OFFRE_BET.md). Interdit : modifier le moteur hydraulique, le Golden Master, `api/core/quotas.py`, les migrations, ou corriger un défaut trouvé (le signaler seulement). Un test qui échoue parce que le défaut existe est marqué `xfail(strict=True)` avec la référence de la tâche.

| Id | Tâche | Critère d'acceptation | État |
|---|---|---|---|
| D-01 | Test du plafond 15 000 regards sur chaque chemin d'import (GPKG, `.inp`, jeu de données), organisation BET : 15 000 accepté, 15 001 refusé | un test par chemin, message de quota vérifié | fait (relecture en cours) |
| D-02 | Test de simultanéité en voie asynchrone (production) : 3 calculs acceptés, le 4ᵉ refusé (403) | un test, message de quota vérifié | fait (relecture en cours) |
| D-03 | Test de course : deux requêtes parallèles quand 2 calculs sont actifs | résultat mesuré consigné (dépassement ou non) | fait (relecture en cours) |
| D-04 | Test d'absence de filigrane pour BET sur `.inp`, `.rpt`, PDF ordre de mission, rapport diagnostic, extraction ; présence pour Académique et Démo | 5 exports × 3 plans | fait (relecture en cours) |
| D-05 | Test de cohérence tarifaire : montants 45 000 / 450 000 identiques entre `licensing.py`, `proforma.py` et le texte de la landing | échec si une valeur diverge ; pour 12 mois = 450 000 | fait (relecture en cours) |
| D-06 | Test de gating plan : le plan Académique appelle `/analyser-bassins` | résultat mesuré consigné (attendu par l'offre : refus 404) | fait (relecture en cours) |
| D-07 | Inventaire des exports disponibles par format (Shapefile, GeoJSON, `.inp`) : route, plan autorisé, contenu | tableau factuel ajouté en annexe de l'audit | fait (relecture en cours) |

Tâches **conservées par Claude Code** : décisions sur les quotas et la sécurité multi-tenant, corrections de code, relecture des tests rendus, validation navigateur, commit et push.

## Lot suivant — agent extérieur

| Id | Tâche | État |
|---|---|---|
| E-01 | Tests d'isolation multi-tenant de `GET /network/export/geojson` (organisation B ne reçoit jamais le réseau de A) | fait (relu par Claude Code) |
| E-02 | Tests des cas limites du même export (aucun projet, projet archivé, GPKG absent, couche manquante, CRS non WGS84) | fait (relu par Claude Code) |
| E-03 | Contre-lecture indépendante de la matrice de [AUDIT_OFFRE_BET.md](AUDIT_OFFRE_BET.md) : confirmer ou contredire chaque ligne avec la preuve (fichier:ligne), sans rien modifier | fait (relu par Claude Code) |

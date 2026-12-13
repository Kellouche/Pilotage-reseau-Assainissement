# Prompt à remettre à l'agent extérieur — lot E-01 à E-03

Copier-coller le bloc ci-dessous tel quel dans l'agent extérieur, depuis la racine du dépôt, sur la branche `feat/P2-42-conformite-offre-bet`.

```text
Tu interviens sur le dépôt DrainPilot (SaaS FastAPI d'assainissement, multi-tenant). Langue de travail : français.
Avant toute action, lis CLAUDE.md (§1, §5, §6, §8), docs/AUDIT_OFFRE_BET.md et docs/TACHES_AGENT_DELEGUE.md.

PÉRIMÈTRE : exécute uniquement E-01, E-02 et E-03 ci-dessous. Rien d'autre.

INTERDIT
- modifier api/, src/, static/, templates/, workers/, config/, migrations, tests/test_golden_master.py,
  tests/data/golden_dataset/, CLAUDE.md ; corriger un défaut trouvé (le consigner seulement) ;
- git commit, git push, --force, --no-verify ; lire ou committer .env, clés, *.db, *.gpkg, uploads/, output/, exports/ ;
- lancer la suite complète (elle est longue et déjà lancée ailleurs) : lance seulement tes fichiers de test.
- utiliser le Python système : toujours .venv/Scripts/python.

CONTEXTE
- Route à tester : GET /api/v1/network/export/geojson, fichier api/routes/network_export_geojson.py. Elle exporte les couches
  « regards » et « canalisations » du GPKG du réseau actif de l'organisation, en GeoJSON WGS84 (champ type_objet).
  Réservée aux plans disposant de has_custom_reports (BET, Régies) hors essai ; sinon 404 « Ressource introuvable. ».
- Règle d'isolation : ressource d'une autre organisation = 404 (jamais 403), aucune fuite d'existence.
- Modèle de fixtures à réutiliser : tests/test_p2_42_offre_bet.py (organisations, jeton, GPKG temporaire, monkeypatch de
  api.services.simulation_service.resoudre_gpkg_effectif_pour_projet).

TÂCHES
E-01 — tests/test_offre_bet_geojson_isolation.py : deux organisations BET actives A et B, chacune avec son projet et son GPKG
  distinct (codes de regards différents). Vérifier que le jeton de A ne reçoit que les entités de A, celui de B que celles de B,
  et qu'aucun code de l'autre organisation n'apparaît. Vérifier aussi qu'un rôle viewer suffit et qu'une requête anonyme est rejetée.
E-02 — tests/test_offre_bet_geojson_limites.py : aucun projet → 404 ; projet archivé seul → 404 ; GPKG introuvable → 404 ;
  GPKG avec une seule couche (regards) → 200 sans erreur ; GPKG en CRS projeté (ex. EPSG:32631) → coordonnées reconverties en
  WGS84 ; en-tête Content-Disposition avec nom de fichier ASCII sûr (nom de projet avec accents et espaces).
E-03 — contre-lecture en lecture seule de la matrice de docs/AUDIT_OFFRE_BET.md : pour chacune des 7 lignes, dis si tu confirmes
  ou contredis, avec la preuve (chemin:ligne). Signale en particulier toute erreur factuelle. Ne modifie pas le document :
  rends tes constats dans ton compte rendu.

RÈGLES D'ÉCRITURE DES TESTS
- En-tête de fichier obligatoire (Projet / Auteur Dr Abdelhakim KELLOUCHE / Date de création / Date de modification / Objet),
  600 lignes max par fichier, noms métier en français.
- Un test qui échoue parce qu'un défaut existe : @pytest.mark.xfail(strict=True, reason="E-0x …"). Ne rends jamais un test
  vert artificiellement : le résultat mesuré compte.
- Vérifie : .venv/Scripts/python -m pytest -q tests/test_offre_bet_geojson_*.py puis .venv/Scripts/python -m ruff check tests.

COMPTE RENDU ATTENDU
Par tâche : fichier créé, résultat mesuré (passe / xfail + cause), défauts découverts, avec chemin:ligne. Aucun chiffre inventé.
Ne présente rien comme fait si tu ne l'as pas exécuté.
```

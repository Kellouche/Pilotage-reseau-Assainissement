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

---

# Prompt à remettre à l'agent extérieur — lot F-01 à F-03

Copier-coller le bloc ci-dessous tel quel, depuis la racine du dépôt, sur la branche `fix/P2-42-mnt-analyser-bassins`.

```text
Tu interviens sur le dépôt DrainPilot (SaaS FastAPI d'assainissement, multi-tenant). Langue de travail : français.
Avant toute action, lis CLAUDE.md (§1, §5, §6, §8), docs/TACHES_AGENT_DELEGUE.md (lot F) et le « Backlog P2-42 » de docs/TODO_ROADMAP_V2.md.

PÉRIMÈTRE : exécute uniquement F-01, F-02 et F-03 ci-dessous. Rien d'autre.

INTERDIT
- modifier api/, src/, static/, workers/, config/, migrations, tests/test_golden_master.py, tests/data/golden_dataset/, CLAUDE.md ;
  corriger un défaut trouvé (le consigner seulement) ;
- git commit, git push, --force, --no-verify ; lire ou committer .env, clés, *.db, *.gpkg, uploads/, output/, exports/ ;
- lancer la suite complète : lance seulement tes fichiers de test ; ne jamais arrêter un serveur que tu n'as pas démarré ;
- utiliser le Python système : toujours .venv/Scripts/python.

CONTEXTE
- Route : POST /api/v1/mnt/analyser-bassins (api/routes/mnt.py), paramètres dem_path, contour_interval, force_refresh.
  Elle vient d'être corrigée (elle renvoyait 500 sur tout MNT valide). Garde : require_module("C") et rôle engineer.
  Cache module global _cache_mnt, durée 3600 s : réinitialise-le entre tests (DELETE /mnt/cache ou _cache_mnt["contours"]=None).
- Fixtures à réutiliser : tests/test_offre_bet_gating_mnt.py (fixture mnt_valide, helper _appeler) et tests/test_extraction_pochoir.py
  (_creer_contexte, _creer_gpkg_reseau, _h, _uid, _supprimer_contexte). Export GeoJSON : api/routes/network_export_geojson.py.
- Règle d'isolation : ressource d'une autre organisation = 404 (jamais 403).

TÂCHES
F-01 — tests/test_mnt_analyser_bassins.py : MNT valide → 200, source « nouvelle_analyse », contours.features non vide, statistiques
  cohérentes avec le MNT de test ; dem_path absent → 404 ; raster sans CRS → 400 (message sur la projection) ; contour_interval
  différent (ex. 5.0 vs 20.0) → nombre de niveaux différent ; deuxième appel sans force_refresh → source « cache » ; avec
  force_refresh=true → « nouvelle_analyse ».
F-02 — tests/test_mnt_analyser_bassins_acces.py : viewer → refus ; anonyme → 401 ; organisation sans module C → 404 « Ressource
  introuvable. ». Consigne dans ton compte rendu (sans corriger, sans test vert artificiel) : (a) dem_path est un chemin serveur libre
  fourni par l'appelant — un chemin hors du répertoire de données est-il lisible ? teste avec un MNT temporaire hors uploads ;
  (b) le cache global est-il servi à une autre organisation ? teste : org A analyse, org B appelle avec un autre dem_path sans
  force_refresh. Si (b) renvoie les contours de A, écris le test en xfail strict avec reason « F-02 … ».
F-03 — tests/test_offre_bet_geojson_couches.py : GPKG dont les couches s'appellent autrement (ex. « noeuds », « troncons ») →
  mesure ce que renvoie GET /api/v1/network/export/geojson ; si le résultat est vide ou erroné alors que le réseau existe,
  xfail strict avec reason « F-03 … » ; sinon test vert normal.

RÈGLES D'ÉCRITURE DES TESTS
- En-tête de fichier obligatoire (Projet / Auteur Dr Abdelhakim KELLOUCHE / Date de création / Date de modification / Objet),
  600 lignes max, noms métier en français.
- Ne rends jamais un test vert artificiellement : le résultat mesuré compte.
- Vérifie : .venv/Scripts/python -m pytest -q tests/test_mnt_analyser_bassins*.py tests/test_offre_bet_geojson_couches.py
  puis .venv/Scripts/python -m ruff check tests.

COMPTE RENDU ATTENDU
Par tâche : fichier créé, résultat mesuré (passe / xfail + cause), défauts découverts avec chemin:ligne. Aucun chiffre inventé.
Ne présente rien comme fait si tu ne l'as pas exécuté.
```

# Audit de l'offre « Bureau d'études (BET) » — promesses de la page d'accueil vs code

Date : 2026-12-13 · Périmètre : section `#tarifs` de [templates/landing.html](../templates/landing.html) (lignes 264-285), carte BET uniquement.
Méthode : **lecture statique du code** (aucun test dynamique encore exécuté). Les points marqués « à prouver » sont confiés à l'agent délégué (voir [TACHES_AGENT_DELEGUE.md](TACHES_AGENT_DELEGUE.md)).

Légende : ✅ tenu et vérifié dans le code · ⚠️ tenu en partie ou formulation excessive · ❌ non tenu.

| # | Promesse affichée | Verdict | Constat (preuve) |
|---|---|---|---|
| 1 | 45 000 DZD/mois, 450 000 DZD/an « 2 mois offerts » | ✅ | 10 × 45 000 = 450 000. Appliqué dans [api/core/licensing.py](../api/core/licensing.py) (`calculate_default_amount_dzd`) et [api/core/proforma.py](../api/core/proforma.py). Les trois endroits (landing, licensing, proforma) répètent les chiffres en dur : risque de dérive. |
| 2 | Rapports certifiés officiels sans filigrane | ⚠️ → reformulé (P2-42) | Absence de filigrane : tenue sur `.inp`, `.rpt`, PDF ordre de mission, rapport diagnostic, extractions. « Certifié / officiel » n'a aucun mécanisme (ni signature, ni visa) : la carte est reformulée. **Le « logo BET » n'existe dans aucun livrable** (seule mention : commentaire de `quotas.py`) : ne pas le promettre. Réserve : `/network/export/inp` ne pose aucun filigrane (backlog). |
| 3 | Audit capacitaire & MNT complet | ⚠️ | `/mnt/analyser-bassins` protégée par `require_module("C")` : le BET y accède. `has_mnt_analysis` n'est appliqué par aucune route (Académique non bloqué). `require_feature` n'est utilisé que depuis P2-42, par l'export GeoJSON. **Nouveau : la route renvoie un 500 sur tout MNT valide** (`mnt.py:149`, `'dict' object has no attribute 'empty'`) : la promesse « analyse MNT » n'est pas tenue en l'état. |
| 4 | Jusqu'à 15 000 regards / projet | ⚠️ | Plafond `max_nodes=15000` appliqué à l'import par jeu de données ([api/routes/network_datasets.py](../api/routes/network_datasets.py)) et dans [api/routes/network.py](../api/routes/network.py) ligne 639. L'endpoint `upload_network_gpkg` (ligne 335) n'appelle pas directement le contrôle : à prouver par test sur chaque chemin d'import (GPKG, `.inp`, jeu de données). |
| 5 | Jusqu'à 3 calculs SWMM simultanés | ✅ (risque de course à prouver) | `/simulations/run` est asynchrone par défaut (`lancer_run_async`) et applique le plafond (`pending/queued/running`, 3 pour le BET). La voie synchrone sans contrôle de simultanéité n'existe que derrière `SIM_SYNC_FOR_TESTS` (tests) : **correction d'un constat initial erroné**. Reste le contrôle « compter puis créer », non atomique : deux requêtes parallèles pourraient dépasser 3 (à prouver). |
| 6 | Export Shapefile, GeoJSON & SWMM .inp | ✅ depuis P2-42 | `.inp` tenu. Shapefile via l'extraction pochoir. GeoJSON : nouvel export du réseau `GET /network/export/geojson`, réservé aux plans à livrables sans filigrane (BET/Régies hors essai), isolé par organisation (E-01), cas limites testés (E-02). Limite : seules les couches nommées exactement `regards` et `canalisations` sont exportées. |
| 7 | « Choisir l'offre BET » (`/register?plan=bet`) | ✅ depuis P2-42 | L'inscription crée un essai de 14 jours borné au périmètre Démo (`plan_effectif` : 2 000 regards, filigrane) ; le profil BET complet s'applique à l'activation de la licence. La carte l'annonce. |

## Incohérence hors périmètre BET, relevée en passant

`licensing.py` facture le plan Exploitation 180 000 DZD/mois, alors que la landing annonce des modules à l'année (650 000 DZD/an pour le pack). À traiter dans l'audit de l'offre Régies.

## Décisions attendues du propriétaire

1. **Tranché (propriétaire, 2026-12-13)** : reformuler, sans mécanisme de certification, en valorisant l'existant.
2. ~~Voie synchrone `/run`~~ : sans objet (test uniquement). Reste à décider si l'on traite la course (verrou) seulement si le test D-03 la confirme.
3. Essai BET : restreindre le périmètre (recommandation : plafond de regards et filigrane conservés pendant l'essai).
4. **Tranché (propriétaire, 2026-12-13)** : créer l'export GeoJSON du réseau.

---

## Annexe D-07 : inventaire des exports par format

Date : 2026-12-13 · Méthode : lecture des décorateurs de routes (`api/routes/`). « Plan autorisé » = dépendance réellement posée sur la route ; le filigrane dépend de `has_custom_reports` (BET et Régies : vrai ; Démo et Académique : faux).

| Format | Route | Plan autorisé | Contenu |
|---|---|---|---|
| `.inp` | `GET /api/v1/simulations/download/inp` (`api/routes/simulations_exports.py:64`) | Tous plans (`get_tenant_context`) ; filigrane sauf BET/Régies | Modèle SWMM de la simulation autorisée, ou assemblé à la volée pour un bassin |
| `.inp` | `GET /api/v1/network/export/inp` (`api/routes/network_geo.py:783`) | Tous plans (rôle viewer) ; aucun filigrane appliqué dans cette route | Modèle SWMM assemblé du réseau actif |
| Shapefile | `POST /api/v1/projets/{project_id}/extraction-pochoir` (`api/routes/extractions.py:35`) | Tous plans (tenant) ; filigrane sauf BET/Régies (prouvé D-04) | Zip thématique : `{nom}_regard.shp` (+ sidecars), `{nom}.gpkg`, `manifeste.json` |
| GeoJSON | `GET /api/v1/network/orphelins/geojson` (`api/routes/network_geo.py:162`) | Tous plans (viewer) | Nœuds et tronçons orphelins |
| GeoJSON | `GET /api/v1/clusters/{cluster_id}/geojson` (`api/routes/clusters.py:499`) | Tous plans (viewer, stealth 404) | Réseau du bassin avec ordre topologique |
| GeoJSON | `GET /api/v1/qualite/anomalies.geojson` (`api/routes/qualite.py:452`) | Tous plans (viewer) | Anomalies localisées (points ; filtres type/sévérité/statut) |
| GeoJSON | `GET /api/v1/projets/{project_id}/aux-layers/{layer_id}/geojson` (`api/routes/aux_layers.py:296`) | Tous plans (tenant) | Couche satellite bornée |
| GeoJSON | `GET /api/v1/network/export/geojson` (`api/routes/network_export_geojson.py:40`) | **En cours** : `require_feature("has_custom_reports")` (BET/Régies) + viewer | Regards et canalisations du réseau actif |

Autres exports hors des trois formats (non détaillés) : `.rpt`, PDF (ordre de mission, rapport diagnostic), CSV des anomalies, JSON (vérité terrain, journal d'audit, export RGPD), artefacts de résultats.


## Annexe A — Inventaire factuel des exports par format (tâche D-07)

Date : 2026-12-13 · Méthode : lecture du code des routes (préfixe `/api/v1`) ; le comportement du filigrane est vérifié par les tests [test_offre_bet_filigrane.py](../tests/test_offre_bet_filigrane.py). L'export GeoJSON général du réseau (`/network/export/geojson`) est en cours de création : il n'est pas inventorié ici.

« Plan autorisé » : aucune de ces routes n'est restreinte par le plan de l'organisation (aucun appel à `require_feature` ni contrôle de plan) ; seul le filigrane varie selon `has_custom_reports` (absent en BET et Régies, présent en Académique et Démo). Le rôle minimal est celui exigé par la route.

| Format | Route | Rôle minimal | Plan autorisé | Contenu | Filigrane Académique / Démo |
|---|---|---|---|---|---|
| Shapefile | `POST /projets/{project_id}/extraction-pochoir` puis `GET /artifacts/download?key=…` (URL renvoyée) | utilisateur authentifié (pas de contrôle de rôle) | tous | ZIP : un `.shp` par thème (`{nom}_regard.shp`, `{nom}_conduite.shp`, …), un `.gpkg` fusionnant les thèmes et le polygone pochoir, `manifeste.json` ; limité au polygone fourni, EPSG:4326 par défaut | oui : champ `filigrane` du manifeste et `LISEZMOI.txt` |
| Shapefile (réseau entier) | aucune route | — | — | pas d'export Shapefile du réseau complet : seule l'extraction par pochoir produit des `.shp` | — |
| GeoJSON | `GET /qualite/anomalies.geojson` | viewer | tous | anomalies de qualité localisées (WGS84), filtrables par type, sévérité, statut | non |
| GeoJSON | `GET /network/orphelins/geojson` | viewer | tous | regards orphelins du projet actif | non |
| GeoJSON | `GET /clusters/{cluster_id}/geojson` | viewer | tous | un bassin (conduites tracées depuis l'exutoire) et son ordre topologique | non |
| GeoJSON | `GET /projets/{project_id}/aux-layers/{layer_id}/geojson` | utilisateur authentifié | tous | une couche SIG satellite importée par l'utilisateur, bornable (`bounds`) | non |
| SWMM `.inp` | `GET /simulations/download/inp` | utilisateur authentifié | tous | modèle du bassin ou de la dernière simulation autorisée (assemblé à la volée si `cluster_id` fourni) | oui : en-tête de commentaires `;;` |
| SWMM `.inp` | `GET /network/export/inp` | viewer | tous | modèle de l'ensemble du réseau actif (`.inp` d'origine s'il existe à côté du GPKG, sinon assemblé) | **non : aucun filigrane appliqué** (défaut D-04b, test `xfail` strict) |
| SWMM `.rpt` | `GET /simulations/download/rpt` | utilisateur authentifié | tous | rapport SWMM de la simulation autorisée | oui : bannière en tête |
| CSV | `POST /qualite/export-csv` | viewer | tous | anomalies de qualité, écrit en arrière-plan dans `exports/` | non |

Constats : (1) aucune différenciation de plan sur les formats SIG ; (2) la promesse « Shapefile » ne vaut que pour l'extraction par pochoir ; (3) `/network/export/inp` contourne le filigrane des plans Académique et Démo.

*Contre-lecture E-03 (agent extérieur, 2026-12-13) : lignes 1, 4, 5 confirmées ; lignes 2, 3, 6, 7 corrigées ci-dessus.*

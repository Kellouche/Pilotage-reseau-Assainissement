# Discussion — Import de réseaux SANS projection (mode « local »)

> Document de travail pour consultation multi-agents.
> Statut : **en discussion, rien d'implémenté**.
> Contexte : DrainPilot 5.2 — plateforme SWMM (FastAPI + SQLite + Leaflet).

---

## 1. Problème posé

Aujourd'hui, tout fichier réseau (`.inp` SWMM ou `.gpkg` GeoPackage) **sans projection
déclarable** est **rejeté à l'import** (HTTP 400) sauf si l'utilisateur saisit un code
EPSG. Proposition utilisateur : **accepter ces fichiers**, désactiver le fond
cartographique et afficher le réseau dans son repère brut (x, y) avec une simple
échelle et une grille.

## 2. État actuel (vérifié dans le code)

| Étape | Comportement actuel | Référence |
|---|---|---|
| Upload `.inp`, CRS non détectable | Rejet 400 ; le frontend redemande une fois via `prompt()` puis abandonne | `api/routes/network.py` (~l. 388), `static/js/app/gestion_projet.js` (~l. 220) |
| Upload `.gpkg`, `gpkg_contents.srs_id` absent/0 | Idem : `detecter_crs_gpkg` → `None` → 400 sauf `crs` fourni → `appliquer_crs_gpkg` | `api/routes/network.py` (~l. 416-437), `api/services/gpkg_versions.py` |
| Détection `.inp` | Heuristique du convertisseur : `crs_source ∈ {utm, lambert, wgs84, defaut, absent}` ; `defaut`/`absent` = échec | `conv_summary["crs_source"]` |
| Affichage carte | Chaque couche lue en GeoPandas est **reprojetée en EPSG:4326** si `gdf.crs` existe ; sinon les coordonnées brutes sont envoyées telles quelles → Leaflet les interprète comme lat/lon → affichage faux/vide | `api/routes/layers.py` (~l. 197-225) |
| Fond de carte | Tuiles OpenStreetMap en dur | `static/js/map/map_core.js:14`, `static/js/app/common.js:188` |
| Moteur SWMM | **Ne consomme pas le CRS** — travaille en coordonnées brutes + unités du fichier | `src/domain/moteur_swmm/` |
| Parseur `.inp` (phase 1) | Lit déjà `[OPTIONS] UNIT SYSTEM` (SI/US) → conversions d'unités | `api/services/inp_parser.py` |

## 3. Impact hydraulique et scientifique

**Le CRS ne sert qu'à la visualisation et aux mesures spatiales** (longueurs,
surfaces, partition Voronoï, emprises). SWMM utilise les coordonnées brutes et les
unités du fichier : l'hydraulique est **strictement inchangée** par ce chantier.

Deux cas « sans projection » très différents :

| Cas | Coordonnées | Mesures planaires | Verdict |
|---|---|---|---|
| **A. Locales en mètres** (cas typique `.inp` artisanal, coords 0–2000) | Repère d'ingénierie local | Correctes en plan | ✅ Le mode « local » est pertinent |
| **B. En degrés** (`.inp` lat/lon non détecté) | Coordonnées géographiques sans CRS | **Fausses** (1° ≈ 111 km) | ❌ Erreur silencieuse de ~100 km — ne JAMAIS accepter sans garde-fou |

Autres cas limites :

- **Unités US (pieds)** : un `.inp` US a des coordonnées en pieds. On connaît les
  unités via `[OPTIONS]` (phase 1) → conversion possible à l'import. Pour un
  `.gpkg` sans CRS, l'unité est **inconnue** → hypothèse mètres + avertissement,
  ou choix utilisateur m/ft.
- **MNT / pente** : le calcul de pente suppose des coordonnées métriques cohérentes ;
  en coordonnées locales métriques c'est correct.
- **Couches auxiliaires** (images satellite, cadastre — `aux_layers_service.py`) :
  **impossibles sans géoréférencement** → à désactiver masquées en mode local.
- **Voronoï / sectorisation** : calcul plan → fonctionne en coordonnées locales
  métriques, inchangé.

## 4. Options d'implémentation

### Option A — « CRS local » fictif + mode dégradé ✅ (recommandée)

- À l'import sans CRS détectable : **accepter**, estampiller
  `crs_source="local"` (ou `sans_projection=True`) sur le projet/version GPKG.
- Carte : tuiles OSM désactivées, `L.CRS.Simple` ou CRS custom en mètres,
  **grille + échelle en unités fichier**, badge permanent
  « non géoréférencé — mesures en unités fichier ».
- Chaîne GeoPandas inchangée : on saute simplement la reprojection
  (`if gdf.crs` déjà conditionnel) et le frontend affiche les coords brutes.
- Export PDF / panneau qualité : mention « non géoréférencé ».

### Option B — Status quo + UX améliorée

- On garde le rejet 400, mais la modale d'import propose un choix explicite :
  « saisir un EPSG » **ou** « importer sans projection (mode local) ».
- Plus sûr (l'utilisateur choisit consciemment), un cran de friction en plus.

### Option C — Mixte avec garde-fou anti-degrés ✅ (recommandée en durcissement)

- Option A **conditionnée** : accepter sans CRS **uniquement si** les coordonnées
  sont manifestement locales — par ex. hors plage lat/lon plausible
  (`|x| > 180` ou `|y| > 90`, ou coordonnées négatives/grandes).
- Si les coords ressemblent à du lat/lon (|x|<180 et |y|<90 avec décimales) →
  **exiger** un CRS au lieu de silencier une erreur de 100 km.

## 5. Questions ouvertes à trancher

1. **Unités en mode local** :
   - `.inp` → on connaît `[OPTIONS]` → conversion fiable, pas de choix utilisateur.
   - `.gpkg` sans CRS → on suppose **mètres** avec avertissement, ou choix m/ft ?
2. **Périmètre** : mode local pour `.inp` seul, ou `.inp` + `.gpkg` ?
3. **Fonctions désactivées en mode local** : fond de carte, satellite/cadastre
   (aux_layers), tout autre ? Le reste (Voronoï, longueurs, exports) fonctionne.
4. **Garde-fou degrés** : option C obligatoire ou simple avertissement ?
5. **Persistance du drapeau** : `crs_source` sur `Project` ? `GpkgVersion` meta ?
   Les deux ? (impacte la résolution de version pour la simulation).
6. **Comportement carte détaillé** : `L.CRS.Simple` vs transformation custom —
   qui connaît Leaflet + notre pile ? Échelle graduée en « m » ou « unité fichier » ?

## 6. Points d'attention pour les relecteurs

- **Ne pas casser l'existant** : les fichiers avec CRS détectable suivent le
  chemin actuel (reprojection WGS84 → tuiles OSM). Le mode local est un
  **embranchement**, pas un remplacement.
- **Multi-tenant / stealth 404** : aucune donnée inter-org exposée par le flag.
- **Tests** : conversion `.inp` sans CRS, `.gpkg` srs_id=0, coords type lat/lon
  (rejet), units US→mètres, rendu carte (Playwright : tuiles absentes, grille
  visible).
- **Doc utilisateur** : le mode local doit être expliqué (mesures « en unités
  fichier », pas de fond de carte).

## 7. Fichiers probablement touchés (estimation)

- `api/routes/network.py` — assouplir les 400, propager `crs_source`
- `api/services/gpkg_versions.py` — `detecter_crs_gpkg`, `appliquer_crs_gpkg`
- `api/routes/layers.py` — court-circuiter la reprojection si `crs=None` (déjà
  conditionnel, à vérifier pour le `total_bounds` et le filtrage spatial)
- `static/js/map/map_core.js`, `static/js/app/common.js` — bascule CRS/basemap
- `static/js/app/gestion_projet.js` — choix « EPSG / local » dans la modale
- `static/js/app/carte_reseau*.js` — grille, échelle, badge « non géoréférencé »
- `api/models*.py` — flag `sans_projection` / `crs_source` sur Project/GpkgVersion
- Tests : `tests/test_inp_import*.py`, nouveau `test_mode_local_sans_projection.py`

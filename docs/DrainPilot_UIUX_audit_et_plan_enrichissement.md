# DrainPilot 5.2 — Audit UI/UX & plan d'enrichissement (front uniquement)

> **Périmètre** : `templates/`, `static/css/`, `static/js/` (présentation et interactions).
> **Interdit** : `src/`, `api/`, `workers/`, `alembic/`, `config/`, tout contrat d'API et tout module de calcul/analyse (SWMM, Voronoï, Horton, qualité, garde-fou).
> **Méthode** : audit statique du dépôt (clone de `master`, scan du code et des gabarits). Je n'ai pas vu l'application rendue : les points marqués *(à confirmer visuellement)* demandent une capture d'écran.

---

## 1. Diagnostic en bref

DrainPilot a déjà une base solide : thème sombre slate cohérent dans le cockpit, Plus Jakarta Sans + JetBrains Mono, un module de dialogues maison (`dialogues.js`), un partial de recherche (`palette_recherche.html`), 790 tests et des specs Playwright. Le vrai écart avec un SaaS « pro » n'est pas le goût, c'est **l'industrialisation du front** : aucun système de design, tout est en style inline.

### Chiffres relevés dans le code

| Indicateur | Valeur | Lecture |
|---|---|---|
| Attributs `style="…"` dans `templates/` | **1 171** | Impossible d'harmoniser ou de thémer sans tout toucher |
| Dont `topbar.html` / `modal_simulation.html` / `modal_resultats_simulation.html` | 104 / 214 / 198 | Les trois pires fichiers |
| `onclick=` inline / `onmouseover=` inline | 194 / 24 | Les survols sont codés en JS inline au lieu de `:hover` |
| `@media` dans tout le CSS | **1** (`cockpit_profils.css`) | Pas de responsive : sidebar figée à 320 px |
| `:focus-visible`, `prefers-reduced-motion`, `prefers-color-scheme` | **0** | Navigation clavier et accessibilité non traitées |
| `aria-*` / `role=` / `alt=` / `tabindex` | 2 / 7 / 0 / 0 | Quasi aucune sémantique d'accessibilité |
| `dir="rtl"` / `lang="ar"` | 0 | Aucun support arabe alors que le public est algérien (ONA, ONM) |
| `alert(` / `confirm(` / `prompt(` dans `static/js` | ~45 / ~13 / ~3 | Dialogues natifs malgré `dialogues.js` existant |
| Échelle de `z-index` | de 1 à **1 000 000** (≈ 30 valeurs ad hoc) | Risque de « guerre de z-index » |
| Variables CSS (`:root`) | uniquement `landing.css` (`--sp-*`) | Le cockpit répète ses couleurs en dur |
| Couleurs les plus répétées | `#94a3b8` ×157, `#38bdf8` ×137, `#f8fafc` ×110, `#cbd5e1` ×96 | Palette de fait, jamais nommée |

### Problèmes par priorité

**P1 — Bloquants pour l'image « pro »**
1. **Quatre identités visuelles** qui cohabitent : landing (clair, Bootstrap, bleu/teal `--sp-*`), login (dégradé sombre + carte blanche), cockpit (slate sombre, accent `#38bdf8`), et du **legacy** (`static/styles.css` en `#1a73e8` sur dégradé gris-bleu ; `templates/map.html` avec son propre CSS, fonds `#1a1a2e`/`#16213e` et le titre « SWMM Platform - Hydraulic Expert »). Le `body` du cockpit est `#1a1a2e` alors que la topbar et la sidebar sont `#0f172a` : deux noirs différents côte à côte.
2. **Styles inline massifs** : chaque bouton réécrit sa bordure, son fond et son survol. Résultat : incohérences de rayon (4, 6, 8, 9999 px), de tailles de texte (0.62 à 1.1 rem) et de survols.
3. **Dialogues natifs** (`alert`/`confirm`/`prompt`) : cassent l'immersion et ne sont ni stylés ni traduisibles.
4. **Pas de responsive** : tablette terrain (ordres de mission, BMS) inutilisable.

**P2 — Qualité perçue**
5. **Topbar surchargée** : sélecteur de projet, pastille bassin avec badge BV + badge fiabilité + bouton reset, pastille DWF masquée « pour compatibilité », pastille BMS, popover, puis la zone utilisateur. Trop d'états concurrents sur 52 px de haut.
6. **Sidebar = liste de cases à cocher** : couches, légende et sous-types d'ouvrages sont mélangés ; la légende (cercles de couleur non interactifs) ressemble à des filtres. Les sections « 1. Réseau physique », « 2. Hydrologie… » ne se replient pas par accordéon *(à confirmer visuellement)*.
7. **Emoji utilisés comme icônes** (⛽, ➤…) mélangés avec Font Awesome : rendu variable selon l'OS (surtout Windows), alignement approximatif.
8. **Dépendances CDN** (Font Awesome 6.4.0, Leaflet via unpkg, Chart.js via jsDelivr, Bootstrap et Google Fonts sur landing/login) : lenteur, indisponibilité en réseau d'entreprise ou intranet ONA, et traçage tiers (cf. `docs/06_CONFORMITE_DONNEES_PERSONNELLES.md`).
9. **~50 `<script>` chargés un par un** avec versionnement manuel `?v=5.2.x` : chargement lent et oublis de bump possibles.

**P3 — Opportunités d'originalité** (voir §4)

---

## 2. Règles d'or de non-régression (à respecter à chaque PR)

1. **Ne jamais renommer un `id`** ni une classe utilisée par le JS (`#f-conduites`, `#topbar-bassin-pill`, `#btn-project-state`…). On *ajoute* des classes, on ne remplace pas les identifiants. Avant de supprimer un `style=""`, vérifier `grep -rn "getElementById('<id>')" static/js`.
2. **Aucun changement dans les appels `fetch`/WebSocket** ni dans les payloads : le front reste un consommateur passif.
3. **Les JS qui écrivent du style** (`element.style.display = …`) restent la source de vérité pour l'affichage/masquage : ne pas les contredire par du CSS `!important`.
4. **Filet de sécurité** : lancer les specs `e2e/` (Playwright) après chaque lot, plus un jeu de captures de référence (`toHaveScreenshot`) sur 6 écrans (landing, login, cockpit vide, cockpit avec réseau, modale simulation, résultats).
5. **Lots petits** : un fichier de gabarit migré = une PR. Ne jamais migrer `topbar` + `sidebar` + modales dans le même commit.

---

## 3. Plan d'enrichissement par phases

| Phase | Objectif | Effort | Impact | Risque |
|---|---|---|---|---|
| **F0** | Garde-fous (captures de référence, inventaire des `id` utilisés par le JS) | 0,5 j | Sécurise tout le reste | Nul |
| **F1** | Tokens de design + thème unique | 1–2 j | ★★★★★ | Faible |
| **F2** | Bibliothèque de composants (boutons, pastilles, cartes, modales, formulaires, toasts) | 3–4 j | ★★★★★ | Faible |
| **F3** | Migration progressive des styles inline (topbar → sidebar → modales) | 4–6 j | ★★★★ | Moyen (IDs) |
| **F4** | Remplacement des `alert/confirm/prompt` + notifications (toasts) | 1 j | ★★★★ | Faible |
| **F5** | Cockpit : topbar allégée, sidebar à accordéon + recherche, légende dédiée, KPI strip, palette Ctrl+K | 3–5 j | ★★★★★ | Moyen |
| **F6** | Responsive tablette/mobile + mode « terrain » | 2–3 j | ★★★★ | Moyen |
| **F7** | Accessibilité (clavier, focus, contrastes, ARIA, mouvement réduit) | 2–3 j | ★★★★ | Faible |
| **F8** | Bilingue FR/AR (RTL) | 3–4 j | ★★★★★ en contexte algérien | Moyen |
| **F9** | Landing, login, onboarding « premier calcul en 5 minutes » | 2–3 j | ★★★★★ conversion | Faible |
| **F10** | Signature visuelle originale (voir §4) | 3–5 j | ★★★★★ différenciation | Faible |
| **F11** | Performance front (auto-hébergement des CDN, bundle, `defer`) | 2 j | ★★★ | Moyen |

**Ordre recommandé** : F0 → F1 → F2 → F4 → F5 → F3 (en continu) → F9 → F7 → F10 → F6 → F8 → F11.
Les quick wins visibles en une semaine : F1 + F2 + F4 + F9.

---

## 4. Idées d'originalité (propres au métier de l'assainissement)

Ce sont des éléments **purement de présentation** : ils lisent des données déjà renvoyées par l'API.

1. **Ruban de vigilance ONM** : un liseré de 3 px sous la topbar dont la couleur suit le niveau d'alerte actif (Jaune / Orange / Rouge). Quand un BMS est chargé, toute l'interface « porte » l'état de crise sans ajouter un seul bouton. Remplace avantageusement la pastille BMS isolée.
2. **Écoulement animé proportionnel** : sur la carte, pointillés animés le long des conduites dont la vitesse suit `Q(t)/Qmax` du Time Slider (le calcul existe déjà). Désactivé si `prefers-reduced-motion`.
3. **Bandeau « Pouls du réseau »** en haut du cockpit : 4 à 5 indicateurs (score qualité, nœuds débordés, conduites en charge, erreur de continuité, fiabilité garde-fou) avec mini-sparkline. Les données sont déjà affichées ailleurs ; on les rassemble.
4. **Esthétique « plan d'ingénieur »** pour le profil en long et le rapport A4 : cartouche (titre, projet, échelle, date, indice de révision), trame millimétrée discrète, typographie mono pour les cotes. Reconnaissable instantanément par un hydraulicien et très différenciant face aux SaaS génériques.
5. **Mode « Salle de crise »** : plein écran sombre, chiffres géants, carte + hydrogramme uniquement, pour les cellules de crise ONA/protection civile pendant un BMS.
6. **Mode « Terrain »** (tablette) : gros boutons, contraste élevé, ordre de mission en une main.
7. **Couleurs sémantiques hydrauliques** unifiées (voir tokens) : bleu = écoulement normal, ambre = vigilance/mise en charge, rouge = débordement, violet = trop-plein, vert = STEP/rétention. La même couleur dit la même chose sur la carte, les badges, les graphiques et le rapport.
8. **Thème par organisation** (logo + couleur d'accent ONA, commune, bureau d'études) via une variable CSS `--brand`. À ne faire que si les champs existent déjà côté profil ; sinon hors périmètre (touche le backend).
9. **États vides illustrés** avec micro-copy métier (« Aucun réseau chargé — glissez un GeoPackage ou un .inp, ou ouvrez un modèle EPA de démonstration »).
10. **Checklist d'onboarding** persistante dans la sidebar : 1 charger un réseau · 2 lancer le diagnostic · 3 détecter les bassins · 4 lancer une simulation · 5 exporter le rapport.

---

## 5. Corrections détaillées et code prêt à copier

### 5.1 F1 — Tokens de design (`static/css/tokens.css`, à charger en premier)

```css
:root {
  /* Surfaces (un seul noir de fond, trois niveaux d'élévation) */
  --bg-0: #0b1220;      /* fond de page / carte */
  --bg-1: #0f172a;      /* topbar, sidebar */
  --bg-2: #162033;      /* cartes, modales */
  --bg-3: #1e293b;      /* champs, survols */
  --line: rgba(255,255,255,.10);
  --line-strong: rgba(255,255,255,.18);

  /* Texte */
  --text-1: #f8fafc;
  --text-2: #cbd5e1;
  --text-3: #94a3b8;    /* ≥ 4.5:1 sur --bg-1 : OK pour du texte courant */

  /* Marque */
  --brand: #38bdf8;
  --brand-strong: #0284c7;
  --brand-soft: rgba(56,189,248,.14);

  /* Sémantique hydraulique */
  --ok: #34d399;        /* conforme, STEP */
  --warn: #fbbf24;      /* vigilance, mise en charge */
  --danger: #f87171;    /* débordement, erreur */
  --special: #a78bfa;   /* trop-plein, ouvrages spéciaux */
  --alert-yellow: #facc15;
  --alert-orange: #fb923c;
  --alert-red: #ef4444;

  /* Forme */
  --r-sm: 6px; --r-md: 10px; --r-lg: 14px; --r-pill: 9999px;
  --shadow-1: 0 2px 8px rgba(0,0,0,.25);
  --shadow-2: 0 12px 36px rgba(0,0,0,.55);

  /* Typographie */
  --font-ui: 'Plus Jakarta Sans', system-ui, -apple-system, 'Segoe UI', sans-serif;
  --font-mono: 'JetBrains Mono', ui-monospace, Menlo, Consolas, monospace;
  --fs-xs: .72rem; --fs-sm: .82rem; --fs-md: .92rem; --fs-lg: 1.05rem; --fs-xl: 1.4rem;

  /* Espacement (échelle de 4) */
  --sp-1: 4px; --sp-2: 8px; --sp-3: 12px; --sp-4: 16px; --sp-6: 24px;

  /* Couches (remplace les 30 z-index ad hoc) */
  --z-map-ui: 1000;
  --z-panel: 1500;
  --z-topbar: 2500;
  --z-popover: 2800;
  --z-modal: 3000;
  --z-toast: 4000;
  --z-blocking: 5000;   /* overlays de verrouillage simulation/chargement */
}

body { background: var(--bg-0); color: var(--text-1); font-family: var(--font-ui); }
```

**Action immédiate** : remplacer `background: #1a1a2e` (body, `cockpit.css`) par `var(--bg-0)` ; supprimer `static/styles.css` et `templates/map.html` s'ils ne sont plus servis (vérifier les routes avant, côté lecture seule uniquement).

### 5.2 F2 — Composants de base (`static/css/components.css`)

```css
/* Bouton */
.btn-dp { display:inline-flex; align-items:center; gap:var(--sp-2); padding:6px 12px;
  border-radius:var(--r-md); border:1px solid var(--line-strong); background:rgba(255,255,255,.05);
  color:var(--text-1); font:600 var(--fs-sm)/1 var(--font-ui); cursor:pointer;
  transition:background .15s, border-color .15s, transform .05s; }
.btn-dp:hover { background:var(--brand-soft); border-color:var(--brand); }
.btn-dp:active { transform:translateY(1px); }
.btn-dp--primary { background:linear-gradient(135deg,var(--brand-strong),#0369a1); border-color:transparent; }
.btn-dp--primary:hover { filter:brightness(1.1); background:linear-gradient(135deg,var(--brand-strong),#0369a1); }
.btn-dp--danger { border-color:var(--danger); color:var(--danger); }
.btn-dp--ghost { background:transparent; border-color:transparent; color:var(--text-3); }
.btn-dp--sm { padding:4px 8px; font-size:var(--fs-xs); }
.btn-dp:disabled { opacity:.45; cursor:not-allowed; }

/* Pastille / badge */
.pill { display:inline-flex; align-items:center; gap:6px; padding:2px 9px; border-radius:var(--r-pill);
  font:700 var(--fs-xs)/1.4 var(--font-ui); border:1px solid var(--line-strong); color:var(--text-2);
  background:rgba(255,255,255,.05); }
.pill--brand  { color:var(--brand);  border-color:rgba(56,189,248,.35); background:var(--brand-soft); }
.pill--ok     { color:var(--ok);     border-color:rgba(52,211,153,.35); background:rgba(52,211,153,.12); }
.pill--warn   { color:var(--warn);   border-color:rgba(251,191,36,.40); background:rgba(251,191,36,.12); }
.pill--danger { color:var(--danger); border-color:rgba(248,113,113,.40); background:rgba(248,113,113,.12); }

/* Carte / section de sidebar */
.card-dp { background:var(--bg-2); border:1px solid var(--line); border-radius:var(--r-lg); padding:var(--sp-4); }

/* Chiffres techniques */
.num { font-family:var(--font-mono); font-variant-numeric:tabular-nums; }
```

**Exemple de migration** (topbar, bouton sélecteur de projet) — on garde l'`id` et le `onclick` :

```html
<!-- AVANT : ~600 caractères de style + onmouseover/onmouseout -->
<!-- APRÈS -->
<button id="btn-project-state" class="btn-dp" onclick="montrerModalProjet(true)"
        title="Changer de réseau ou charger un modèle officiel EPA">
  <i class="fas fa-folder-open" aria-hidden="true"></i>
  <span id="topbar-project-label" class="truncate">Projet de réseau</span>
  <i class="fas fa-chevron-down" aria-hidden="true"></i>
</button>
```

```css
.truncate { max-width:170px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
```

### 5.3 F4 — Fin des dialogues natifs

`dialogues.js` expose déjà `dialogueAlerte`, `dialogueNotifier` et `dialogueConfirmer`. Deux étapes :

1. **Remplacement mécanique des `alert(msg)`** par `dialogueAlerte(msg, 'info')` (ou `'erreur'` quand le texte l'indique).
2. **`confirm()` → asynchrone** : le code appelant doit passer en `async/await`.

```js
// AVANT
if (!confirm('Supprimer cette simulation ?')) return;

// APRÈS (dans une fonction async)
const ok = await dialogueConfirmer({
  titre: 'Supprimer la simulation',
  message: 'Cette action est irréversible.',
  type: 'danger',
  libelleValider: 'Supprimer',
  libelleIgnorer: 'Annuler'
});
if (!ok) return;
```

Pour les messages non bloquants (enregistrement réussi, copie, filtre appliqué), ajouter un **toast** discret (coin bas-droit, 4 s, `--z-toast`) plutôt qu'une modale. Les `prompt()` (3 occurrences) deviennent de petites modales à champ texte.

> Piège : une fonction qui devient `async` change son moment de retour. Vérifier les appelants qui utilisent sa valeur de retour avant de migrer.

### 5.4 F5 — Cockpit

**Topbar (cible : 3 zones lisibles)**
- **Gauche** : logo + projet. **Centre** : pastille bassin unique avec le badge de fiabilité *dans* le menu déroulant (pas en 3 badges alignés). **Droite** : simulation, aide, profil.
- Supprimer `#topbar-dwf-pill` (« conservé masqué pour compatibilité ») **uniquement** si aucun JS ne le référence encore (`grep topbar-dwf`) ; sinon le laisser et le sortir du flux visuel.
- Le BMS devient le **ruban de vigilance** (§4.1) : le détail (popover, ordre de mission) s'ouvre au clic sur le ruban.

**Sidebar**
- Passer chaque volet en accordéon (`<details class="sb-section" open>`) : Réseau physique · Hydrologie · Contrôle qualité · Couches auxiliaires.
- Ajouter un champ « Filtrer les couches… » en tête (filtrage CSS/JS pur sur les libellés).
- **Séparer légende et filtres** : la légende (sous-types d'ouvrages) devient un petit contrôle Leaflet « Légende » repliable en bas-gauche de la carte, au lieu de lignes ressemblant à des cases à cocher.
- Remplacer les emoji d'icônes par des icônes Font Awesome (`fa-gas-pump`, `fa-arrow-right`) ou des SVG inline pour un rendu identique sur tous les OS.
- Compteurs (`badge-orphelins-count`, `badge-subcatchments-count`) alignés à droite avec `.pill`.

**KPI strip (« Pouls du réseau »)**

```html
<div id="kpi-strip" class="kpi-strip" role="status" aria-live="polite">
  <div class="kpi"><span class="kpi__label">Score qualité</span><span class="kpi__val num" id="kpi-score">--</span></div>
  <div class="kpi"><span class="kpi__label">Nœuds débordés</span><span class="kpi__val num" id="kpi-flood">--</span></div>
  <div class="kpi"><span class="kpi__label">Erreur continuité</span><span class="kpi__val num" id="kpi-cont">--</span></div>
</div>
```

```css
.kpi-strip { display:flex; gap:var(--sp-3); padding:var(--sp-2) var(--sp-4); background:var(--bg-1);
  border-bottom:1px solid var(--line); }
.kpi { display:flex; flex-direction:column; min-width:96px; }
.kpi__label { font-size:var(--fs-xs); color:var(--text-3); text-transform:uppercase; letter-spacing:.05em; }
.kpi__val { font-size:var(--fs-xl); font-weight:800; }
```

Les `kpi-*` sont alimentés par un petit JS qui **relit les valeurs déjà présentes dans le DOM ou les réponses déjà reçues** ; aucun nouvel endpoint.

**Palette de commandes Ctrl+K** : `palette_recherche.html` existe déjà. La rendre globale (ouvrir un projet, lancer un diagnostic, aller à un regard, basculer une couche, exporter le rapport) avec raccourcis affichés.

**Ruban de vigilance ONM**

```css
#vigilance-ribbon { height:3px; background:transparent; transition:background .3s; }
body[data-vigilance="jaune"]  #vigilance-ribbon { background:var(--alert-yellow); }
body[data-vigilance="orange"] #vigilance-ribbon { background:var(--alert-orange); }
body[data-vigilance="rouge"]  #vigilance-ribbon { background:var(--alert-red); box-shadow:0 0 12px var(--alert-red); }
```

Le JS qui gère déjà `topbar-bms-pill` ajoute simplement `document.body.dataset.vigilance = niveau`.

**Écoulement animé** (Leaflet, classes CSS sur les polylines)

```css
.conduite-flow { stroke-dasharray:6 8; animation:flow var(--flow-speed,1.6s) linear infinite; }
@keyframes flow { to { stroke-dashoffset:-14; } }
@media (prefers-reduced-motion: reduce) { .conduite-flow { animation:none; } }
```

### 5.5 F6 — Responsive

```css
@media (max-width: 1024px) {
  #sidebar { position:absolute; inset:0 auto 0 0; transform:translateX(-100%); z-index:var(--z-panel);
             width:min(88vw,340px); max-width:none; flex-basis:auto; transition:transform .25s; }
  #app-workspace.sidebar-open #sidebar { transform:none; box-shadow:var(--shadow-2); }
  #saas-topbar .hide-md { display:none; }
}
@media (max-width: 640px) {
  .modal-dp { width:100vw; height:100dvh; border-radius:0; }
  .kpi-strip { overflow-x:auto; }
}
```

À prévoir : un bouton « Panneau » dans la topbar (le mécanisme `sidebar-collapsed` existe déjà dans `cockpit.css`, il faut seulement l'exposer sur tablette). Ajouter `viewport-fit=cover` pour les encoches iOS si le cockpit est utilisé en PWA.

### 5.6 F7 — Accessibilité

```css
:focus-visible { outline:2px solid var(--brand); outline-offset:2px; border-radius:var(--r-sm); }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration:.001ms !important; transition-duration:.001ms !important; }
}
.sr-only { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); white-space:nowrap; }
```

Checklist :
- Boutons icône seule : `aria-label` obligatoire (`×`, ⏷, reset bassin…).
- Modales : `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, piégeage du focus, fermeture avec Échap, retour du focus à l'élément déclencheur (à vérifier aussi dans `dialogues.js`).
- Pastilles d'état : ne pas coder l'information **uniquement par la couleur** ; ajouter une icône ou un libellé (« Vigilance orange »).
- Contrastes : `--text-3` (#94a3b8) passe sur `--bg-1`, mais pas en petit corps (< 0.72 rem) sur `--bg-3` : relever à `--text-2` pour les libellés de formulaires.
- Titres : un seul `<h1>` par page ; hiérarchie h2/h3 dans les modales.
- Cibles tactiles ≥ 40 × 40 px sur tablette.
- Graphiques Chart.js : fournir un résumé texte (`aria-label` ou tableau masqué) des valeurs clés.

### 5.7 F8 — Arabe / RTL

1. `<html lang="fr" dir="ltr">` piloté par un sélecteur de langue ; `lang="ar" dir="rtl"` pour l'arabe.
2. **Propriétés logiques** dans le nouveau CSS : `margin-inline-start`, `padding-inline-end`, `inset-inline-start`, `border-inline-end` au lieu de `left/right`.
3. Chaînes extraites dans `static/i18n/fr.json` et `ar.json`, avec `data-i18n="cle"` sur les libellés ; `dialogues.js` et les toasts lisent le même dictionnaire.
4. Police arabe : ajouter `Noto Sans Arabic` ou `IBM Plex Sans Arabic` dans `--font-ui`. Les nombres techniques restent en chiffres occidentaux et en `--font-mono`.
5. Carte et graphiques ne s'inversent pas ; seules les interfaces (sidebar, topbar, modales) se miroitent. Les icônes directionnelles (flèches, chevrons) doivent s'inverser.

### 5.8 F9 — Landing, login, onboarding

**Landing** (le hero actuel est correct mais très textuel) :
- Remplacer le pill-badge d'une ligne (« Conçu pour les Bureaux d'Études VRD, Régies… ») par 3 pastilles courtes : *Bureaux d'études · Régies · Directions de l'Hydraulique*.
- Un hero en **deux colonnes** : promesse courte à gauche, **capture ou courte vidéo du cockpit** (carte + profil en long HGL) à droite. C'est l'élément le plus convaincant pour un public technique.
- Raccourcir le sous-titre à 2 lignes ; déplacer le Fascicule 70, les vitesses 0,6–3,0 m/s et les détails dans les cartes fonctionnalités.
- Bandeau de preuves : 790 tests, erreur de continuité < 0,2 %, SWMM 5.2.4, hébergement/isolation multi-tenant. Ajouter des logos ou témoignages réels dès qu'ils existent (ONA, bureaux d'études).
- Tarifs en DZD : tableau comparatif avec plan recommandé mis en avant, FAQ et CTA « Demander une démo » en plus de l'essai.
- Unifier la landing avec le cockpit via les tokens (même bleu, même typographie, même rayon).

**Login / inscription** :
- Colonne gauche visuelle (réseau stylisé, baseline), colonne droite formulaire.
- Bouton afficher/masquer le mot de passe, message d'erreur lié au champ (`aria-describedby`), état de chargement sur le bouton.
- Lien « Mot de passe oublié » seulement s'il existe déjà côté backend.

**Onboarding** : checklist en 5 étapes (§4.10) + modèle EPA de démonstration préchargeable en un clic (la bibliothèque de benchmarks existe déjà).

### 5.9 F10 — Signature « plan d'ingénieur » (profil en long et rapport A4)

```css
.plan-sheet { background:#0b1220;
  background-image:linear-gradient(rgba(56,189,248,.06) 1px,transparent 1px),
                   linear-gradient(90deg,rgba(56,189,248,.06) 1px,transparent 1px);
  background-size:24px 24px; border:1px solid var(--line-strong); }
.plan-cartouche { display:grid; grid-template-columns:2fr 1fr 1fr 1fr; border-top:1px solid var(--line-strong);
  font:500 var(--fs-xs)/1.4 var(--font-mono); color:var(--text-2); }
.plan-cartouche > div { padding:6px 10px; border-inline-start:1px solid var(--line-strong); }
```

Champs du cartouche : projet · tronçon (regard amont → aval) · échelle H/V · date · indice de révision. Même cartouche dans `rapport_print.js` pour le PDF A4.

### 5.10 F11 — Performance front

1. **Auto-héberger** Font Awesome (sous-ensemble), Leaflet, Chart.js et les polices dans `static/vendor/` (réduit la dépendance aux CDN et le traçage tiers).
2. Ajouter `defer` aux scripts applicatifs quand l'ordre est préservé, ou regrouper avec **esbuild** (un bundle `app.min.js`, cache-busting par hash de contenu) pour supprimer les `?v=5.2.x` manuels.
3. Charger Chart.js et le module rapport à la demande (`import()` au premier usage).
4. Les GeoJSON volumineux (+11 000 tronçons) : afficher un indicateur de progression dans l'overlay de chargement existant ; côté rendu, préférer le canvas Leaflet (`preferCanvas: true`) *(à confirmer : peut déjà être actif)*.

---

## 6. Plan de migration des styles inline (F3), ordre conseillé

1. `topbar.html` (104 styles) — le plus visible.
2. `sidebar_engineering.html` (55).
3. `modal_simulation.html` (214) et `modal_resultats_simulation.html` (198) — les deux plus gros ; découper par onglet.
4. `modal_apports_dwf.html` (86), `modal_cotes_suspectes.html` (53), `panel_profil_long.html` (40), `modal_simulation_options.html` (39).
5. Pages `qualite.html`, `aide.html`, `index.html`.
6. En dernier : styles écrits par JS (`innerHTML` avec `style="…"` dans `static/js/app/*.js`) — à remplacer par des classes utilitaires, au fil des modifications.

Méthode par fichier : (a) lister les `id` utilisés par le JS ; (b) remplacer les blocs de style répétés par une classe de `components.css` ; (c) supprimer les `onmouseover/onmouseout` (le `:hover` CSS suffit) ; (d) lancer Playwright + comparer les captures ; (e) commit.

---

## 7. Définition de « terminé » pour chaque écran

- [ ] Aucune couleur hexadécimale en dur : uniquement des `var(--…)`.
- [ ] Zéro `style=""` statique (les `style` écrits dynamiquement par JS pour une position ou une taille restent tolérés).
- [ ] Navigation complète au clavier, focus visible, Échap ferme.
- [ ] Rendu correct à 1920, 1366, 1024 et 768 px.
- [ ] Textes en français sans fautes, avec les mêmes termes métier qu'ailleurs (« regard », « tronçon », « bassin versant »).
- [ ] État vide, état de chargement et état d'erreur conçus (pas seulement l'état nominal).
- [ ] Specs Playwright et captures de référence vertes.
- [ ] Aucun fichier hors `templates/` et `static/` modifié.

---

## 8. Ce que je recommande de faire cette semaine

1. **Jour 1** : F0 + `tokens.css` + `components.css`, charger les deux en tête de `index.html`, `landing.html` et `login.html`.
2. **Jour 2** : migrer `topbar.html` et supprimer les survols inline.
3. **Jour 3** : F4 (dialogues et toasts) + ruban de vigilance.
4. **Jour 4** : sidebar en accordéon avec filtre de couches et légende séparée.
5. **Jour 5** : nouvelle landing (hero deux colonnes avec capture du cockpit) et login refait.

Pour affiner l'audit visuel (hiérarchie réelle, alignements, densité, rendu de la carte), envoie-moi 4 à 6 captures : landing, cockpit avec réseau chargé, modale de simulation, résultats, profil en long, version tablette si elle existe. Je compléterai alors ce document avec des corrections écran par écran.

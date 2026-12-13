# État des normes & références citées dans DrainPilot

> Audit exhaustif demandé le 2026-12-05 — objectif : trancher ensemble, référence par référence, si elle existe / est correctement attribuée / doit être corrigée ou retirée.

## Légende

- ✅ **Légitime** : organisme/document réel, usage correct
- ⚠️ **À vérifier** : existe peut-être mais attribution ou formulation douteuse
- ❌ **Faux / trompeur** : référence présentée comme normative alors qu'elle n'en est pas une
- 🏢 **Contexte client** : usage organisationnel légitime (ONA = client), pas une norme

---

## 1. Fascicule 70 (CCTG)

| Usage | Fichier |
|---|---|
| « Fascicule 70 & Norme Algérienne NP 650 » (email licence) | `api/core/mailer.py:75` |
| « NP 650 / Fascicule 70 » (proforma) | `api/core/proforma.py:235,243` |
| « Fascicule 70 du CCTG » (agent génie civil) | `src/domain/agents_expertise/agent2_geniecivil.py:202` |
| « Prescriptions structurelles de pose (Fascicule 70 / ONA) » | `static/js/app/rapport_sections.js:356-359` |
| Marketing landing | `templates/landing.html:60,100` |

**Statut : ⚠️ À vérifier.** Le CCTG (Cahier des Clauses Techniques Générales) possède bien des fascicules ; le fascicule 70 concerne les « fournitures pour réseaux d'assainissement » — il existe. **Attention** : l'utilisateur parlait de « Fascicule 77 » — le code dit partout **70**, pas 77. À confirmer : est-ce bien le fascicule visé (pose, fournitures) ou une confusion avec un autre fascicule ?

## 2. NP 650 « Norme Algérienne »

| Usage | Fichier |
|---|---|
| **Formule de dimensionnement** `Q = 3.1 · D^2.2` (D en mm, Q en L/s) présentée comme « formule NP 650 » | `src/qualite_reseau_detecteurs.py:271-301` |
| « débits nominaux NP 650 » | `docs/01_PRODUIT_CADRAGE_ET_TARIFICATION.md:30,100,106,153,211` |
| « Module B — Diagnostic autocurage NP 650 » | `static/js/auth/register.js:111` |
| « Conformité NP 650 & Fascicule 70 » (landing) | `templates/landing.html:60,100,229,273,308` |
| `src/qualite_reseau.py:75` — « Phase 3 : Capacite debitaire (NP 650) » | idem |

**Statut : ⚠️ À vérifier — point critique.** Deux questions :
1. **La norme existe-t-elle ?** Il existe une série de « Normes Algériennes » (NA) ; un « NP 650 » dédié à l'assainissement n'est pas une référence courante en France — à confirmer auprès de la documentation algérienne (IANOR / Journal Officiel).
2. **La formule est-elle bien de cette norme ?** `Q = 3.1·D^2.2` ressemble à une formule empirique d'autocurage/débit nominal — si NP 650 n'existe pas ou ne contient pas cette formule, c'est une **attribution erronée** qui engage la responsabilité en rapport d'expertise. À faire valider par un BET/ingénieur algérien.

## 3. ONA — deux sens à démêler

### 3a. ONA comme client / destinataire (légitime) 🏢

| Usage | Fichier |
|---|---|
| « Ordre de mission terrain PDF pour équipes d'astreinte ONA » | `api/routes/simulations_exports.py:258-269`, `src/domain/bms_ordre_mission.py` |
| En-tête « Ministère de l'Hydraulique — Office National de l'Assainissement (ONA) » | `src/domain/bms_ordre_mission.py:152-155`, `src/domain/rapport_diagnostic_story.py:169`, `static/js/app/rapport_sections.js:146` |
| Agents : « Direction Générale (ONA, DRE, Wilaya) » | `src/domain/agents_expertise/agent6_synthese.py:94`, etc. |

### 3b. ONA comme source de norme (problématique) ❌

| Citation | Fichier |
|---|---|
| « **Norme ONA Assainissement** » | `src/domain/agents_expertise/agent2_geniecivil.py:202` |
| « **Standard ONA** » / « **Standard Réglementaire ONA** » pour la pluie décennale | `src/domain/referentiel_pluvio.py:236-252`, `static/js/app/simulation_ui.js:250` |
| « conforme aux **standards ONA / ANRH** » | `api/routes/simulations_exports.py:321`, `src/domain/rapport_diagnostic.py:198` |
| « **guide ONA assainissement** » | `static/js/app/rapport_sections.js:176` |
| « **clapet anti-reflux ONA** » | `src/domain/agents_expertise/agent4_risques.py:115-116` |
| « **BPU ONA 1800 DZD/ml** » (bordereau prix unitaire) | `src/domain/agents_expertise/agent4_risques.py:121` |
| « **normes comptables ONA / DRE** » | `static/js/app/common.js:130` |
| « **contrainte réglementaire ONA** » | `src/domain/rapport_diagnostic_story.py:279` |
| « **Fascicule 70 / ONA** » (présentés comme équivalents) | `static/js/app/rapport_sections.js:356-359` |

**Constat de l'utilisateur : exact.** L'ONA est un office d'exploitation — il ne publie pas de « normes » au sens normatif. Ces formulations doivent être reformulées : soit « référentiel interne ONA » (s'il existe réellement), soit « règles de l'art », soit retirées. **Question à trancher : existe-t-il un document interne ONA (guide d'assainissement, BPU) que le produit peut légitimement citer ?**

## 4. ANRH — Agence Nationale des Ressources Hydriques

| Usage | Fichier |
|---|---|
| « courbes IDF officielles ANRH, Wilaya de Chlef » | `static/js/app/rapport_sections.js:196`, `src/domain/referentiel_pluvio.py` |
| « Paramétrage ANRH Chlef Siège (UHBC) : Montana, Chicago, P24 = 56 mm » | `static/js/app/simulation_ui.js:250` |
| « référentiel ANRH / ONA » | `static/js/app/rapport_sections.js:162-166` |
| Données : `data/referentiel_pluviometrie_algerie.json` | `src/domain/referentiel_pluvio.py:18` |

**Statut : ⚠️ Non confirmé pour les valeurs du projet.** L'ANRH publie des données et bulletins pluviométriques, mais aucune pièce consultée ne confirme les paramètres IDF du JSON station par station. « Courbes IDF officielles » et « certifié » ne doivent pas être employés pour ces valeurs en l'absence de source primaire.

## 5. Valeurs « réglementaires » sans norme citée ❌/⚠️

Des seuils sont présentés comme « réglementaires » ou « de l'art » sans référence vérifiable :

| Valeur | Présentation actuelle | Fichier |
|---|---|---|
| Vitesse d'autocurage **0.6 m/s** (« seuil réglementaire d'auto-curage ») | `src/domain/agents_expertise/agent1_diagnostic.py:122` |
| Plages 0.6–4.0 m/s « conforme aux règles de l'art » | `src/domain/moteur_swmm/analyse_rapport_impl.py:350-360` |
| Pente autocurage **0,2 %** (« seuil usuel ») | `src/qualite_seuils.py:48-52` |
| Vitesse 0.3 < V < 3.0 m/s dans NP 650 | `src/qualite_reseau_detecteurs.py:273` |
| Pluie décennale T=10 ans « standard réglementaire » | `src/domain/referentiel_pluvio.py:236-252` |
| `Q = 3.1·D^2.2`, `V` bornée 0.3–3.0 | `src/qualite_reseau_detecteurs.py:301+` |

**Statut : ⚠️** — ces valeurs sont des **heuristiques d'ingénierie courantes** (autocurage ~0,6 m/s est effectivement une règle de l'art répandue), mais les qualifier de « réglementaires » engage la responsabilité. Recommandation : les présenter comme « seuils d'ingénierie (paramétrables) » sauf si une norme citée les fonde.

## 6. Références légitimes accessoires

| Référence | Usage | Statut |
|---|---|---|
| **Manning-Strickler** | Formule de perte de charge | ✅ Réelle, usage correct |
| **SWMM 5.5 / EPA SWMM** | Moteur de calcul | ✅ Réel (produit EPA) |
| **C250** (classe de charge) | « avaloir siphoïde C250 » | ⚠️ Classe NF EN 124 réelle, mais attribution « ONA » à corriger |
| **BET** | Type de client (Bureau d'Études) | ✅ Contexte commercial, pas une norme |
| **DRE / Wilaya** | Destinataires des rapports | ✅ Contexte institutionnel algérien |
| **Fascicules 1-5** (roadmap archivée) | Volumes du rapport produit | ✅ Nommage interne, sans lien avec le CCTG |

## 7. Inventaire des fichiers à corriger si décision de retrait

- `api/core/mailer.py`, `api/core/proforma.py` — mentions commerciales
- `src/domain/agents_expertise/agent2_geniecivil.py:202` — « Norme ONA Assainissement »
- `src/domain/agents_expertise/agent4_risques.py:115-121` — « ONA », « BPU ONA »
- `src/domain/referentiel_pluvio.py:236-252` — « Standard ONA »
- `src/domain/rapport_diagnostic.py:198`, `api/routes/simulations_exports.py:321` — « standards ONA/ANRH »
- `static/js/app/rapport_sections.js:162-196,356-359` — « guide ONA », « ANRH/ONA », « Fascicule 70/ONA »
- `static/js/app/simulation_ui.js:250`, `common.js:130` — « Standard ONA », « normes ONA/DRE »
- `templates/landing.html`, `static/js/auth/register.js` — marketing « NP 650 », « Fascicule 70 »
- `src/qualite_reseau_detecteurs.py`, `docs/01_*.md`, `README.md`, `TODO.md` — formule NP 650

## Questions à trancher ensemble

1. **NP 650** : existe-t-elle ? La formule `3.1·D^2.2` en est-elle issue ? → sinon reformuler « formule empirique de dimensionnement (à valider) ».
2. **Fascicule 70 vs 77** : confirmer le bon numéro CCTG.
3. **ONA** : quelles mentions sont du contexte client (garder) vs de la pseudo-norme (corriger) ? Y a-t-il un document interne ONA citable ?
4. **ANRH** : la provenance des données IDF/pluviométrie est-elle documentable ?
5. **Seuils d'autocurage** : les présenter comme « règles de l'art paramétrables » plutôt que « réglementaires » ?

## 8. Vérification du référentiel pluviométrique — 2026-12-07

### Sources consultées et portée

| Source | Ce qu'elle établit | Ce qu'elle ne valide pas |
|---|---|---|
| [ANRH — Produits et études](https://anrh.dz/produits/) | L'ANRH produit des données hydroclimatiques, cartes et études. | Aucun paramètre Montana/IDF du JSON n'y est rattaché à une station, une série ou un rapport précis. |
| [ANRH — Pluviométrie](https://anrh.dz/pluviometrie/) | Publication de bulletins/flashs pluviométriques datés. | Ce contenu n'est pas une série longue de maxima annuels ni un tableau IDF stationnel. |
| Benhattab, Bouvier & Meddi (2014), [DOI 10.7202/1027805ar](https://doi.org/10.7202/1027805ar) | Étude évaluée par les pairs d'analyse fréquentielle régionale des maxima journaliers annuels dans le bassin du Chéliff. | Elle ne fournit pas les courbes subjournalières ni les coefficients IDF/Montana des stations de ce JSON. |
| Taibi, Meddi & Mahé (2015), [DOI 10.5194/piahs-369-175-2015](https://doi.org/10.5194/piahs-369-175-2015) | Analyse des pluies extrêmes dans le bassin du Chéliff sur 1971–2010. | Son objet est journalier/régional, pas la validation des paramètres IDF 15 min et P4h du JSON. |
| Touaibia et al. (2022), [DOI 10.1201/9781003262640-21](https://doi.org/10.1201/9781003262640-21) | Chapitre consacré à l'établissement de courbes IDF en Algérie. | Les informations publiques consultables ne permettent pas d'associer les valeurs du projet aux stations listées. |

### Conclusion de provenance

Le fichier [referentiel_pluviometrie_algerie.json](../data/referentiel_pluviometrie_algerie.json) contient 12 stations, des codes, coordonnées, périodes d'observation et paramètres numériques. Son historique de provenance n'est pas traçable : les mentions UHBC/ANRH/ONM et les intitulés de documents qui s'y trouvaient n'étaient pas accompagnés de rapports, d'identifiants de série, de tableaux ou de liens vérifiables. Les codes et périodes d'observation sont donc eux aussi à confirmer, pas seulement les valeurs d'intensité.

Le référentiel et l'interface marquent désormais ces éléments **provisoires et non vérifiés**. Les données numériques n'ont pas été remplacées par une extrapolation. Les périodes de retour sans paramètres complets sont omises; une averse illustrative n'est plus présentée comme une pluie T=20 ans. Une confirmation de l'ANRH/ONM devra fournir, pour chaque station, le code officiel, la série et son millésime, la méthode fréquentielle, la courbe IDF/tabulation des durées et les coefficients de Montana.

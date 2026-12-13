# Plan de rattrapage — audit d'usage par personas (11/12/2026)

> Source : [AUDIT_USAGE_PERSONAS.md](AUDIT_USAGE_PERSONAS.md) (constats F-01 à F-24, contradictions C1 à C8).
> Statut : **proposition**, à valider avant inscription dans [TODO_ROADMAP_V2.md](TODO_ROADMAP_V2.md).

## 1. Objectif et règle de mesure

| | Aujourd'hui | Cible de sortie |
|---|:-:|:-:|
| Moyenne BET (6 critères) | 3,25 | **≥ 3,8** |
| Moyenne exploitant (6 critères) | 2,75 | **≥ 3,5** |
| Plus mauvais critère | 2 (cohérence) | **≥ 3** partout |

Les notes de sortie ne seront pas déclarées : elles seront **remesurées** en rejouant les deux parcours
de l'audit (lot R5, rendu scripté en e2e). Les projections du §5 sont des cibles, pas des résultats.

**Leviers.** La note est tirée vers le bas par trois critères : la cohérence (2/5), la stabilité
fonctionnelle (2,5/5) et l'utilité pour l'exploitant (2,5/5). La stabilité technique (4/5) n'est pas
le problème. Le plan consacre donc l'essentiel de l'effort à des corrections de vérité et de
comportement, pas à de nouvelles fonctions.

**Garde-fous.** Aucun lot ne modifie la physique : le Golden Master reste intact. Les chiffres
corrigés sont ceux de l'**affichage**, alignés sur ce que le moteur calcule réellement.

## 2. Ce que la roadmap couvre déjà, et ce qu'elle ne couvre pas

| Constat | Tâche existante | Couverture |
|---|---|---|
| F-01 fuite inter-organisations | — | **Livré : P0-19** (PR en attente) |
| F-02 RBAC inversé (simulations, terrain) | — | **Non couvert** |
| F-03 / F-04 collaborateurs (mot de passe, rattachement) | P5-20 « membres » (portail client) | Non couvert (P5-20 ne traite pas la sécurité) |
| F-05 modules souscrits non appliqués | P4-10 (accès mobile seulement) | Partiel |
| F-06 chemins serveur exposés | — | **Non couvert** |
| C1-C8 une source par chiffre | — | **Non couvert** |
| F-09 altimétrie synthétique → confiance | P2-28 (PDF : qualité des données) | Partiel (PDF seulement, pas le verdict) |
| F-10 / C6 raccordement virtuel par défaut | P2-28 (PDF : hypothèses) | Partiel (affichage, pas la valeur par défaut) |
| F-11 / C8 aller-retour `.inp` | — | **Non couvert** |
| F-15 / F-17 verdict sans vitesses, prescription | — | **Non couvert** |
| F-16 maître d'ouvrage dans le PDF | P3-42 (synthèse imprimable) | Partiel |
| F-07 / F-19 dérogations perdues, sans justification | P3-11 (UI Contrôle Qualité) | Partiel (UI, pas la persistance) |
| F-08 correction proposée inapplicable | — | **Non couvert** |
| F-12 / F-14 / F-20 / F-24 ergonomie carte et fiches | P3-11, P3-12 | Partiel |
| F-13 / F-23 import (double envoi, messages) | P3-09 (catalogue d'erreurs) | Partiel |
| F-18 écran d'équipe | P5-20 | Couvert, mais en P5 (trop tard) |
| F-21 mode simple de simulation | — | **Non couvert** |
| F-22 libellés internes visibles | — | **Non couvert** |
| `alert()` / états vides / erreurs | P3-07, P3-08 | Couvert, non démarré |
| « Où envoyer les équipes demain ? » | P3-14, P5-13, P5-14 | Couvert, mais en P3/P5 |
| Re-mesure scriptée des parcours | P3-30 | Couvert, non démarré |

**Lecture.** La roadmap couvre en partie, et tard, environ 40 % des constats, surtout l'UX (P3) et les
besoins de l'exploitant (P5). Elle ne couvre **rien** de ce qui pèse le plus sur la note :
les droits (F-02 à F-06), la cohérence des chiffres (C1-C8) et la confiance des verdicts (F-10, F-11, F-15).
Ce n'est pas un défaut de la roadmap : elle a été écrite avant le premier usage de bout en bout.

## 3. Lots de rattrapage

Les identifiants proposés prolongent la numérotation existante : P0-20+ pour la sécurité, P2-31+ pour
la fiabilité, P3-43+ pour l'UX. Les efforts sont en jours-homme et incluent les tests et la validation navigateur.

### R0 — Sécurité et droits (4-5 j) · *débloque le parcours exploitant*

| Id | Tâche | Constat | Effort | Critère d'acceptation |
|---|---|---|:-:|---|
| P0-20 | Matrice rôle × action appliquée : `/simulations/run` réservé à `engineer`+ ; `field_operator` autorisé à déclarer un incident, saisir une inspection, synchroniser | F-02 | 1,5 j | Test paramétré sur toute la matrice (5 rôles × actions) |
| P0-21 | Invitation des collaborateurs : mot de passe à usage unique et changement forcé, ou lien d'invitation ; un compte existant n'est rattaché qu'après son acceptation | F-03, F-04 | 1,5 j | Plus aucune occurrence de `SwmmPass2026!` ; test de non-rattachement |
| P0-22 | Modules souscrits enregistrés à l'inscription et appliqués (`require_feature`), reflétés par `/auth/me` | F-05 | 1 j | Une offre A+B n'accède pas au module C (404) |
| P0-23 | Chemins serveur retirés des réponses API | F-06 | 0,5 j | Test : aucun chemin absolu dans `/network/datasets` |

### R1 — Vérité des chiffres (7-9 j) · *cohérence 2 → 4*

| Id | Tâche | Constat | Effort |
|---|---|---|:-:|
| P2-31 | Une source par chiffre affiché : surface simulée (tampon inclus) partout ; « débordants » et « en charge » distingués ; débordements nuls exclus ; compteur d'anomalies actives unique | C1, C2, C3, C5 | 2 j |
| P2-32 | Regards isolés pris en compte dans le score et le verdict qualité | C4 | 1 j |
| P2-33 | Niveau de confiance : même lecture de l'altimétrie par le contrôle qualité et le moteur ; altimétrie synthétique classée « majeure » ; verdicts nuancés (« à confirmer par levé ») et budget présenté comme ordre de grandeur | C7, F-09 | 2 j |
| P2-34 | Hypothèses par défaut explicites : raccordement virtuel annoncé (ou décoché) ; analyse de sensibilité calculée avec les options de la simulation | F-10, C6 | 1 j |
| P2-35 | Verdict tenant compte des vitesses (érosion et dépôts) ; prescription de surélévation revue par le relecteur hydraulique | F-15, F-17 | 1 j |
| P2-36 | Aller-retour `.inp` reproductible : le raccordement virtuel reste virtuel, plus de préfixe d'exutoire cumulatif | F-11, C8 | 1-1,5 j |

Critère commun : un test par contradiction C1 à C8 compare la valeur affichée à la valeur du moteur.
P2-33 et P2-34 absorbent une partie de **P2-28** (PDF : hypothèses et qualité des données).

### R2 — Des corrections qui tiennent (4-5 j) · *stabilité fonctionnelle 2,5 → 4*

| Id | Tâche | Constat | Effort |
|---|---|---|:-:|
| P2-37 | Dérogations persistées côté serveur (orphelins compris), justification obligatoire et tracée dans le journal d'audit | F-07, F-19 | 1,5 j |
| P2-38 | Corrections proposées seulement si elles sont applicables ; sinon, une action alternative | F-08 | 1 j |
| P3-43 | Fiche de regard rechargée à sa réouverture ; « Recalculer l'audit » avec un retour visible et l'horodatage | F-20, F-24 | 1 j |
| P3-44 | Import : un seul envoi par clic ; diagnostics justes (texte, `.inp`, GPKG) | F-13, F-23 | 1 j |

### R3 — Ergonomie des deux métiers (8-10 j) · *facilité exploitant 2,5 → 3,5*

| Id | Tâche | Constat ou tâche existante | Effort |
|---|---|---|:-:|
| P3-45 | Fenêtre de simulation en **mode simple** (période de retour, bassin, lancer), le reste dans « Avancé » | F-21 | 2 j |
| P3-46 | Couches utiles allumées par défaut ; consigne du profil en long visible ; libellés internes masqués ; client (maître d'ouvrage) saisi pour le PDF | F-12, F-14, F-22, F-16 | 1,5 j |
| P3-47 | Écran d'équipe : inviter, changer un rôle, désactiver (repose sur P0-21) | F-18, sous-ensemble de **P5-20** | 2 j |
| — | **P3-07** (`alert()` → toasts) et **P3-08** (états vides et d'erreur), avancées dans le temps | Existantes | 3-4 j |

### R4 — Valeur pour l'exploitant (8-10 j) · *utilité exploitant 2,5 → 3,5*

| Id | Tâche | Tâche existante | Effort |
|---|---|---|:-:|
| P3-48 | **Liste d'interventions priorisée** (« où envoyer les équipes demain ») : regards et tronçons classés selon les résultats de simulation, les incidents ouverts et les anomalies ; export et assignation | Sous-ensemble de **P5-14** et **P3-14** | 4 j |
| P3-49 | Boucle terrain → bureau sur le web : incident déclaré par l'agent, visible sur la carte et dans la liste, clôturé par le bureau (le mobile hors ligne reste en P4) | Repose sur P0-20 | 3 j |
| P3-50 | Tableau de bord exploitant : incidents ouverts, interventions de la semaine, points noirs récurrents | Sous-ensemble de **P3-14** | 2 j |

### R5 — Remesure (2 j)

| Id | Tâche | Tâche existante |
|---|---|---|
| P3-51 | Parcours BET et régie de l'audit scriptés en Playwright (contrôles de cohérence inclus), grille de notation rejouée, nouveau rapport | Sous-ensemble de **P3-30** |

**Total : 33 à 41 jours-homme**, soit 7 à 8 semaines pour une personne.

## 4. Séquencement et repriorisation

| Semaines | Lots | Point de contrôle |
|---|---|---|
| 1-2 | R0, puis début de R1 | Matrice des droits verte ; P0 bouclée à nouveau |
| 3-4 | Fin de R1, R2 | **Remesure intermédiaire** : cohérence et stabilité fonctionnelle |
| 5-6 | R3 | Parcours exploitant sans aide |
| 7-8 | R4, R5 | Remesure finale, décision de passage en démonstration client |

**À geler jusqu'à la remesure finale** (plusieurs semaines de charge libérées, sans effet mesurable sur la note) :
P3-01 (Vite), P3-02 (CDN locaux), P3-21 à P3-24 (i18n, arabe RTL), P2-25 (mypy), P2-26 (couverture),
P5 hors des sous-ensembles repris ci-dessus.

**À maintenir** : P1-31/32 (CI, prérequis de toute PR) ; P2-01/02 (vérité terrain du contrôle qualité,
en tâche de fond) ; P2-24 seulement sur les fichiers que les lots modifient.

## 5. Projection des notes (à vérifier par R5)

| Critère | BET : avant → cible | Exploitant : avant → cible | Lots |
|---|:-:|:-:|---|
| Facilité d'utilisation | 3,5 → 4 | 2,5 → 3,5 | R3 |
| Ergonomie | 3,5 → 4 | 3 → 3,5 | R2, R3 |
| Utilité | 4 → 4 | 2,5 → 3,5 | R0, R4 |
| Cohérence tableau de bord ↔ rapports | 2 → 4 | 2 → 4 | R1 |
| Stabilité technique | 4 → 4 | 4 → 4 | — |
| Stabilité fonctionnelle | 2,5 → 4 | 2,5 → 3,5 | R2 |
| **Moyenne** | **3,25 → 4,0** | **2,75 → 3,7** | |

Si l'on s'arrête après R0 à R2 (environ 17 j), on vise ≈ 3,8 pour le BET et ≈ 3,3 pour l'exploitant :
le BET devient présentable, l'exploitant pas encore.

## 6. Risques

- **Chiffres qui changent pour les clients existants** (P2-32, P2-33, P2-34) : des verdicts « CONFORME »
  ou « SAIN » vont baisser. C'est voulu, mais il faut l'annoncer (note de version).
- **Valeur par défaut du raccordement virtuel** (P2-34) : la décocher change le résultat d'une simulation
  par défaut. Le Golden Master n'est pas concerné (sa configuration est figée), mais les tests qui
  dépendent de la valeur par défaut devront être relus, sans re-baseliner la physique.
- **R4 sans mobile** : la boucle terrain passe par le web en attendant P4 ; il faut que l'écran soit
  utilisable sur une tablette.

## 7. Décisions attendues du propriétaire

1. Valider le gel listé au §4.
2. Raccordement virtuel : **décoché par défaut**, ou coché mais annoncé en tête des résultats et du PDF ?
3. Les regards isolés doivent-ils pouvoir faire tomber le verdict qualité (P2-32) ?
4. Périmètre de R4 : la liste d'interventions doit-elle inclure une assignation nominative à un agent ?

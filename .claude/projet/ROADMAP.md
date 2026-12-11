# DrainPilot 5.2 — Feuille de route (vue de pilotage)

> Vue synthétique pour orienter le travail. **Source de vérité item par item** :
> [docs/TODO_ROADMAP_V2.md](../../docs/TODO_ROADMAP_V2.md) (cases à cocher, critères d'acceptation, journal §9).
> Vision pluriannuelle : [docs/04](../../docs/04_EXPLOITATION_OPERATIONS_ET_ROADMAP.md) §5.
> Mettre ce fichier à jour quand une phase change de statut.

## 1. État des phases (au 2026-12-11)

| Phase | Objet | Avancement | Reste |
|---|---|---|---|
| **P0** Sécurité & vérité documentaire | Auth, licences, quotas, conformité | 17/18 | P0-04 anti-brute-force login |
| **P1** Industrialisation | Docker, CI, Celery, S3, observabilité | 66/68 | P1-31 verdict Trivy, P1-32 smoke test compose en CI |
| **P2** Fiabilité métier & Contrôle Qualité V2 | Vérité terrain, spec 05, hydrologie explicite | 22/30 | P2-01/02 vérité terrain + métriques P/R/F1, P2-21 sectionnement réel, P2-24 découpage > 600 l., P2-25 mypy, P2-26 couverture, P2-28 PDF hypothèses |
| **P3** UX, accessibilité, i18n | Build front, design system, a11y, FR/AR | démarrée par les correctifs P3-30→P3-41 | socle front (P3-01→06), interactions (P3-07→10), parcours (P3-11→16), a11y, i18n |
| **P4** Mobile offline-first | Flutter, sync, conflits, photos | 0/20 | tout |
| **P5** Produit & API publique | Clés d'API, QGIS, scénarios, copilote IA, facturation | 0/22 | tout |

Travail récent (branches en attente de PR, agrégées dans `local/integration`) : P3-30 e2e, P3-31/33 performance
graphe et profil, P3-32/35 rapport PDF, P3-34/36/38 panneau multi-agents, P3-37/39/40 justesse des agents, P3-41 synthèse imprimable.

## 2. Priorités recommandées (ordre)

1. **Fusionner le stock de branches P3-30→P3-41** sur `master` (PR + CI verte) : c'est de la valeur livrée mais non publiée.
2. **Clore P0/P1** : P0-04 (anti-brute-force, prérequis mise en ligne), P1-32 (smoke test compose), lecture du verdict Trivy.
3. **Prouver la qualité de détection (P2-01/02)** : échantillon vérité terrain validé par un hydraulicien,
   précision/rappel/F1 dans la CI — c'est l'argument commercial n° 1.
4. **P2-28 + P2-24** : rapport PDF honnête sur ses hypothèses ; découper les plus gros fichiers (un lot = une PR, Golden Master identique).
5. **Socle front P3-01/02/07/08** : build Vite, fin des CDN (on-premise hors Internet), toasts et états standard.
6. **Parcours « première valeur en 5 minutes » (P3-12)** et tableau de bord Direction (P3-14) → démonstrations commerciales.
7. Ensuite seulement : **P4 mobile** (pilote terrain 2 équipes), puis **P5** (comparateur de scénarios P5-09, clés d'API, QGIS).

## 3. Jalons business

| Jalon | Condition de sortie | Indicateur |
|---|---|---|
| **J1 — Mise en ligne pilote** | P0 + P1 bouclées, déploiement Docker sur serveur souverain | `/health` 200, sauvegardes testées |
| **J2 — Crédibilité métier** | P2 bouclée, métriques de détection publiées | P/R/F1 ≥ seuils P2-02 |
| **J3 — Produit démontrable** | P3-11/12/14 livrés, a11y sans violation critique | import → score ≤ 5 min |
| **J4 — Premiers revenus** | 2 clients pilotes payants (BET ou régie) | ≥ 2 licences `SP-LIC2` actives |
| **J5 — Terrain** | P4 + pilote 2 équipes × 2 semaines | taux de perte de données = 0 |
| **J6 — Plateforme** | P5 : API publique, QGIS, scénarios | clés d'API actives, comparateur utilisé |

## 4. Règles de pilotage

- Une phase active à la fois ; une tâche `XL` est découpée avant de démarrer.
- Toute découverte hors périmètre → nouvelle ligne au backlog §8 de la roadmap, jamais du travail silencieux.
- Identifiant de tâche dans la branche et le commit : `fix/P3-31-…`, `fix(P3-31): …`.
- **Gel 2027+** (jumeau numérique IoT, IA prédictive, international) tant que le socle 2026 n'est pas audité.

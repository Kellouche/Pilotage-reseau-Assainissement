---
name: tache-roadmap
description: Prend en charge une tâche de la roadmap DrainPilot (identifiant Px-yy, ex. P2-24) ou en crée une nouvelle — lit son critère d'acceptation dans docs/TODO_ROADMAP_V2.md, prépare la branche depuis master, planifie, puis enchaîne réalisation et livraison. À utiliser quand l'utilisateur cite un identifiant de tâche, demande « quelle est la prochaine tâche », ou décrit un travail qui doit être tracé dans la roadmap.
---

# Travailler une tâche de la roadmap

## 1. Identifier la tâche

- Identifiant donné → `grep -n "<Px-yy>" docs/TODO_ROADMAP_V2.md` et lire la ligne complète + sous-points (CA, fichiers).
- « Prochaine tâche » → lire `.claude/projet/ROADMAP.md` §2 (priorités) puis le tableau §1 de la roadmap ;
  proposer **une** tâche avec sa justification.
- Travail nouveau non listé → l'ajouter dans la bonne phase avec le prochain numéro libre
  (`grep -o "P3-[0-9]*" docs/TODO_ROADMAP_V2.md | sort -t- -k2 -n | tail -1`), format :
  `- [ ] **Px-yy · P1|P2|P3 · S|M|L|XL — Titre** : description ; CA : critère vérifiable.`
- Tâche `XL` → la découper en sous-tâches avant de commencer.
- Respecter le gel : rien de la vision 2027+ sans décision explicite du propriétaire.

## 2. Préparer

```bash
git fetch origin
git worktree add -b <type>/<Px-yy>-<desc> ../swmm-wt-<px-yy> origin/master   # ou git switch -c si l'arbre est libre
```

Lire `.claude/projet/CARTE_CODE.md` pour localiser le code, puis les fichiers concernés. Pour une tâche
hydraulique, relire la section correspondante de `docs/03`.

## 3. Réaliser

- Écrire/adapter les tests d'abord quand c'est possible (le CA doit devenir un test).
- Respecter `CLAUDE.md` §5-6 : invariance SWMM, `org_id` + stealth 404, chiffres mesurés, en-têtes, 600 lignes.
- Découverte hors périmètre → nouvelle ligne au backlog §8, pas de travail silencieux.

## 4. Livrer

Enchaîner avec le skill `livrer` (validation complète, journal §9, commit `type(Px-yy): …`, push, lien de PR).

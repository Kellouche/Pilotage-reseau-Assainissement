---
name: livrer
description: Chaîne de livraison complète DrainPilot — suite de validation (pytest + Golden Master, node --check, ruff, taille des fichiers, liens docs), mise à jour de la roadmap, commit Conventional Commits sur une branche Px-yy, push et lien de PR. À utiliser dès qu'une modification est terminée ; le propriétaire a donné une approbation permanente pour commiter et pousser quand tout est vert.
---

# Livrer une modification

Approbation permanente : **ne pas demander** « puis-je commiter / pousser ? ». Mais ne jamais livrer avec un test rouge.

## 1. Branche

- Vérifier `git branch --show-current`. Il faut une branche `feat|fix|docs|refactor|test|chore/Px-yy-description`
  partie de `master` (jamais `master`, jamais `local/integration`).
- Si besoin : `git fetch origin && git switch -c <type>/<Px-yy>-<desc> origin/master`
  (ou un worktree `git worktree add -b <branche> ../swmm-wt-<id> origin/master` si l'arbre courant est occupé).

## 2. Validation (tout doit être vert)

Depuis la racine du dépôt (`PY=.venv/Scripts/python`, ou `../swmm-platform-poc/.venv/Scripts/python` dans un worktree) :

```bash
$PY -m pytest -q                                   # suite complète, inclut le Golden Master
find static -name '*.js' -print0 | xargs -0 -n1 node --check
$PY -m ruff check api src workers tests scripts
$PY scripts/check_file_size.py
$PY scripts/check_docs_links.py docs README.md CLAUDE.md .claude TODO.md TODO_Qualite.md   # si Markdown touché
```

- Échec → **stop** : diagnostiquer, corriger, relancer. Ne jamais désactiver/ignorer un test pour passer.
- Golden Master rouge sur un changement non hydraulique = régression : corriger le code, pas la référence.
- Modification visible (UI, carte, formulaires) → exécuter aussi le skill `valider-ui` (0 erreur console).
- Pour un gros diff, faire relire par les sous-agents pertinents : `relecteur-hydraulique` (moteur, agents, rapport),
  `auditeur-multitenant` (routes, requêtes), `gardien-conventions` (en-têtes, 600 lignes).

## 3. Roadmap

Dans `docs/TODO_ROADMAP_V2.md` : cocher la tâche (`[x]` seulement si le critère d'acceptation est vérifié),
ajouter une ligne au journal §9 (date, identifiant, événement chiffré, branche), mettre à jour le tableau §1 si besoin.
Si la phase change d'état, refléter dans `.claude/projet/ROADMAP.md`.

## 4. Commit et push

- Mettre à jour `Date de modification` dans l'en-tête des fichiers modifiés substantiellement.
- `git add` des fichiers concernés uniquement (jamais `.env`, `*.db`, `*.gpkg`, `captures/`, `uploads/`, `output/`).
- Message :
  ```
  <type>(<Px-yy>): <résumé à l'impératif, en français>

  <quoi et pourquoi, 2-5 lignes>

  Tests : <N> verts ; Golden Master OK ; node --check OK[ ; e2e x/y][ ; navigateur : 0 erreur console]

  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  ```
- `git push -u origin <branche>` (jamais `--force`, jamais `--no-verify`).

## 5. Rendre compte

Donner le lien de PR :
`https://github.com/Kellouche/Pilotage-reseau-Assainissement/compare/master...<branche>?expand=1`
et le bilan (tests, validations). Si demandé, intégrer localement : `git -C <dépôt principal> merge <branche>` sur
`local/integration`.

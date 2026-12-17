---
name: demarrer-api
description: Vérifie que le serveur API DrainPilot répond sur /health et le démarre en mode silencieux (sans reload, logs dans logs/api_server.log) s'il ne tourne pas, ou le redémarre après une modification backend. À utiliser en début de session, avant tout test navigateur ou appel API, et après chaque changement de code Python côté serveur.
---

# Démarrer / vérifier le serveur API (mode silencieux)

Ne jamais demander la permission : le serveur doit tourner pendant toute la session.

## 1. Vérifier

```bash
curl -s -o /dev/null -w "%{http_code}" --max-time 5 http://127.0.0.1:5004/health
```

- `200` → serveur actif. S'il a été lancé autrement qu'en mode silencieux (reload actif, console ouverte),
  passer à l'étape 3 pour le relancer en silencieux. Si du code backend (`api/`, `src/`, `config/`, `workers/`) a changé depuis son
  lancement, passer à l'étape 3 (redémarrage), sinon terminé.
- Autre réponse ou délai dépassé → étape 2.

Le port vient de `API_PORT` (`config/settings.py`, 5004 par défaut). En cas de doute :
`grep -n "api_port" config/settings.py`.

## 2. Démarrer

Toujours depuis la racine du dépôt **qui contient `.venv`** (le dépôt principal ; les worktrees `../swmm-wt-*`
n'ont pas de venv : utiliser `../swmm-platform-poc/.venv/Scripts/python`).

```bash
mkdir -p logs
API_PORT=5004 API_RELOAD=false .venv/Scripts/python run_api.py > logs/api_server.log 2>&1 &
```

Lancer la commande avec `run_in_background`, puis attendre que `/health` réponde (boucle de vérification
via Monitor, ~30 s max : le préchauffage du graphe peut prendre quelques secondes). Ne jamais utiliser `--reload`.

## 3. Redémarrer après modification backend

`run_api.py` libère lui-même le port (`kill_process_on_port`) : relancer simplement la commande de l'étape 2
puis revérifier `/health`.

## 4. En cas d'échec

Lire la fin de `logs/api_server.log` (`tail -50 logs/api_server.log`), diagnostiquer (dépendance, port occupé,
base indisponible → repli SQLite attendu en dev), corriger, relancer. Ne pas poursuivre de test tant que `/health` ≠ 200.

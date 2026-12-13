# Runbook — Version Démo DrainPilot (bêta fermée)

> Périmètre : un seul conteneur (`docker-compose.demo.yml`), sans PostgreSQL, Redis, MinIO ni worker.
> État de validation : démarrage en `APP_ENV=production` + `APP_MODE=demo` testé hors Docker (migrations Alembic sur SQLite vierge,
> inscription, réseau d'exemple, simulation, résultats, 0 erreur hors backlog) ; l'image elle-même est construite par la CI,
> **jamais lancée sur un hôte réel à ce jour**.

## 1. Prérequis

- Un hôte avec Docker Compose et un **disque persistant** (le volume `demo-data` contient la base et les fichiers).
- Un nom de domaine et du HTTPS devant le conteneur (reverse proxy de l'hébergeur, ou Caddy). Le conteneur écoute en HTTP sur 5002.
- Un secret JWT d'au moins 32 caractères : `openssl rand -hex 32`. Il n'est jamais committé ; le garder dans le gestionnaire de secrets de l'hébergeur.

## 2. Déploiement

```
export JWT_SECRET_KEY=<secret de 64 caractères hexadécimaux>
export CORS_ALLOWED_ORIGINS=https://demo.exemple.dz     # origine publique, sans slash final
docker compose -f docker-compose.demo.yml up -d --build
curl -s http://127.0.0.1:5002/ready                      # → status "healthy"
```

L'entrée du conteneur joue `alembic upgrade head` puis démarre **un seul** worker uvicorn (SQLite n'admet pas l'écriture multi-processus).
Ne pas augmenter `UVICORN_WORKERS`.

## 3. Ce que fait la Démo

| Sujet | Comportement |
|---|---|
| Inscription | Gratuite, sans carte, plan forcé `demo`, e-mail considéré vérifié |
| Réseau d'exemple | Chaque nouveau compte reçoit `data/demo_reseau.gpkg` (59 regards, 58 conduites) dans son projet initial |
| Limites | 2 000 regards, 3 projets, 2 comptes, 1 calcul simultané, 5 min par calcul, 50 simulations par mois |
| Exports | Rapport PDF et `.inp` filigranés « version d'évaluation » |
| Hors Démo | Collecte terrain, synchro mobile, ordre de mission : 404 |
| Fin d'essai (J+14) | Création de projets, de comptes et de simulations fermée ; message explicite |
| Purge | Toutes les 6 h, les organisations Démo échues perdent leurs projets, réseaux, simulations, tâches et fichiers. L'organisation, les utilisateurs et le journal d'audit sont conservés |

## 4. Sauvegarde

Tout l'état est dans le volume `demo-data` (`/data/demo.db` et `/data/artifacts/`).

```
# copie cohérente de la base pendant que l'API tourne
docker compose -f docker-compose.demo.yml exec demo python -c "import sqlite3;s=sqlite3.connect('/data/demo.db');d=sqlite3.connect('/data/demo.backup.db');s.backup(d);d.close()"
# archive de tout le volume (base sauvegardée + fichiers)
docker run --rm -v drainpilot-demo_demo-data:/data -v "$PWD":/sauv alpine tar czf /sauv/demo-$(date +%F).tgz -C /data .
```

Fréquence recommandée : une fois par jour, conservation 7 jours, copie hors de l'hôte.

## 5. Restauration

```
docker compose -f docker-compose.demo.yml down
docker run --rm -v drainpilot-demo_demo-data:/data -v "$PWD":/sauv alpine sh -c "rm -rf /data/* && tar xzf /sauv/demo-AAAA-MM-JJ.tgz -C /data && mv /data/demo.backup.db /data/demo.db"
docker compose -f docker-compose.demo.yml up -d
```

## 6. Mise à jour et retour arrière

- Mise à jour : `git pull`, puis `docker compose -f docker-compose.demo.yml up -d --build`. Les migrations sont jouées au démarrage.
- Retour arrière : sauvegarder d'abord (§4), redéployer l'ancienne révision (`git checkout <commit>`), restaurer la sauvegarde si une migration a modifié le schéma.

## 7. Surveillance

- Santé : `GET /health` (vivant) et `GET /ready` (base et stockage). Le conteneur déclare déjà un contrôle de santé.
- Logs : `docker compose -f docker-compose.demo.yml logs -f demo` (JSON en production). Ligne `[purge démo]` à chaque purge.
- Espace disque : surveiller le volume ; les artefacts de simulation sont les plus volumineux.

## 8. Liste de contrôle avant d'inviter les premiers testeurs

- [ ] `/ready` répond « healthy » derrière le HTTPS public
- [ ] Inscription d'un compte réel, ouverture du réseau d'exemple, simulation de bout en bout
- [ ] Une sauvegarde prise, **et une restauration rejouée** sur un volume vierge
- [ ] `JWT_SECRET_KEY` hors dépôt, noté dans le gestionnaire de secrets
- [ ] Adresse de contact pour les retours des testeurs communiquée
- [ ] Limites connues lues (§9)

## 9. Limites connues de la Démo

- SQLite et un seul worker : quelques dizaines d'utilisateurs simultanés au plus. Au-delà, passer au déploiement complet (`docker-compose.yml`, PostgreSQL).
- Pas d'envoi d'e-mails (pas de SMTP) : pas de réinitialisation de mot de passe par message.
- Mesure de satisfaction (P6-04) non livrée : recueillir les retours par un canal externe.
- Le catalogue de réseaux du cockpit affiche encore une carte « Métropole Chlef » (désactivée, réservée au super-administrateur) : à masquer en mode Démo.
- Le navigateur journalise un 404 `GET /api/v1/qualite/resume` tant qu'aucun audit qualité n'a été lancé (contrat voulu de l'API, sans effet visible).

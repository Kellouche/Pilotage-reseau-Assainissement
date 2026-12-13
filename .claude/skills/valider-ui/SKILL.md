---
name: valider-ui
description: Protocole de validation navigateur DrainPilot — serveur actif, scénario réel sur la zone modifiée du cockpit (carte, couches, formulaires, panneaux, rapport), zéro erreur console, captures. Obligatoire avant de livrer toute modification visible dans l'interface.
---

# Valider une modification d'interface dans le navigateur

Une modification visible non validée dans le navigateur n'est pas validée.

## 1. Préparer

1. Skill `demarrer-api` : `/health` = 200 ; **redémarrer** si le backend a changé.
2. Outil navigateur, par ordre de préférence : le navigateur intégré de l'IDE s'il est disponible,
   sinon le MCP Playwright du projet (`.mcp.json`, outils `mcp__playwright__*`).
3. Les frontends sont servis sans build : un simple rechargement (cache désactivé par le middleware anti-cache) suffit.

## 2. Se connecter et charger le cockpit

- Ouvrir `http://127.0.0.1:5004/` ; se connecter avec un compte de dev (demander les identifiants à l'utilisateur
  s'ils ne sont pas connus, ne jamais les écrire dans le dépôt).
- Ouvrir le projet / réseau concerné ; pour un test reproductible, le réseau témoin `demo_temoin`.

## 3. Dérouler le scénario de la zone touchée

Exemples :
- **Carte / couches** : affichage, zoom, clic sur un objet, popup, légende.
- **Simulation** : choisir un bassin → Simuler → attendre la fin du job → résultats, profil en long, time slider.
- **Multi-agents / rapport** : ouvrir le panneau, vérifier que les chiffres affichés correspondent aux résultats
  de la simulation (jamais de valeur figée), imprimer la synthèse / générer le PDF.
- **Qualité** (`/qualite`) : filtres, file d'anomalies, fiche, statut.
- **Formulaires** : saisie valide, saisie invalide (message clair), annulation.

## 4. Contrôler

- Console : **0 erreur** (`browser_console_messages` niveau error). Les avertissements sont à noter.
- Réseau : pas de 4xx/5xx inattendu (`browser_network_requests`).
- Capture d'écran de l'état final pour le compte rendu (dans le dossier de travail temporaire, pas dans le dépôt).

## 5. Conclure

- Erreur trouvée → la corriger, puis rejouer le scénario complet.
- Correctif impossible dans le périmètre → compte rendu exhaustif : erreur, trace, cause, contournement,
  nouvelle ligne au backlog §8 de `docs/TODO_ROADMAP_V2.md`.
- Noter dans le message de commit : « navigateur : <scénario>, 0 erreur console ».

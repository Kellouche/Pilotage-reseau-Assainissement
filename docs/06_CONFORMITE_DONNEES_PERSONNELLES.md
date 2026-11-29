# 06 — Conformité Données Personnelles (P0-18)

> **Statut** : registre opérationnel — à faire valider par un juriste avant tout déploiement client.
> **Cadre** : loi algérienne n° 18-07 relative à la protection des données à caractère personnel ; principes RGPD-like appliqués par défaut (minimisation, finalité, durées, droits d'accès/effacement).

## 1. Registre des traitements

| # | Traitement | Données collectées | Finalité | Base légale | Durée de conservation |
|---|---|---|---|---|---|
| T1 | **Comptes utilisateurs** | `email`, `full_name`, `password_hash` (scrypt), `locale`, `email_verified`, `password_changed_at` | Authentification, gestion des accès | Exécution du contrat | Durée de vie du compte + 30 j après suppression |
| T2 | **Adhésions & rôles** | `org_id`, `user_id`, `role` (owner/admin/engineer/field_operator/viewer) | Isolation multi-tenant, habilitations | Exécution du contrat | Idem T1 |
| T3 | **Codes de vérification email** | `verification_code` (empreinte HMAC uniquement), `verification_attempts`, expiration | Activation de compte | Exécution du contrat | ≤ 15 min ; purgé après usage ou expiration |
| T4 | **Journaux d'audit** | `user_id`, `action`, `target_type/id`, `ip_address`, `details` (JSON) | Traçabilité sécurité, litiges, conformité | Intérêt légitime | **24 mois** glissants, puis purge planifiée (TODO P1) |
| T5 | **Clés API machine** | `key_hash`, `prefix`, `label`, `scopes`, `last_used_at`, `user_id` (créateur) | Intégrations M2M | Exécution du contrat | Jusqu'à révocation + 12 mois |
| T6 | **Fiches terrain** (inspections, incidents) | `inspecteur`/`signale_par` (id ou nom saisi), `device_id`, photos (JSON), coordonnées GPS, commentaires | Gestion des interventions terrain | Exécution du contrat (données de l'**organisation**) | Durée de vie du projet ; suppression par l'organisation |
| T7 | **Bons de commande / contacts** | `contact_name`, `contact_email`, `contact_phone`, `entity_name` (B2B) | Facturation, licences | Exécution du contrat | Durée contractuelle + obligations comptables (10 ans, à confirmer juriste) |
| T8 | **Simulations & jobs** | paramètres, `result_refs`, logs d'exécution | Calculs SWMM, traçabilité | Exécution du contrat | Durée de vie du projet |
| T9 | **Tokens de session** | JWT access/refresh (cookies httpOnly) | Maintien de session | Exécution du contrat | Access 7 j (config. `JWT_ACCESS_TOKEN_TTL_MINUTES`), refresh 30 j (`JWT_REFRESH_TOKEN_TTL_DAYS`) ; révocation au changement de mot de passe |
| T10 | **Codes promo / invitations** | email, code promo (hashé) | Activation bêta/pilotes | Exécution du contrat | Expiration du code + 12 mois |

**Données explicitement NON collectées** : pas de tracking publicitaire, pas de cookies non essentiels, pas de données de localisation continue (GPS uniquement ponctuel lors des relevés terrain, saisi par l'opérateur).

## 2. Droits des personnes — mise en œuvre

| Droit | Endpoint / procédure |
|---|---|
| **Accès / portabilité** | `GET /api/v1/auth/me/export` → JSON complet : profil, adhésions, métadonnées clés API, 1000 derniers événements d'audit, fiches terrain rattachées. |
| **Rectification** | `PATCH /api/v1/auth/profile` (nom), `POST /api/v1/auth/change-password`. |
| **Effacement** | `DELETE /api/v1/auth/me` (mot de passe requis) : suppression du compte, anonymisation des audits (`user_id → NULL`) et des fiches terrain (`[compte supprimé]`), détachement des clés API. **Garde-fou** : refusé si dernier `owner` d'une organisation — transfert de propriété préalable requis. |
| **Opposition / limitation** | Désactivation du compte par l'admin de l'organisation (`is_active=false`). |
| **Réclamation** | Contacter l'équipe DrainPilot (canal à compléter : DPO / contact@drainpilot…). |

> **Responsabilité** : les données des organisations (réseaux, simulations, projets, T6-T8) relèvent du **responsable de traitement = l'organisation cliente** ; la plateforme agit en sous-traitant. La suppression d'un compte n'efface pas les données de l'organisation — celles-ci sont gérées par l'org (suppression de projet, archivage).

## 3. Sécurité des données

- Mots de passe : hachage **scrypt**, politique de complexité (`PASSWORD_MIN_LENGTH`, refus mots courants).
- Sessions : JWT signés (secret obligatoire ≥32 car. en production), cookies `Secure`/`SameSite` configurables, CSRF double-submit, TTL courts + refresh révocable au changement de mot de passe.
- Communications : HTTPS obligatoire en production (HSTS activé hors dev).
- Clés API : stockées sous forme d'**empreinte** uniquement ; licences `SP-LIC2` signées Ed25519, révocables.
- Chiffrement au repos : **à documenter selon l'hébergement** (PostgreSQL/S3 — voir §5).

## 4. Hébergement & transferts

- **Développement** : poste local (SQLite/PostgreSQL local), données de test uniquement.
- **Production** : hébergement à définir (voir `docs/04` §infrastructure). Toute donnée hébergée hors d'Algérie doit faire l'objet d'une **autorisation de transfert** selon la loi 18-07 (à valider avec le juriste).
- Sauvegardes : chiffrement et rétention des backups à spécifier avec l'hébergeur (recommandation : 30 j glissants, chiffrement AES-256).

## 5. Points ouverts — validation juriste requise

1. **Conformité loi 18-07** : textes exacts sur consentement, transfert international, durée de conservation des logs — **non validés juridiquement**, ce document est un brouillon opérationnel.
2. **Durées exactes** : les durées du §1 (24 mois audits, 10 ans BC) sont des valeurs par défaut raisonnables, à confirmer.
3. **DPO / contact** : désigner un correspondant protection des données et une adresse de contact publique.
4. **Photos terrain** : si des visages ou plaques d'immatriculation apparaissent sur les photos, définir une consigne de floutage pour les opérateurs (procédure terrain à rédiger).
5. **Suppression de compte vs org** : prévoir une procédure de dissolution d'organisation (suppression en cascade des projets/données) — actuellement la suppression de compte est personnelle uniquement.

## 6. Procédure type — demande d'export ou de suppression

1. L'utilisateur authentifié appelle `GET /api/v1/auth/me/export` (export JSON immédiat).
2. Pour la suppression : `DELETE /api/v1/auth/me` avec `{"current_password": "…"}`.
3. Si 409 (dernier owner) : le rôle `owner` doit être transféré à un autre membre (`PATCH /organizations/.../members/{id}`) ou l'organisation supprimée par le superadmin.
4. Traçabilité : l'acte de suppression est journalisé dans `audit_logs` (action `user.account_deleted`, `user_id=NULL`, `details.deleted_user_id`) avant suppression du compte.

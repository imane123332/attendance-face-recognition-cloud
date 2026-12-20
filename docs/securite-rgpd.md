# Sécurité et RGPD

Les photos de visage et les vecteurs qui en sont tirés sont des **données biométriques**
(article 9 du RGPD, et loi marocaine 09-08). Leur traitement est interdit sauf exception : ici,
le **consentement explicite** de l'étudiant. Ce document décrit comment l'application applique ces
règles dans le code, et pas seulement dans la documentation.

## 1. Ce que fait l'application

| Principe RGPD | Mise en œuvre | Où |
|---|---|---|
| **Consentement** (art. 9.2.a) | Aucune photo de référence n'est acceptée sans `consent_biometric` (HTTP 409). La reconnaissance ignore aussi tout étudiant sans consentement. | `student-service` (`POST /students/{id}/reference-photo`), `face-recognition-service` (requête SQL) |
| **Retrait du consentement** (art. 7.3) | `PUT /students/{id}/consent` avec `false` : les photos sont supprimées de Swift et les vecteurs de PostgreSQL, immédiatement. | `student-service` |
| **Droit d'accès et portabilité** (art. 15 et 20) | `GET /students/{id}/data-export` : JSON avec l'identité, les inscriptions, les métadonnées des photos et toutes les présences. Les vecteurs eux-mêmes ne sont pas exportés : on indique seulement s'ils existent. | `student-service` (admin) |
| **Droit à l'effacement** (art. 17) | `DELETE /students/{id}/biometric-data` efface seulement la biométrie. `DELETE /students/{id}` efface tout : objets Swift, vecteurs, inscriptions, présences, fiche. L'identifiant est aussi retiré des résultats de reconnaissance bruts. | `student-service` (admin) |
| **Limitation de la conservation** (art. 5.1.e) | Rétention à deux niveaux, voir la section 1 bis : purge applicative (Swift + base) et `X-Delete-After` posé sur chaque objet Swift. Photos de séance : 90 jours (Terraform), la feuille P/A est gardée. Photos de référence : 365 jours. | `attendance-service` et `student-service` (`app/retention.py`), `app/storage.py` |
| **Minimisation** | La base ne stocke pas d'image, seulement un vecteur de 128 valeurs. Les photos vont dans Swift, dans des conteneurs privés (ACL limitée au compte de service, voir `infra/terraform/swift.tf`). | toute l'architecture |
| **Exactitude** (art. 5.1.d) | L'enseignant corrige un P/A avec `PATCH /sessions/{id}/records/{student_id}`. Le statut passe en `MANUAL` et la reconnaissance ne peut plus l'écraser, même si un message Kafka est rejoué. | `attendance-service` |
| **Traçabilité** (art. 5.2, responsabilité) | Journal `audit_logs` : envoi de photo, création de séance, correction, consentement, export, effacement, purge, création de compte. Il ne contient que des identifiants, jamais de nom ni d'e-mail. Consultation : `GET /audit-logs` (admin). | tous les services |
| **Sécurité** (art. 32) | Voir section 3. | |

Les effacements sont **idempotents** et faits dans le bon ordre : les objets Swift sont supprimés
d'abord. Si Swift ne répond pas, la base n'est pas modifiée (HTTP 502) et la demande peut être relancée.

## 1 bis. Rétention des objets Swift

La durée de conservation est définie **une seule fois**, dans Terraform (`infra/terraform/swift.tf`,
variables `photo_retention_days` = 90 et `reference_retention_days` = 365). Terraform l'écrit sur
chaque conteneur (`X-Container-Meta-Retention-Days`), et l'application la lit à l'envoi de chaque photo.

| Niveau | Quand | Ce qui est supprimé |
|---|---|---|
| **1. Purge applicative** (toutes les heures, ou `POST /admin/retention/purge` et `POST /admin/retention/purge-references`) | à l'échéance | l'objet Swift **et** la ligne en base (`photo_objects`, ou `reference_photos` avec son vecteur) |
| **2. `X-Delete-After`** posé par l'application sur chaque objet (échéance + 1 jour) | 1 jour plus tard | l'objet, par Swift lui-même (`swift-object-expirer`), même si l'application est arrêtée |

Le niveau 2 est un **filet de sécurité** : aucune photo ne survit à sa durée de rétention, même en
cas de panne de l'application. Le délai d'un jour garantit que la base ne pointe jamais vers un objet
déjà disparu (de toute façon, une suppression qui reçoit une 404 est ignorée).

Ordre de priorité de la durée : variable d'environnement (`PHOTO_RETENTION_DAYS`,
`REFERENCE_RETENTION_DAYS`), puis métadonnée du conteneur, puis valeur par défaut (photos 30 jours,
références jamais). `0` veut dire « jamais ».

Chaque objet porte aussi des métadonnées sans donnée personnelle (`X-Object-Meta-Session-Id`,
`-Module-Id` ou `-Student-Id`, `-Retention-Days`). Pour vérifier sur DevStack :
```bash
openstack object show attendance-photos <clé>
```
Les propriétés affichent `X-Delete-At` (date d'expiration Unix) et les métadonnées.

**Tester sans DevStack** avec un vrai Swift (Swift All-In-One) :
```bash
docker compose -f docker-compose.yml -f docker-compose.swift.yml up -d
```
```bash
docker compose -f docker-compose.yml -f docker-compose.swift.yml run --rm swift-init list
```

## 2. Rôles et droits

| Action | student | teacher | admin |
|---|:-:|:-:|:-:|
| Se connecter, `GET /auth/me` | ✅ | ✅ | ✅ |
| Lire étudiants, modules, séances, feuilles P/A, export CSV | ❌ | ✅ | ✅ |
| Créer étudiants, modules, inscriptions, listes officielles, séances | ❌ | ✅ | ✅ |
| Envoyer une photo de référence, gérer le consentement | ❌ | ✅ | ✅ |
| Corriger un P/A | ❌ | ✅ (ses modules) | ✅ |
| Export RGPD, effacement, purge, journal d'audit | ❌ | ❌ | ✅ |
| Créer un compte local (`POST /auth/register`) | ❌ | ❌ | ✅ |

### Correspondance avec Keystone

Les comptes peuvent venir d'**OpenStack Keystone** (IAM centralisé) :

- `POST /auth/keystone/login` reçoit `{username, password}`. Le service demande à Keystone un jeton limité au projet `attendance`.
- `POST /auth/keystone/validate` reçoit `{token}`, un jeton déjà obtenu, par exemple avec `openstack token issue`.

Le service valide le jeton auprès de Keystone (`GET /v3/auth/tokens`). Il vérifie que le jeton est
bien limité au projet `attendance`, puis traduit les rôles du projet avec `KEYSTONE_ROLE_MAP` :

| Rôle Keystone (projet `attendance`) | Rôle applicatif |
|---|---|
| `attendance_admin` ou `admin` | admin |
| `teacher` | teacher |
| `member` | student |

Le rôle le plus élevé l'emporte. Sans rôle reconnu, l'accès est refusé (403). L'utilisateur est
créé ou mis à jour dans `users` (`keystone_user_id`), et son rôle est recalculé à chaque connexion :
un rôle retiré dans Keystone est donc pris en compte à la connexion suivante. Les rôles `teacher` et
`attendance_admin` sont créés par Terraform (`infra/terraform/keystone.tf`).

Exemple sur DevStack :
```bash
openstack role add --project attendance --user prof.alami teacher
```
```bash
curl -X POST http://<auth>/auth/keystone/login -H 'Content-Type: application/json' -d '{"username":"prof.alami","password":"..."}'
```

## 3. Mesures de sécurité

| Menace | Mesure |
|---|---|
| Vol de mot de passe par force brute | Verrouillage après `LOGIN_MAX_FAILURES` échecs (5) pendant `LOGIN_LOCKOUT_SECONDS` (15 min) → HTTP 429. Le compteur est propre à chaque replica ; pour un verrouillage global, utiliser Keystone ou un rate-limit sur l'Ingress. |
| Création de compte admin par n'importe qui | `POST /auth/register` est réservé aux admins, avec un mot de passe d'au moins 8 caractères. |
| Comptes de démonstration en production | `ALLOW_DEMO_ACCOUNTS=false` désactive `admin@demo.local` et `teacher@demo.local`. |
| Secret JWT par défaut | Avec `APP_ENV=production`, les services refusent de démarrer si `JWT_SECRET` vaut encore `change-me-in-prod`. Le secret vient d'un Secret Kubernetes. |
| Jetons volés | JWT court (60 min), envoyé dans l'en-tête `Authorization` (pas de cookie, donc pas de CSRF). |
| Appels depuis un site tiers | `CORS_ORIGINS` limite les origines autorisées (par exemple `https://attendance.example.org`). |
| Injection SQL | Toutes les requêtes passent par des paramètres liés (SQLAlchemy `text()` + `:param`). |
| XSS dans l'interface | Les noms affichés dans le tableau sont échappés (`esc()`). |
| Données au repos | Chiffrement côté serveur de Swift (`infra/devstack/scripts/enable-swift-encryption.sh`, middleware keymaster + encryption). Le volume PostgreSQL se trouve sur un disque Cinder, chiffrable avec un type de volume LUKS. |
| Données en transit | TLS sur l'Ingress (certificat cert-manager ou certificat de l'école). Les appels internes restent dans le réseau du cluster. |
| Accès réseau | Groupes de sécurité Neutron (Heat) : seuls 22, 80/443, 6443 et le réseau interne sont ouverts. Les NetworkPolicies Kubernetes peuvent isoler PostgreSQL. |
| Secrets dans Git | Les secrets restent dans `~/.attendance-private/` et dans des Secrets Kubernetes ; `deployment-info-private.md` est ignoré par Git. |

## 4. Configuration

| Variable | Défaut | Rôle |
|---|---|---|
| `APP_ENV` | `dev` | `production` active les vérifications de démarrage |
| `JWT_SECRET` | `change-me-in-prod` | **à changer** (Secret Kubernetes) |
| `CORS_ORIGINS` | `*` | origines autorisées, séparées par des virgules |
| `ALLOW_DEMO_ACCOUNTS` | `true` | `false` en production |
| `LOGIN_MAX_FAILURES` / `LOGIN_LOCKOUT_SECONDS` | `5` / `900` | anti force brute |
| `KEYSTONE_PROJECT_NAME` | `attendance` | projet exigé dans le jeton Keystone |
| `KEYSTONE_ROLE_MAP` | voir `.env.example` | rôle Keystone → rôle applicatif |
| `PHOTO_RETENTION_DAYS` | métadonnée du conteneur (90), sinon 30 | conservation des photos de séance (0 = illimitée) |
| `REFERENCE_RETENTION_DAYS` | métadonnée du conteneur (365), sinon jamais | conservation des photos de référence |
| `RETENTION_CHECK_INTERVAL_SECONDS` | `3600` | fréquence de la purge |

Sur Kubernetes, ces variables vont dans le ConfigMap applicatif, sauf `JWT_SECRET`, qui va dans le Secret.

## 5. Démonstration (vidéo)

1. Se connecter en `teacher@demo.local`, créer un étudiant **sans** consentement, puis envoyer une
   photo de référence : refus (409).
2. Faire une prise de présence, puis dans la carte 8 cliquer sur **P** ou **A** : la source passe en `MANUAL`.
3. Se connecter en `admin@demo.local`. Dans la carte 9 :
   - **Exporter ses données** : on obtient le JSON du droit d'accès ;
   - **Supprimer l'étudiant** : l'objet disparaît de Swift (`openstack object list student-references`) ;
   - **Lancer la purge** avec `0` jour : la photo de groupe disparaît de `attendance-photos`.
   - Avant la purge, montrer `X-Delete-At` sur l'objet (`openstack object show attendance-photos <clé>`) :
     Swift le supprimera seul à l'échéance.
4. Montrer le journal d'audit avec `GET /audit-logs`, et les métriques `rgpd_erasures_total` et
   `retention_photos_purged_total` dans Prometheus.

## 6. Ce qui reste organisationnel

Cela relève de l'établissement, pas du code :
- l'**AIPD** (analyse d'impact) obligatoire pour la biométrie ;
- l'information des étudiants (finalité, durée, droits) ;
- une solution de repli (appel manuel) pour les étudiants qui refusent ;
- la déclaration ou l'autorisation auprès de la CNDP (Maroc) ;
- la désignation d'un délégué à la protection des données.

# Rapport de mini-projet : gestion d'absence par reconnaissance faciale sur OpenStack DevStack

**Cours** : Architecture des services cloud · ENSA · 2025-2026
**Dépôt** : https://github.com/imane123332/attendance-face-recognition-cloud

**Groupe (5 membres)** :

| Membre | Rôle principal |
|---|---|
| [Nom Prénom 1] | Infrastructure OpenStack / DevStack, Terraform, Heat (P1) |
| [Nom Prénom 2] | Conteneurs et Kubernetes (P2) |
| [Nom Prénom 3] | Démonstration, preuves, données de test (P3) |
| [Nom Prénom 4] | [à compléter] |
| [Nom Prénom 5] | [à compléter] |

---

## 1. Objectif

Automatiser la prise de présence à partir d'une photo des étudiants présents :

1. l'enseignant prend une photo du groupe et l'envoie depuis l'interface web ;
2. la photo est stockée dans **OpenStack Swift**, pas dans la base de données ;
3. un **modèle de reconnaissance faciale extrait de Hugging Face** identifie les visages ;
4. le résultat est comparé, dans **PostgreSQL**, à la liste officielle de l'administration ;
5. l'application produit la feuille de présence **P/A** et l'exporte en CSV.

Le tout est déployé sur **OpenStack DevStack** et mobilise les concepts du cours : microservices,
IaaS/PaaS/SaaS, Kafka, autoscaling, haute disponibilité, sécurité et RGPD, observabilité, CI/CD,
optimisation des coûts.

## 2. Architecture

![Architecture cloud](../images/architecture.png)

*Figure 1 : architecture cloud. Version vectorielle : `docs/images/architecture.svg`.*

### 2.1 Microservices

| Service | Responsabilité | Données |
|---|---|---|
| `auth-service` | connexion, JWT, connexion Keystone et traduction des rôles | `users` |
| `student-service` | étudiants, modules, inscriptions, photos de référence, liste officielle, droits RGPD | `students`, `reference_photos`, `official_lists` + Swift `student-references` |
| `face-recognition-service` | détection et reconnaissance des visages (modèles HF), matching | lit Swift et `reference_photos` |
| `attendance-service` | séances, calcul P/A, correction manuelle, export CSV, purge des photos | `attendance_sessions`, `attendance_records` + Swift `attendance-photos` |
| `notification-service` | prévient l'enseignant quand la feuille est prête (e-mail, webhook) | — |
| `frontend` | interface web (nginx) | — |

### 2.2 Flux complet (numéroté sur la figure 1)

| # | Étape | Technologie |
|---|---|---|
| 1 | L'enseignant envoie la photo du groupe (`POST /sessions`) | Ingress → `attendance-service` |
| 2 | La photo est stockée dans Swift avec `X-Delete-After` ; seule la clé de l'objet va en base | Swift `attendance-photos`, table `photo_objects` |
| 3 | Événement `attendance.photo.uploaded` | Kafka |
| 4 | Le service de reconnaissance lit la photo dans Swift et les vecteurs de référence en base, détecte (YuNet) et compare (SFace, distance cosinus) | Hugging Face, HPA 2 → 10 pods |
| 5 | Événement `attendance.face.recognized` (étudiants reconnus + confiance) | Kafka |
| 6 | Comparaison avec la liste officielle → `P` ou `A` pour chaque étudiant | PostgreSQL `attendance_records` |
| 7 | Événement `attendance.sheet.generated` → e-mail à l'enseignant | Kafka → `notification-service` |
| 8 | Consultation, correction manuelle éventuelle, export CSV `P/A` | `attendance-service` |

## 3. Les concepts cloud dans le projet

| Concept exigé | Réalisation | Où le voir |
|---|---|---|
| **Microservices** | 5 services indépendants (+ frontend), chacun avec son image, son Deployment et son API | `services/`, `infra/k8s/` |
| **OpenStack DevStack** | **Keystone** (projet `attendance`, compte de service, rôles), **Nova** (4 VM), **Neutron** (réseau privé, groupes de sécurité, IP flottantes), **Glance** (Ubuntu 22.04), **Swift** (photos), **Heat** (stack complète) | `infra/devstack/`, `infra/heat/stack.yaml`, `infra/terraform/` |
| **Docker + Kubernetes** | une image par service ; k3s installé automatiquement par Heat (cloud-init) ; Deployments, Services, Ingress, HPA | `services/*/Dockerfile`, `infra/k8s/` |
| **IaaS / PaaS / SaaS** | voir section 4 | |
| **Swift : ACL, chiffrement, rétention** | conteneurs créés par **Terraform** ; ACL limitée au compte de service (pas de lecture publique) ; chiffrement au repos (keymaster + encryption) ; rétention 90 j / 365 j en métadonnée, appliquée par l'application (`X-Delete-After` sur chaque objet + purge) | `infra/terraform/swift.tf`, `enable-swift-encryption.sh`, `app/storage.py` |
| **PostgreSQL** | données structurées : étudiants, inscriptions, listes officielles, présences, audit. Aucune image en base | `sql/001_schema.sql` |
| **Kafka** | 3 topics qui découplent envoi, reconnaissance, calcul P/A et notification ; les consommateurs se reconnectent après une panne | `app/kafka_utils.py` |
| **Élasticité** | HPA du service de reconnaissance : 2 → 10 pods selon le CPU et la mémoire ; les messages Kafka absorbent les pics | `infra/k8s/hpa.yaml` |
| **Haute disponibilité** | 2 réplicas par service critique, Services K8s (load balancing), redémarrage automatique, nœuds sur 3 VM | `infra/k8s/` |
| **Sécurité** | IAM Keystone (rôles → droits), JWT court, secrets K8s, chiffrement Swift, verrouillage anti force brute, CORS | `docs/securite-rgpd.md` |
| **RGPD (biométrie)** | consentement exigé, retrait = effacement immédiat, droit d'accès (export JSON), droit à l'effacement (Swift + base), rétention, journal d'audit sans donnée personnelle | `docs/securite-rgpd.md` |
| **Observabilité** | métriques Prometheus, logs JSON centralisés (Loki), traces OpenTelemetry (Jaeger) propagées dans Kafka, 6 alertes (Alertmanager), tableau de bord Grafana | `infra/monitoring/` |
| **CI/CD** | GitHub Actions : lint → tests (PostgreSQL) → e2e → images + scan Trivy → ghcr.io → déploiement sur DevStack | `.github/workflows/ci.yml`, `docs/ci-cd.md` |
| **Coûts** | modèle ONNX sur CPU (image de 0,7 Go au lieu de 2 Go), autoscaling, rétention Swift, ressources K8s dimensionnées | section 7 |

Le détail de chaque justification se trouve dans `docs/justification-cloud.md`.

## 4. Choix IaaS / PaaS / SaaS

| Composant | Modèle | Pourquoi |
|---|---|---|
| Nova, Neutron, Glance, Swift (DevStack) | **IaaS** | le groupe contrôle les VM, le réseau, les images et le stockage, ce qui permet d'installer Kubernetes |
| Kubernetes k3s sur les VM | **PaaS / CaaS** | planification, scaling, redémarrage automatique des conteneurs, sans gérer chaque VM |
| PostgreSQL, Kafka en conteneurs | PaaS auto-géré sur IaaS | images prêtes à l'emploi ; en production, on choisirait un DBaaS et un Kafka managé (Trove, MSK…) |
| Keystone | service d'identité de la plateforme | IAM consommé par API (validation de jetons, rôles) |
| Modèles Hugging Face | modèle pré-entraîné (« Model as a Service » au build) | pas d'entraînement à faire, modèle versionné et téléchargé une seule fois |
| Application web | **SaaS** pour l'enseignant | utilisée depuis un navigateur, sans installation |

## 5. Stockage : Swift pour les images, PostgreSQL pour les données

- **Swift** stocke les binaires : photos de groupe (`attendance-photos`) et photos de référence
  (`student-references`). Les conteneurs sont **créés par Terraform** (annexe A) avec :
  - une **ACL** `<project_id>:<user_id>` : seul le compte de service lit et écrit, sans `.r:*` (pas de lecture publique) ;
  - une métadonnée **`Retention-Days`** (90 / 365), que l'application lit pour poser **`X-Delete-After`**
    sur chaque objet (avec un jour de marge) : Swift supprime l'objet même si l'application est arrêtée ;
  - un **chiffrement au repos** (middleware `keymaster` + `encryption` du proxy Swift).
- **PostgreSQL** ne garde que les **métadonnées** (conteneur, clé, sha256, taille) et les vecteurs de
  128 valeurs, chacun avec l'identifiant du modèle qui l'a calculé.
- **Test sans DevStack** : `docker-compose.swift.yml` lance un vrai Swift (Swift All-In-One), avec des
  conteneurs créés comme par Terraform.

## 6. Reconnaissance faciale (Hugging Face)

| Étape | Modèle | Licence |
|---|---|---|
| Détection | `opencv/face_detection_yunet` | MIT |
| Reconnaissance | `opencv/face_recognition_sface` (vecteur de 128 dimensions) | Apache-2.0 |

Chaque visage de la photo est comparé aux vecteurs de référence des étudiants inscrits **qui ont
donné leur consentement**. En dessous d'une distance cosinus de 0,637, l'étudiant est présent.

Mesures : même personne, 0,24 à 0,30 ; personnes différentes, 0,76 à 0,97.

Les modèles sont téléchargés **au build de l'image** : les VM n'ont pas besoin d'Internet.

## 7. Optimisation des coûts et des ressources

- **Modèle léger** : ONNX sur CPU, sans GPU ni TensorFlow. L'image passe de plus de 2 Go à environ 0,7 Go, donc un pod ajouté par l'HPA démarre plus vite.
- **Autoscaling** : on paie les pods de reconnaissance seulement pendant les séances (2 au repos, jusqu'à 10 en pic).
- **Rétention Swift** : les photos de groupe sont supprimées après 90 jours (la feuille P/A est gardée), les références après 365 jours.
- **Stockage objet** plutôt que des BLOB en base : moins cher, et la base reste petite et rapide à sauvegarder.
- **Dimensionnement** : requests/limits par service ; le flavor `m1.medium` permet de tout faire tenir sur une machine DevStack de 16 Go.
- **Logs** conservés 7 jours dans Loki.

## 8. Sécurité et RGPD

Les photos de visage sont des **données biométriques** (art. 9 RGPD, loi 09-08 au Maroc).

| Droit / principe | Mise en œuvre |
|---|---|
| Consentement | photo de référence refusée sans consentement (HTTP 409) ; la reconnaissance ignore les étudiants sans consentement |
| Retrait du consentement | effacement immédiat des photos (Swift) et des vecteurs (base) |
| Droit d'accès / portabilité | `GET /students/{id}/data-export` (JSON) |
| Droit à l'effacement | `DELETE /students/{id}` : Swift + base ; idempotent |
| Limitation de la conservation | `X-Delete-After` + purge applicative |
| Exactitude | correction manuelle P/A, jamais écrasée par la reconnaissance, auditée |
| Responsabilité | journal `audit_logs`, sans nom ni e-mail |

**IAM** : les rôles Keystone du projet `attendance` sont traduits en rôles applicatifs
(`attendance_admin` → admin, `teacher` → teacher, `member` → student).

**Autres mesures** :
- création de compte réservée à l'admin ;
- verrouillage après 5 échecs de connexion ;
- refus de démarrer en production avec le secret JWT par défaut ;
- groupes de sécurité Neutron.

Détails : `docs/securite-rgpd.md`.

## 9. Observabilité

- **Métriques** : `/metrics` dans chaque service, avec le trafic HTTP et des métriques métier
  (séances, P/A, durée photo → P/A, temps de reconnaissance, messages Kafka).
- **Logs** : JSON avec `session_id` et `trace_id`, collectés par Grafana Alloy dans Loki.
- **Traces** : OpenTelemetry → Jaeger. Une seule trace suit la photo à travers les 3 topics Kafka.
- **Alertes** : service arrêté, erreurs 5xx, modèle non chargé, erreurs Kafka, séance en échec,
  reconnaissance lente → e-mail.
- **Grafana** : tableau de bord provisionné automatiquement.

[Capture : tableau de bord Grafana]  [Capture : trace Jaeger d'une séance]  [Capture : e-mail d'alerte]

## 10. Tests et CI/CD

| Niveau | Contenu |
|---|---|
| Tests d'API (vrai PostgreSQL) | 40 tests sur 5 services : rôles, consentement, RGPD, calcul P/A, liste officielle, correction face à un rejeu Kafka, rétention, Keystone |
| Bout en bout | pile complète, photo de groupe → S001 P, S002 P, S003 A |
| Lint | ruff, docker compose, kubeconform (25 ressources K8s), promtool, shellcheck, actionlint |
| Pipeline | lint → tests → e2e → images + Trivy → ghcr.io → déploiement DevStack (runner auto-hébergé) |

[Capture : onglet Checks de GitHub Actions]

## 11. Déploiement sur DevStack

Procédure : `docs/deploiement-devstack.md`. Les scripts `infra/devstack/scripts/00` à `06` font
chaque étape :
1. secrets ;
2. Keystone et Swift avec Terraform ;
3. image Glance ;
4. stack Heat ;
5. kubeconfig ;
6. informations privées ;
7. collecte des preuves.

Preuves à insérer (générées dans `~/attendance-evidence/`) :

| Preuve | Capture |
|---|---|
| `openstack service list` | [capture] |
| `openstack container list` / `openstack object list attendance-photos` | [capture] |
| `openstack object show attendance-photos <clé>` (X-Delete-At) | [capture] |
| `openstack stack show attendance-stack` | [capture] |
| `openstack server list` (4 VM) | [capture] |
| `kubectl get nodes` (3 nœuds Ready) | [capture] |
| `kubectl -n attendance get pods,hpa` | [capture] |
| Feuille P/A dans l'interface + export CSV | [capture] |

## 12. Limites et pistes d'amélioration

- PostgreSQL et Kafka ont **une seule réplique** dans les manifests de démo. En production :
  PostgreSQL répliqué (CloudNativePG, Patroni) et Kafka à 3 brokers avec un facteur de réplication de 3.
- Le verrouillage anti force brute est **propre à chaque réplica**. Pour un verrouillage global, utiliser Redis ou un rate-limit sur l'Ingress.
- **TLS** : prévu sur l'Ingress avec cert-manager, mais pas encore configuré dans `infra/k8s/ingress.yaml`.
- La précision dépend de la qualité des photos (lumière, visages cachés) : la correction manuelle couvre ces cas.
- Il reste à faire par l'établissement : l'**AIPD**, l'information des étudiants, la déclaration à la CNDP.

## 13. Conclusion

L'application réalise le flux demandé, de la photo à l'export P/A, sur une architecture
microservices déployée sur OpenStack DevStack. Elle s'appuie sur :
- Swift pour les images, PostgreSQL pour les données ;
- Kafka pour absorber les pics ;
- un modèle Hugging Face léger qui passe à l'échelle avec l'HPA ;
- des règles RGPD appliquées dans le code, avec observabilité et CI/CD complètes.

---

## Annexe A. Prompts IA utilisés (déploiement et Terraform)

L'énoncé demande d'indiquer les prompts utilisés pour le déploiement et pour la création des blobs
de stockage d'images avec Terraform. **La liste complète et mot pour mot est dans
[`docs/prompts-ia.md`](../prompts-ia.md).** En résumé :

**Outil** : Claude (Claude Code).

**Déploiement OpenStack** : texte de l'issue #1 « [P1] Déploiement OpenStack / DevStack » (Keystone,
Swift, Glance, Heat, k3s, preuves, aucun secret committé) et « donner les commands a faire ».

**Création des blobs Swift avec Terraform** :

> « Écris une configuration Terraform (provider `terraform-provider-openstack/openstack` ~> 3.5)
> pour OpenStack DevStack qui crée : le projet Keystone `attendance`, l'utilisateur de service
> `attendance-svc` avec le rôle `member`, les rôles `teacher` et `attendance_admin`, et deux
> conteneurs Swift privés `attendance-photos` et `student-references`, créés dans le compte du
> projet `attendance`. Les conteneurs doivent avoir une ACL lecture/écriture limitée au compte de
> service (`<project_id>:<user_id>`, sans `.r:*`), des métadonnées de rétention (90 j / 365 j) et un
> objet de test avec `delete_after`. Aucun secret dans les fichiers : mot de passe via `TF_VAR_`. »

> « Chaque photo envoyée dans Swift doit recevoir `X-Delete-After`. La durée doit être lue dans la
> métadonnée `Retention-Days` que Terraform pose sur le conteneur. Garde la base et Swift cohérents
> avec une purge applicative, et teste contre un vrai Swift. »

## Annexe B. Documents du dépôt

| Document | Contenu |
|---|---|
| `docs/architecture.md` | architecture détaillée, séquence, modèle de données |
| `docs/justification-cloud.md` | justification de chaque concept cloud |
| `docs/deploiement-devstack.md` | procédure de déploiement sur DevStack |
| `docs/guide-utilisation.md` | guide d'utilisation et démonstration |
| `docs/securite-rgpd.md` | sécurité, RGPD, rôles, rétention |
| `docs/ci-cd.md` | tests et pipeline |
| `infra/monitoring/README.md` | observabilité |
| `docs/rapport/plan-video.md` | déroulé de la vidéo de 10 minutes |

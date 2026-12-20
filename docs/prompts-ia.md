# Prompts IA utilisés

L'énoncé autorise l'IA, à condition d'indiquer dans le rapport **les prompts utilisés pour le
déploiement et pour la création des blobs de stockage d'images avec Terraform**. Ce document les
regroupe tous.

- **Outil** : Claude (Claude Code, session cloud), avec l'énoncé du mini-projet (.docx) et le dépôt GitHub du groupe.
- **Méthode** : pour chaque partie, l'IA analysait le code, proposait et écrivait les changements, puis
  les testait dans son environnement (Docker, PostgreSQL, Kafka, Swift All-In-One, navigateur headless).
  Elle livrait ensuite un patch Git, que le membre du groupe relisait, appliquait (`git am`) et poussait.
- Les prompts des sections 1 à 3 sont reproduits **mot pour mot**, fautes de frappe comprises.

## 1. Prompts réellement envoyés, dans l'ordre

| # | Prompt (tel quel) | Résultat | Branche |
|---|---|---|---|
| 1 | « est ce que tu peut me aide pour faire ce projet mon coligue est deja commancer le projet https://github.com/imane123332/attendance-face-recognition-cloud verfier tout d'abord le projet est donner les choses qui sont manquer » (+ énoncé .docx joint) | Audit du dépôt : bugs bloquants (jsonb, consumers Kafka, export CSV, Ingress) et exigences manquantes (Terraform, modèle HF, observabilité, RGPD, tests) | — |
| 2 | « Bugs puis Terraform » | Correction des bugs bloquants, testée avec docker-compose | `fix/app-bugs` |
| 3 | « donner les commands a faire » | Commandes Git et de déploiement, pas à pas | — |
| 4 | Texte de l'issue #1 « [P1] Déploiement OpenStack / DevStack (infrastructure cloud) » collé tel quel : tâches Keystone, Swift, Glance, Heat, k3s, preuves à capturer, fichiers à ne pas modifier | **Terraform** (Keystone + conteneurs Swift), Heat avec k3s, scripts de déploiement `00` à `06` | `deploy/openstack-infra` |
| 5 | « creer un bransh achaque partie » | Une branche par partie manquante | — |
| 6 | « ok let start » | Modèles de reconnaissance faciale **Hugging Face** (YuNet + SFace) | `feature/huggingface-model` |
| 7 | « continu » | Observabilité : métriques, logs, traces, alertes, Grafana | `feature/observability` |
| 8 | « ok go to the next step » | RGPD et sécurité (consentement, effacement, rôles Keystone…) | `feature/rgpd-security` |
| 9 | « passe a next step » | Rétention Swift `X-Delete-After` appliquée par l'application | `feature/swift-retention-app` |
| 10 | « next step » | Tests réels et pipeline CI/CD | `feature/tests-ci` |
| 11 | « est ce que tu peut me donner ces commit » | Commits livrés en bundle Git | — |
| 12 | « nest step » | Ce rapport, le schéma d'architecture, le PowerPoint | `docs/rapport-final` |

## 2. Prompts pour le déploiement

### 2.1 Déploiement OpenStack DevStack (prompt 4, issue #1)

> **[P1] Déploiement OpenStack / DevStack (infrastructure cloud)**
> Rôle : Responsable de l'infrastructure cloud / OpenStack. Branche : `deploy/openstack-infra`.
> Tâches : Installer DevStack sur une machine Ubuntu avec `infra/devstack/local.conf` (Swift et Heat
> déjà activés). Vérifier les services : `source openrc admin admin` puis `openstack service list`
> (Keystone, Nova, Neutron, Glance, Swift, Heat). Keystone : créer le projet `attendance`, l'utilisateur
> `attendance-svc`, le rôle `member` (et optionnellement `teacher` / `attendance_admin`). Swift : créer
> les conteneurs `attendance-photos` et `student-references` + test upload/list. Glance : uploader
> l'image Ubuntu 22.04 cloud. Heat : créer la keypair `attendance-key` et le stack `attendance-stack`
> depuis `infra/heat/stack.yaml`. Vérifier les 4 VMs : `k8s-master`, `k8s-worker-1`, `k8s-worker-2`,
> `postgres-db`. Installer k3s sur le master et les workers ; `kubectl get nodes` → tous `Ready`.
> Créer un fichier local non commité `deployment-info-private.md` (IPs, URL Keystone, identifiants, clé SSH).
> Preuves à capturer : `openstack service list`, `openstack container list`, `openstack object list
> attendance-photos`, `openstack object list student-references`, `openstack stack show attendance-stack`,
> `openstack server list`, `kubectl get nodes`.
> Ne pas modifier `services/`, `infra/k8s/`, données de démo. Ne jamais committer de secrets.

Ce qui a été produit :
- `infra/devstack/scripts/00-init-secrets.sh` à `06-collect-evidence.sh` : un script par tâche, réexécutable sans risque ;
- `infra/heat/stack.yaml` : les 4 VM, le réseau Neutron, les groupes de sécurité (dont UDP 8472 et TCP 6443 pour k3s) et l'installation automatique de k3s par cloud-init ;
- `enable-swift-encryption.sh` : active le chiffrement au repos de Swift.

### 2.2 Prompt réutilisable : déploiement de l'application sur le cluster

> « Déploie l'application de gestion d'absence sur le cluster k3s créé par Heat dans DevStack :
> applique `infra/k8s/` avec kustomize (images `ghcr.io/<owner>/attendance-*` taguées avec le commit),
> crée le Secret (JWT_SECRET, mot de passe PostgreSQL, identifiants Swift du compte `attendance-svc`)
> sans le committer, configure `STORAGE_BACKEND=swift` avec Keystone v3, vérifie le rollout de chaque
> Deployment et l'HPA du service de reconnaissance, puis teste le flux complet photo → P/A.
> Ajoute une pipeline GitHub Actions qui teste, construit, scanne et déploie automatiquement. »

Ce qui a été produit : `.github/workflows/ci.yml` et `docs/ci-cd.md`. Le déploiement automatique passe
par un runner auto-hébergé sur DevStack.

## 3. Prompts pour la création des blobs de stockage d'images avec Terraform

### 3.1 Prompt envoyé
« Bugs puis Terraform » (prompt 2), avec l'issue #1 en contexte (prompt 4).

### 3.2 Prompt détaillé équivalent (réutilisable)

> « Écris une configuration Terraform (provider `terraform-provider-openstack/openstack` ~> 3.5)
> pour OpenStack DevStack qui crée : le projet Keystone `attendance`, l'utilisateur de service
> `attendance-svc` avec le rôle `member`, les rôles `teacher` et `attendance_admin`, et deux
> conteneurs Swift privés `attendance-photos` et `student-references`, créés dans le compte du
> projet `attendance` (second provider authentifié avec le compte de service). Les conteneurs
> doivent avoir une ACL lecture/écriture limitée au compte de service (`<project_id>:<user_id>`,
> sans `.r:*`), des métadonnées de rétention (90 j / 365 j) et un objet de test avec
> `delete_after`. Aucun secret dans les fichiers : mot de passe via `TF_VAR_`. »

### 3.3 Prompt complémentaire : rétention appliquée par l'application (prompt 9)

> « Chaque photo envoyée dans Swift doit recevoir `X-Delete-After`. La durée doit être lue dans la
> métadonnée `Retention-Days` que Terraform pose sur le conteneur, et pouvoir être surchargée par une
> variable d'environnement. Garde la base et Swift cohérents avec une purge applicative, et teste
> contre un vrai Swift. »

**Résultat** : `infra/terraform/` (`keystone.tf`, `swift.tf`, `variables.tf`, `outputs.tf`…), plus
`app/storage.py` et `docker-compose.swift.yml` côté application.

```hcl
resource "openstack_objectstorage_container_v1" "this" {
  provider        = openstack.service
  for_each        = local.containers           # attendance-photos, student-references
  name            = each.key
  container_read  = local.service_acl          # "<project_id>:<user_id>" : pas de lecture publique
  container_write = local.service_acl
  versioning      = each.value.versioning
  metadata = {
    Purpose        = each.value.purpose
    Data-Class     = "biometric-sensitive"
    Retention-Days = tostring(each.value.retention_days)   # lue par l'application
  }
  force_destroy = false
}
```

## 4. Vérification humaine et limites

- Chaque changement a été testé par l'IA avant d'être livré : tests automatiques, flux complet avec
  docker-compose, vrai Swift, `terraform validate`, `actionlint`, kubeconform. Le membre responsable
  l'a ensuite relu et appliqué.
- **Non testé par l'IA**, faute d'OpenStack dans son environnement : `terraform apply`,
  `openstack stack create` et le déploiement réel sur DevStack. Ces étapes sont validées par le groupe
  sur la machine DevStack, avec les preuves dans `~/attendance-evidence/` (captures dans le rapport).
- Les décisions d'équipe ont été signalées à chaque fois : changement de modèle (Facenet → modèles HF),
  Ingress de k3s (Traefik), variables de ConfigMap à ajouter.

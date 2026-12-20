# Prompts IA utilisés (à reporter dans le rapport)

L'énoncé autorise l'IA à condition d'indiquer dans le rapport les prompts utilisés pour
le déploiement et pour la création des « blobs » de stockage d'images avec Terraform.
Outil utilisé : Claude (Claude Code).

## 1. Analyse du projet existant
> « est ce que tu peut me aide pour faire ce projet mon coligue est deja commancer le projet
> https://github.com/imane123332/attendance-face-recognition-cloud — verfier tout d'abord le
> projet est donner les choses qui sont manquer » (énoncé du mini-projet joint en .docx)

Résultat : liste des bugs bloquants et des exigences manquantes, dont l'absence de Terraform.

## 2. Corrections puis Terraform
> « Bugs puis Terraform »

## 3. Partie infrastructure (rôle P1, issue #1)
> Contenu de l'issue « [P1] Déploiement OpenStack / DevStack (infrastructure cloud) »
> collé tel quel (tâches Keystone, Swift, Glance, Heat, k3s, preuves à capturer,
> fichiers à ne pas modifier).

Résultat : `infra/terraform/` (Keystone + conteneurs Swift avec ACL, métadonnées de
rétention et objet de test à expiration), scripts `infra/devstack/scripts/`, Heat avec
installation automatique de k3s et règles réseau (UDP 8472, TCP 6443).

## 4. Prompt réutilisable (création des conteneurs Swift avec Terraform)
> « Écris une configuration Terraform (provider terraform-provider-openstack/openstack ~> 3.5)
> pour OpenStack DevStack qui crée : le projet Keystone `attendance`, l'utilisateur de service
> `attendance-svc` avec le rôle `member`, les rôles `teacher` et `attendance_admin`, et deux
> conteneurs Swift privés `attendance-photos` et `student-references` créés dans le compte du
> projet `attendance` (second provider authentifié avec le compte de service). Les conteneurs
> doivent avoir une ACL lecture/écriture limitée au compte de service (`<project_id>:<user_id>`,
> sans `.r:*`), des métadonnées de rétention (90 j / 365 j) et un objet de test avec
> `delete_after`. Aucun secret dans les fichiers : mot de passe via `TF_VAR_`. »

## 5. Vérifications faites
- `terraform validate` et `terraform fmt -check` passent avec le provider officiel 3.5.1.
- Template Heat : syntaxe YAML vérifiée.
- Scripts : `shellcheck`, et test avec un faux client `openstack`.
- Non testé faute d'OpenStack dans l'environnement de l'IA : `terraform apply` et
  `openstack stack create` réels. À valider sur l'hôte DevStack (preuves dans
  `~/attendance-evidence/`).

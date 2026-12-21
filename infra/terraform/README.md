# Terraform : IAM Keystone + stockage objet Swift

Crée sur OpenStack DevStack :

| Ressource | Nom | Détails |
|---|---|---|
| Projet Keystone | `attendance` | |
| Utilisateur de service | `attendance-svc` | rôle `member` sur `attendance` |
| Rôles applicatifs | `teacher`, `attendance_admin` | optionnels (`create_app_roles`) |
| Conteneur Swift | `attendance-photos` | photos de séance, privé, ACL compte de service, rétention 90 j |
| Conteneur Swift | `student-references` | photos de référence, privé, ACL compte de service, rétention 365 j |
| Objet de test | `_terraform-test.txt` | un par conteneur, `X-Delete-After` = rétention |

Deux providers : `openstack` (admin, via `openrc`) crée l'IAM, et `openstack.service`
(compte `attendance-svc`) crée les conteneurs **dans le compte Swift du projet `attendance`**,
celui que l'application utilise.

## Utilisation

Le plus simple est de passer par le script : `infra/devstack/scripts/01-keystone-swift-terraform.sh`.
À la main :

```bash
source ~/devstack/openrc admin admin
cd infra/terraform
export TF_VAR_auth_url="$OS_AUTH_URL"
export TF_VAR_service_user_password='<mot de passe fort>'   # jamais dans un fichier commité
terraform init
terraform plan
terraform apply
terraform output
```

Vérifier avec le compte de service :

```bash
openstack --os-username attendance-svc --os-project-name attendance \
  --os-user-domain-id default --os-project-domain-id default \
  --os-password "$TF_VAR_service_user_password" container show attendance-photos
```

`Read ACL` / `Write ACL` doivent valoir `<project_id>:<user_id>`, et les métadonnées
contenir `Retention-Days`.

## Sécurité / RGPD
- Pas de lecture publique (`.r:*` absent de l'ACL).
- Rétention : `X-Container-Meta-Retention-Days` documente la politique ; Swift
  supprime chaque objet à l'échéance de son `X-Delete-After` (démon `swift-object-expirer`).
- Chiffrement au repos : `infra/devstack/scripts/enable-swift-encryption.sh`.
- `terraform.tfstate` contient le mot de passe en clair : il est ignoré par git, ne pas le partager.
- `force_destroy = false` : `terraform destroy` refuse de supprimer un conteneur qui contient encore des photos.

## Nettoyage
```bash
terraform destroy
```

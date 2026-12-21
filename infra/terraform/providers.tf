# Provider "admin" : lit les variables OS_* de l'environnement (source openrc admin admin).
# Aucun identifiant n'est ecrit dans les fichiers Terraform.
provider "openstack" {
  region = var.region
}

# Provider "service" : authentifie avec le compte de service attendance-svc dans le
# projet attendance. Les conteneurs Swift sont ainsi crees dans le compte Swift du
# projet attendance (celui que l'application utilise), et non dans le projet admin.
# delayed_auth (defaut true) : l'authentification n'a lieu qu'a la creation, apres
# que le projet / l'utilisateur / le role ont ete crees par le provider admin.
provider "openstack" {
  alias               = "service"
  auth_url            = var.auth_url
  region              = var.region
  user_name           = var.service_user_name
  password            = var.service_user_password
  tenant_name         = var.project_name
  user_domain_name    = "Default"
  project_domain_name = "Default"
}

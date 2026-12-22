# ---------- IAM Keystone ----------
resource "openstack_identity_project_v3" "attendance" {
  name        = var.project_name
  description = "Mini-projet Cloud ENSA - gestion d'absence par reconnaissance faciale"
  enabled     = true
}

resource "openstack_identity_user_v3" "service" {
  name               = var.service_user_name
  description        = "Compte de service des microservices (acces Swift)"
  default_project_id = openstack_identity_project_v3.attendance.id
  password           = var.service_user_password
  enabled            = true

  # Compte technique : pas de changement de mot de passe force a la 1re connexion
  ignore_change_password_upon_first_use = true
}

data "openstack_identity_role_v3" "member" {
  name = "member"
}

resource "openstack_identity_role_assignment_v3" "service_member" {
  project_id = openstack_identity_project_v3.attendance.id
  user_id    = openstack_identity_user_v3.service.id
  role_id    = data.openstack_identity_role_v3.member.id
}

# Roles applicatifs optionnels (mapping Keystone -> roles de l'application)
resource "openstack_identity_role_v3" "app" {
  for_each = var.create_app_roles ? toset(["teacher", "attendance_admin"]) : toset([])
  name     = each.key
}

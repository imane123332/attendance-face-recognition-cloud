variable "auth_url" {
  description = "URL publique de Keystone v3, ex. http://<DEVSTACK_HOST_IP>/identity/v3 (DevStack) ou http://<IP>:5000/v3"
  type        = string
}

variable "region" {
  description = "Region OpenStack"
  type        = string
  default     = "RegionOne"
}

variable "project_name" {
  description = "Projet Keystone de l'application (valeur figee par l'equipe)"
  type        = string
  default     = "attendance"
}

variable "service_user_name" {
  description = "Compte de service utilise par les microservices pour acceder a Swift"
  type        = string
  default     = "attendance-svc"
}

variable "service_user_password" {
  description = "Mot de passe du compte de service. A fournir via TF_VAR_service_user_password, jamais dans un fichier commite."
  type        = string
  sensitive   = true
}

variable "create_app_roles" {
  description = "Creer les roles applicatifs optionnels teacher et attendance_admin"
  type        = bool
  default     = true
}

variable "photo_container" {
  type    = string
  default = "attendance-photos"
}

variable "reference_container" {
  type    = string
  default = "student-references"
}

variable "photo_retention_days" {
  description = "Duree de conservation des photos de seance (RGPD : minimisation). Appliquee par objet via X-Delete-After."
  type        = number
  default     = 90
}

variable "reference_retention_days" {
  description = "Duree de conservation des photos de reference (ex. fin d'annee universitaire)."
  type        = number
  default     = 365
}

variable "enable_versioning" {
  description = "Versioning Swift sur student-references. Necessite allow_object_versioning = true cote Swift (desactive par defaut sur DevStack)."
  type        = bool
  default     = false
}

variable "create_test_objects" {
  description = "Deposer un objet de test dans chaque conteneur (preuve d'upload, expire automatiquement)"
  type        = bool
  default     = true
}

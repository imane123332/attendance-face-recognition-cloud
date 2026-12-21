output "project_id" {
  value = openstack_identity_project_v3.attendance.id
}

output "service_user_id" {
  value = openstack_identity_user_v3.service.id
}

output "swift_containers" {
  value = { for k, c in openstack_objectstorage_container_v1.this : k => {
    read_acl  = c.container_read
    write_acl = c.container_write
  } }
}

# Valeurs a reporter (sans le mot de passe) dans le ConfigMap/Secret Kubernetes
output "app_storage_settings" {
  value = {
    STORAGE_BACKEND            = "swift"
    OS_AUTH_URL                = var.auth_url
    OS_PROJECT_NAME            = var.project_name
    OS_USERNAME                = var.service_user_name
    OS_REGION_NAME             = var.region
    SWIFT_CONTAINER_PHOTOS     = var.photo_container
    SWIFT_CONTAINER_REFERENCES = var.reference_container
  }
}

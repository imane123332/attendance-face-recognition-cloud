# ---------- Stockage objet Swift ("blob storage") ----------
# Les photos ne vont JAMAIS dans PostgreSQL : seules les references (conteneur + cle
# d'objet) y sont stockees. Les conteneurs sont crees dans le compte du projet attendance.

locals {
  # ACL Swift au format "<project_id>:<user_id>" : seul le compte de service peut lire/ecrire.
  # Aucune entree ".r:*" -> pas de lecture publique / anonyme (donnees biometriques, RGPD).
  service_acl = "${openstack_identity_project_v3.attendance.id}:${openstack_identity_user_v3.service.id}"

  containers = {
    (var.photo_container) = {
      purpose        = "photos de groupe prises en seance"
      retention_days = var.photo_retention_days
      versioning     = false
    }
    (var.reference_container) = {
      purpose        = "photos de reference des etudiants (biometrie)"
      retention_days = var.reference_retention_days
      versioning     = var.enable_versioning
    }
  }
}

resource "openstack_objectstorage_container_v1" "this" {
  provider = openstack.service
  for_each = local.containers

  name            = each.key
  container_read  = local.service_acl
  container_write = local.service_acl
  versioning      = each.value.versioning

  # Metadonnees de gouvernance (X-Container-Meta-*) : documentent la politique
  # appliquee ; la suppression effective est faite par objet via X-Delete-After.
  metadata = {
    Purpose        = each.value.purpose
    Data-Class     = "biometric-sensitive"
    Retention-Days = tostring(each.value.retention_days)
    Owner          = var.project_name
  }

  # Protection : refuse de detruire un conteneur non vide (photos reelles)
  force_destroy = false

  depends_on = [openstack_identity_role_assignment_v3.service_member]
}

# Objet de test : prouve l'upload et la retention (supprime automatiquement par
# swift-object-expirer apres la duree de retention du conteneur).
resource "openstack_objectstorage_object_v1" "test" {
  provider = openstack.service
  for_each = var.create_test_objects ? local.containers : {}

  container_name = openstack_objectstorage_container_v1.this[each.key].name
  name           = "_terraform-test.txt"
  content_type   = "text/plain"
  content        = "Objet de test cree par Terraform dans ${each.key} (retention ${each.value.retention_days} jours).\n"
  delete_after   = each.value.retention_days * 86400
}

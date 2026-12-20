#!/usr/bin/env bash
# Keystone (projet attendance, utilisateur attendance-svc, rôles) + conteneurs Swift
# avec ACL / métadonnées de rétention, via Terraform (exigé par l'énoncé).
# shellcheck source=common.sh
source "$(dirname "$0")/common.sh"
require_admin_openrc
load_secrets
command -v terraform >/dev/null || die "terraform introuvable (voir docs/deploiement-devstack.md, section Terraform)"

cd "$REPO_ROOT/infra/terraform" || die "dossier infra/terraform introuvable"
export TF_VAR_auth_url="$OS_AUTH_URL"
export TF_VAR_region="${OS_REGION_NAME:-RegionOne}"
export TF_VAR_service_user_password="$ATTENDANCE_SVC_PASSWORD"

log "terraform init"
terraform init -input=false
log "terraform plan"
terraform plan -input=false -out=attendance.tfplan
log "terraform apply"
terraform apply -input=false attendance.tfplan
rm -f attendance.tfplan
terraform output

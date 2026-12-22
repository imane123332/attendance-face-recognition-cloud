#!/usr/bin/env bash
# shellcheck disable=SC2034  # variables utilisées par les scripts qui sourcent ce fichier
# Fonctions communes aux scripts P1. Ne contient aucun secret.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PRIVATE_DIR="${ATTENDANCE_PRIVATE_DIR:-$HOME/.attendance-private}"   # hors du dépôt, chmod 700
SECRETS_FILE="$PRIVATE_DIR/secrets.env"

# Valeurs figées par l'équipe (TEAM_DEPLOYMENT_PLAN_3_PEOPLE.md)
PROJECT=attendance
SVC_USER=attendance-svc
STACK=attendance-stack
KEYPAIR=attendance-key
IMAGE=ubuntu-22.04
KEY_FILE="$PRIVATE_DIR/attendance-key.pem"

log()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31mERREUR: %s\033[0m\n' "$*" >&2; exit 1; }

require_admin_openrc() {
  [ -n "${OS_AUTH_URL:-}" ] || die "Charger d'abord les identifiants admin : source ~/devstack/openrc admin admin"
  command -v openstack >/dev/null || die "client 'openstack' introuvable"
}

load_secrets() {
  [ -f "$SECRETS_FILE" ] || die "Secrets absents : lancer d'abord 00-init-secrets.sh"
  # shellcheck disable=SC1090
  source "$SECRETS_FILE"
}

# Exécute une commande openstack en tant que compte de service, dans le projet attendance
# (c'est là que se trouvent les conteneurs Swift utilisés par l'application).
as_svc() {
  load_secrets
  env -u OS_TOKEN -u OS_CLOUD -u OS_PROJECT_ID -u OS_TENANT_ID -u OS_TENANT_NAME \
    OS_USERNAME="$SVC_USER" OS_PASSWORD="$ATTENDANCE_SVC_PASSWORD" \
    OS_PROJECT_NAME="$PROJECT" OS_USER_DOMAIN_ID=default OS_PROJECT_DOMAIN_ID=default \
    "$@"
}
